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

os.environ.setdefault("BUZZARD_DATA", tempfile.mkdtemp(prefix="bz-fixtures-"))
os.environ.setdefault("BUZZARD_SIM", "1")
os.environ.setdefault("BUZZARD_CLOUD_CONFIG", "/nonexistent")
os.environ.setdefault("BUZZARD_TTS", "off")            # no voice service: "audio" is {"available": false}

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from buzzard import storage  # noqa: E402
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
    for p in list(hub.game.finalists):
        await hub.do("final_judge", player=p, correct=(p == "R"))
    dump("done")
    print(f"wrote {n} fixtures to {out}")


if __name__ == "__main__":
    asyncio.run(run(sys.argv[1] if len(sys.argv) > 1 else "../appletv/Fixtures"))
