"""The buzzer test (fairness.py): the countdown, who was first, how far behind, and is a button slow."""
import asyncio
import time

import pytest

from buzzard import fairness
from buzzard.engine import MS
from buzzard.fairness import BuzzTest
from buzzard.hub import hub


def play(test, **ms):
    """One round; ms after GO per player."""
    test.go(test.go_ns + 10 ** 10)
    for p, t in sorted(ms.items(), key=lambda x: -x[1]):       # handled last-pressed first, on purpose
        test.press(p, test.go_ns + int(t * MS))
    assert test.tick(test.go_ns + int(4e9))


def by_id(view):
    return {p["id"]: p for p in view["players"]}


def test_order_comes_from_press_times():
    t = BuzzTest(0)
    play(t, R=230, G=200.5, B=310, Y=205)
    v = t.view(t.go_ns + int(5e9), 1000.0)
    p = by_id(v)
    assert v["phase"] == "result" and v["winner"] == "G"
    assert [p[x]["place"] for x in "GYRB"] == [1, 2, 3, 4]
    assert p["G"]["behind_ms"] == 0 and p["R"]["behind_ms"] == 29.5 and p["B"]["after_go_ms"] == 310


def test_early_repeated_and_missing_presses():
    t = BuzzTest(0)
    t.go(0)
    go = t.go_ns
    assert t.press("R", go - 2 * 10 ** 9) == "ignored"          # fiddling before the count: may still play
    assert t.press("R", go + 200 * MS) == "test"
    assert t.press("R", go + 100 * MS) == "ignored"             # only the first counts
    assert t.press("G", go - 30 * MS) == "test, early"
    assert t.press("G", go + 5 * MS) == "ignored"
    assert t.press("B", go + 4000 * MS) == "ignored"            # too late
    assert not t.tick(go + 10 ** 9)                             # still waiting for blue and yellow
    with pytest.raises(ValueError):
        t.go(go + 10 ** 9)
    assert t.tick(go + int(3.2e9))
    p = by_id(t.view(go + int(4e9), 0))
    assert p["G"]["early_ms"] == 30 and p["G"]["place"] is None and p["R"]["place"] == 1
    assert p["B"]["place"] is None and p["B"]["early_ms"] is None
    assert p["R"]["total"]["rounds"] == 0 and p["R"]["total"]["wins"] == 1 and p["G"]["total"]["early"] == 1     # nobody to compare with


def test_round_ends_when_all_have_pressed_but_not_before_go():
    t = BuzzTest(0)
    t.go(0)
    for p in "RGBY":
        t.press(p, t.go_ns - 10 * MS)
    assert not t.tick(t.go_ns - 5 * MS)
    assert t.tick(t.go_ns) and t.view(t.go_ns, 0)["winner"] is None


def test_verdict_finds_the_slow_button():
    t = BuzzTest(0)
    for i in range(4):
        play(t, R=200 + i, G=210 - i, B=320, Y=205)
    v = t.view(t.go_ns + 10 ** 10, 0)
    assert v["verdict"] == {"kind": "more", "slow": [], "rounds_left": 1}
    play(t, R=200, G=210, B=320, Y=205)
    v = t.view(t.go_ns + 10 ** 10, 0)
    assert v["verdict"]["kind"] == "slow" and v["verdict"]["slow"] == ["B"]
    assert by_id(v)["B"]["total"]["late_ms"] == 115


def test_people_being_people_is_not_a_slow_button():
    t = BuzzTest(0)
    for r in ((200, 260, 230, 215), (270, 205, 220, 240), (210, 230, 290, 205), (225, 215, 200, 280), (240, 220, 210, 205)):
        play(t, **dict(zip("RGBY", r)))
    assert t.view(t.go_ns + 10 ** 10, 0)["verdict"]["kind"] == "even"


def test_on_the_hub(client, monkeypatch):
    monkeypatch.setattr(fairness, "COUNT_S", 0.3)
    monkeypatch.setattr(fairness, "LEAD_S", 0)

    def do(step):
        return client.post("/api/action", json={"action": "buzz_test", "step": step})

    client.post("/api/action", json={"action": "load", "game_id": hub.game.game_id})
    joined = set(hub.game.joined)
    assert "buzz_test" not in client.get("/api/state").json()       # only while it's on the TV
    assert do("nonsense").status_code == 400
    assert do("open").status_code == 200
    assert client.get("/api/state").json()["buzz_test"]["phase"] == "ready"
    client.post("/api/press/H")                                     # the host button starts it, not the game
    assert not hub.game.started and hub.buzz_test.running
    while time.monotonic_ns() < hub.buzz_test.go_ns:
        time.sleep(0.01)
    for b in "YRGB":
        client.post(f"/api/press/{b}")
    view = client.get("/api/diag").json()["buzz_test"]
    assert view["phase"] == "result" and view["winner"] == "Y" and view["rounds"] == 1
    assert {p["place"] for p in view["players"]} == {1, 2, 3, 4} and view["players"][0]["name"]
    assert hub.game.joined == joined and not hub.game.started       # the game saw none of it
    do("clear")
    assert hub.buzz_test.view(0, 0)["rounds"] == 0
    client.post("/api/action", json={"action": "start"})            # going on with the game ends the test
    assert hub.game.started and hub.buzz_test is None
    client.post("/api/action", json={"action": "select", "category": 0, "clue": 0})
    assert do("open").status_code == 400 and hub.buzz_test is None  # not during a clue
    client.post("/api/action", json={"action": "end"})


def test_leaves_the_tv_by_itself(client, monkeypatch):
    monkeypatch.setattr(fairness, "IDLE_S", 0.1)
    client.post("/api/action", json={"action": "buzz_test", "step": "open"})
    time.sleep(0.4)
    assert client.get("/api/state").json().get("buzz_test") is None


def test_ring_follows_the_test():
    from buzzard import lights
    from buzzard.ring import RingDriver
    driver, hub.buzz_test = RingDriver(hub), BuzzTest(0)
    try:
        now = driver._t0 + 10
        hub.buzz_test.go(time.monotonic_ns())
        assert driver.compute(now) != lights.fill((255, 255, 255))
        hub.buzz_test.go_ns = time.monotonic_ns()
        assert driver.compute(now) == lights.fill((255, 255, 255))
        hub.buzz_test.press("B", hub.buzz_test.go_ns + MS)
        hub.buzz_test.running = False
        assert driver.compute(now) == lights.fill(lights.hex_rgb(driver._led["B"]))
    finally:
        hub.buzz_test = None


def test_mcp_tool_is_local_only():
    from buzzard.mcp_server import CLOUD_HOST_TOOLS, CLOUD_TOOLS, mcp

    async def run():
        out = await mcp.call_tool("buzz_test", {"action": "open"})
        assert hub.buzz_test
        await mcp.call_tool("buzz_test", {"action": "close"})
        return out
    assert "ready" in str(asyncio.run(run())) and hub.buzz_test is None
    assert "buzz_test" not in CLOUD_TOOLS | CLOUD_HOST_TOOLS
