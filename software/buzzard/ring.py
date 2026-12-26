"""Drive the 16 WS2812 LEDs on the lid over SPI (GPIO10 / MOSI, /dev/spidev0.0).

Each WS2812 bit is sent as one SPI byte at 6.4 MHz (the same trick Adafruit's
neopixel_spi uses): 0 -> 0b11000000, 1 -> 0b11111000. That needs only `spidev`,
no root and no PWM/DMA channel, and it tolerates the small gaps the Pi's SPI
sometimes leaves between bytes. Needs `dtparam=spi=on` and a fixed core clock
(`core_freq=500`, `core_freq_min=500`) so the SPI clock doesn't drift.

    python -m buzzard.ring off      # all LEDs off (systemd runs this when the app stops)
    python -m buzzard.ring test     # cycle red, green, blue, yellow, white, rainbow
"""
from __future__ import annotations

import asyncio
import logging
import os
import re
import sys
import time

from . import lights, ringcal
from .fairness import COUNT_S

log = logging.getLogger("buzzard.ring")

SPI_HZ = 6_400_000
BIT0, BIT1 = 0b11000000, 0b11111000
RESET_BYTES = 240                     # ~300 us of low between frames
# Cap from wiring.md: 16 LEDs at full white draw ~0.9 A from the Pi's 5 V pin. 0.5 keeps it ~0.45 A.
MAX_BRIGHTNESS = 0.5
FPS = 30


_LINEAR = [bytes(range(256))] * 3


def encode(pixels: list[lights.Pixel], brightness: float, lut: list[bytes] | None = None) -> bytes:
    """GRB order, MSB first, one SPI byte per WS2812 bit, then the reset gap.
    lut: per-channel (r, g, b) correction tables from ringcal.table() (gamma + white balance)."""
    k = max(0.0, min(MAX_BRIGHTNESS, brightness))
    lr, lg, lb = lut or _LINEAR
    out = bytearray(b"\x00")          # leading low byte so MOSI starts low
    for r, g, b in pixels:
        for v in (lg[int(g)], lr[int(r)], lb[int(b)]):
            v = int(v * k)
            for bit in range(7, -1, -1):
                out.append(BIT1 if v >> bit & 1 else BIT0)
    out += bytes(RESET_BYTES)
    return bytes(out)


class NullStrip:
    """No LEDs (simulator, or SPI missing): just remembers the last frame."""
    name = "none"

    def show(self, data: bytes) -> None:
        pass

    def close(self) -> None:
        pass


class SpiStrip:
    name = "spi"

    def __init__(self, bus: int = 0, device: int = 0) -> None:
        import spidev                 # python3-spidev (apt) or spidev (pip)
        self.spi = spidev.SpiDev()
        self.spi.open(bus, device)
        self.spi.max_speed_hz = SPI_HZ
        self.spi.mode = 0

    def show(self, data: bytes) -> None:
        self.spi.writebytes2(data)

    def close(self) -> None:
        self.spi.close()


def open_strip(want_hardware: bool):
    """The SPI strip on the Pi; a NullStrip in the simulator or if SPI isn't available."""
    if not want_hardware:
        return NullStrip(), None
    try:
        return SpiStrip(), None
    except Exception as e:  # missing module, no /dev/spidev0.0, no permission
        msg = f"LED ring unavailable ({type(e).__name__}: {e}); check dtparam=spi=on and the spi group"
        log.error(msg)
        return NullStrip(), msg


