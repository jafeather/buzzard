"""Multi-round games: a board per round, a different host each round, scores that carry on."""
import asyncio
import json

import pytest

from buzzard import history, storage
from buzzard.engine import COLOR_NAMES
from buzzard.hub import Hub
from buzzard.match import Match


def board(title, final=False):
    g = {"title": title, "daily_doubles": 0, "categories": [{"name": f"{title} things", "clues": [
        {"value": 200, "clue": "c1", "response": "r1"}, {"value": 400, "clue": "c2", "response": "r2"}]}]}
    return {**g, "final": {"category": "End", "clue": "last", "response": "z"}} if final else g


def match_of(n, hosts=(), final=False, **kw):
    hosts = [*hosts, *[None] * n]
    rounds = []
    for i in range(n):
        gid = storage.save(board(f"Board {i + 1}", final))
        rounds.append({"game_id": gid, **({"host": hosts[i]} if hosts[i] else {})})
    return storage.save({"game_type": "match", "title": "Family night", "rounds": rounds, **kw})


@pytest.fixture(autouse=True)
def hub(tmp_path, monkeypatch):
    monkeypatch.setenv("BUZZARD_TTS", "off")
    monkeypatch.setenv("BUZZARD_DATA", str(tmp_path))
    h = Hub()
    h.game.names.update(R="Dad", G="Emma", B="Leo", Y="Mom")
    return h


async def play(hub, winner, clues=2, value=(200, 400)):
    """Play the board on the TV; winner gets every clue."""
    await hub.do("start")
    for i in range(clues):
        await hub.do("select", category=0, clue=i)
        await hub.do("reveal")
        await hub.do("rejudge", category=0, clue=i, results={winner: True})
        await hub.do("board")


def test_four_rounds_everyone_hosts_once_and_scores_carry(hub):
    mid = match_of(4)

    async def run():
        await hub.do("load", game_id=mid)
        hosts = []
        for i, winner in enumerate("GRRR"):
            g = hub.game
            hosts.append(g.host)
            assert g.host not in g.active and len(g.active) == 3
            assert g.press(g.host, 1) == "ignored"          # on the title screen
            before = dict(g.scores)
            await play(hub, winner)
            assert g.phase == "done" and g.scores[winner] == before[winner] + 600
            assert g.scores[g.host] == before[g.host]       # the host keeps the score they had
            if i < 3:
                assert history.leaderboard("match") == [] and " lead" in g.message
                await hub.handle_press("H", 1)              # the host button goes on
                assert not hub.game.started and hub.game.scores == g.scores
        assert hosts == ["R", "G", "B", "Y"]
        assert hub.game.message == "Dad wins!" and hub.game.scores["R"] == 1800
        with pytest.raises(ValueError, match="last round"):
            await hub.do("next_round")
        rows = {r["name"]: r for r in history.leaderboard("match")}
        assert rows["Dad"]["wins"] == 1 and rows["Dad"]["best"] == 1800 and rows["Mom"]["games"] == 1
        assert history.leaderboard("jeopardy") == []        # counted once, by itself
        assert next(g for g in storage.list_all() if g["id"] == mid)["played_at"]
        # a fix after the end replaces the result
        await hub.do("adjust", player="G", delta=5000)
        rows = {r["name"]: r for r in history.leaderboard("match")}
        assert rows["Emma"]["wins"] == 1 and rows["Dad"]["wins"] == 0 and rows["Dad"]["games"] == 1
        await hub.do("load", game_id=mid)                   # a new evening: from the start
        assert hub.game.match.round == 0 and set(hub.game.scores.values()) == {0}
    asyncio.run(run())


def test_the_host_cannot_buzz_or_answer(hub):
    mid = match_of(2)

    async def run():
        await hub.do("load", game_id=mid)
        g = hub.game
        with pytest.raises(ValueError, match="hosts this round"):
            await hub.do("join", player="R")
        await hub.do("select", category=0, clue=0)          # straight from the title screen
        assert g.active == ("G", "B", "Y")
        g.open_buzzers()
        assert g.press("R", 5) == "ignored" and g.press("G", 6) == "accepted"
        g.phase = "dd_wager"
        with pytest.raises(ValueError, match="hosts this round"):
            g.daily_double_wager("R", 100)
    asyncio.run(run())


