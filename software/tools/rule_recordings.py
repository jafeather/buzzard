"""Play random quiz ladder climbs with the hub's rules and write down everything that happened.

The iPhone and iPad app has the rules a second time, in Swift, for playing without a hub
(appletv/BuzzardKit, LadderRules.swift). Its tests play these recordings again and must end up with
the same state after every step. After changing ladder.py, record again and change the Swift rules
until its tests pass:

    cd software && python3 tools/rule_recordings.py ../appletv/Recordings

Every step has the random picks it used, so the Swift rules don't need Python's random numbers.
"""
from __future__ import annotations

import json
import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from buzzard.ladder import CHOICES, LIFELINES, LadderGame, question_key  # noqa: E402

START = 1_800_000_000.0
LEFT_OUT = ("ring", "settings", "categories")      # the app has no LED ring; settings are passed in


class Dice(random.Random):
    """Remembers what it picked, as positions."""
    log: list

    def choice(self, seq):
        i = self.randrange(len(seq))
        self.log.append([i])
        return seq[i]

    def sample(self, population, k):
        items = list(population)
        picked = super().sample(range(len(items)), k)
        self.log.append(picked)
        return [items[i] for i in picked]


def game(levels: int, extra) -> dict:
    """Level n has 1 + extra(n) questions."""
    return {"game_type": "ladder", "title": f"Recorded {levels}", "levels": levels, "questions": [
        {"level": n, "question": f"Question {k} of level {n}?" + " And a few more words to read" * (k % 2),
         "correct": f"Right {n}-{k}", "wrong": [f"Wrong {n}-{k}{x}" for x in "abc"],
         **({"note": f"A note about {n}-{k}.", "sources": ["https://example.com/a"]} if k == 0 else {})}
        for n in range(1, levels + 1) for k in range(1 + extra(n))]}


def view(g: LadderGame) -> dict:
    """The state, flat: {"phase": …, "ladder.level": …}."""
    snap = json.loads(json.dumps(g.snapshot()))
    ladder = snap.pop("ladder")
    return {**{k: v for k, v in snap.items() if k not in LEFT_OUT}, **{f"ladder.{k}": v for k, v in ladder.items()}}


def step(rng: random.Random, g: LadderGame, skill: float) -> dict:
    """Something a player, or the clock, could do now. Sometimes something that isn't allowed."""
    if rng.random() < 0.06:
        return rng.choice([{"op": "lock"}, {"op": "next"}, {"op": "walk_away"}, {"op": "skip"}, {"op": "accept_answer"},
                           {"op": "answer", "choice": rng.choice("ABCDE")}, {"op": "start"},
                           {"op": "lifeline", "lifeline": rng.choice([*LIFELINES, "phone"])}, {"op": "join", "player": "R"}])
    if not g.started:
        return rng.choice([{"op": "join", "player": rng.choice("RGBY")}, {"op": "leave", "player": rng.choice("RGBY")}, {"op": "start"}])
    if g.phase == "result":
        return {"op": "accept_answer"} if g.outcome in ("wrong", "timeout") and rng.random() < 0.3 else {"op": "next"}
    if g.phase == "choosing":
        r = rng.random()
        if r < 0.12:
            return {"op": "lifeline", "lifeline": rng.choice(LIFELINES)}
        if r < 0.14:
            return {"op": "walk_away"}
        if r < 0.16:
            return {"op": "skip"}
        if r < 0.20 and g.next_due() is not None:
            return {"op": "tick"}
        if g.selected and r < 0.65:
            return {"op": "lock"}
        return {"op": "answer", "choice": g.right if rng.random() < skill else rng.choice(CHOICES)}
    return {"op": "tick"}


def do(g: LadderGame, s: dict) -> None:
    op = s["op"]
    if op in ("join", "leave"):
        g.join(s["player"], op == "join")
    elif op == "answer":
        g.answer(s["choice"])
    elif op == "lifeline":
        g.lifeline(s["lifeline"])
    else:
        getattr(g, op)()


def climb(seed: int) -> dict:
    rng = random.Random(seed)
    data = game(rng.choice((10, 15)), lambda n: (n * 7 + seed) % 3)
    timer = rng.choice((0, 0, 30))
    seen = {question_key(q): START - i for i, q in enumerate(data["questions"]) if rng.random() < 0.5} if seed % 2 else {}
    now = [START]
    g = LadderGame(data, f"recorded-{seed}", {"question_timer_s": timer}, seen=seen, clock=lambda: now[0])
    g.rng = Dice(seed)
    before, steps = view(g), []
    out = {"game": data, "timer": timer, "start": START, "first": before, "steps": steps,
           "seen": {str(i): seen[question_key(q)] for i, q in enumerate(data["questions"]) if question_key(q) in seen}}
    skill = rng.choice((0.8, 0.97, 1.0))
    while len(steps) < 400 and not (g.phase == "done" and rng.random() < 0.7):
        s = step(rng, g, skill)
        due = g.next_due()
        now[0] = due if s["op"] == "tick" and due is not None else now[0] + rng.choice((0.0, 0.25, 1.0, 3.5))
        s["at"] = now[0]
        g.rng.log = []
        try:
            do(g, s)
        except ValueError as e:
            s["error"] = str(e)
        after = view(g)
        s["due"] = g.next_due()
        if g.rng.log:
            s["dice"] = g.rng.log
        s["changed"] = {k: v for k, v in after.items() if k not in before or before[k] != v}
        if gone := [k for k in before if k not in after]:
            s["gone"] = gone
        before = after
        steps.append(s)
    return out


def text() -> str:
    lines = [json.dumps(climb(seed), ensure_ascii=False, separators=(",", ":")) for seed in range(12)]
    return "[\n" + ",\n".join(lines) + "\n]\n"


if __name__ == "__main__":
    os.makedirs(sys.argv[1], exist_ok=True)
    with open(os.path.join(sys.argv[1], "ladder.json"), "w") as f:
        f.write(text())