class RingDriver:
    """Renders the hub's game state to the ring 30 times a second."""

    def __init__(self, hub, strip=None, brightness: float | None = None) -> None:
        self.hub = hub
        self.strip = strip or NullStrip()
        self.error: str | None = None
        self.brightness = float(brightness if brightness is not None
                                else os.environ.get("BUZZARD_RING_BRIGHTNESS", MAX_BRIGHTNESS))
        self.pixels: list[lights.Pixel] = lights.fill(lights.OFF)
        self._cal_key = None
        self._lut = None
        self._swap: dict[str, str] = {}
        self._led: dict[str, str] = {}
        self.hold_color: str | None = None            # calibration: show one colour steadily
        self.test_pattern: str | None = None
        self.test_until = 0.0
        self.frames = 0
        self._event_seq = None
        self._event_at = 0.0
        self._task: asyncio.Task | None = None
        self._t0 = time.monotonic()

    # --- control ---------------------------------------------------------------
    def test(self, name: str, seconds: float = 5.0) -> None:
        """Show a test pattern for a while ('auto' returns to the game right away)."""
        if name == "auto":
            self.test_pattern, self.test_until = None, 0.0
            return
        lights.pattern(name, 0)                       # validates the name
        self.test_pattern = name
        self.test_until = time.monotonic() + max(0.5, min(60.0, float(seconds)))

    def show_color(self, color: str, seconds: float = 20.0) -> None:
        """Calibration: hold one colour on the whole ring (it goes through gamma/balance)."""
        if not re.match(r"^#[0-9a-fA-F]{6}$", color):
            raise ValueError("colour must look like #ff0000")
        self.hold_color = color
        self.test_pattern = "hold"
        self.test_until = time.monotonic() + max(0.5, min(120.0, float(seconds)))

    def _theme_ring(self) -> dict | None:
        from . import themes
        now = time.monotonic()
        if now - getattr(self, "_theme_at", -99.0) > 30:        # re-check now and then (date changes)
            self._theme_at = now
            try:
                self._theme = themes.active(getattr(self.hub, "settings", {}) or {})["ring"]
            except Exception:
                self._theme = None
        return self._theme

    def _calibration(self):
        cal = ringcal.current(getattr(self.hub, "settings", {}) or {})
        key = repr(cal)
        if key != self._cal_key:
            self._cal_key, self._lut = key, ringcal.table(cal)
            self._swap, self._led = ringcal.screen_to_led(cal), ringcal.led_colors(cal)
        return self._lut

    def status(self) -> dict:
        return {"driver": self.strip.name, "error": self.error, "brightness": self.brightness,
                "test_pattern": self.test_pattern if time.monotonic() < self.test_until else None,
                "frames": self.frames,
                "pixels": ["#%02x%02x%02x" % p for p in self.pixels]}

    # --- rendering -------------------------------------------------------------
    def compute(self, now: float) -> list[lights.Pixel]:
        t = now - self._t0
        self._calibration()
        if self.test_pattern and now < self.test_until:
            if self.test_pattern == "hold":
                return lights.fill(lights.hex_rgb(self.hold_color))
            player = {"red": "R", "green": "G", "blue": "B", "yellow": "Y"}.get(self.test_pattern)
            if player:                                # player colours as the ring really shows them
                return lights.fill(lights.hex_rgb(self._led[player]))
            return lights.pattern(self.test_pattern, t)
        if t < 1.2:                                   # boot sweep
            return lights.chase((255, 255, 255), t)
        test = getattr(self.hub, "buzz_test", None)
        if test and test.number:
            return self._buzz_test(test)
        g = self.hub.game
        ev = g.event
        if ev.get("seq") != self._event_seq:
            self._event_seq, self._event_at = ev.get("seq"), now
        remaining = limit = None
        if g.phase == "open" and g.deadline:
            limit = float(g.settings.get("buzz_timeout_s") or 0) or None
            remaining = max(0.0, g.deadline - time.time())
        elif g.game_type == "ladder" and g.deadline:  # question timer, or the family talking
            limit = g.deadline_s or None
            remaining = max(0.0, g.deadline - time.time())
        elif g.phase == "final_clue" and g.deadline:  # time to write the final answer down
            limit = g.final_clock_s or None
            remaining = max(0.0, g.deadline - time.time())
        reading_left = None                           # the TV's reading bar, on the ring
        opens_at = self.hub.opens_at
        if g.phase == "reading" and opens_at:
            reading_left = max(0.0, opens_at - time.time()) / self.hub.open_wait
        ring = dict(g.ring())
        ring["color"] = self._swap.get(ring.get("color", "").lower(), ring.get("color", "#000000"))
        return lights.frame(ring, g.started, ev, now - self._event_at, t, self._led,
                            remaining, limit, theme_ring=self._theme_ring(),
                            reading_left=reading_left)

    def _buzz_test(self, test) -> list[lights.Pixel]:
        """The buzzer test: the countdown drains, white = GO, then the winner's colour."""
        left = (test.go_ns - time.monotonic_ns()) / 1e9
        if test.running:
            return lights.drain(lights.READING, left / COUNT_S) if left > 0 else lights.fill((255, 255, 255))
        order = test.ranked(test.presses)
        return lights.fill(lights.hex_rgb(self._led[order[0][0]]) if order else lights.OFF)

    def render(self, now: float | None = None) -> None:
        now = time.monotonic() if now is None else now
        self.pixels = self.compute(now)
        self.strip.show(encode(self.pixels, self.brightness, self._lut))
        self.frames += 1

    async def run(self) -> None:
        # Don't flash an event that happened before the driver started.
        self._event_seq = self.hub.game.event.get("seq")
        while True:
            try:
                self.render()
            except Exception:
                log.exception("ring frame failed")
                await asyncio.sleep(1)
            await asyncio.sleep(1 / FPS)

    def start(self) -> None:
        self._task = asyncio.get_running_loop().create_task(self.run())

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
        try:
            self.strip.show(encode(lights.fill(lights.OFF), 0))
        finally:
            self.strip.close()


def _cli(argv: list[str]) -> int:
    cmd = argv[1] if len(argv) > 1 else "off"
    strip = SpiStrip()
    try:
        if cmd == "off":
            strip.show(encode(lights.fill(lights.OFF), 0))
        elif cmd == "test":
            for name in ("red", "green", "blue", "yellow", "white"):
                print(name)
                strip.show(encode(lights.pattern(name, 0), MAX_BRIGHTNESS))
                time.sleep(1)
            print("rainbow")
            t0 = time.monotonic()
            while (t := time.monotonic() - t0) < 3:
                strip.show(encode(lights.rainbow(t, speed=0.5), MAX_BRIGHTNESS))
                time.sleep(1 / FPS)
            strip.show(encode(lights.fill(lights.OFF), 0))
        else:
            print(__doc__)
            return 2
    finally:
        strip.close()
    return 0


if __name__ == "__main__":
    sys.exit(_cli(sys.argv))
