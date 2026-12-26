import asyncio

import pytest

from buzzard import history, storage
from buzzard.engine import MS
from buzzard.hub import hub
from buzzard.jeopardy import Game

ONE = {"value": 200, "clue": "c", "response": "r"}


def small(final=True, dd=False):
    d = {"title": "Small", "daily_doubles": 0, "categories": [
        {"name": "A", "clues": [dict(ONE), {**ONE, "value": 400, "daily_double": dd}]}]}
    if final:
        d["final"] = {"category": "F", "clue": "fc", "response": "fr"}
    return d


def buzz(g, p, t):
    g.press(p, t * MS)
    g.resolve(t * MS)


def test_picker_is_last_correct_player():
    g = Game(small())
    g.select(0, 0); g.open_buzzers(); buzz(g, "B", 1); g.judge(True)
    assert g.picker == "B"


def test_daily_double_flow():
    g = Game(small(dd=True))
    g.picker = "G"
    g.select(0, 1)
    assert g.phase == "dd_wager"
    with pytest.raises(ValueError):
        g.daily_double_wager("G", 5000)          # more than max(score, top value)
    g.daily_double_wager("G", 300)
    g.judge(False)
    assert g.scores["G"] == -300 and g.phase == "reveal"   # no reopening on a Daily Double


def test_random_daily_double_never_in_top_row():
    data = storage.load("family-starter")
    for seed in range(20):
        assert all(qi > 0 for _, qi in Game(data, seed=seed).daily_doubles)


def test_timeout_reveals():
    g = Game(small())
    g.select(0, 0); g.open_buzzers(); g.timeout()
    assert g.phase == "reveal" and g.event["type"] == "timeout"
    assert g.answer_shown is False          # hidden on the TV after a timeout
    g.reveal()                              # host chooses to show it
    assert g.answer_shown is True and g.phase == "reveal"


def test_final_jeopardy():
    g = Game(small())
    g.select(0, 0); g.open_buzzers(); buzz(g, "R", 1); g.judge(True); g.back_to_board()
    g.select(0, 1); g.open_buzzers(); buzz(g, "Y", 2); g.judge(True); g.back_to_board()
    assert g.phase == "final_wager" and set(g.finalists) == {"R", "Y"}
    g.final_wager("R", 200)
    with pytest.raises(ValueError):
        g.final_wager("Y", 9999)
    g.final_wager("Y", 100)
    g.final_clue()
    g.final_judge("R", False)
    assert g.phase == "final_clue"
    g.final_judge("Y", True)
    assert g.phase == "done" and g.scores == {"R": 0, "G": 0, "B": 0, "Y": 500}
    assert g.leaders() == ["Y"]


def final_clue(settings=None, now=None):
    """A game with red and yellow in the final, and its clue on screen."""
    g = Game(small(), settings=settings, clock=lambda: now[0]) if now else Game(small(), settings=settings)
    g.select(0, 0); g.open_buzzers(); buzz(g, "R", 1); g.judge(True); g.back_to_board()
    g.select(0, 1); g.open_buzzers(); buzz(g, "Y", 2); g.judge(True); g.back_to_board()
    with pytest.raises(ValueError):
        g.final_timer()                         # not before the clue
    g.final_clue()
    return g


def test_final_timer():
    now = [100.0]
    g = final_clue(now=now)
    assert g.snapshot()["final"]["timer"] == "ready" and g.snapshot()["final"]["timer_s"] == 30
    assert g.next_due() is None and g.snapshot()["deadline"] is None
    g.host_button()
    assert g.snapshot()["deadline"] == g.next_due() == 130.0
    now[0] = 110.0
    g.host_button()                             # a second press doesn't start it over ...
    assert g.deadline == 130.0
    g.final_timer()                             # ... the host page can
    assert g.deadline == 140.0
    g.settings = {**g.settings, "final_timer_s": 60}
    assert g.snapshot()["final"]["timer_s"] == 30       # the one that's running stays as it is
    assert g.tick() is False
    now[0] = 140.0
    assert g.tick() is True and g.event["type"] == "timeout"
    assert g.phase == "final_clue" and g.snapshot()["final"]["timer"] == "up" and g.next_due() is None
    g.final_judge("R", False); g.final_judge("Y", True)
    assert g.phase == "done"


