"""Hardware layer without hardware: debouncing, LED encoding, light effects, and the GPIO
reader driven by a fake libgpiod that replays scripted edges."""
import asyncio
import sys
import time
import types
from enum import Enum

import pytest

from buzzard import lights, ring
from buzzard.engine import COLORS
from buzzard.gpio import STABLE_NS, ButtonReader, Debouncer

MS = 1_000_000


# --- debouncing ----------------------------------------------------------------
def test_debouncer_keeps_first_edge_and_drops_bounce():
    d = Debouncer()
    t = 10_000 * MS
    assert d.edge("R", True, t)                    # press
    assert not d.edge("R", False, t + 1 * MS)      # bounce up
    assert not d.edge("R", True, t + 2 * MS)       # bounce down: not a second press
    assert not d.edge("R", False, t + 300 * MS)    # release
    assert not d.edge("R", True, t + 302 * MS)     # release bounce: not a press
    assert not d.edge("R", False, t + 303 * MS)
    assert d.edge("R", True, t + 303 * MS + STABLE_NS)   # a real second press later


def test_debouncer_buttons_are_independent():
    d = Debouncer()
    assert d.edge("R", True, 100 * MS)
    assert d.edge("G", True, 100 * MS + 1000)      # 1 us later, different button: counts


# --- LED encoding ------------------------------------------------------------------
def test_encode_grb_order_and_brightness_cap():
    data = ring.encode([(255, 0, 0)] + [(0, 0, 0)] * 15, brightness=1.0)
    assert len(data) == 1 + 16 * 24 + ring.RESET_BYTES
    first = data[1:25]
    g, r, b = first[0:8], first[8:16], first[16:24]
    assert set(g) == {ring.BIT0} and set(b) == {ring.BIT0}
    # red 255 capped at 50% -> 127 = 0b01111111
    assert list(r) == [ring.BIT0] + [ring.BIT1] * 7
    assert set(data[25:25 + 15 * 24]) == {ring.BIT0}
    assert data[-ring.RESET_BYTES:] == bytes(ring.RESET_BYTES)


# --- light effects ---------------------------------------------------------------
def frame(ring_state, started=True, event=None, age=10.0, t=0.0, remaining=None, limit=None):
    return lights.frame(ring_state, started, event, age, t, COLORS, remaining, limit)


def test_frames_follow_the_game():
    red = lights.hex_rgb(COLORS["R"])
    assert len(set(frame({"mode": "off"}, started=False, t=1.0))) > 4          # title: rainbow
    assert frame({"mode": "off"}) == lights.fill(lights.OFF)
    assert frame({"mode": "solid", "color": COLORS["R"]}) == lights.fill(red)
    dim = frame({"mode": "dim", "color": "#ffffff"})[0]
    assert 0 < dim[0] < 60
    # buzz-in countdown: half the time left -> half the LEDs lit
    half = frame({"mode": "pulse", "color": "#ffffff"}, remaining=2.5, limit=5.0)
    assert sum(p != lights.OFF for p in half) == 8


def test_reading_countdown_frames():
    def reading(left, **kw):
        return lights.frame({"mode": "dim", "color": "#ffffff"}, True, kw.get("event"), kw.get("age", 10.0),
                            0.0, COLORS, reading_left=left)
    assert reading(1.0) == lights.fill(lights.READING)
    assert reading(0.5) == [lights.OFF] * 8 + [lights.READING] * 8      # clockwise from the top
    assert reading(0.0) == lights.fill(lights.OFF)
    part = reading(1 - 0.5 / 16)                     # the LED whose turn it is fades
    assert 0 < part[0][2] < lights.READING[2] and part[1:] == [lights.READING] * 15
    # an early press still blinks that player's colour over the countdown
    early = reading(0.5, event={"type": "early", "player": "G"}, age=0.01)
    assert early == lights.fill(lights.hex_rgb(COLORS["G"]))


