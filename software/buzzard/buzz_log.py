"""Who buzzed when on the clue in play, for the TV: first, how far behind, too early, locked out.

Pure logic beside the rules: the game decides who answers (engine.py), and this only remembers the
presses it had no use for, such as the ones just after the winner's.
"""
from __future__ import annotations

from .engine import MS, PLAYERS

LATE_S = 3.0        # a press this long after the winner's wasn't a try to beat them


class BuzzLog:
    def __init__(self) -> None:
        self.key = self.race = None

    def _follow(self, game) -> bool:
        """Start afresh on a new clue, and the race when buzzing reopens. False = no clue to buzz on."""
        clue = getattr(game, "current", None)
        if game.game_type != "jeopardy" or clue is None or game.wager is not None or game.phase == "dd_wager":
            self.key = None
            return False
        if self.key != (game, clue):
            self.key, self.race = (game, clue), None
            self.early: set[str] = set()             # pressed while the host was still reading
        if self.race != game.open_seq:
            self.race = game.open_seq
            self.blocked: set[str] = set()           # pressed again before the early penalty was over
            self.times: dict[str, int] = {}          # press plus handicap, as the winner is decided
            self.winner: str | None = None
        b = game.buzzer
        if b.winner and b.presses:                   # kept here: a wrong answer clears it there
            self.winner = b.winner
            self.times.update({p: ts + b.delay_ns(p) for p, ts in b.presses})
        return True

    def press(self, game, player: str, ts: int, result: str) -> None:
        """After the game has handled a press; result is what it made of it."""
        if not self._follow(game) or player not in game.active:
            return
        b = game.buzzer
        if result == "early":
            self.early.add(player)
        if result != "ignored" or player in self.times or player in b.excluded:
            return
        if game.phase == "open" or self.winner:
            if any(p == player for p, _ in b.presses):
                return
            if ts < b.penalty_until.get(player, 0):
                self.blocked.add(player)
            elif self.winner and ts + b.delay_ns(player) - self.times[self.winner] <= LATE_S * 1e9:
                self.times[player] = ts + b.delay_ns(player)

    def view(self, game) -> dict[str, dict | None]:
        """Per player: None, or {first, behind_ms, early, locked_out}."""
        if not self._follow(game):
            return dict.fromkeys(PLAYERS)
        out = {}
        for p in PLAYERS:
            timed = self.winner is not None and p in self.times
            out[p] = {
                "first": p == self.winner,
                "behind_ms": round(max(0, self.times[p] - self.times[self.winner]) / MS, 1) if timed else None,
                "early": p in self.early, "locked_out": p in self.blocked,
            } if timed or p in self.early or p in self.blocked else None
        return out
