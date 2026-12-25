"""The quiz ladder on the running hub: timers, buttons, history, MCP, and next to other games."""
import asyncio
import time

import pytest

from buzzard import history, mcp_server, storage, tts
from buzzard.hub import GAME_ACTIONS, hub
from tests.test_ladder import data
from tests.test_rules import small

SEC = 1_000_000_000


@pytest.fixture
def ladder(monkeypatch):
    """A saved ladder game on the TV, playing at full speed."""
    for name in ("LOCK_S", "LOCK_LATE_S", "RESULT_GUARD_S"):
        monkeypatch.setattr(f"buzzard.ladder.{name}", 0.0)
    monkeypatch.setattr(hub, "_pace", lambda g, text, step: 0.0)
    gid = storage.save(data(10), "hub-climb", overwrite=True)
    storage.save_ladder_seen(gid, None)
    names = dict(hub.game.names)
    yield gid
    storage.delete(gid) if gid in {x["id"] for x in storage.list_all()} else None
    asyncio.run(hub.do("load", game_id="family-starter"))
    hub.game.names = names


async def until(phase):
    for _ in range(300):
        if hub.game.phase == phase:
            return
        await asyncio.sleep(0.005)
    raise AssertionError(f"still {hub.game.phase}, not {phase}")


async def answer(right=True):
    g = hub.game
    await until("choosing")
    await hub.do("answer", choice=g.right if right else next(c for c in "ABCD" if c != g.right))
    await hub.do("lock")
    await until("result")


def test_a_whole_climb_with_only_the_buttons(ladder):
    async def run():
        await hub.do("load", game_id=ladder)
        t = time.monotonic_ns()
        await hub.handle_press("B", t)
        await hub.do("name", player="blue", name="Climber")
        await hub.handle_press("H", t)
        for level in range(1, 11):
            await until("choosing")
            assert hub.game.level == level
            code = {"A": "R", "B": "B", "C": "G", "D": "Y"}[hub.game.right]
            await hub.handle_press(code, t + level * 10 * SEC)
            await hub.handle_press(code, t + level * 10 * SEC + SEC)
            await until("result")
            await hub.handle_press("H", t)
        assert hub.game.phase == "done" and hub.game.take_home == 1_000_000
        assert hub.press_log[-1]["result"] == "host"
        await hub.handle_press("G", t)                     # the next player
        assert hub.game.phase == "question" and not hub.game.started and hub.game.joined == {"G"}
        assert hub.game.names["B"] == "Climber"
    asyncio.run(run())
    row = next(r for r in history.leaderboard("ladder") if r["name"] == "Climber")
    assert row["wins"] == 1 and row["best"] == 1_000_000
    assert not any(r["name"] == "Climber" for r in history.leaderboard("jeopardy"))
    assert len(storage.ladder_seen(ladder)) == 10


def test_count_as_right_after_the_end_replaces_the_result(ladder):
    async def run():
        await hub.do("load", game_id=ladder)
        await hub.do("name", player="red", name="Fixed")
        await hub.do("join", player="red")
        await hub.do("start")
        await answer(False)
        await hub.do("next")
        assert hub.game.phase == "done"
        await hub.do("accept_answer")
        await hub.do("next")
        await until("choosing")
        await hub.do("walk_away")
        await hub.do("next")
    asyncio.run(run())
    rows = [r for r in history.leaderboard("ladder") if r["name"] == "Fixed"]
    assert len(rows) == 1 and rows[0]["games"] == 1 and rows[0]["best"] == 100


def test_leaderboard_ranks_by_best_climb():
    history.record("ladder", "x", "X", [("Winner", "Red", 5000, True)])
    history.record("ladder", "x", "X", [("Higher", "Red", 64000, False)])
    order = [r["name"] for r in history.leaderboard("ladder") if r["name"] in ("Winner", "Higher")]
    assert order == ["Higher", "Winner"]


def test_actions_belong_to_their_game(ladder):
    async def run():
        await hub.do("load", game_id=ladder)
        for a in ("open", "correct", "catch_up", "adjust"):
            with pytest.raises(ValueError, match="quiz ladder"):
                await hub.do(a, player="red", delta=1, on=True)
        await hub.do("load", game_id="family-starter")
        with pytest.raises(ValueError, match="Jeopardy"):
            await hub.do("lock")
    asyncio.run(run())
    assert {"lock", "select"} <= GAME_ACTIONS and "load" not in GAME_ACTIONS


