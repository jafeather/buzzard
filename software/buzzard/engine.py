"""Buzzer arbitration: who pressed first, lockouts, penalties, handicaps.

Pure logic, no I/O. Timestamps are integers in nanoseconds on one monotonic
clock (time.monotonic_ns() in the simulator; libgpiod edge-event timestamps,
which also use CLOCK_MONOTONIC, on the Pi), so the order of presses is decided
by when they happened, not when the code got around to handling them.
"""
from __future__ import annotations

PLAYERS = ("R", "G", "B", "Y")
HOST = "H"
COLORS = {"R": "#e53935", "G": "#43a047", "B": "#1e88e5", "Y": "#fdd835"}
COLOR_NAMES = {"R": "Red", "G": "Green", "B": "Blue", "Y": "Yellow"}

MS = 1_000_000


class Buzzer:
    """States: closed (host still reading), open (buzzing allowed), decided."""

    def __init__(self, early_penalty_ms: int = 250):
        self.early_penalty_ns = early_penalty_ms * MS
        self.handicap_ns = {p: 0 for p in PLAYERS}
        self.sitting_out: set[str] = set()   # not playing this game (didn't press to join)
        self.new_clue()

    # --- setup -----------------------------------------------------------
    def set_handicap(self, player: str, ms: int) -> None:
        self.handicap_ns[player] = max(0, int(ms)) * MS

    def arbitration_ns(self) -> int:
        """How long to wait after the first press before deciding.

        With no handicaps the first press wins at once. With handicaps we must
        wait long enough that a slightly later press from a player with a
        smaller handicap can still win.
        """
        return max(self.handicap_ns.values())

    def new_clue(self) -> None:
        self.state = "closed"
        self.excluded: set[str] = set()      # answered wrong on this clue
        self.penalty_until: dict[str, int] = {}
        self.presses: list[tuple[str, int]] = []
        self.winner: str | None = None

    # --- flow ------------------------------------------------------------
    def open(self) -> None:
        self.state = "open"
        self.presses = []
        self.winner = None

    def close(self) -> None:
        self.state = "closed"

    def press(self, player: str, ts: int) -> str:
        """Returns 'early', 'accepted' or 'ignored'."""
        if player not in PLAYERS or player in self.sitting_out:
            return "ignored"
        if self.state == "closed":
            # Buzzing before the host opens it: locked out briefly (show rule).
            self.penalty_until[player] = ts + self.early_penalty_ns
            return "early"
        if self.state != "open":
            return "ignored"
        if player in self.excluded or ts < self.penalty_until.get(player, 0):
            return "ignored"
        if any(p == player for p, _ in self.presses):
            return "ignored"
        self.presses.append((player, ts))
        return "accepted"

    def resolve(self, now: int) -> str | None:
        """Pick the winner once the arbitration window has passed."""
        if self.state != "open" or not self.presses:
            return None
        first_ts = min(ts for _, ts in self.presses)
        if now < first_ts + self.arbitration_ns():
            return None
        self.winner = min(self.presses, key=lambda pt: pt[1] + self.handicap_ns[pt[0]])[0]
        self.state = "decided"
        return self.winner

    def wrong(self) -> bool:
        """Current winner answered wrong. Reopens for the others.

        Returns True if anyone is still eligible to buzz.
        """
        if self.winner:
            self.excluded.add(self.winner)
        self.winner = None
        if self.eligible():
            self.open()
            return True
        self.close()
        return False

    def eligible(self) -> list[str]:
        return [p for p in PLAYERS if p not in self.excluded and p not in self.sitting_out]
