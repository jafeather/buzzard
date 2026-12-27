"""A game in progress survives a crash: it's saved after every change and can be resumed."""
import asyncio
import json
import os
import signal
import subprocess
import sys
import time

import pytest

from buzzard import history, storage
from buzzard.hub import Hub
from buzzard.ladder import CHOICES

BOARD = {"title": "Cut Off", "daily_doubles": 0, "categories": [
    {"name": "One", "clues": [{"value": 200, "clue": "c1", "response": "r1"},
                              {"value": 400, "clue": "c2", "response": "r2", "daily_double": True}]},
    {"name": "Two", "clues": [{"value": 200, "clue": "c3", "response": "r3"},
                              {"value": 400, "clue": "c4", "response": "r4"}]}],
    "final": {"category": "F", "clue": "fc", "response": "fr"}}
LADDER = {"game_type": "ladder", "title": "Cut Climb", "levels": 10, "questions": [
    {"level": n, "question": f"Question {n}{x}?", "correct": f"Right {n}{x}", "wrong": [f"W{n}{x}a", f"W{n}{x}b", f"W{n}{x}c"]}
    for n in range(1, 11) for x in "xy"]}


@pytest.fixture(autouse=True)
def own_library(tmp_path, monkeypatch):
    monkeypatch.setenv("BUZZARD_TTS", "off")
    monkeypatch.setenv("BUZZARD_DATA", str(tmp_path))


def files(tmp_path):
    return sorted((tmp_path / "progress").glob("*"))


def crash(hub):
    """A hub started again from what's on the card. (test_killed_for_real really kills one.)"""
    assert hub.progress.flush()
    return Hub()


def view(hub):
    """The game as the screens see it, without what may differ after a resume."""
    snap = json.loads(json.dumps(hub.snapshot()))
    for p in snap["players"]:
        p.pop("buzz")                       # who buzzed when: only for the moment itself
    return {k: v for k, v in snap.items() if k not in ("event", "opens_at", "settings")}


async def buzz(hub, button):
    await hub.handle_press(button, time.monotonic_ns())


async def begin(hub, gid):
    await hub.do("load", game_id=gid)
    await hub.do("name", player="red", name="Dad")
    await hub.do("name", player="green", name="Emma")
    await hub.do("handicap", player="red", ms=1)
    for p in ("red", "green", "blue"):
        await hub.do("join", player=p)
    await hub.do("start")


def test_every_moment_of_a_board_comes_back():
    """After each step: crash, resume, and go on from there with the game that came back."""
    async def run():
        gid = storage.save(BOARD)
        hub = Hub()
        await begin(hub, gid)
        assert hub.unfinished() == [] and hub.progress.saved == {}       # nothing to lose yet
        steps = [
            ("select", dict(category=0, clue=0)), ("open", {}), "R", ("wrong", {}), "G", ("correct", {}),
            ("rejudge", dict(category=0, clue=0, results={"green": True})), ("board", {}),
            ("select", dict(category=0, clue=1)), ("dd_wager", dict(player="green", amount=300)), ("wrong", {}), ("board", {}),
            ("adjust", dict(player="blue", delta=700)),
            ("select", dict(category=1, clue=0)), ("reveal", {}), ("board", {}),
            ("select", dict(category=1, clue=1)), ("open", {}), "G", ("correct", {}), ("board", {}),
            ("final_wager", dict(player="green", amount=100)), ("final_clue", {}), ("final_timer", {}),
            ("final_judge", dict(player="green", correct=True))]
        for step in steps:
            if isinstance(step, str):
                await buzz(hub, step)
            else:
                await hub.do(step[0], **step[1])
            before = view(hub)
            hub = crash(hub)
            assert not hub.game.started
            (u,) = hub.unfinished()
            assert u["title"] == "Cut Off" and u["clues"] == 4 and u["game_id"] == gid
            assert [p["name"] for p in u["players"]] == ["Dad", "Emma", "Blue"]
            await hub.do("resume")
            after = view(hub)
            if before["phase"] == "open":                       # the host opens buzzing again
                assert after["phase"] == "reading"
                await hub.do("open")
                after = view(hub)
                for v in (before, after):
                    v.pop("deadline"), v.pop("message")
            if (before["final"] or {}).get("timer") == "running":
                assert after["final"]["timer"] == "ready" and after["deadline"] is None
                for v in (before, after):
                    v.pop("deadline"), v.pop("ring"), v["final"].pop("timer")
            assert after == before, step
            assert hub.unfinished() == []                       # it's the one on the TV
        await hub.do("final_judge", player="blue", correct=False)
        assert hub.game.phase == "done" and hub.game.scores["G"] == 200 - 300 + 400 + 100
        assert len(history.recent(10)) >= 1
        assert crash(hub).unfinished() == []                    # finished: nothing left to resume
    asyncio.run(run())


