"""Player stats: saved answers, streaks, best and worst categories, and showing them on the TV."""
import asyncio

import pytest

from buzzard import history, player_stats, storage
from buzzard.hub import hub
from buzzard.ladder import LadderGame

BOARD = {"title": "Stats Night", "daily_doubles": 0, "categories": [
    {"name": "Space", "clues": [{"value": v, "clue": f"Space clue {v}", "response": f"Planet {v}"} for v in (200, 400)]},
    {"name": "Food", "clues": [{"value": v, "clue": f"Food clue {v}", "response": f"Dish {v}"} for v in (200, 400)]}],
    "final": {"category": "Oceans", "clue": "The largest one", "response": "The Pacific"}}


@pytest.fixture(autouse=True)
def empty(tmp_path, monkeypatch):
    """An empty history for each test."""
    monkeypatch.setattr(history, "data_dir", lambda: tmp_path)


def add(ts, *answers, game_id="g"):
    history.record_answers("jeopardy", game_id, [(n, c, 200, "clue", ok) for n, c, ok in answers], ts)


def test_streaks_run_from_game_to_game():
    add(1, *[("Ann", "Space", ok) for ok in (True, True, True, False, True)])
    add(2, ("Ann", "Food", True), ("Ben", "Food", False))
    ann, ben = player_stats.find("ann"), player_stats.find("Ben")
    assert (ann["streak"], ann["best_streak"], ann["right"], ann["wrong"], ann["percent"]) == (2, 3, 5, 1, 83)
    assert (ben["streak"], ben["best_streak"], ben["percent"]) == (0, 0, 0)


def test_best_and_worst_categories():
    add(1, *[("Ann", "Space", True)] * 2, *[("Ann", "Food", True)] * 3, ("Ann", "Once", True),
        ("Ann", "Even", True), ("Ann", "Even", False), ("Ann", "Rivers", True), ("Ann", "Rivers", False))
    add(2, ("Ann", " SPACE", True), ("Ann", "space", True), ("Ann", "rivers", False), game_id="h")
    ann = player_stats.find("Ann")
    assert [(c["name"], c["right"]) for c in ann["top_categories"]] == [("space", 4), ("Food", 3)]
    assert ann["worst_categories"] == [{"name": "rivers", "right": 1, "wrong": 2}]


def test_games_count_once_and_old_ones_have_no_answers():
    history.record("jeopardy", "a", "A", [("Ann", "Red", 500, True), ("Ben", "Blue", 100, False)], ts=1)
    history.record("ladder", "b", "B", [("Ann", "Red", 32000, False)], ts=2)
    s = player_stats.everyone()
    assert (s["games"], s["by_type"], s["answers"], s["answers_since"]) == (2, {"jeopardy": 1, "ladder": 1}, 0, None)
    ann = s["players"][0]
    assert (ann["name"], ann["games"], ann["wins"], ann["best"]) == ("Ann", 2, 1, {"jeopardy": 500, "ladder": 32000})
    assert ann["percent"] is None and ann["top_categories"] == []
    with pytest.raises(ValueError, match="Ann, Ben"):
        player_stats.find("Zed")
    for i in range(8):
        history.record("jeopardy", "c", "C", [(f"P{i}", "Red", 1, False)], ts=3)
    tv = player_stats.for_tv(None)
    assert len(tv["players"]) == 6 and tv["more"] == 4
    assert [p["name"] for p in player_stats.for_tv("ben")["players"]] == ["Ben"]