def test_who_plays_is_kept_only_within_a_game_type(ladder):
    gid = storage.save(small(), "small-board", overwrite=True)

    async def run():
        await hub.do("load", game_id=gid)
        await hub.do("join", player="red")
        await hub.do("join", player="green")
        await hub.do("load", game_id=ladder)
        assert hub.game.joined == set()
        await hub.do("join", player="yellow")
        await hub.do("start")
        await hub.do("end")
        assert hub.game.joined == {"Y"} and hub.game.game_type == "ladder"
        await hub.do("load", game_id=gid)
        assert hub.game.joined == set()
    asyncio.run(run())
    storage.delete(gid)


def test_question_timer_setting(ladder):
    async def run():
        with pytest.raises(ValueError, match="0 to 120"):
            await hub.do("settings", question_timer_s=121)
        await hub.do("settings", question_timer_s=60)
        await hub.do("load", game_id=ladder)
        await hub.do("start")
        await until("choosing")
        assert 58 < hub.game.deadline - time.time() <= 60
        hub.game.deadline = time.time() + 0.05             # as if a minute went by
        await hub.broadcast()
        await until("result")
        assert hub.game.outcome == "timeout"
        await hub.do("settings", question_timer_s=0)
    asyncio.run(run())


def test_old_timers_leave_a_new_game_alone(ladder, monkeypatch):
    monkeypatch.setattr(hub, "_pace", lambda g, text, step: 0.05)

    async def run():
        await hub.do("load", game_id=ladder)
        await hub.do("start")
        await hub.do("end")
        await asyncio.sleep(0.15)
        assert not hub.game.started and hub.game.shown == 0
    asyncio.run(run())


def test_delete_forgets_what_was_seen(ladder):
    storage.save_ladder_seen(ladder, {"k": 1.0})
    storage.delete(ladder)
    assert storage.ladder_seen(ladder) == {}


def test_library_and_audio_texts(ladder):
    item = next(x for x in storage.list_all() if x["id"] == ladder)
    assert item["game_type"] == "ladder" and item["levels"] == 10 and item["clues"] == 20
    assert item["categories"] == []
    starter = next(x for x in storage.list_all() if x["id"] == "family-starter")
    assert starter["game_type"] == "jeopardy"
    texts = tts.game_texts(data(10, 1))
    assert len(texts) == 10 * 5


def test_ladder_over_mcp(ladder):
    async def run():
        await mcp_server.load_game(ladder)
        await mcp_server.host_action("join", player="red")
        await mcp_server.host_action("start")
        await until("choosing")
        s = await mcp_server.use_lifeline("fifty_fifty")
        assert sum(c["gone"] for c in s["ladder"]["choices"]) == 2
        wrong = next(c["id"] for c in s["ladder"]["choices"] if not c["gone"] and c["id"] != s["ladder"]["correct"])
        await mcp_server.host_action("answer", choice=wrong)
        await mcp_server.host_action("lock")
        await until("result")
        s = await mcp_server.fix_result()
        assert s["ladder"]["won"] == 1
        await mcp_server.host_action("next")
        await until("choosing")
        await mcp_server.host_action("skip")
        await until("choosing")
        s = await mcp_server.host_action("walk_away")
        assert s["ladder"]["outcome"] == "walked" and s["ladder"]["take_home"] == 100
        with pytest.raises(mcp_server.ToolError, match="quiz ladder"):
            await mcp_server.set_catch_up(on=True)
    asyncio.run(run())


def test_ai_can_write_one():
    plan = mcp_server.plan_game("a quiz ladder about animals", audience="ages 8 and 10",
                                categories=["Animals"], game_type="ladder")
    assert plan["ready"] and plan["brief"]["levels"] == 15 and "ladder" in plan["next"]
    assert not mcp_server.plan_game("a quiz ladder", game_type="ladder")["ready"]
    quick = mcp_server.plan_game("quiz", size="quick", you_choose=True, game_type="ladder")
    assert quick["brief"]["levels"] == 10
    fmt = mcp_server.get_game_format("ladder")
    assert fmt["schema"]["game_type"].startswith("'ladder'")
    board = mcp_server.get_game_format()
    assert board is mcp_server.GAME_FORMAT
    assert board["format_for"].startswith("jeopardy") and 'game_type="ladder"' in board["other_format"]
    untyped = {k: v for k, v in data(10).items() if k != "game_type"}
    with pytest.raises(ValueError, match="Quiz Ladder"):
        storage.validate(untyped)
    assert "ladder" in mcp_server.write_game_prompt(kind="ladder")


def test_ai_save_marks_and_refuses(ladder):
    async def run():
        d = data(10)
        d["questions"][0].update(question="Is an orange a fruit called orange?", correct="orange")
        with pytest.raises(mcp_server.ToolError, match="give their answer away"):
            await mcp_server.save_game(d, "ai-climb")
        out = await mcp_server.save_game(data(10), "ai-climb")
        assert next(x for x in storage.list_all() if x["id"] == "ai-climb")["made_by"]
        storage.delete(out["game_id"])
    asyncio.run(run())
