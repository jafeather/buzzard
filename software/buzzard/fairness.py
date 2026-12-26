"""The buzzer test: a countdown on the TV, everyone presses at GO, and the TV shows who was first and
how far behind the others were. Several rounds show whether one button keeps coming in late.

Pure logic, no I/O. Times are monotonic nanoseconds, the same as in engine.py, so the test measures
exactly what a game goes by. Handicaps are left out: this compares the buttons themselves.
"""
from __future__ import annotations

from statistics import median

from .engine import MS, PLAYERS

COUNT_S = 3                  # 3, 2, 1, GO
LEAD_S = 0.4                 # so the TV has the message before the "3"
EARLY_S = 1.0                # a press this long before GO is fiddling, not a try: it doesn't count at all
WINDOW_S = 3.0               # after GO; whoever hasn't pressed by then sat this round out
GRACE_S = 0.15               # for a press inside the window that is handled a little after it
IDLE_S = 300                 # the test leaves the TV by itself after this long without a press
KEEP = 100                   # rounds
# When a button counts as slow. People's own reactions differ by tens of ms from press to press, so it
# takes several rounds, late in nearly all of them, by clearly more than that.
ENOUGH_ROUNDS = 5
SLOW_MS = 40
SLOW_SHARE = 0.8


class BuzzTest:
    def __init__(self, now: int) -> None:
        self.rounds: list[dict[str, int]] = []       # finished: player -> ns after GO (negative = too early)
        self.presses: dict[str, int] = {}            # this round, the same way
        self.number = 0                              # the round on screen; 0 = none yet
        self.go_ns = 0
        self.running = False
        self.touched = now

    def go(self, now: int) -> None:
        """Start the countdown of the next round."""
        if self.running:
            raise ValueError("a countdown is already running")
        self.number += 1
        self.presses = {}
        self.go_ns = now + int((LEAD_S + COUNT_S) * 1e9)
        self.running, self.touched = True, now

    def clear(self, now: int) -> None:
        """Forget every round, for example after swapping buttons."""
        self.__init__(now)

    def press(self, player: str, ts: int) -> str:
        """Returns 'test', 'test, early' or 'ignored'. Only a player's first press in a round counts."""
        self.touched = max(self.touched, ts)
        after = ts - self.go_ns
        if (not self.running or player not in PLAYERS or player in self.presses
                or after < -EARLY_S * 1e9 or after > WINDOW_S * 1e9):
            return "ignored"
        self.presses[player] = after
        return "test, early" if after < 0 else "test"

    def tick(self, now: int) -> bool:
        """End the round once everyone has pressed or the time is up. True if it just ended."""
        if not self.running or now < self.go_ns:
            return False
        if len(self.presses) < len(PLAYERS) and now < self.go_ns + (WINDOW_S + GRACE_S) * 1e9:
            return False
        self.running = False
        if self.presses:
            self.rounds = [*self.rounds, self.presses][-KEEP:]
        return True

    def idle(self, now: int) -> bool:
        return not self.running and now - self.touched > IDLE_S * 1e9

    # --- results ---------------------------------------------------------------
    @staticmethod
    def ranked(presses: dict[str, int]) -> list[tuple[str, int]]:
        """Who pressed after GO, first to last."""
        return sorted(((p, t) for p, t in presses.items() if t >= 0), key=lambda x: x[1])

    def totals(self) -> dict[str, dict]:
        """Per button, over the finished rounds. rounds counts those where someone else pressed too: only they
        compare buttons.

        behind_ms: how far behind the first press it usually is. late_ms: how far behind the middle of
        the *other* buttons (negative = ahead), which one very quick player can't distort.
        """
        behind: dict[str, list] = {p: [] for p in PLAYERS}
        late: dict[str, list] = {p: [] for p in PLAYERS}
        wins = dict.fromkeys(PLAYERS, 0)
        for r in self.rounds:
            order = self.ranked(r)
            if order:
                wins[order[0][0]] += 1
            if len(order) < 2:
                continue
            for p, t in order:
                behind[p].append((t - order[0][1]) / MS)
                late[p].append((t - median(x for q, x in order if q != p)) / MS)
        return {p: {"rounds": len(late[p]), "wins": wins[p],
                    "early": sum(r.get(p, 0) < 0 for r in self.rounds),
                    "behind_ms": round(median(behind[p]), 1) if behind[p] else None,
                    "late_ms": round(median(late[p]), 1) if late[p] else None,
                    "slow": len(late[p]) >= ENOUGH_ROUNDS and median(late[p]) >= SLOW_MS
                    and sum(x > 0 for x in late[p]) >= SLOW_SHARE * len(late[p])}
                for p in PLAYERS}

    def verdict(self, totals: dict[str, dict]) -> dict:
        """kind: more (not enough rounds yet), even, or slow (with the buttons that are)."""
        slow = [p for p in PLAYERS if totals[p]["slow"]]
        used = [t["rounds"] for t in totals.values() if t["rounds"]]
        left = max(0, ENOUGH_ROUNDS - min(used)) if len(used) > 1 else ENOUGH_ROUNDS
        return {"kind": "slow" if slow else "more" if left else "even", "slow": slow, "rounds_left": left}

    def view(self, now: int, unix: float) -> dict:
        """For the screens. go_at and now are unix times on the hub's clock; a screen uses the
        difference, so its own clock doesn't matter."""
        order = self.ranked(self.presses)
        place = {p: i + 1 for i, (p, _) in enumerate(order)}
        totals = self.totals()
        phase = ("ready" if not self.number else "result" if not self.running
                 else "countdown" if now < self.go_ns else "open")
        return {
            "phase": phase, "round": self.number, "count_s": COUNT_S, "now": unix,
            "go_at": unix + (self.go_ns - now) / 1e9 if self.number else None,
            "winner": order[0][0] if order and phase == "result" else None,
            "players": [{
                "id": p, "place": place.get(p),
                "after_go_ms": round(self.presses[p] / MS, 1) if p in place else None,
                "behind_ms": round((self.presses[p] - order[0][1]) / MS, 1) if p in place else None,
                "early_ms": round(-self.presses[p] / MS, 1) if self.presses.get(p, 0) < 0 else None,
                "total": totals[p]} for p in PLAYERS],
            "rounds": len(self.rounds), "verdict": self.verdict(totals)}