def test_only_the_people_who_joined_take_turns(hub):
    mid = match_of(4)

    async def run():
        await hub.do("load", game_id=mid)
        await hub.do("join", player="G")
        await hub.do("join", player="B")
        await play(hub, "G")
        assert hub.game.standing() == ("R", "G", "B")
        await hub.do("next_round")
        g = hub.game
        assert g.host == "G" and g.joined == {"R", "B"}     # who's playing is filled in
        assert [h["name"] for h in g.match.plan(g.names)] == ["Dad", "Emma", "Leo", "Dad"]
        await hub.do("start")
        assert g.picker is None                             # two share the last place
        await hub.do("load", game_id=storage.save(board("Other")))
        assert hub.game.joined == {"R", "G", "B"} and hub.game.match is None
    asyncio.run(run())


def test_last_place_picks_first(hub):
    mid = match_of(2)

    async def run():
        await hub.do("load", game_id=mid)
        await play(hub, "B")
        await hub.do("adjust", player="Y", delta=-100)
        await hub.do("next_round")
        await hub.do("start")
        assert hub.game.scores["Y"] == -100 and hub.game.picker == "Y"
    asyncio.run(run())


def test_changing_the_host_swaps_turns(hub):
    mid = match_of(4)

    async def run():
        await hub.do("load", game_id=mid)
        await hub.do("round_host", player="blue")
        order = lambda: [h["player"] for h in hub.game.match.plan(hub.game.names)]
        assert order() == ["B", "G", "R", "Y"] and hub.game.host == "B"
        await hub.do("round_host", player="none")           # grandma, without a buzzer
        assert hub.game.host is None and len(hub.game.active) == 4
        await hub.do("start")
        with pytest.raises(ValueError, match="title screen"):
            await hub.do("round_host", player="red")
        await hub.do("end")                                 # ending a round doesn't forget who hosts
        assert hub.game.host is None and not hub.game.started
    asyncio.run(run())


def test_hosts_by_name(hub):
    mid = match_of(4, hosts=["emma", "Grandpa", "yellow"])

    async def run():
        await hub.do("load", game_id=mid)
        plan = hub.game.match.plan(hub.game.names)
        assert [(h["player"], h["name"]) for h in plan] == [
            ("G", "Emma"), (None, "Grandpa"), ("Y", "Mom"), ("R", "Dad")]
        await hub.do("name", player="G", name="Sis")
        await hub.do("name", player="B", name="Emma")       # they swapped colors
        assert hub.game.host == "B"
    asyncio.run(run())


def test_a_restart_between_rounds_goes_on(hub):
    mid = match_of(3)

    async def run():
        await hub.do("load", game_id=mid)
        await play(hub, "G")
        await hub.do("adjust", player="G", delta=50)        # fixed on the final screen: carries on too
        again = Hub()
        assert again.game.match.round == 1 and again.game.scores["G"] == 650
        assert again.game.names["G"] == "Emma" and again.game.host == "G"
        await again.do("start")
        await again.do("adjust", player="R", delta=999)
        await again.do("end")                               # only this round starts again
        assert again.game.scores["R"] == 0 and again.game.scores["G"] == 650 and again.game.match.round == 1
        await again.do("load", game_id=storage.save(board("Other")))
        assert Hub().game.match is None                     # not on the TV any more
        assert next(g for g in storage.list_all() if g["id"] == mid)["next_round"] == 2
        await again.do("load", game_id=mid)
        assert again.game.match.round == 1
        await again.do("start_over")
        assert again.game.match.round == 0 and set(again.game.scores.values()) == {0}
    asyncio.run(run())


