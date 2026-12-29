"""Write the TV-protocol fixtures: the hub's real state at each screen a TV client draws.

The Apple TV app's tests decode every file (appletv/BuzzardKit/Tests), and docs/tv-protocol.md
describes the fields. Re-run after changing what the hub sends:

    cd software && BUZZARD_SIM=1 python3 tools/tv_fixtures.py ../appletv/Fixtures
"""
import asyncio
import json
import os
import sys
import tempfile
import time

os.environ.setdefault("BUZZARD_DATA", tempfile.mkdtemp(prefix="bz-fixtures-"))
os.environ.setdefault("BUZZARD_SIM", "1")
os.environ.setdefault("BUZZARD_CLOUD_CONFIG", "/nonexistent")
os.environ.setdefault("BUZZARD_TTS", "off")            # no voice service: "audio" is {"available": false}

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from buzzard import ladder, storage  # noqa: E402
from buzzard.hub import hub  # noqa: E402

GAME = {"title": "Fixture Night", "daily_doubles": 0, "categories": [
    {"name": "Space", "clues": [
        {"value": 200, "clue": "The planet we live on", "response": "What is Earth?",
         "sources": [{"url": "https://en.wikipedia.org/wiki/Earth", "title": "Earth (Wikipedia)"}]},
        {"value": 400, "clue": "The closest star to us", "response": "What is the Sun?", "daily_double": True}]},
    {"name": "Animals", "clues": [
        {"value": 200, "clue": "The largest land animal", "response": "What is the elephant?"},
        {"value": 400, "clue": "A baby kangaroo", "response": "What is a joey?"}]}],
    "final": {"category": "Oceans", "clue": "The largest ocean on Earth", "response": "What is the Pacific?"}}

LADDER = {"game_type": "ladder", "title": "Fixture Climb", "levels": 10, "questions": [
    {"level": 1, "question": "What do bees make?", "correct": "Honey", "wrong": ["Milk", "Butter", "Jam"],
     "note": "A hive stores honey for the winter."},
    {"level": 2, "question": "Which planet is the Red Planet?", "correct": "Mars",
     "wrong": ["Venus", "Jupiter", "Saturn"]},
    *({"level": n, "question": f"Fixture question {n}?", "correct": f"Right {n}",
       "wrong": [f"Wrong {n}a", f"Wrong {n}b", f"Wrong {n}c"]} for n in range(3, 11))]}

BOARD_2 = {"title": "Fixture Food", "daily_doubles": 0, "categories": [
    {"name": "Fruit", "clues": [{"value": 200, "clue": "A long yellow one", "response": "What is a banana?"}]}]}

MATCH = {"game_type": "match", "title": "Family Night", "finals": "last",
         "rounds": [{"game_id": "fixture-food", "host": "Dad"}, {"game_id": "fixture-night"}]}

NS = 1_000_000_000


def clean(state: dict) -> dict:
    """Stable, sanitized: no addresses, ids or timings that change between runs."""
    s = json.loads(json.dumps(state))
    s["boot"] = "fixture"
    # The shape diag.network() sends, with example addresses.
    s["network"] = {"host": "buzzard.local", "ip": "192.168.1.20", "hotspot": None,
                    "https": "https://s1.buzzard.example.com"}
    s["cloud"] = None
    s["idle_s"] = 0
    g = s.get("game") or {}
    if s.get("buzz_test"):
        s["buzz_test"].update(now=1767225600.0, go_at=1767225590.0 if s["buzz_test"]["round"] else None)
    if g.get("deadline"):
        g["deadline"] = 1767225600.0
    return s


async def run(out: str) -> None:
    os.makedirs(out, exist_ok=True)
    storage.save(GAME, "fixture-night", overwrite=True)
    n = 0

    def dump(name: str) -> None:
        nonlocal n
        n += 1
        with open(os.path.join(out, f"{n:02d}-{name}.json"), "w") as f:
            json.dump(clean(hub.state()), f, indent=1, sort_keys=True)
            f.write("\n")

    await hub.do("settings", theme="classic")             # same theme whatever the date
    await hub.do("load", game_id="fixture-night")
    await hub.do("name", player="red", name="Dad")
    await hub.do("name", player="green", name="Emma")
    dump("title")
    await hub.handle_press("R", 1 * NS)
    await hub.handle_press("G", 2 * NS)
    dump("title-joined")
    await hub.do("start")
    dump("board")
    await hub.do("select", category=0, clue=0)
    dump("reading")
    await hub.do("open")
    dump("open")
    await hub.handle_press("G", 10 * NS)
    dump("answering")
    await hub.do("wrong")
    dump("after-wrong")
    await hub.do("reveal")
    dump("reveal")
    await hub.do("board")
    await hub.do("select", category=0, clue=1)          # the Daily Double
    dump("daily-double")
    await hub.do("dd_wager", player=hub.game.picker or "red", amount=300)
    dump("daily-double-clue")
    await hub.do("correct")
    dump("daily-double-correct")
    await hub.do("board")
    for ci, qi in ((1, 0), (1, 1)):
        await hub.do("select", category=ci, clue=qi)
        await hub.do("open")
        await hub.handle_press("R", (20 + ci + qi) * NS)
        await hub.do("correct")
        await hub.do("board")
    dump("final-wager")
    for p in hub.game.finalists:
        await hub.do("final_wager", player=p, amount=100)
    await hub.do("final_clue")
    dump("final-clue")
    await hub.do("final_timer")
    dump("final-timer")
    for p in list(hub.game.finalists):
        await hub.do("final_judge", player=p, correct=(p == "R"))
    dump("done")
    await quiz_ladder(dump)
    await buzzes(dump)
    await multi_round(dump)
    print(f"wrote {n} fixtures to {out}")