def test_judging_ends_the_final_timer():
    g = final_clue()
    g.final_timer()
    g.final_judge("R", True)
    assert g.next_due() is None and g.snapshot()["final"]["timer"] == "up"
    with pytest.raises(ValueError):
        g.final_timer()


def test_final_timer_off():
    g = final_clue({"final_timer_s": 0})
    g.host_button()
    assert g.snapshot()["final"]["timer"] == "off" and g.next_due() is None
    with pytest.raises(ValueError):
        g.final_timer()


def test_final_timer_on_the_hub(monkeypatch):
    async def run():
        gid = storage.save(small(), "small-final", overwrite=True)
        await hub.do("load", game_id=gid)
        with pytest.raises(ValueError):
            await hub.do("settings", final_timer_s=301)
        await hub.do("settings", final_timer_s=1)
        for q, p in ((0, "red"), (1, "yellow")):
            await hub.do("select", category=0, clue=q)
            await hub.do("open")
            await hub.handle_press(p[0].upper(), (q + 1) * 10**9)
            await hub.do("correct")
            await hub.do("board")
        await hub.do("final_clue")
        await hub.do("final_timer")
        assert hub.snapshot()["deadline"] and hub.game.ring()["mode"] == "pulse"
        assert hub.state(host=False)["game"]["final"]["timer"] == "running"      # the TV sees it too
        for _ in range(60):
            await asyncio.sleep(0.05)
            if hub.snapshot()["final"]["timer"] == "up":
                break
        assert hub.snapshot()["final"]["timer"] == "up" and hub.game.message == "Time's up!"
        await hub.do("settings", final_timer_s=30)
        await hub.do("load", game_id="family-starter")
        storage.delete(gid)
    asyncio.run(run())


def test_no_final_ends_game():
    g = Game(small(final=False))
    for qi in (0, 1):
        g.select(0, qi); g.reveal(); g.back_to_board()
    assert g.phase == "done"


def test_buzz_timer_starts_when_a_game_reuses_an_old_address():
    """Python gives a new game the memory address of one that's gone, so id() can't tell them apart."""
    async def run():
        gid = storage.save(small(final=False), "small-hub", overwrite=True)
        await hub.do("load", game_id=gid)
        hub._timer_key = (id(hub.game), 1)          # what an earlier game at this address left behind
        await hub.do("settings", buzz_timeout_s=0.01)
        await hub.do("select", category=0, clue=0)
        await hub.do("open")
        assert hub.game.open_seq == 1
        await asyncio.sleep(0.05)
        assert hub.game.phase == "reveal"
        await hub.do("settings", buzz_timeout_s=5)
    asyncio.run(run())


def test_hub_timer_handicap_and_history():
    async def run():
        gid = storage.save(small(final=False), "small-hub", overwrite=True)
        await hub.do("load", game_id=gid)
        await hub.do("name", player="red", name="Dad")
        await hub.do("handicap", player="red", ms=150)
        assert history.get_player("Dad")["handicap_ms"] == 150
        await hub.do("settings", buzz_timeout_s=0.05)
        await hub.do("select", category=0, clue=0)
        await hub.do("open")
        await asyncio.sleep(0.15)
        assert hub.game.phase == "reveal"          # nobody buzzed: time's up
        await hub.do("board")
        await hub.do("select", category=0, clue=1)
        await hub.do("open")
        await hub.handle_press("R", 0)
        await hub.do("correct")
        await hub.do("board")
        assert hub.game.phase == "done"
        board = {r["name"]: r for r in history.leaderboard()}
        assert board["Dad"]["wins"] >= 1
        await hub.do("settings", buzz_timeout_s=5)
    asyncio.run(run())


def test_end_game_early():
    import asyncio
    import pytest
    from buzzard import history, storage
    from buzzard.hub import hub

    async def run():
        gid = storage.save(small(final=False), "small-end", overwrite=True)
        await hub.do("load", game_id=gid)
        with pytest.raises(ValueError):
            await hub.do("end")                       # nothing to end on the title screen
        await hub.do("name", player="red", name="Mom")
        before = len(history.recent(100))
        await hub.do("start")
        await hub.do("adjust", player="red", delta=400)
        await hub.do("end")
        g = hub.game
        assert not g.started and g.game_id == gid
        assert all(p["score"] == 0 for p in g.snapshot()["players"])
        assert g.names["R"] == "Mom"                 # names kept
        assert len(history.recent(100)) == before    # nothing recorded
    asyncio.run(run())
