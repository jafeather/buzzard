"""The automatic catch-up handicap: a player far ahead gets a short buzzer delay."""
import asyncio
import sqlite3
import time

import pytest

from buzzard import history, storage
from buzzard.engine import MS, Buzzer
from buzzard.hub import hub
from buzzard.jeopardy import DEFAULT_CATCH_UP, Game, catch_up_delay

ON = {"on": True}


def data(clues=4, dd=False, final=False):
    d = {"title": "Catch", "daily_doubles": 0, "categories": [{"name": "A", "clues": [
        {"value": 1000 * (i + 1), "clue": f"c{i}", "response": f"r{i}",
         **({"daily_double": True} if dd and i == 0 else {})} for i in range(clues)]}]}
    if final:
        d["final"] = {"category": "F", "clue": "fc", "response": "fr"}
    return d


def game(catch_up=ON, **kw):
    g = Game(data(**kw), catch_up=catch_up)
    g.start()
    return g


def delay(g, p):
    return g.buzzer.catch_up_ns[p] // MS


def play(g, qi, player, correct=True, t=0):
    g.select(0, qi)
    g.open_buzzers()
    g.press(player, t)
    g.resolve(t + g.buzzer.delay_ns(player))
    g.judge(correct)
    if g.phase == "open":
        g.reveal()
    g.back_to_board()


def test_curve():
    conf = {**DEFAULT_CATCH_UP, "on": True}
    assert [catch_up_delay(x, conf) for x in (0, 2500, 3500, 4000, 6500, 50_000)] == [0, 0, 100, 150, 400, 400]
    assert catch_up_delay(50_000, DEFAULT_CATCH_UP) == 0            # off by default


def test_delay_follows_the_lead_up_and_down():
    g = game()
    play(g, 3, "R")                                                 # R 4000, others 0
    assert delay(g, "R") == 150
    play(g, 2, "G")                                                 # G 3000: the gap closes
    assert delay(g, "R") == 0
    g.adjust("G", 4000)                                             # G 7000: now G is far ahead
    assert delay(g, "R") == 0 and delay(g, "G") == 50
    g.adjust("R", 3000)                                             # a tie for first
    assert not any(g.buzzer.catch_up_ns.values())


def test_only_people_playing_count():
    g = Game(data(), catch_up=ON)
    g.join("R")
    g.start()
    g.adjust("R", 9000)
    assert delay(g, "R") == 0                                       # alone: nobody to catch up


def test_added_to_the_manual_handicap():
    g = game()
    g.buzzer.set_handicap("R", 100)
    g.adjust("R", 4500)
    assert g.buzzer.delay_ns("R") == 300 * MS
    me = g.snapshot()["players"][0]
    assert me["handicap_ms"] == 100 and me["catch_up_ms"] == 200


def test_never_changes_during_a_clue():
    g = game()
    g.adjust("R", 4500)
    g.select(0, 0)
    for step in (lambda: g.adjust("G", 4500), lambda: g.set_catch_up(on=False), g.open_buzzers):
        step()
        assert delay(g, "R") == 200
    g.press("R", 0)
    g.resolve(200 * MS)
    g.judge(False)                                                  # wrong: buzzing reopens
    assert g.phase == "open" and delay(g, "R") == 200
    g.reveal()
    assert delay(g, "R") == 200
    g.back_to_board()
    assert delay(g, "R") == 0


def test_leader_still_wins_alone_and_loses_a_close_race():
    g = game()
    g.adjust("R", 4500)                                             # 200 ms
    g.select(0, 0)
    g.open_buzzers()
    g.press("R", 0)
    assert g.resolve(199 * MS) is None
    assert g.resolve(200 * MS) == "R"                               # nobody else pressed
    g.judge(True)
    g.back_to_board()                                               # R 5500: 300 ms
    g.select(0, 1)
    g.open_buzzers()
    g.press("R", 0)
    g.press("Y", 250 * MS)
    assert g.resolve(250 * MS) == "Y"


def test_undelayed_press_wins_at_once():
    b = Buzzer()
    b.set_catch_up({"R": 400})
    b.open()
    b.press("G", 10 * MS)
    assert b.resolve(10 * MS) == "G"                                # no waiting for R's delay