def test_a_played_game_and_a_fix(client):
    async def play():
        await hub.do("load", game_id=storage.save(BOARD, overwrite=True))
        for p in list(hub.game.joined):
            await hub.do("leave", player=p)
        for p, n in (("red", "Ann"), ("blue", "Ben")):
            await hub.do("name", player=p, name=n)
            await hub.do("join", player=p)
        g = hub.game
        for ci, qi, wrong_first in ((0, 0, False), (0, 1, False), (1, 0, True), (1, 1, False)):
            await hub.do("select", category=ci, clue=qi)
            await hub.do("open")
            if wrong_first:
                g.buzzer.winner, g.phase = "B", "answering"
                await hub.do("wrong")
            g.buzzer.winner, g.phase = "R", "answering"
            await hub.do("correct")
            await hub.do("board")
        assert player_stats.everyone()["answers"] == 0          # not before the game is over
        await hub.do("final_clue")
        for p in list(g.finalists):
            await hub.do("final_judge", player=p, correct=False)
        ann = player_stats.find("Ann")
        assert (ann["right"], ann["wrong"], ann["streak"], ann["best_streak"]) == (4, 1, 0, 4)
        assert ann["finals"] == {"right": 0, "wrong": 1} and ann["games"] == 1
        assert {c["name"] for c in ann["top_categories"]} == {"Space", "Food"}
        assert player_stats.find("Ben")["wrong"] == 1
        await hub.do("rejudge", category=0, clue=0, results={"blue": True})
        assert (player_stats.find("Ann")["right"], player_stats.find("Ben")["right"]) == (3, 1)
        assert player_stats.everyone()["games"] == 1            # replaced, not added
    try:
        client.portal.call(play)
    finally:                                    # the other tests share this hub
        client.post("/api/action", json={"action": "load", "game_id": hub.game.game_id})
        for c in "red", "blue":
            client.post("/api/action", json={"action": "leave", "player": c})
            client.post("/api/action", json={"action": "name", "player": c, "name": ""})


def test_ladder_answers_survive_a_resume_and_a_fix():
    data = {"game_type": "ladder", "title": "Climb", "levels": 10, "questions": [
        {"level": n, "question": f"Q{n}", "correct": "yes", "wrong": ["a", "b", "c"]} for n in range(1, 11)]}
    g = LadderGame(data, clock=lambda: 0)
    g.join("R")
    g.start()
    g._win()
    g.next()
    g._end("wrong")
    assert g.answers() == [("R", "Climb", 100, "ladder", True), ("R", "Climb", 500, "ladder", False)]
    again = LadderGame(data, clock=lambda: 0)
    again.resume(g.progress())
    again.accept_answer()
    assert [a[-1] for a in again.answers()] == [True, True]
    again.next()
    again._end("walked")                                        # walking away isn't an answer
    assert len(again.answers()) == 2


def test_on_the_tv(client):
    history.record("jeopardy", "a", "A", [("Ann", "Red", 500, True)], ts=1)

    def do(**kw):
        return client.post("/api/action", json=kw)
    state = lambda: client.get("/api/state").json()             # noqa: E731
    do(action="load", game_id=storage.save(BOARD, overwrite=True))
    joined = set(hub.game.joined)
    assert "player_stats" not in state()
    assert do(action="show_stats", name="Nobody").status_code == 400
    assert do(action="show_stats", name="ann").status_code == 200
    assert state()["player_stats"]["player"] == "Ann"
    client.post("/api/press/R")                                 # the game behind it sees no buttons
    client.post("/api/press/H")                                 # the host button only goes back
    assert "player_stats" not in state() and hub.game.joined == joined and not hub.game.started
    do(action="show_stats")
    do(action="buzz_test", step="open")                         # one thing on the TV at a time
    assert "player_stats" not in state()
    do(action="show_stats")
    assert "buzz_test" not in state() and state()["player_stats"]["player"] is None
    do(action="select", category=0, clue=0)
    assert "player_stats" not in state()
    assert do(action="show_stats").status_code == 400           # not during a clue
    do(action="end")
    assert client.get("/stats").status_code == 200
    assert client.get("/api/player-stats").json()["players"][0]["name"] == "Ann"


def test_mcp():
    from buzzard.mcp_server import mcp
    history.record("jeopardy", "a", "A", [("Ann", "Red", 500, True), ("Ben", "Blue", 1, False)], ts=1)

    async def run():
        one = await mcp.call_tool("get_player_stats", {"player": "ben"})
        on = await mcp.call_tool("show_player_stats", {"player": "Ann"})
        assert hub.stats_tv == {"name": "Ann"}
        await mcp.call_tool("show_player_stats", {"on": False})
        return str(one), str(on)
    if hub.game.started:
        hub._load(hub.game.game_id)
    one, on = asyncio.run(run())
    assert "Ben" in one and "Ann" not in one and "Ann" in on and hub.stats_tv is None