def test_event_animations():
    green = lights.hex_rgb(COLORS["G"])
    early = frame({"mode": "dim", "color": "#ffffff"}, event={"type": "early", "player": "G"}, age=0.01)
    assert early == lights.fill(green)
    fill_start = frame({"mode": "solid", "color": COLORS["G"]}, event={"type": "buzz", "player": "G"}, age=0.06)
    assert 0 < sum(p != lights.OFF for p in fill_start) < 16
    done = frame({"mode": "solid", "color": COLORS["G"]}, event={"type": "buzz", "player": "G"}, age=1.0)
    assert done == lights.fill(green)


def test_patterns_and_bad_name():
    for p in lights.PATTERNS:
        assert len(lights.pattern(p, 0.3)) == 16
    with pytest.raises(ValueError):
        lights.pattern("plaid", 0)


def test_ring_driver_test_mode_and_boot_sweep():
    from buzzard.hub import hub

    shown = []

    class Strip(ring.NullStrip):
        def show(self, data):
            shown.append(data)

    drv = ring.RingDriver(hub, Strip())
    now = time.monotonic()
    drv.render(now)                                # boot sweep: a few LEDs lit
    assert 0 < sum(p != lights.OFF for p in drv.pixels) < 16
    drv.test("blue", 5)
    drv.render(now + 2)
    assert drv.pixels == lights.fill(lights.hex_rgb("#0000ff"))   # the LED blue, not the screen blue
    assert drv.status()["test_pattern"] == "blue"
    drv.test("auto")
    drv.render(now + 2)
    assert drv.status()["test_pattern"] is None
    assert len(shown) == 3
    with pytest.raises(ValueError):
        drv.test("plaid")


# --- GPIO reader with a fake libgpiod ---------------------------------------------------
def install_fake_gpiod(script):
    """script: list of (gpio, falling, ts_ns) delivered as one batch of kernel events."""
    class Type(Enum):
        RISING_EDGE = 1
        FALLING_EDGE = 2

    class Value(Enum):
        INACTIVE = 0
        ACTIVE = 1

    class Ev:
        def __init__(self, off, falling, ts):
            self.line_offset, self.timestamp_ns = off, ts
            self.event_type = Type.FALLING_EDGE if falling else Type.RISING_EDGE

    class Req:
        def __init__(self):
            self.batches = [[Ev(*e) for e in script]]
            self.released = False

        def wait_edge_events(self, timeout):
            if self.batches:
                return True
            time.sleep(0.01)
            return False

        def read_edge_events(self):
            return self.batches.pop(0)

        def get_values(self, offsets):
            return [Value.ACTIVE for _ in offsets]    # all released (pulled high)

        def release(self):
            self.released = True

    gpiod = types.ModuleType("gpiod")
    line = types.ModuleType("gpiod.line")
    line.Bias = Enum("Bias", "PULL_UP")
    line.Direction = Enum("Direction", "INPUT")
    line.Edge = Enum("Edge", "BOTH")
    line.Value = Value
    gpiod.line = line
    gpiod.EdgeEvent = types.SimpleNamespace(Type=Type)
    gpiod.LineSettings = lambda **kw: kw
    gpiod.Chip = None
    gpiod.request_lines = lambda path, consumer, config: Req()
    sys.modules["gpiod"], sys.modules["gpiod.line"] = gpiod, line


def test_button_reader_passes_kernel_timestamps(monkeypatch):
    t0 = time.monotonic_ns() - 50 * MS
    install_fake_gpiod([
        (19, True, t0 + 2 * MS),      # red (GPIO19) presses...
        (19, False, t0 + 3 * MS),     # ...bounces
        (19, True, t0 + 4 * MS),
        (13, True, t0 + 2 * MS + 300),  # green (GPIO13), 0.3 us after red
        (26, True, t0),               # host (delivered last, but earliest timestamp)
    ])
    try:
        calls = []

        class FakeHub:
            async def handle_press(self, button, ts, source="sim"):
                calls.append((button, ts, source))

        async def run():
            r = ButtonReader(FakeHub(), asyncio.get_running_loop())
            r.start()
            assert r.error is None
            for _ in range(100):
                if len(calls) == 3:
                    break
                await asyncio.sleep(0.01)
            st = r.status()
            r.stop()
            return st

        st = asyncio.run(run())
        assert sorted(calls, key=lambda c: c[1]) == [
            ("H", t0, "gpio"), ("R", t0 + 2 * MS, "gpio"), ("G", t0 + 2 * MS + 300, "gpio")]
        assert st["edges"] == 5 and st["buttons"]["R"]["pressed"] is False
    finally:
        sys.modules.pop("gpiod", None)
        sys.modules.pop("gpiod.line", None)


