"""Who buzzed when on a clue (buzz_log.py), as the TV shows it by the names."""
import asyncio

import pytest

from buzzard import storage
from buzzard.buzz_log import BuzzLog
from buzzard.engine import MS
from buzzard.jeopardy import Game


class Table:
    """A game and its log, wired the way the hub does it."""

    def __init__(self):
        self.g, self.log = Game({**storage.load("family-starter"), "daily_doubles": 0}), BuzzLog()
        self.g.select(0, 0)

    def press(self, p, ms):
        self.log.press(self.g, p, int(ms * MS), self.g.press(p, int(ms * MS)))
        self.g.resolve(int(ms * MS))
        return self.view()[p]

    def view(self):
        return self.log.view(self.g)


@pytest.fixture
def t():
    return Table()


def test_later_presses_show_how_far_behind(t):
    assert t.view() == dict.fromkeys("RGBY")
    t.g.open_buzzers()
    assert t.press("G", 1000) == {"first": True, "behind_ms": 0, "early": False, "locked_out": False}
    assert t.press("R", 1084.5)["behind_ms"] == 84.5
    assert t.press("R", 1200)["behind_ms"] == 84.5              # the first press counts
    assert t.press("B", 4500) is None                           # not a try to beat them
    t.g.judge(True)
    assert t.view()["R"]["behind_ms"] == 84.5                   # stays while the answer is up
    t.g.back_to_board()
    assert t.view() == dict.fromkeys("RGBY")


def test_early_and_locked_out(t):
    for p in "RGB":
        t.press(p, 900)
    assert t.view()["R"] == {"first": False, "behind_ms": None, "early": True, "locked_out": False}
    t.g.open_buzzers()
    assert t.press("R", 1000)["locked_out"]                     # before the penalty is over
    t.press("Y", 1100)
    assert t.press("G", 1120)["locked_out"]                     # the same after someone won
    b = t.press("B", 1200)
    assert b["early"] and not b["locked_out"] and b["behind_ms"] == 100
    r = t.press("R", 1300)                                      # tried again, in time
    assert r["locked_out"] and r["behind_ms"] == 200


def test_wrong_answer_starts_a_new_race(t):
    t.press("Y", 0)
    t.g.open_buzzers()
    t.press("G", 1000)
    t.press("R", 1050)
    t.g.judge(False)
    v = t.view()
    assert v["G"] is None and v["R"] is None and v["Y"]["early"]
    assert t.press("G", 1900) is None                           # had their turn
    assert t.press("R", 2000)["first"] and t.press("B", 2030)["behind_ms"] == 30


def test_last_race_stays_when_nobody_is_left(t):
    t.g.active, t.g.buzzer.sitting_out = ("R", "G"), {"B", "Y"}
    t.g.open_buzzers()
    t.press("R", 1000)
    t.view()
    t.g.judge(False)
    t.press("G", 2000)
    assert t.press("B", 2010) is None                           # sits this game out
    t.g.judge(False)
    assert t.g.phase == "reveal" and t.view()["G"]["first"]


def test_handicap_counts(t):
    t.g.buzzer.set_handicap("R", 150)
    t.g.open_buzzers()
    t.press("R", 1000)
    assert t.view()["R"] is None                                # not decided yet
    t.press("G", 1100)
    assert t.view()["G"]["first"] and t.view()["R"]["behind_ms"] == 50


def test_daily_double_has_no_race():
    g = Game({**storage.load("family-starter")}, seed=1)
    log = BuzzLog()
    g.select(*next(iter(g.daily_doubles)))
    assert log.view(g) == dict.fromkeys("RGBY")
    g.daily_double_wager("R", 100)
    log.press(g, "G", 5, g.press("G", 5))
    assert log.view(g) == dict.fromkeys("RGBY")


def test_screens_and_assistants_get_it(client):
    from buzzard.hub import hub
    from buzzard.mcp_server import mcp

    def act(action, **kw):
        assert client.post("/api/action", json={"action": action, **kw}).status_code == 200
    act("load", game_id="family-starter")
    hub.game.daily_doubles = set()
    act("select", category=0, clue=0)
    client.post("/api/press/Y")
    act("open")
    client.post("/api/press/G")
    client.post("/api/press/R")
    b = {p["id"]: p["buzz"] for p in client.get("/api/state").json()["game"]["players"]}
    assert b["G"]["first"] and 0 < b["R"]["behind_ms"] < 3000 and b["Y"]["early"] and b["B"] is None
    assert "behind_ms" in str(asyncio.run(mcp.call_tool("get_status", {})))
    act("end")