def test_who_answered_wrong_stays_out():
    async def run():
        hub = Hub()
        await begin(hub, storage.save(BOARD))
        await hub.do("select", category=0, clue=0)
        await hub.do("open")
        await buzz(hub, "R")
        await hub.do("wrong")
        hub = crash(hub)
        await hub.do("resume")
        await hub.do("open")
        await buzz(hub, "R")
        await buzz(hub, "Y")                                    # never joined
        assert hub.game.phase == "open"
        await buzz(hub, "G")
        assert hub.game.buzzer.winner == "G"
    asyncio.run(run())


def test_every_moment_of_a_ladder_comes_back():
    async def run():
        hub = Hub()
        await hub.do("load", game_id=storage.save(LADDER))
        await hub.do("settings", question_timer_s=60)
        await hub.do("join", player="blue")
        await hub.do("start")

        async def again():
            nonlocal hub
            before = view(hub)["ladder"]
            hub = crash(hub)
            await hub.do("resume")
            g, after = hub.game, view(hub)["ladder"]
            assert g.active == ("B",) and g.next_due() or g.phase == "result"
            for v in (before, after):
                v.pop("deadline_s"), v.pop("menu")
                if g.phase == "question":
                    v.pop("shown")
            assert after == before

        async def appear():
            while hub.game.phase == "question":
                hub.game._due = 0
                hub.game.tick()
            await hub.broadcast()

        await again()
        await appear()
        await again()
        assert 55 < hub.game.deadline - time.time() <= 60
        await hub.do("lifeline", lifeline="fifty_fifty")
        await again()
        await hub.do("lifeline", lifeline="ask_family")
        await again()
        assert hub.game.family
        await hub.do("answer", choice=hub.game.right)
        await again()
        await hub.do("lock")
        await again()
        hub.game._due = 0
        hub.game.tick()
        await hub.broadcast()
        await again()
        assert hub.game.won == 1 and hub.game.scores["B"] == 100
        await hub.do("next")
        await appear()
        await hub.do("answer", choice=next(c for c in CHOICES if c != hub.game.right))
        await hub.do("lock")
        hub.game._due = 0
        hub.game.tick()
        await hub.do("next")
        assert hub.game.phase == "done" and crash(hub).unfinished() == []
        # counted as right after all: it goes on, and isn't a second game in the history
        await hub.do("accept_answer")
        hub = crash(hub)
        await hub.do("resume")
        await hub.do("next")
        await appear()
        await hub.do("walk_away")
        await hub.do("next")
        assert hub.game.phase == "done"
        assert len({r["ts"] for r in history.recent(50) if r["game_id"] == hub.game.game_id}) <= 1
    asyncio.run(run())


def test_putting_another_game_on_keeps_it_and_ending_does_not():
    async def run():
        hub = Hub()
        gid, other = storage.save(BOARD), storage.save({**BOARD, "title": "Other"})
        await begin(hub, gid)
        await hub.do("adjust", player="red", delta=500)
        await hub.do("load", game_id=other)
        (first,) = hub.unfinished()
        await hub.do("start")
        await hub.do("adjust", player="red", delta=100)
        await hub.do("resume", play_id=first["play_id"])
        assert hub.game.scores["R"] == 500 and [u["title"] for u in hub.unfinished()] == ["Other"]
        await hub.do("end")
        assert [u["title"] for u in hub.unfinished()] == ["Other"]
        with pytest.raises(ValueError):
            await hub.do("resume", play_id=first["play_id"])
        await hub.do("forget_unfinished", play_id=hub.unfinished()[0]["play_id"])
        with pytest.raises(ValueError):
            await hub.do("resume")
        assert crash(hub).unfinished() == []
    asyncio.run(run())


