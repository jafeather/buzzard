"""Read the five buttons on the Pi's GPIO with libgpiod (python3-libgpiod, v2 API).

Wiring (docs/wiring.md): each button shorts its GPIO to ground through 1 kOhm,
with 100 nF to ground and the Pi's internal pull-up. Pressed = falling edge.

Order matters more than anything here, so every edge carries the kernel's
timestamp (CLOCK_MONOTONIC, the same clock as time.monotonic_ns()) and that
timestamp, not the time Python got around to reading it, goes to
Hub.handle_press(). Contact bounce is filtered in software (Debouncer) instead
of the kernel's debounce, because kernel debounce on the Pi is emulated with a
timer and would replace the precise edge time with the timer's.
"""
from __future__ import annotations

import asyncio
import glob
import logging
import threading
import time
from collections import deque
from datetime import timedelta

log = logging.getLogger("buzzard.gpio")

# BCM GPIO number -> button. Header pins: H 37, R 35, G 33, B 31, Y 29 (docs/wiring.md).
PINS = {26: "H", 19: "R", 13: "G", 6: "B", 5: "Y"}
STABLE_NS = 20_000_000    # a press counts only after the line sat released this long


class Debouncer:
    """Turns raw edges into presses.

    A falling edge is a press only if the button is up and its line has been
    high for at least STABLE_NS. Bounces right after a press (fall-rise-fall) and
    after a release (rise-fall-rise) are therefore ignored, and the press keeps
    the timestamp of its very first edge.
    """

    def __init__(self, stable_ns: int = STABLE_NS) -> None:
        self.stable_ns = stable_ns
        self.last_rise: dict[str, int] = {}
        self.down: dict[str, bool] = {}

    def edge(self, button: str, falling: bool, ts: int) -> bool:
        """Feed one edge; True if it is a new press."""
        if falling:
            ok = (not self.down.get(button)
                  and ts - self.last_rise.get(button, -10 ** 18) >= self.stable_ns)
            if ok:
                self.down[button] = True
            return ok
        self.last_rise[button] = ts
        self.down[button] = False
        return False


def find_chip() -> str:
    """The Pi's main GPIO controller (its /dev/gpiochipN number varies by kernel)."""
    import gpiod
    for path in sorted(glob.glob("/dev/gpiochip*")):
        try:
            with gpiod.Chip(path) as chip:
                label = chip.get_info().label
        except OSError:
            continue
        if "bcm2711" in label or "bcm2835" in label:
            return path
    return "/dev/gpiochip0"


class ButtonReader:
    """Background thread: GPIO edges -> hub.handle_press(button, kernel_ts)."""

    def __init__(self, hub, loop: asyncio.AbstractEventLoop) -> None:
        self.hub, self.loop = hub, loop
        self.debounce = Debouncer()
        self.error: str | None = None
        self.chip: str | None = None
        self.edges = 0
        self.recent: deque = deque(maxlen=30)    # raw accepted presses, for /diag
        self._req = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        try:
            import gpiod
            from gpiod.line import Bias, Direction, Edge
            self.chip = find_chip()
            self._req = gpiod.request_lines(
                self.chip, consumer="buzzard",
                config={tuple(PINS): gpiod.LineSettings(
                    direction=Direction.INPUT, bias=Bias.PULL_UP, edge_detection=Edge.BOTH)})
        except Exception as e:  # no gpiod module, no chip, line busy, no permission
            self.error = f"buttons unavailable ({type(e).__name__}: {e}); check python3-libgpiod and the gpio group"
            log.error(self.error)
            return
        # Lines already held down at start (stuck button, shorted cable) must be released first.
        for pin, held in self.levels().items():
            if held:
                self.debounce.down[PINS[pin]] = True
                log.warning("button %s is held down at start; ignoring it until released", PINS[pin])
        self._thread = threading.Thread(target=self._run, name="buzzard-gpio", daemon=True)
        self._thread.start()
        log.info("buttons ready on %s: %s", self.chip,
                 ", ".join(f"{b}=GPIO{p}" for p, b in PINS.items()))

    def levels(self) -> dict[int, bool]:
        """GPIO -> True if the button is pressed right now (line low)."""
        if not self._req:
            return {}
        from gpiod.line import Value
        vals = self._req.get_values(list(PINS))
        return {pin: v == Value.INACTIVE for pin, v in zip(PINS, vals)}

    def _run(self) -> None:
        import gpiod
        falling_type = gpiod.EdgeEvent.Type.FALLING_EDGE
        while not self._stop.is_set():
            try:
                if not self._req.wait_edge_events(timedelta(milliseconds=500)):
                    continue
                for ev in self._req.read_edge_events():
                    self.edges += 1
                    button = PINS.get(ev.line_offset)
                    if button and self.debounce.edge(button, ev.event_type == falling_type,
                                                     ev.timestamp_ns):
                        self.recent.append({"button": button, "ts": ev.timestamp_ns,
                                            "at": time.time()})
                        asyncio.run_coroutine_threadsafe(
                            self.hub.handle_press(button, ev.timestamp_ns, source="gpio"), self.loop)
            except Exception:
                log.exception("GPIO read failed; retrying")
                time.sleep(1)

    def status(self) -> dict:
        lv = {}
        try:
            lv = self.levels()
        except Exception as e:
            self.error = f"reading levels failed: {e}"
        return {"driver": "gpiod" if self._req else "none", "chip": self.chip, "error": self.error,
                "edges": self.edges,
                "buttons": {b: {"gpio": p, "pressed": lv.get(p)} for p, b in PINS.items()}}

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)
        if self._req:
            self._req.release()
