"""Jeopardy-style game rules on top of the buzzer engine."""
from __future__ import annotations

import json
from pathlib import Path

from .engine import COLOR_NAMES, COLORS, PLAYERS, Buzzer

GAMES_DIR = Path(__file__).parent / "games"


def list_games() -> list[dict]:
    out = []
    for f in sorted(GAMES_DIR.glob("*.json")):
        try:
            out.append({"id": f.stem, "title": json.loads(f.read_text())["title"]})
        except (ValueError, KeyError):
            continue
    return out


def load_game_data(game_id: str) -> dict:
    path = (GAMES_DIR / f"{game_id}.json").resolve()
    if path.parent != GAMES_DIR.resolve():
        raise ValueError("bad game id")
    data = json.loads(path.read_text())
    validate(data)
    return data


def validate(data: dict) -> None:
    if not data.get("title"):
        raise ValueError("game needs a title")
    cats = data.get("categories") or []
    if not 1 <= len(cats) <= 6:
        raise ValueError("game needs 1-6 categories")
    for c in cats:
        if not c.get("name"):
            raise ValueError("every category needs a name")
        for q in c.get("clues", []):
            if not (q.get("clue") and q.get("response") and int(q.get("value", 0)) > 0):
                raise ValueError(f"incomplete clue in {c['name']!r}")


class Game:
    """Phases: board -> reading -> open -> answering -> reveal -> board ... -> done."""

    def __init__(self, data: dict, game_id: str = ""):
        self.data = data
        self.game_id = game_id
        self.buzzer = Buzzer()
        self.names = dict(COLOR_NAMES)
        self.scores = {p: 0 for p in PLAYERS}
        self.used: set[tuple[int, int]] = set()
        self.phase = "board"
        self.current: tuple[int, int] | None = None
        self.message = ""

    # --- helpers ---------------------------------------------------------
    def clue(self) -> dict | None:
        if not self.current:
            return None
        ci, qi = self.current
        return self.data["categories"][ci]["clues"][qi]

    def _all_used(self) -> bool:
        return all((ci, qi) in self.used
                   for ci, c in enumerate(self.data["categories"])
                   for qi in range(len(c["clues"])))

    # --- host actions ----------------------------------------------------
    def select(self, ci: int, qi: int) -> None:
        if self.phase != "board" or (ci, qi) in self.used:
            return
        self.data["categories"][ci]["clues"][qi]  # IndexError if bad
        self.current = (ci, qi)
        self.buzzer.new_clue()
        self.phase = "reading"
        self.message = "Host is reading… wait for the light!"

    def open_buzzers(self) -> None:
        if self.phase == "reading":
            self.buzzer.open()
            self.phase = "open"
            self.message = "Buzz in!"

    def host_button(self) -> None:
        """The physical host button: opens buzzing after reading the clue."""
        self.open_buzzers()

    def judge(self, correct: bool) -> None:
        if self.phase != "answering":
            return
        p, value = self.buzzer.winner, int(self.clue()["value"])
        if correct:
            self.scores[p] += value
            self.phase = "reveal"
            self.message = f"{self.names[p]} is right! +{value}"
        else:
            self.scores[p] -= value
            if self.buzzer.wrong():
                self.phase = "open"
                self.message = f"{self.names[p]} -{value}. Anyone else?"
            else:
                self.phase = "reveal"
                self.message = f"{self.names[p]} -{value}. Nobody got it."

    def reveal(self) -> None:
        if self.phase in ("reading", "open", "answering"):
            self.buzzer.close()
            self.phase = "reveal"
            self.message = "Time's up!"

    def back_to_board(self) -> None:
        if self.current:
            self.used.add(self.current)
        self.current = None
        self.buzzer.new_clue()
        self.phase = "done" if self._all_used() else "board"
        self.message = "Game over!" if self.phase == "done" else ""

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
        return result

    def resolve(self, now: int) -> str | None:
        winner = self.buzzer.resolve(now)
        if winner:
            self.phase = "answering"
            self.message = f"{self.names[winner]}!"
        return winner

    # --- views ---------------------------------------------------------------
    def ring(self) -> dict:
        """What the lid ring should show."""
        if self.phase == "open":
            return {"mode": "pulse", "color": "#ffffff"}
        if self.phase == "answering":
            return {"mode": "solid", "color": COLORS[self.buzzer.winner]}
        if self.phase == "reading":
            return {"mode": "dim", "color": "#ffffff"}
        return {"mode": "off", "color": "#000000"}

    def snapshot(self) -> dict:
        clue = self.clue()
        return {
            "game_id": self.game_id,
            "title": self.data["title"],
            "phase": self.phase,
            "message": self.message,
            "categories": [
                {"name": c["name"],
                 "clues": [{"value": q["value"], "used": (ci, qi) in self.used}
                           for qi, q in enumerate(c["clues"])]}
                for ci, c in enumerate(self.data["categories"])
            ],
            "current": list(self.current) if self.current else None,
            "clue": clue and {"value": clue["value"], "clue": clue["clue"],
                              "response": clue["response"]},
            "players": [{"id": p, "name": self.names[p], "color": COLORS[p],
                         "score": self.scores[p],
                         "excluded": p in self.buzzer.excluded} for p in PLAYERS],
            "winner": self.buzzer.winner,
            "ring": self.ring(),
        }