def test_cut_off_at_any_moment(hub):
    """After every step of two rounds: crash, and resume where it was."""
    import json
    mid = match_of(2, final=True)

    def view(h):
        snap = json.loads(json.dumps(h.snapshot()))
        for p in snap["players"]:
            p.pop("buzz")
        return {k: v for k, v in snap.items() if k not in ("event", "opens_at", "settings")}

    def crash(h):
        assert h.progress.flush()
        return Hub()

    async def run():
        h = hub
        await h.do("load", game_id=mid)
        for p in "GB":
            await h.do("join", player=p)
        for n in range(2):
            winner, other = "GR"[n], "B"
            await h.do("start")
            assert h.unfinished() == []
            for action, kw in [
                    ("select", dict(category=0, clue=0)), ("reveal", {}),
                    ("rejudge", dict(category=0, clue=0, results={winner: True})), ("board", {}),
                    ("adjust", dict(player=other, delta=300)), ("select", dict(category=0, clue=1)), ("reveal", {}),
                    ("board", {}), ("final_wager", dict(player=winner, amount=100)), ("final_clue", {}),
                    ("final_judge", dict(player=winner, correct=True))]:
                await h.do(action, **kw)
                before = view(h)
                h = crash(h)
                assert not h.game.started
                if n:                                   # the TV is back at the start of round 2
                    assert h.game.match.round == 1 and h.game.scores == {"R": 0, "G": 300, "B": 300, "Y": 0}
                (u,) = h.unfinished()
                assert u["title"] == f"Family night, round {n + 1}: Board {n + 1}"
                assert [p["id"] for p in u["players"]] == ["R", "G", "B"]
                await h.do("resume")
                assert view(h) == before, (n, action)
                assert h.game.press(h.game.host, 1) == "ignored"
            await h.do("final_judge", player=other, correct=False)
            assert h.game.phase == "done"
            h = crash(h) if not n else h
            assert h.unfinished() == []
        assert h.game.scores == {"R": 300, "G": 300, "B": 600, "Y": 0} and h.game.leaders() == ["B"]
        assert history.leaderboard("match")[0]["name"] == "Leo"
        assert crash(h).unfinished() == []
    asyncio.run(run())


def test_old_rounds_are_not_brought_back(hub):
    mid = match_of(2)

    async def run():
        await hub.do("load", game_id=mid)
        await hub.do("select", category=0, clue=0)
        await hub.do("load", game_id=mid)               # left half-way, then played from its start
        assert len(hub.unfinished()) == 1
        await play(hub, "G")
        assert hub.unfinished() == []
        await hub.do("next_round")
        await hub.do("select", category=0, clue=0)
        await hub.do("end")                             # on purpose
        assert hub.unfinished() == [] and hub.game.scores["G"] == 600
        await hub.do("select", category=0, clue=0)
        await hub.do("start_over")
        assert hub.unfinished() == [] and hub.game.match.round == 0
    asyncio.run(run())


@pytest.mark.parametrize("finals,expected", [("each", [True, True]), ("last", [False, True]), ("none", [False, False])])
def test_finals(hub, finals, expected):
    data = storage.load(match_of(2, final=True, finals=finals))
    assert [Match(data, "m", {"round": i}).has_final for i in range(2)] == expected
    g = hub._round(Match(data, "m"))
    assert bool(g.snapshot()["final"]) == expected[0]


def test_what_cant_be_saved(hub):
    a, b = storage.save(board("A")), storage.save(board("B"))
    ladder = next(g["id"] for g in storage.list_all() if g["game_type"] == "ladder")
    game = lambda *ids, **kw: {"game_type": "match", "title": "M", "rounds": [{"game_id": i} for i in ids], **kw}
    for bad, why in [(game(a), "at least 2"), (game(a, a), "twice"), (game(a, "nope"), "no saved game"),
                     (game(a, ladder), "isn't a board"), (game(a, b, finals="x"), "finals")]:
        with pytest.raises(ValueError, match=why):
            storage.save(bad)
    mid = storage.save(game(a, b))
    with pytest.raises(ValueError, match="round of 'M'"):
        storage.delete(a)
    listed = next(g for g in storage.list_all() if g["id"] == mid)
    assert listed["game_type"] == "match" and listed["clues"] == 4
    assert [r["title"] for r in listed["rounds"]] == ["A", "B"]
    storage.delete(mid)
    storage.delete(a)


def test_a_single_game_has_no_match(hub):
    snap = hub.snapshot()
    assert "match" not in snap and "hosting" not in snap["players"][0]
    assert COLOR_NAMES["R"] == "Red"

    async def run():
        for action in ("next_round", "round_host", "start_over"):
            with pytest.raises(ValueError):
                await hub.do(action, player="red")
    asyncio.run(run())