async def buzzes(dump) -> None:
    """The buzzer test, and a clue where one player was early and another late."""
    from buzzard.fairness import BuzzTest

    await hub.do("load", game_id="fixture-night")
    test = hub.buzz_test = BuzzTest(time.monotonic_ns())       # no timers: the rounds are played by hand
    dump("buzz-test-ready")
    for late in (118, 124, 121, 130, 119):
        test.go(time.monotonic_ns())
        for p, ms in (("G", 212), ("R", 240.5), ("Y", 251), ("B", 212 + late)):
            test.press(p, test.go_ns + int(ms * 1e6))
        test.tick(test.go_ns + 4 * NS)
    dump("buzz-test-result")
    hub.buzz_test = None
    await hub.do("start")
    await hub.do("select", category=0, clue=0)
    # Soon after boot on the shared clock: a later press would be in the future on a fresh machine.
    await hub.handle_press("Y", 20 * NS)
    await hub.handle_press("B", 20 * NS)
    await hub.do("open")
    await hub.handle_press("G", 21 * NS)
    await hub.handle_press("R", 21 * NS + 84_000_000)
    await hub.handle_press("Y", 21 * NS + 310_000_000)
    dump("buzz-times")


async def multi_round(dump) -> None:
    """A round's title screen with its host, that round played and over, and the next one's title screen."""
    await hub.do("end")
    storage.save(BOARD_2, "fixture-food", overwrite=True)
    storage.save(MATCH, "family-night", overwrite=True)
    await hub.do("load", game_id="family-night")
    for p in ("green", "blue"):
        await hub.do("join", player=p)
    dump("match-title")
    await hub.do("select", category=0, clue=0)
    dump("match-reading")
    await hub.do("open")
    await hub.handle_press("G", 30 * NS)
    await hub.do("correct")
    await hub.do("board")
    dump("match-round-over")
    await hub.do("next_round")
    dump("match-title-2")


async def quiz_ladder(dump) -> None:
    """Every screen of a quiz ladder. The answers' order is fixed and nothing waits."""
    ladder.LOCK_S = ladder.LOCK_LATE_S = ladder.RESULT_GUARD_S = 0.0
    storage.save(LADDER, "fixture-climb", overwrite=True)
    await hub.do("load", game_id="fixture-climb")
    g = hub.game
    g.rng.seed(4)
    hold = {2}                                           # stop after two answers, for one fixture
    g.pace = lambda text, step: 3600.0 if step in hold else 0.0

    async def until(phase: str) -> None:
        for _ in range(500):
            if g.phase == phase:
                return
            await asyncio.sleep(0.002)
        raise RuntimeError(f"stuck in {g.phase}, waiting for {phase}")

    dump("ladder-title")
    await hub.handle_press("G", 100 * NS)
    dump("ladder-title-seated")
    await hub.handle_press("H", 101 * NS)
    while g.shown < 2:
        await asyncio.sleep(0.002)
    dump("ladder-question")
    hold.clear()
    g._due = time.time()
    await hub.broadcast()
    await until("choosing")
    dump("ladder-choosing")
    wrong = next(c for c in ladder.CHOICES if c != g.right)
    await hub.handle_press(ladder.BUTTON[wrong], 110 * NS)
    dump("ladder-selected")
    await hub.handle_press("H", 111 * NS)
    dump("ladder-menu")
    await hub.do("lifeline", lifeline="fifty_fifty")
    dump("ladder-fifty")
    await hub.do("lifeline", lifeline="ask_family")
    dump("ladder-family")
    ladder.LOCK_S = 3600.0
    await hub.do("answer", choice=g.right)
    await hub.do("lock")
    dump("ladder-locked")
    ladder.LOCK_S = 0.0
    g._due = time.time()
    await hub.broadcast()
    await until("result")
    dump("ladder-right")
    await hub.do("next")
    await until("choosing")
    await hub.do("answer", choice=next(c for c in ladder.CHOICES if c != g.right))
    await hub.do("lock")
    await until("result")
    dump("ladder-wrong")
    await hub.do("next")
    dump("ladder-done")


if __name__ == "__main__":
    asyncio.run(run(sys.argv[1] if len(sys.argv) > 1 else "../appletv/Fixtures"))
