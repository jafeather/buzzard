"""Play random games with the hub's rules and write down everything that happened.

The iPhone and iPad app has the rules a second time, in Swift, for playing without a hub
(appletv/BuzzardKit, LadderRules.swift and BoardRules.swift). Its tests play these recordings again and must end up with
the same state after every step. After changing ladder.py, jeopardy.py or engine.py, record again and change the Swift rules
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
from buzzard.jeopardy import Game  # noqa: E402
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


# --- the board game ----------------------------------------------------------------------------
def board_view(g: Game) -> dict:
    snap = json.loads(json.dumps(g.snapshot()))
    return {k: v for k, v in snap.items() if k not in ("ring", "settings")}


def board_step(rng: random.Random, g: Game, ts: int) -> dict:
    """The same for a board game. Presses and what they decide have their own clock, in nanoseconds."""
    who = rng.choice("RGBY")
    if rng.random() < 0.05:
        return rng.choice([{"op": "open"}, {"op": "judge", "correct": True}, {"op": "reveal"}, {"op": "board"}, {"op": "timeout"},
                           {"op": "start"}, {"op": "join", "player": who}, {"op": "dd_wager", "player": who, "amount": 200},
                           {"op": "final_wager", "player": who, "amount": 0}, {"op": "final_clue"}, {"op": "resolve", "ts": ts},
                           {"op": "final_judge", "player": who, "correct": True}, {"op": "press", "player": who, "ts": ts}])
    if not g.started:
        return rng.choice([{"op": "join", "player": who}, {"op": "join", "player": who}, {"op": "leave", "player": who}, {"op": "start"}])
    if g.phase == "board":
        left = [(c, q) for c, x in enumerate(g.data["categories"]) for q in range(len(x["clues"])) if (c, q) not in g.used]
        c, q = rng.choice(left)
        return {"op": "select", "category": c, "clue": q}
    if g.phase == "reading":
        return {"op": "press", "player": who, "ts": ts} if rng.random() < 0.35 else {"op": "open"}
    if g.phase == "open":
        r = rng.random()
        if r < 0.06:
            return {"op": "timeout"}
        return {"op": "resolve", "ts": ts} if g.buzzer.presses and r < 0.6 else {"op": "press", "player": who, "ts": ts}
    if g.phase == "answering":
        return {"op": "judge", "correct": rng.random() < 0.55}
    if g.phase == "dd_wager":
        return {"op": "dd_wager", "player": who, "amount": rng.choice([4, 5, 100, g.max_wager(who), g.max_wager(who) + 1])}
    if g.phase == "reveal":
        return {"op": "board"} if g.answer_shown or rng.random() < 0.5 else {"op": "reveal"}
    if g.phase == "final_wager":
        top = max(0, g.scores[who])
        return {"op": "final_clue"} if rng.random() < 0.2 else {"op": "final_wager", "player": who, "amount": rng.choice([0, top // 2, top, top + 1])}
    r = rng.random()
    if r < 0.3:
        return {"op": "final_timer"}
    if r < 0.5:                                     # its time is up, or (nothing happens) not yet
        return {"op": "tick"}
    return {"op": "host"} if r < 0.6 else {"op": "final_judge", "player": who, "correct": rng.random() < 0.5}


def board_do(g: Game, s: dict) -> None:
    op, p = s["op"], s.get("player")
    if op in ("join", "leave"):
        g.join(p, op == "join")
    elif op in ("press", "resolve"):
        g.press(p, s["ts"]) if op == "press" else g.resolve(s["ts"])
    elif op == "select":
        g.select(s["category"], s["clue"])
    elif op == "judge":
        g.judge(s["correct"])
    elif op == "final_judge":
        g.final_judge(p, s["correct"])
    elif op in ("dd_wager", "final_wager"):
        (g.daily_double_wager if op == "dd_wager" else g.final_wager)(p, s["amount"])
    else:
        {"open": g.open_buzzers, "board": g.back_to_board, "host": g.host_button}.get(op, getattr(g, op, None))()


def board_game(seed: int) -> dict:
    rng = random.Random(1000 + seed)
    cats = [{"name": f"Category {c}", "clues": [
        {"value": 200 * q, "clue": f"Clue {q} of {c}", "response": f"What is {c}-{q}?",
         **({"sources": ["https://example.com/a"], "note": "A note."} if q == 1 else {}),
         **({"daily_double": True} if seed % 4 == 1 and (c, q) == (0, 2) else {})} for q in range(1, 4)]} for c in range(1 + seed % 3)]
    data = {"title": f"Recorded board {seed}", "categories": cats, "daily_doubles": seed % 3}
    if seed % 2:
        data["final"] = {"category": "Last", "clue": "The last clue", "response": "What is the end?"}
    timer, now = 0 if seed % 4 == 3 else 30, [START]
    g = Game(data, f"recorded-{seed}", {"final_timer_s": timer}, seed=seed, clock=lambda: now[0])
    pool = [(c, q) for c, x in enumerate(cats) for q in range(1, len(x["clues"]))]
    flagged = any(q.get("daily_double") for x in cats for q in x["clues"])
    delays = {p: rng.choice((0, 0, 100, 300)) for p in "RGBY"}
    for p, ms in delays.items():
        g.buzzer.set_handicap(p, ms)
    before, steps, ts = board_view(g), [], 5_000_000_000
    out = {"game": data, "dice": [] if flagged or not g.daily_doubles else [sorted(pool.index(x) for x in g.daily_doubles)],
           "handicaps": delays, "final_timer": timer, "first": before, "steps": steps}
    while len(steps) < 400 and g.phase != "done":
        ts += rng.choice((1, 20, 90, 200, 260)) * 1_000_000
        s = board_step(rng, g, ts)
        now[0] = g.next_due() if s["op"] == "tick" and g.next_due() and rng.random() < 0.7 else now[0] + 1.0
        s["at"] = now[0]
        try:
            board_do(g, s)
        except ValueError as e:
            s["error"] = str(e)
        after = board_view(g)
        s["due"] = g.next_due()
        s["changed"] = {k: v for k, v in after.items() if before[k] != v}
        before = after
        steps.append(s)
    return out


def text(play=climb, n: int = 12) -> str:
    lines = [json.dumps(play(seed), ensure_ascii=False, separators=(",", ":")) for seed in range(n)]
    return "[\n" + ",\n".join(lines) + "\n]\n"


FILES = {"ladder.json": climb, "board.json": board_game}

if __name__ == "__main__":
    os.makedirs(sys.argv[1], exist_ok=True)
    for name, play in FILES.items():
        with open(os.path.join(sys.argv[1], name), "w") as f:
            f.write(text(play))
