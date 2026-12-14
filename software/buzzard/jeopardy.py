"""Jeopardy-style game rules on top of the buzzer engine. Pure logic, no I/O.

Phases:
  board -> reading -> open -> answering -> reveal -> board ...
  board -> dd_wager -> answering -> reveal -> board          (Daily Double)
  ... all clues used -> final_wager -> final_clue -> done    (Final Jeopardy, if the game has one)
  ... all clues used -> done                                 (no Final Jeopardy)
"""
from __future__ import annotations

import random

from .engine import COLOR_NAMES, COLORS, PLAYERS, Buzzer

DEFAULT_SETTINGS = {"buzz_timeout_s": 5}


class Game:
    game_type = "jeopardy"

    def __init__(self, data: dict, game_id: str = "", settings: dict | None = None,
                 seed: int | None = None):
        self.data = data
        self.game_id = game_id
        self.settings = {**DEFAULT_SETTINGS, **(settings or {})}
        self.buzzer = Buzzer()
        self.names = dict(COLOR_NAMES)
        self.scores = {p: 0 for p in PLAYERS}
        self.used: set[tuple[int, int]] = set()
        self.phase = "board"
        self.current: tuple[int, int] | None = None
        self.message = ""
        self.picker: str | None = None          # who picks next (last correct answer)
        self.wager: int | None = None           # Daily Double wager in play
        self.open_seq = 0                       # bumps every time buzzing opens (for timers)
        self.deadline: float | None = None      # set by the hub while a timer runs
        self.final_wagers: dict[str, int] = {}
        self.final_results: dict[str, bool] = {}
        self.finalists: list[str] = []
        self.event = {"seq": 0, "type": "", "player": None}
        self.started = False                    # False = TV shows the title screen
        self.answer_shown = False               # response visible on the TV during reveal
        self.daily_doubles = self._pick_daily_doubles(seed)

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

    def _event(self, kind: str, player: str | None = None) -> None:
        self.event = {"seq": self.event["seq"] + 1, "type": kind, "player": player}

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
        top = max(self.scores.values())
        return [p for p in PLAYERS if self.scores[p] == top]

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
            who = self.names[self.picker] if self.picker else "Host: choose a player"
            self.message = f"Daily Double! {who}"
            self._event("daily_double", self.picker)
        else:
            self.phase = "reading"
            self.message = "Host is reading… wait for the light!"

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

    def start(self) -> None:
        """Leave the title screen and show the board."""
        if not self.started:
            self.started = True
            self._event("start")

    def host_button(self) -> None:
        """The physical host button: starts the game from the title screen, then opens buzzing."""
        if not self.started:
            self.start()
        else:
            self.open_buzzers()

    def judge(self, correct: bool) -> None:
        if self.phase != "answering":
            return
        p = self.buzzer.winner
        value = self.wager if self.wager is not None else int(self.clue()["value"])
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
        self.used.add(self.current)
        self.current = None
        self.wager = None
        self.buzzer.new_clue()
        if not self._all_used():
            self.phase, self.message = "board", ""
        elif self.data.get("final"):
            self.finalists = [p for p in PLAYERS if self.scores[p] > 0] or list(PLAYERS)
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
            self.message = "Write down your answers!"

    def final_judge(self, player: str, correct: bool) -> None:
        if self.phase != "final_clue":
            raise ValueError("final answers aren't being judged right now")
        if player not in self.finalists:
            raise ValueError(f"{self.names[player]} isn't in the final round")
        self.final_results[player] = bool(correct)
        if set(self.final_results) == set(self.finalists):
            for p, ok in self.final_results.items():
                self.scores[p] += self.final_wagers[p] if ok else -self.final_wagers[p]
            self._finish()

    def _finish(self) -> None:
        self.phase = "done"
        lead = self.leaders()
        self.message = " & ".join(self.names[p] for p in lead) + (" wins!" if len(lead) == 1 else " win!")
        self._event("done", lead[0])

    # --- players -------------------------------------------------------------
    def set_name(self, player: str, name: str) -> None:
        if player in PLAYERS:
            self.names[player] = (name or COLOR_NAMES[player]).strip()[:20]

    def adjust(self, player: str, delta: int) -> None:
        if player in PLAYERS:
            self.scores[player] += int(delta)

    # --- buttons -------------------------------------------------------------
    def press(self, player: str, ts: int) -> str:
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

    # --- views ---------------------------------------------------------------
    def ring(self) -> dict:
        """What the lid ring should show."""
        if self.phase == "open":
            return {"mode": "pulse", "color": "#ffffff"}
        if self.phase == "answering":
            return {"mode": "solid", "color": COLORS[self.buzzer.winner]}
        if self.phase in ("reading", "dd_wager", "final_clue"):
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
            "categories": [
                {"name": c["name"],
                 "clues": [{"value": q["value"], "used": (ci, qi) in self.used}
                           for qi, q in enumerate(c["clues"])]}
                for ci, c in enumerate(self.data["categories"])
            ],
            "current": list(self.current) if self.current else None,
            "clue": clue and {"value": clue["value"], "clue": clue["clue"],
                              "response": clue["response"],
                              "daily_double": self.current in self.daily_doubles},
            "wager": self.wager,
            "picker": self.picker,
            "players": [{"id": p, "name": self.names[p], "color": COLORS[p],
                         "score": self.scores[p],
                         "handicap_ms": self.buzzer.handicap_ns[p] // 1_000_000,
                         "excluded": p in self.buzzer.excluded,
                         "max_wager": self.max_wager(p)} for p in PLAYERS],
            "winner": self.buzzer.winner,
            "deadline": self.deadline if self.phase == "open" else None,
            "final": final and {
                "category": final["category"], "clue": final["clue"],
                "response": final["response"], "finalists": self.finalists,
                "wagers": self.final_wagers, "results": self.final_results,
            },
            "leaders": self.leaders() if self.phase == "done" else [],
            "event": self.event,
            "ring": self.ring(),
        }