def test_the_board_comes_from_the_save():
    async def run():
        hub = Hub()
        gid = storage.save(BOARD)
        await begin(hub, gid)
        await hub.do("select", category=1, clue=1)
        storage.delete(gid)
        hub = crash(hub)
        await hub.do("resume")
        assert hub.game.clue()["clue"] == "c4"
    asyncio.run(run())


def test_damaged_and_old_files(tmp_path):
    async def run():
        hub = Hub()
        gid = storage.save(BOARD)
        for n in range(4):
            await begin(hub, gid)
            await hub.do("adjust", player="red", delta=100 + n)
        hub.progress.flush()
        assert len(files(tmp_path)) == 3                        # the newest three
        old, cut, bad = files(tmp_path)
        old.write_text(json.dumps({**json.loads(old.read_text()), "at": time.time() - 8 * 86400}))
        cut.write_text(cut.read_text()[:500])
        bad.write_text(json.dumps({**json.loads(bad.read_text()), "state": {}}))
        (tmp_path / "progress" / "half.tmp").write_text("{")
        hub = Hub()
        assert len(hub.unfinished()) == 1
        with pytest.raises(ValueError, match="damaged"):
            await hub.do("resume")
        assert not hub.game.started
    asyncio.run(run())


def test_a_full_card_does_not_stop_the_game(monkeypatch):
    from buzzard import progress

    async def run():
        hub = Hub()
        await begin(hub, storage.save(BOARD))
        write = progress._write

        def full(path, text):
            raise OSError(28, "No space left on device")
        monkeypatch.setattr(progress, "_write", full)
        await hub.do("adjust", player="red", delta=100)
        assert hub.progress.flush() and hub.game.scores["R"] == 100
        monkeypatch.setattr(progress, "_write", write)
        await hub.do("adjust", player="red", delta=100)
        hub = crash(hub)
        await hub.do("resume")
        assert hub.game.scores["R"] == 200
    asyncio.run(run())


def test_killed_for_real(tmp_path):
    """The app as it runs on the hub, killed with no chance to tidy up, then started again."""
    import socket
    import urllib.request
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = {**os.environ, "BUZZARD_DATA": str(tmp_path), "BUZZARD_SIM": "1", "PORT": str(port), "BUZZARD_PORT": str(port)}
    url = f"http://127.0.0.1:{port}/api/"

    def call(path, body=None):
        r = urllib.request.Request(url + path, json.dumps(body).encode() if body else None, {"Content-Type": "application/json"})
        with urllib.request.urlopen(r, timeout=5) as f:
            return json.loads(f.read())

    def start():
        p = subprocess.Popen([sys.executable, "-m", "uvicorn", "buzzard.server:app", "--port", str(port), "--host", "127.0.0.1"],
                             env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(600):                                    # a busy computer can take a while
            try:
                call("state")
                return p
            except OSError:
                time.sleep(0.1)
        p.kill()
        raise AssertionError("the app didn't start")

    gid = storage.save(BOARD)
    p = start()
    try:
        for a in ({"action": "load", "game_id": gid}, {"action": "adjust", "player": "red", "delta": 900},
                  {"action": "select", "category": 0, "clue": 0}, {"action": "reveal"}, {"action": "board"}):
            call("action", a)
        time.sleep(0.5)                                         # a moment for the card
        p.send_signal(signal.SIGKILL)
        p.wait()
        p = start()
        s = call("state")
        assert not s["game"]["started"] and s["unfinished"][0]["played"] == 1
        call("action", {"action": "resume", "play_id": s["unfinished"][0]["play_id"]})
        g = call("state")["game"]
        assert g["players"][0]["score"] == 900 and g["categories"][0]["clues"][0]["used"] and g["phase"] == "board"
    finally:
        p.kill()
        p.wait()
