"""Press your button to join."""
import asyncio
import time

import pytest

from buzzard import storage
from buzzard.hub import hub
from buzzard.jeopardy import Game
from tests.test_rules import buzz, small


def test_join_then_only_they_play():
    g = Game(small())
    assert g.press("R", 1) == "joined" and g.press("R", 2) == "ignored"   # a bounce, not a second press
    g.press("B", 3)
    assert g.event["type"] == "joined" and g.snapshot()["players"][0]["joined"]
    g.start()
    assert g.active == ("R", "B")
    g.select(0, 0); g.open_buzzers()
    assert g.press("G", 10) == "ignored"                      # sitting out: button does nothing
    buzz(g, "B", 11); g.judge(True); g.back_to_board()
    assert [p["playing"] for p in g.snapshot()["players"]] == [True, False, True, False]
    g.select(0, 1); g.open_buzzers(); buzz(g, "R", 20); g.judge(False)
    assert g.phase == "open"                                  # Blue can still buzz; G/Y aren't counted
    buzz(g, "B", 30); g.judge(False)
    assert g.phase == "reveal"                                # everyone playing has tried


def test_nobody_joined_means_everyone_plays():
    g = Game(small())
    g.start()
    assert g.active == ("R", "G", "B", "Y")


def test_leaders_and_final_only_count_players():
    g = Game(small())
    g.join("G"); g.join("Y"); g.start()
    g.scores["R"] = 5000                                      # not playing: doesn't win
    g.scores["G"] = 200
    assert g.leaders() == ["G"]


def test_host_and_mcp_can_check_players_in():
    async def run():
        gid = storage.save(small(), "small-join", overwrite=True)
        await hub.do("load", game_id=gid)
        await hub.do("join", player="green")
        await hub.do("join", player="yellow")
        await hub.do("leave", player="yellow")
        assert hub.game.joined == {"G"}
        await hub.handle_press("B", time.monotonic_ns())      # a real button press joins too
        assert hub.game.joined == {"G", "B"}
        await hub.do("start")
        with pytest.raises(ValueError):
            await hub.do("join", player="red")                # too late
        await hub.do("end")                                   # same players carry over
        assert hub.game.joined == {"G", "B"}
        hub.game.joined.clear()                               # leave the shared hub as found
    asyncio.run(run())


def test_second_press_drops_out_again():
    g = Game(small())
    s = 1_000_000_000
    assert g.press("R", 1 * s) == "joined"
    assert g.press("R", 2 * s) == "left" and g.event["type"] == "left" and "R" not in g.joined
    assert g.press("R", 3 * s) == "joined"
    assert g.press("G", 3 * s) == "joined" and g.press("G", 4 * s) == "left"
    g.start()
    assert g.active == ("R",)
    assert g.press("R", 5 * s) != "left"                     # after the start, presses are buzzes