def test_made_and_played_over_mcp():
    from buzzard.hub import hub as shared
    from buzzard.mcp_server import mcp

    def call(name, **args):
        r = asyncio.run(mcp.call_tool(name, args))
        return getattr(r, "structured_content", None) or r

    for t in ("Round one", "Round two"):
        call("save_game", game=board(t))
    call("set_players", names={"red": "Dad", "green": "Emma"})
    call("save_multi_round", title="Cousins", game_ids=["round-one", "round-two"], hosts=["Emma"], load=True)
    assert shared.game.match.id == "cousins" and shared.game.host == "G"
    call("host_action", action="round_host", player="red")
    assert shared.game.host == "R"
    call("host_action", action="start")
    for i in (0, 1):
        call("host_action", action="select", category=0, clue=i)
        call("host_action", action="reveal")
        call("host_action", action="board")
    call("host_action", action="next_round")
    assert shared.game.match.round == 1 and shared.game.host == "G"
    call("host_action", action="start_over")
    call("load_game", game_id="round-one")


def test_planning_rounds():
    from buzzard.game_plan import plan
    r = plan("four rounds, each of us hosts", audience="ages 9, 11 and two adults", rounds=4)
    assert r["brief"]["rounds"] == 4 and "3 categories" in r["brief"]["board"]
    assert "rounds=4" in r["next"]
    r = plan("four rounds", audience="adults", rounds=4, you_choose=True)
    assert "save_multi_round" in r["next"] and "other 12" in r["assumed"]["categories"]
    with pytest.raises(ValueError):
        plan("x", rounds=2, game_type="ladder")


def test_planning_asks_how_many_rounds():
    from buzzard.game_plan import plan
    q = plan("a multi-round game", audience="adults", rounds=0)
    assert not q["ready"] and q["ask_user"][0]["about"] == "rounds"
    assert q["ask_user"][0]["options"] == ["2", "3", "4"]
    assert q["brief"]["rounds"] is None and "the number they picked as rounds" in q["next"]
    assert "lineup" in q["still_to_come"]
    for n in (2, 3, 4):
        r = plan("a multi-round game", audience="adults", rounds=n, asked=["rounds"])
        assert r["brief"]["rounds"] == n and f"rounds={n}" in r["next"]
    # Left to us: one for each player.
    seats = [{"color": c, "name": n, "named": True, "avatar": True} for c, n in
             [("red", "Dad"), ("green", "Emma"), ("blue", "Leo")]]
    r = plan("a multi-round game", rounds=0, asked=["rounds"], seats=seats)
    assert r["brief"]["rounds"] == 3 and "rounds=3" in r["next"]
    r = plan("a multi-round game", rounds=0, you_choose=True, seats=seats)
    assert r["ready"] and "3 rounds" in r["assumed"]["rounds"] and "Write 3 boards" in r["next"]
    for n in (5, -1):
        with pytest.raises(ValueError, match="2 to 4"):
            plan("x", rounds=n)
    assert "rounds" not in plan("a quick board", size="quick")["brief"]


def test_four_rounds_at_most_but_a_longer_saved_game_still_plays(hub):
    with pytest.raises(ValueError, match="2 to 4 rounds, not 5"):
        match_of(5)
    mid = match_of(4)
    path = storage.find(mid)[0]
    data = json.loads(path.read_text())
    data["rounds"].append({"game_id": storage.save(board("Extra"))})
    path.write_text(json.dumps(data))           # saved when more rounds were allowed
    assert len(next(g for g in storage.list_all() if g["id"] == mid)["rounds"]) == 5
    asyncio.run(hub.do("load", game_id=mid))
    assert len(hub.game.match.plan(hub.game.names)) == 5


def test_the_host_page_has_the_same_limit():
    from pathlib import Path

    import buzzard
    from buzzard.match import MAX_ROUNDS
    js = (Path(buzzard.__file__).parent / "static" / "match-host.js").read_text()
    assert f"const MAX_ROUNDS = {MAX_ROUNDS};" in js