def test_hardware_order_decides_the_winner():
    """Red's edge is earlier by 0.3 us even though green's press reaches the hub first."""
    from buzzard import storage
    from buzzard.hub import hub

    async def run():
        await hub.do("load", game_id=storage.list_all()[0]["id"])
        await hub.do("handicap", player="red", ms=0)
        await hub.do("handicap", player="green", ms=0)
        await hub.do("start")
        ci, qi = next((c, q) for c in range(len(hub.game.data["categories"])) for q in range(3)
                      if (c, q) not in hub.game.daily_doubles)
        await hub.do("select", category=ci, clue=qi)
        await hub.do("open")
        t = time.monotonic_ns()
        # with no handicap the first press handled wins at once, so feed the earlier one first
        # the way the kernel delivers them (in timestamp order)
        await hub.handle_press("R", t, source="gpio")
        await hub.handle_press("G", t + 300, source="gpio")
        assert hub.game.buzzer.winner == "R"
        assert hub.press_log[-2]["result"] == "won"
        assert hub.press_log[-1]["result"] == "ignored"
        await hub.do("wrong")
        await hub.do("reveal")
        await hub.do("board")
    asyncio.run(run())


def test_diag_page_api_and_mcp_tools(client):
    from tests.test_mcp import call, tool_names
    assert {"get_diagnostics", "test_ring"} <= tool_names()
    assert client.get("/diag").status_code == 200
    rep = client.get("/api/diag").json()
    assert rep["mode"] == "simulator"
    assert rep["ring"]["driver"] == "none" and len(rep["ring"]["pixels"]) == 16
    assert {"hostname", "version", "throttled"} <= set(rep["system"])
    assert client.post("/api/diag/ring", json={"pattern": "green", "seconds": 3}).status_code == 200
    assert client.get("/api/diag").json()["ring"]["test_pattern"] == "green"
    assert client.post("/api/diag/ring", json={"pattern": "plaid"}).status_code == 400
    client.post("/api/press/R")
    assert client.get("/api/diag").json()["presses"][0]["button"] == "R"
    call("test_ring", pattern="auto")
    with pytest.raises(Exception):
        call("test_ring", pattern="plaid")
    assert call("get_diagnostics") is not None


def test_ring_calibration():
    """Gamma kills the small green/blue in a screen red; players get their LED colours."""
    from buzzard import ringcal
    from buzzard.hub import hub
    cal = ringcal.current({})
    lut = ringcal.table(cal)
    assert lut[1][57] <= 6 and lut[0][255] == 255            # green in #e53935: 22% -> 2%
    data = ring.encode([(229, 57, 53)] * 16, 1.0, lut)
    assert data != ring.encode([(229, 57, 53)] * 16, 1.0)
    with pytest.raises(ValueError):
        ringcal.update({}, colors={"R": "red"})
    with pytest.raises(ValueError):
        ringcal.update({}, gamma=9)
    old = dict(hub.settings)
    try:
        hub.calibrate_ring(colors={"red": "#ff1000"}, balance=[1, 0.8, 0.7])
        drv = ring.RingDriver(hub, ring.NullStrip())
        drv.test("red", 5)
        drv.render(time.monotonic() + 2)
        assert drv.pixels[0] == (255, 16, 0)
        assert drv._swap["#e53935"] == "#ff1000"      # the game's red becomes the LED red
        drv.show_color("#123456", 5)
        drv.render(time.monotonic() + 2)
        assert drv.pixels[0] == (0x12, 0x34, 0x56)
        assert hub.calibrate_ring(reset=True)["colors"]["R"] == "#ff0000"
    finally:
        hub.settings.clear(); hub.settings.update(old)
