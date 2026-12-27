"""Jeopardy-style game rules on top of the buzzer engine. Pure logic, no I/O.

Phases:
  board -> reading -> open -> answering -> reveal -> board ...
  board -> dd_wager -> answering -> reveal -> board          (Daily Double)
  ... all clues used -> final_wager -> final_clue -> done    (Final Jeopardy, if the game has one)
  ... all clues used -> done                                 (no Final Jeopardy)
"""
from __future__ import annotations

import random
import time
from collections.abc import Callable

from .base import DEFAULT_SETTINGS, GameBase
from .engine import COLORS, PLAYERS
from .refs import refs

# Automatic catch-up handicap: a player far ahead of second place gets a short buzzer delay.
# threshold: the lead (in points) where it starts; step_ms: delay per 1,000 points of lead over
# that; cap_ms: the most it can reach. Saved per game (storage.save_catch_up).
DEFAULT_CATCH_UP = {"on": False, "threshold": 2500, "step_ms": 100, "cap_ms": 400}
CATCH_UP_LIMITS = {"threshold": (0, 100_000), "step_ms": (10, 500), "cap_ms": (25, 500)}

READING = "Host is reading… wait for the light!"


def catch_up_delay(lead: int, conf: dict) -> int:
    """Milliseconds of delay for a player this many points ahead of second place."""
    over = lead - conf["threshold"]
    return min(conf["cap_ms"], over * conf["step_ms"] // 1000) if conf["on"] and over > 0 else 0


class Game(GameBase):
    game_type = "jeopardy"
    actions = {"select", "open", "correct", "wrong", "reveal", "board", "dd_wager", "final_wager",
               "final_clue", "final_timer", "final_judge", "adjust", "catch_up", "rejudge", "final_rejudge"}

    def __init__(self, data: dict, game_id: str = "", settings: dict | None = None,
                 seed: int | None = None, catch_up: dict | None = None,
                 clock: Callable[[], float] = time.time):
        super().__init__(data, game_id, settings)
        self.clock = clock
        self.catch_up = {**DEFAULT_CATCH_UP, **(catch_up or {})}
        self.catch_up_used = False              # on for at least one buzzer clue (kept in the history)
        self.used: set[tuple[int, int]] = set()
        self.phase = "board"
        self.current: tuple[int, int] | None = None
        self.picker: str | None = None          # who picks next (last correct answer)
        self.wager: int | None = None           # Daily Double wager in play
        self.open_seq = 0                       # bumps every time buzzing opens (for timers)
        self.final_wagers: dict[str, int] = {}
        self.final_results: dict[str, bool] = {}
        self.finalists: list[str] = []
        self.final_clock = "ready"              # the final's timer: ready, running or up
        self.final_clock_s = 0                  # how long the running (or finished) one is in all
        self.answer_shown = False               # response visible on the TV during reveal
        self.daily_doubles = self._pick_daily_doubles(seed)
        # What happened on each clue, so a mis-tap can be fixed later:
        # (ci, qi) -> {"value": points at stake, "dd": bool, "results": {player: correct}}
        self.outcomes: dict[tuple[int, int], dict] = {}
        self.corrections: list[dict] = []      # log of fixes, newest last

    # --- helpers ---------------------------------------------------------
    def _pick_daily_doubles(self, seed) -> set[tuple[int, int]]:
        cats = self.data["categories"]
        flagged = {(ci, qi) for ci, c in enumerate(cats)
                   for qi, q in enumerate(c["clues"]) if q.get("daily_double")}
        if flagged:
            return flagged
        n = int(self.data.get("daily_doubles", 1))
        pool = [(ci, qi) for ci, c in enumerate(cats) for qi in range(1, len(c["clues"]))]
        return set(random.Random(seed).sample(pool, min(n, len(pool)))) if n > 0 and pool else set()

    def clue(self) -> dict | None:
        if not self.current:
            return None
        ci, qi = self.current
        return self.data["categories"][ci]["clues"][qi]

    def _all_used(self) -> bool:
        return all((ci, qi) in self.used
                   for ci, c in enumerate(self.data["categories"])
                   for qi in range(len(c["clues"])))

    def max_clue_value(self) -> int:
        return max(int(q["value"]) for c in self.data["categories"] for q in c["clues"])

    def max_wager(self, player: str) -> int:
        return max(self.scores[player], self.max_clue_value())

    def leaders(self) -> list[str]:
        top = max(self.scores[p] for p in self.active)
        return [p for p in self.active if self.scores[p] == top]

    # --- catch-up handicap -------------------------------------------------
    def _update_catch_up(self) -> None:
        """Work out the automatic delay from the scores. Only between clues: a clue is played to
        its end with the delays it started with."""
        if self.phase != "board":
            return
        ranked = sorted(self.active, key=lambda p: self.scores[p], reverse=True)
        delays = {}
        if len(ranked) > 1:
            lead = self.scores[ranked[0]] - self.scores[ranked[1]]
            delays[ranked[0]] = catch_up_delay(lead, self.catch_up)
        self.buzzer.set_catch_up(delays)

    def set_catch_up(self, **changes) -> dict:
        """Change any of on, threshold, step_ms, cap_ms (None = leave as it is). Mid-clue, it
        counts from the next clue."""
        new = {**self.catch_up, **{k: v for k, v in changes.items() if v is not None}}
        new["on"] = bool(new["on"])
        for k, (lo, hi) in CATCH_UP_LIMITS.items():
            new[k] = int(new[k])
            if not lo <= new[k] <= hi:
                raise ValueError(f"{k} must be {lo} to {hi}")
        self.catch_up = new
        self._update_catch_up()
        return new

    # --- host actions ----------------------------------------------------
    def select(self, ci: int, qi: int) -> None:
        if self.phase != "board" or (ci, qi) in self.used:
            return
        self.data["categories"][ci]["clues"][qi]  # IndexError if bad
        self.started = True
        self.current = (ci, qi)
        self.buzzer.new_clue()
        self.wager = None
        self.answer_shown = False
        if (ci, qi) in self.daily_doubles:
            self.phase = "dd_wager"
            self.buzzer.set_catch_up({})        # nobody buzzes on a Daily Double
            who = self.names[self.picker] if self.picker else "Host: choose a player"
            self.message = f"Daily Double! {who}"
            self._event("daily_double", self.picker)
        else:
            self.phase = "reading"
            self.catch_up_used = self.catch_up_used or self.catch_up["on"]
            self.message = READING

    def daily_double_wager(self, player: str, amount: int) -> None:
        if self.phase != "dd_wager":
            raise ValueError("no Daily Double waiting for a wager")
        amount, top = int(amount), self.max_wager(player)
        if not 5 <= amount <= top:
            raise ValueError(f"wager must be between 5 and {top}")
        self.wager = amount
        self.buzzer.winner, self.buzzer.state = player, "decided"
        self.phase = "answering"
        self.message = f"{self.names[player]} wagers {amount}"

    def open_buzzers(self) -> None:
        if self.phase == "reading":
            self.buzzer.open()
            self.phase = "open"
            self.open_seq += 1
            self.message = "Buzz in!"
            self._event("open")

    def join(self, player: str, on: bool = True) -> bool:
        """Check a player in (or out) on the title screen. Returns True if that changed anything."""
        if self.started or player not in PLAYERS or (player in self.joined) == on:
            return False
        if on:
            self.joined.add(player)
            self.message = f"{self.names[player]} is in!"
            self._event("joined", player)
        else:
            self.joined.discard(player)
            self.message = f"{self.names[player]} is sitting out"
            self._event("left", player)
        return True

    def start(self) -> None:
        """Leave the title screen and show the board. Only checked-in players play (all, if none)."""
        if not self.started:
            self.active = tuple(p for p in PLAYERS if p in self.joined) or PLAYERS
            self.buzzer.sitting_out = set(PLAYERS) - set(self.active)
            self.started = True
            self._update_catch_up()             # who's playing may have changed
            self.message = ""
            self._event("start")

    def host_button(self) -> None:
        """The physical host button: starts the game from the title screen, then opens buzzing.
        In the final it starts the timer (only once, so a second press can't start it over)."""
        if not self.started:
            self.start()
        elif self.phase == "final_clue":
            if self._final_timer_view()["timer"] == "ready" and not self.final_results:
                self.final_timer()
        else:
            self.open_buzzers()

    def _outcome(self) -> dict:
        """The record for the clue in play (created on first use)."""
        return self.outcomes.setdefault(self.current, {
            "value": self.wager if self.wager is not None else int(self.clue()["value"]),
            "dd": self.current in self.daily_doubles, "results": {}})

    def judge(self, correct: bool) -> None:
        if self.phase != "answering":
            return
        p = self.buzzer.winner
        value = self.wager if self.wager is not None else int(self.clue()["value"])
        self._outcome()["results"][p] = bool(correct)
        if correct:
            self.scores[p] += value
            self.picker = p
            self.phase = "reveal"
            self.answer_shown = True
            self.message = f"{self.names[p]} is right! +{value}"
            self._event("correct", p)
        elif self.wager is not None:            # Daily Double: no one else can answer
            self.scores[p] -= value
            self.phase = "reveal"
            self.answer_shown = True
            self.message = f"{self.names[p]} −{value}"
            self._event("wrong", p)
        else:
            self.scores[p] -= value
            self._event("wrong", p)
            if self.buzzer.wrong():
                self.phase = "open"
                self.open_seq += 1
                self.message = f"{self.names[p]} −{value}. Anyone else?"
            else:
                self.phase = "reveal"
                self.answer_shown = True
                self.message = f"{self.names[p]} −{value}. Nobody got it."

    def timeout(self) -> None:
        """Nobody buzzed in time. (A press still being arbitrated wins over the timer.)
        The answer stays hidden on the TV until the host chooses to show it."""
        if self.phase == "open" and not self.buzzer.presses:
            self.buzzer.close()
            self.phase = "reveal"
            self.answer_shown = False
            self.message = "Time's up!"
            self._event("timeout")

    def reveal(self) -> None:
        """Show the correct response on the TV (also ends the clue if it's still live)."""
        if self.phase in ("reading", "open", "answering", "dd_wager"):
            self.buzzer.close()
            self.phase = "reveal"
            self.answer_shown = True
            self.message = "Here's the answer"
        elif self.phase == "reveal" and not self.answer_shown:
            self.answer_shown = True
            self.message = "Here's the answer"

    def back_to_board(self) -> None:
        if self.phase != "reveal":
            return
        self._outcome()                         # nobody answered: still recorded (results empty)
        self.used.add(self.current)
        self.current = None
        self.wager = None
        self.buzzer.new_clue()
        if not self._all_used():
            self.phase, self.message = "board", ""
            self._update_catch_up()
            return
        self.buzzer.set_catch_up({})            # the board is done: no more buzzing
        if self.data.get("final"):
            self.finalists = [p for p in self.active if self.scores[p] > 0] or list(self.active)
            self.phase = "final_wager"
            self.message = "Final round! Make your wagers"
            self._event("final")
        else:
            self._finish()

    # --- Final Jeopardy ----------------------------------------------------
    def final_wager(self, player: str, amount: int) -> None:
        if self.phase != "final_wager":
            raise ValueError("not taking final wagers right now")
        if player not in self.finalists:
            raise ValueError(f"{self.names[player]} isn't in the final round")
        amount, top = int(amount), max(self.scores[player], 0)
        if not 0 <= amount <= top:
            raise ValueError(f"wager must be between 0 and {top}")
        self.final_wagers[player] = amount

    def final_clue(self) -> None:
        if self.phase == "final_wager":
            for p in self.finalists:
                self.final_wagers.setdefault(p, 0)
            self.phase = "final_clue"
            self.deadline = None                # what's left of the last clue's
            self.message = "Write down your answers!"

    def final_timer(self) -> None:
        """Start the time to write the answer down, once the clue has been read. Again: start over."""
        if self.phase != "final_clue":
            raise ValueError("the timer starts once the final clue is showing")
        if self.final_results:
            raise ValueError("the answers are already being judged")
        limit = int(self.settings.get("final_timer_s") or 0)
        if limit <= 0:
            raise ValueError("the final round's timer is off (settings: final_timer_s)")
        self.final_clock, self.final_clock_s = "running", limit
        self.deadline = self.clock() + limit
        self.message = "Write down your answers!"

    def next_due(self) -> float | None:
        return self.deadline if self.phase == "final_clue" else None

    def tick(self) -> bool:
        """The final's time is up. The host still judges every answer."""
        if self.phase != "final_clue" or self.deadline is None or self.clock() < self.deadline:
            return False
        self.final_clock, self.deadline = "up", None
        self.message = "Time's up!"
        self._event("timeout")
        return True

    def _final_timer_view(self) -> dict:
        """timer: off, ready, running or up; timer_s: how long it is in all."""
        if self.final_clock == "ready":
            limit = int(self.settings.get("final_timer_s") or 0)
            return {"timer": "ready" if limit > 0 else "off", "timer_s": limit}
        return {"timer": self.final_clock, "timer_s": self.final_clock_s}

    def final_judge(self, player: str, correct: bool) -> None:
        if self.phase != "final_clue":
            raise ValueError("final answers aren't being judged right now")
        if player not in self.finalists:
            raise ValueError(f"{self.names[player]} isn't in the final round")
        self.final_results[player] = bool(correct)
        if self.final_clock == "running":       # everyone was done early
            self.final_clock, self.deadline = "up", None
        if set(self.final_results) == set(self.finalists):
            for p, ok in self.final_results.items():
                self.scores[p] += self.final_wagers[p] if ok else -self.final_wagers[p]
            self._finish()

    # --- fixing a result after the fact --------------------------------------
    def rejudge(self, ci: int, qi: int, results: dict[str, bool], wager: int | None = None) -> None:
        """Replace what happened on a clue: results = {player: correct} for everyone who answered
        (at most one right; empty = nobody answered). Scores move by the difference. Works on the
        clue just played (while its answer is up) and on any clue already used, also after the game.
        Daily Double: exactly one player, and the wager can be changed too."""
        key = (int(ci), int(qi))
        cats = self.data["categories"]
        if not (0 <= key[0] < len(cats) and 0 <= key[1] < len(cats[key[0]]["clues"])):
            raise ValueError("no such clue")
        live = self.current == key and self.phase == "reveal"
        if key not in self.used and not live:
            raise ValueError("that clue hasn't been played yet" if self.current != key
                             else "finish judging this clue first (or reveal the answer)")
        results = {p: bool(c) for p, c in results.items()}
        for p in results:
            if p not in PLAYERS:
                raise ValueError(f"unknown player {p!r}")
        if sum(results.values()) > 1:
            raise ValueError("only one player can be right")
        base = int(cats[key[0]]["clues"][key[1]]["value"])
        old = self.outcomes.get(key) or {"value": base, "dd": key in self.daily_doubles, "results": {}}
        value = old["value"]
        if old["dd"]:
            if len(results) > 1:
                raise ValueError("a Daily Double has only one player")
            if wager is not None:
                p = next(iter(results), None)
                top = self.max_clue_value() if p is None else max(
                    self.scores[p] - self._delta(old, p), self.max_clue_value())
                if not 5 <= int(wager) <= top:
                    raise ValueError(f"wager must be between 5 and {top}")
                value = int(wager)
        new = {"value": value, "dd": old["dd"], "results": results}
        for p in PLAYERS:
            self.scores[p] += self._delta(new, p) - self._delta(old, p)
        self.outcomes[key] = new
        right = next((p for p, c in results.items() if c), None)
        if right and self._latest() == key:     # the next pick goes to whoever really got it
            self.picker = right
        clue = cats[key[0]]["clues"][key[1]]
        self.corrections.append({"category": cats[key[0]]["name"], "value": clue["value"],
                                 "before": old["results"], "after": results})
        self.revision += 1
        self._update_catch_up()
        who = self.names[right] if right else "nobody"
        self.message = f"Fixed: {cats[key[0]]['name']} ${clue['value']} → {who} right"
        self._event("fixed", right)
        if self.phase == "done":
            self._finish(event=False)

    def final_rejudge(self, player: str, correct: bool) -> None:
        """Fix one Final Jeopardy result after the game ended."""
        if self.phase != "done" or player not in self.final_results:
            raise ValueError("the final round hasn't been judged for that player")
        old = self.final_results[player]
        if old != bool(correct):
            w = self.final_wagers.get(player, 0)
            self.scores[player] += 2 * w if correct else -2 * w
            self.final_results[player] = bool(correct)
            self.corrections.append({"category": "Final", "player": player,
                                     "before": old, "after": bool(correct)})
            self.revision += 1
        self._finish(event=False)

    def _delta(self, outcome: dict, player: str) -> int:
        c = outcome["results"].get(player)
        return 0 if c is None else (outcome["value"] if c else -outcome["value"])

    def _latest(self) -> tuple[int, int] | None:
        """The most recently played clue (the one whose winner picks next)."""
        if self.current and self.phase == "reveal":
            return self.current
        return next(reversed(self.outcomes), None)

    def _finish(self, event: bool = True) -> None:
        self.phase = "done"
        lead = self.leaders()
        self.message = " & ".join(self.names[p] for p in lead) + (" wins!" if len(lead) == 1 else " win!")
        if event:
            self._event("done", lead[0])

    # --- players -------------------------------------------------------------
    def adjust(self, player: str, delta: int) -> None:
        if player in PLAYERS:
            self.scores[player] += int(delta)
            self._update_catch_up()

    # --- buttons -------------------------------------------------------------
    def press(self, player: str, ts: int) -> str:
        if not self.started:
            return self._title_press(player, ts)
        if self.phase not in ("reading", "open"):
            return "ignored"
        result = self.buzzer.press(player, ts)
        if result == "early":
            self.message = f"{self.names[player]} buzzed too early!"
            self._event("early", player)
        return result

    def resolve(self, now: int) -> str | None:
        winner = self.buzzer.resolve(now)
        if winner:
            self.phase = "answering"
            self.message = f"{self.names[winner]}!"
            self._event("buzz", winner)
        return winner

    # --- saving and going on (progress.py) ---------------------------------------
    @property
    def under_way(self) -> bool:
        return super().under_way and bool(self.used or self.current or any(self.scores.values()))

    def progress(self) -> dict:
        reading = self.phase in ("reading", "open")     # buzzing was open: the host opens it again
        return {**super().progress(),
                "phase": "reading" if reading else self.phase,
                "message": READING if reading else self.message,
                "used": sorted(map(list, self.used)), "current": self.current and list(self.current),
                "picker": self.picker, "wager": self.wager, "answer_shown": self.answer_shown,
                "daily_doubles": sorted(map(list, self.daily_doubles)),
                "outcomes": [[*k, {**o, "results": dict(o["results"])}] for k, o in self.outcomes.items()],
                "corrections": list(self.corrections),
                "catch_up": dict(self.catch_up), "catch_up_used": self.catch_up_used,
                "excluded": sorted(self.buzzer.excluded),
                "winner": None if reading else self.buzzer.winner,
                "finalists": list(self.finalists), "final_wagers": dict(self.final_wagers),
                "final_results": dict(self.final_results),
                # a timer that was running starts over when the host is ready
                "final_clock": "up" if self.final_clock == "up" else "ready",
                "final_clock_s": self.final_clock_s if self.final_clock == "up" else 0}

    def resume(self, s: dict) -> None:
        super().resume(s)
        for k in ("phase", "picker", "wager", "answer_shown", "corrections", "catch_up", "catch_up_used",
                  "finalists", "final_wagers", "final_results", "final_clock", "final_clock_s"):
            setattr(self, k, s[k])
        self.used = set(map(tuple, s["used"]))
        self.daily_doubles = set(map(tuple, s["daily_doubles"]))
        self.current = tuple(s["current"]) if s["current"] else None
        self.outcomes = {(ci, qi): o for ci, qi, o in s["outcomes"]}
        self.buzzer.sitting_out = set(PLAYERS) - set(self.active)
        self.buzzer.excluded, self.buzzer.winner = set(s["excluded"]), s["winner"]
        self.buzzer.state = "decided" if s["winner"] else "closed"

    # --- for the hub -----------------------------------------------------------
    @property
    def played(self) -> int:
        return len(self.used)

    def results(self) -> list[tuple[str, int, bool]]:
        lead = self.leaders()
        return [(p, self.scores[p], p in lead) for p in self.active]

    def answers(self) -> list[tuple[str, str, int, str, bool]]:
        cats = self.data["categories"]
        out = [(p, cats[ci]["name"], o["value"], "daily_double" if o["dd"] else "clue", ok)
               for (ci, _), o in self.outcomes.items() for p, ok in o["results"].items()]
        return out + [(p, self.data["final"]["category"], self.final_wagers.get(p, 0), "final", ok)
                      for p, ok in self.final_results.items()]

    # --- views ---------------------------------------------------------------
    def for_players(self, snap: dict) -> dict:
        clue, final = snap["clue"], snap["final"]
        if clue:
            clue = {k: clue[k] for k in ("value", "clue", "daily_double")} | {
                "response": clue["response"] if self.answer_shown else ""}
            if self.phase == "dd_wager":            # they wager before they see it
                clue["clue"] = ""
        if final:
            show = {"category": self.phase.startswith("final") or self.phase == "done",
                    "clue": self.phase in ("final_clue", "done"), "response": self.phase == "done"}
            final = {k: final[k] for k in ("finalists", "wagers", "results", "timer", "timer_s")} | {
                k: final[k] if on else "" for k, on in show.items()}
        return {**snap, "clue": clue, "final": final}

    def ring(self) -> dict:
        """What the lid ring should show. Dark while a clue is read, then all white the moment
        buzzing opens: "wait for the light" is the players' only cue, so nothing leads up to it."""
        if self.phase == "open":
            return {"mode": "solid", "color": "#ffffff"}
        if self.phase == "final_clue" and self.final_clock == "running":
            return {"mode": "pulse", "color": "#ffffff"}
        if self.phase == "answering":
            return {"mode": "solid", "color": COLORS[self.buzzer.winner]}
        if self.phase in ("dd_wager", "final_clue"):
            return {"mode": "dim", "color": "#ffffff"}
        if self.phase == "done":
            return {"mode": "pulse", "color": COLORS[self.leaders()[0]]}
        return {"mode": "off", "color": "#000000"}

    def snapshot(self) -> dict:
        clue = self.clue()
        final = self.data.get("final")
        return {
            "game_type": self.game_type,
            "game_id": self.game_id,
            "title": self.data["title"],
            "phase": self.phase,
            "started": self.started,
            "answer_shown": self.answer_shown,
            "message": self.message,
            "settings": self.settings,
            "catch_up": self.catch_up,
            "categories": [
                {"name": c["name"],
                 "clues": [{"value": q["value"], "used": (ci, qi) in self.used,
                            **({"outcome": self.outcomes[(ci, qi)]} if (ci, qi) in self.outcomes else {})}
                           for qi, q in enumerate(c["clues"])]}
                for ci, c in enumerate(self.data["categories"])
            ],
            "current": list(self.current) if self.current else None,
            "clue": clue and {"value": clue["value"], "clue": clue["clue"],
                              "response": clue["response"],
                              "daily_double": self.current in self.daily_doubles, **refs(clue)},
            "wager": self.wager,
            "picker": self.picker,
            "players": [{"id": p, "name": self.names[p], "color": COLORS[p],
                         "score": self.scores[p],
                         "handicap_ms": self.buzzer.handicap_ns[p] // 1_000_000,
                         "catch_up_ms": self.buzzer.catch_up_ns[p] // 1_000_000,
                         "excluded": p in self.buzzer.excluded,
                         "joined": p in self.joined, "playing": p in self.active,
                         "max_wager": self.max_wager(p)} for p in PLAYERS],
            "winner": self.buzzer.winner,
            "deadline": self.deadline if self.phase in ("open", "final_clue") else None,
            "final": final and {
                "category": final["category"], "clue": final["clue"],
                "response": final["response"], "finalists": self.finalists, **refs(final),
                "wagers": self.final_wagers, "results": self.final_results,
                **self._final_timer_view(),
            },
            "leaders": self.leaders() if self.phase == "done" else [],
            "event": self.event,
            "corrections": self.corrections[-10:],
            "ring": self.ring(),
        }