def test_not_used_for_the_daily_double_or_the_final():
    g = game(clues=2, dd=True, final=True)
    g.adjust("R", 6000)
    assert delay(g, "R") > 0
    g.select(0, 0)
    assert g.phase == "dd_wager" and delay(g, "R") == 0 and not g.catch_up_used
    g.daily_double_wager("R", 5)
    g.judge(True)
    g.back_to_board()
    assert delay(g, "R") > 0
    play(g, 1, "R")
    assert g.phase == "final_wager" and delay(g, "R") == 0 and g.catch_up_used


def test_fixing_a_result_updates_it():
    g = game()
    play(g, 3, "R")
    assert delay(g, "R") == 150
    g.rejudge(0, 3, {"G": True})
    assert delay(g, "R") == 0 and delay(g, "G") == 150


def test_bad_settings_change_nothing():
    g = game()
    for bad in ({"threshold": -1}, {"step_ms": 0}, {"cap_ms": 501}):
        with pytest.raises(ValueError):
            g.set_catch_up(on=False, **bad)
    assert g.catch_up == {**DEFAULT_CATCH_UP, "on": True}


def test_hub_saves_it_per_game_and_marks_the_history():
    async def run():
        a = storage.save(data(clues=1), "catch-a", overwrite=True)
        b = storage.save(data(clues=1), "catch-b", overwrite=True)
        await hub.do("load", game_id=a)
        with pytest.raises(ValueError):
            await hub.do("catch_up")
        await hub.do("catch_up", on=True, threshold=1000)
        await hub.do("load", game_id=b)
        assert hub.game.catch_up == DEFAULT_CATCH_UP                # another game: its own settings
        await hub.do("load", game_id=a)
        assert hub.game.catch_up == {**DEFAULT_CATCH_UP, "on": True, "threshold": 1000}
        await hub.do("name", player="red", name="Catcher")
        await hub.do("start")
        await hub.do("adjust", player="red", delta=2000)            # 1000 over: 100 ms
        await hub.do("select", category=0, clue=0)
        await hub.do("open")
        t = time.monotonic_ns()
        red = asyncio.create_task(hub.handle_press("R", t))
        await asyncio.sleep(0.03)
        assert hub.game.phase == "open"                             # red has to wait
        # Pressed 30 ms after red, however late a busy machine wakes this test up.
        await hub.handle_press("G", t + 30_000_000)
        assert hub.game.buzzer.winner == "G"                        # at once
        await red
        assert hub.game.buzzer.winner == "G"
        await hub.do("wrong")
        await hub.do("reveal")
        await hub.do("board")
        assert hub.game.phase == "done"
        row = next(r for r in history.leaderboard() if r["name"] == "Catcher")
        assert row["games"] == 1 and row["catch_up_games"] == 1
        assert next(r for r in history.recent(5) if r["name"] == "Catcher")["catch_up"] is True
        await hub.do("load", game_id=b)
        storage.delete(a)
        assert a not in storage.catch_ups()
    asyncio.run(run())


def test_old_database_gets_the_new_column(tmp_path, monkeypatch):
    monkeypatch.setenv("BUZZARD_DATA", str(tmp_path))
    with sqlite3.connect(tmp_path / "buzzard.db") as con:
        con.executescript(history.SCHEMA)
        con.execute("INSERT INTO results (ts, game_type, game_id, title, name, color, score, won) "
                    "VALUES (1, 'jeopardy', 'g', 'G', 'Dad', 'Red', 500, 1)")
    assert history.leaderboard()[0]["catch_up_games"] == 0
    assert history.recent()[0]["catch_up"] is False


def test_mcp_tool_and_web_action(client):
    from tests.test_mcp import call
    gid = storage.save(data(), "catch-mcp", overwrite=True)
    call("load_game", game_id=gid)
    call("set_catch_up", on=True, cap_ms=300)
    assert hub.game.catch_up["on"] and hub.game.catch_up["cap_ms"] == 300
    with pytest.raises(Exception, match="step_ms must be"):
        call("set_catch_up", step_ms=9999)
    assert client.post("/api/action", json={"action": "catch_up", "on": False}).status_code == 200
    assert storage.catch_ups()[gid]["on"] is False
