"""Fixing a judgement after the fact."""
import asyncio

import pytest

from buzzard import history, storage
from buzzard.hub import hub
from buzzard.jeopardy import Game
from tests.test_rules import buzz, small


def test_wrong_tap_fixed_on_the_live_clue():
    g = Game(small())
    g.select(0, 0); g.open_buzzers(); buzz(g, "R", 1); g.judge(False)   # meant Correct
    buzz(g, "G", 2); g.judge(False)
    buzz(g, "B", 3); g.judge(False)
    buzz(g, "Y", 4); g.judge(False)
    assert g.phase == "reveal" and g.scores["R"] == -200
    g.rejudge(0, 0, {"R": True})                 # only Red answered, and was right
    assert g.scores == {"R": 200, "G": 0, "B": 0, "Y": 0} and g.picker == "R"
    g.back_to_board()
    assert g.snapshot()["categories"][0]["clues"][0]["outcome"]["results"] == {"R": True}


def test_fix_an_earlier_clue_keeps_the_current_picker():
    g = Game(small(final=False))
    g.select(0, 0); g.open_buzzers(); buzz(g, "R", 1); g.judge(True); g.back_to_board()
    g.select(0, 1); g.open_buzzers(); buzz(g, "B", 2); g.judge(True)
    g.rejudge(0, 0, {"R": False, "G": True})     # Red was actually wrong, Green right
    assert g.scores == {"R": -200, "G": 200, "B": 400, "Y": 0}
    assert g.picker == "B"                       # still the last clue's winner
    assert g.corrections[-1]["after"] == {"R": False, "G": True}


def test_rules():
    g = Game(small(final=False))
    with pytest.raises(ValueError):
        g.rejudge(0, 0, {"R": True})             # not played yet
    g.select(0, 0); g.open_buzzers(); buzz(g, "R", 1)
    with pytest.raises(ValueError):
        g.rejudge(0, 0, {"R": True})             # still being judged
    g.judge(True)
    with pytest.raises(ValueError):
        g.rejudge(0, 0, {"R": True, "G": True})  # two right
    g.rejudge(0, 0, {})                          # nobody answered after all
    assert all(v == 0 for v in g.scores.values())


def test_daily_double_player_and_wager():
    g = Game(small(dd=True))
    g.select(0, 0); g.open_buzzers(); buzz(g, "G", 1); g.judge(True); g.back_to_board()
    g.select(0, 1); g.daily_double_wager("G", 300); g.judge(False)
    assert g.scores["G"] == -100
    with pytest.raises(ValueError):
        g.rejudge(0, 1, {"G": True, "R": False})
    g.rejudge(0, 1, {"G": True}, wager=400)
    assert g.scores["G"] == 600


def test_final_and_leaderboard_resaved():
    async def run():
        gid = storage.save(small(), "small-fix", overwrite=True)
        await hub.do("load", game_id=gid)
        await hub.do("name", player="red", name="Fixy")
        await hub.do("name", player="yellow", name="Wins")
        await hub.do("start")
        for qi, p in ((0, "R"), (1, "Y")):
            await hub.do("select", category=0, clue=qi)
            await hub.do("open")
            buzz(hub.game, p, 1 + qi)
            await hub.do("correct")
            await hub.do("board")
        await hub.do("final_wager", player="R", amount=200)
        await hub.do("final_wager", player="Y", amount=100)
        await hub.do("final_clue")
        await hub.do("final_judge", player="R", correct=False)
        await hub.do("final_judge", player="Y", correct=False)
        assert hub.game.phase == "done" and hub.game.leaders() == ["Y"]
        rows = lambda: {r["name"]: r for r in history.recent(50) if r["title"] == "Small"}
        n = len(history.recent(500))
        await hub.do("final_rejudge", player="red", correct=True)        # Red was right
        assert hub.game.scores["R"] == 400 and hub.game.leaders() == ["R"]
        assert hub.game.message.startswith("Fixy")
        assert rows()["Fixy"]["score"] == 400 and rows()["Fixy"]["won"] == 1
        assert rows()["Wins"]["won"] == 0
        assert len(history.recent(500)) == n                              # replaced, not added
        await hub.do("rejudge", category=0, clue=0, results={"red": False})
        assert rows()["Fixy"]["score"] == 0
    asyncio.run(run())
