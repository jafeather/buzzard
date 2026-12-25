"""Paired AI assistants: each one gets its own long-lived key, so it keeps working after the
hub restarts (the TV's PIN changes every start and is only used to pair).

Keys look like `bz_<random>` (keys.py; agents.json). The settings page lists them and can remove any;
so can the MCP tools.
"""
from __future__ import annotations

import time

from .keys import KeyStore

PREFIX = "bz_"
store = KeyStore("agents.json", PREFIX, "AI assistant")
pair, list_all, remove, check = store.pair, store.list_all, store.remove, store.check


class PairLimiter:
    """Slows down guessing the 6-digit code: 5 wrong tries, then 10 minutes' wait. One for everything
    the code pairs, so AI assistants and phones share the tries."""

    def __init__(self, tries: int = 5, window: float = 600) -> None:
        self.tries, self.window = tries, window
        self.fails: list[float] = []

    def blocked(self) -> bool:
        now = time.monotonic()
        self.fails = [t for t in self.fails if now - t < self.window]
        return len(self.fails) >= self.tries

    def fail(self) -> None:
        self.fails.append(time.monotonic())

    def reset(self) -> None:
        self.fails.clear()


limiter = PairLimiter()
