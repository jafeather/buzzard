"""How long until a screen has all of a game's read-aloud audio, for the health stats (metrics.py).

It starts when a game is put on the TV (or reading aloud is switched on) and ends when one screen
says it has fetched every reading. The hub knows when the last reading is made; only then does the
state carry `audio.confirm`, a random token that a screen sends back with how many it has
(docs/tv-protocol.md). The token stays between the hub and its screens. Nothing here holds up a game.
docs/fleet-metrics.md (`audio_deliveries`) says what the records mean.
"""
from __future__ import annotations

import asyncio
import secrets
import time

CLIENTS = ("web", "apple")
NO_SCREEN_S = 30.0          # everything is made and there's nobody to send it to
TIMEOUT_S = 60.0            # everything is made and no screen has it all
LIMIT_S = 3600.0            # the audio itself never gets finished

clock = time.monotonic      # tests use their own


class _Request:
    def __init__(self, game):
        self.game, self.started = game, clock()
        self.expected = 0
        self.urls: frozenset | None = None      # every file, once they're all made
        self.token: str | None = None
        self.made_at = 0.0
        self.alone_since: float | None = None   # no screen connected, since then
        self.failed: dict = {}                  # websocket -> how many readings it did get


class Deliveries:
    def __init__(self, hub, on_delivery, measuring):
        self.hub, self.on_delivery, self.measuring = hub, on_delivery, measuring
        self.clients: dict = {}                 # websocket -> web / apple / unknown: can confirm
        self.now: _Request | None = None

    @property
    def token(self) -> str | None:
        return self.now.token if self.now else None

    def start(self) -> None:
        """The game on the TV was asked for. Replaces an unfinished earlier request, unreported."""
        self.now = None
        if self.hub.tts and self.measuring() and self.hub.settings.get("read_aloud"):
            self.now = _Request(self.hub.game)
            asyncio.get_running_loop().create_task(self._watch(self.now))

    def drop(self) -> None:
        self.now = None

    def refresh(self) -> bool:
        """Look at what's made. True if the screens should hear about it (a new token)."""
        r, tts = self.now, self.hub.tts
        if not r:
            return False
        if self.hub.game is not r.game or not self.hub.settings.get("read_aloud"):
            self.drop()
            return False
        game_id = r.game.game_id
        r.expected, urls = tts.files(game_id)
        if len(urls) == r.expected > 0:
            if urls != r.urls:
                r.urls, r.token, r.made_at, r.failed = urls, secrets.token_hex(8), clock(), {}
                return True
            return False
        r.urls = r.token = None
        if game_id not in tts.order and tts.current != game_id:     # nobody is making the rest
            if r.expected and not tts.status(game_id)["cleared"]:
                self._finish("failed")
            else:
                self.drop()
        return False

    def confirm(self, ws, msg) -> None:
        """A screen says how many of the readings it has."""
        r, client = self.now, self.clients.get(ws)
        if not (r and r.token and client and isinstance(msg, dict) and msg.get("token") == r.token):
            return                              # late, from before a change, or not a screen
        n = msg.get("fetched")
        if type(n) is not int or not 0 <= n <= r.expected:
            return
        if n == r.expected:
            return self._finish("ready", client, n)
        r.failed[ws] = n
        if all(c in r.failed for c in self.clients):
            self._finish("failed", self._kind(self.clients.values()), max(r.failed.values()))

    def tick(self) -> bool:
        """Once a second: give up when it takes too long. True if the screens should hear something."""
        changed, r, t = self.refresh(), self.now, clock()
        if not r:
            return changed
        tvs = [ws for ws, page in self.hub.client_pages.items() if page == "tv"]
        able = [self.clients[ws] for ws in tvs if ws in self.clients]
        if tvs or self.clients:                 # (an iPad that hosts may be showing the game too)
            r.alone_since = None
        elif r.alone_since is None:
            r.alone_since = t
        if r.token and r.alone_since is not None and t - max(r.alone_since, r.made_at) >= NO_SCREEN_S:
            self._finish("no_screen")
        elif t - r.made_at >= TIMEOUT_S if r.token else t - r.started >= LIMIT_S:
            if able:
                self._finish("failed" if r.failed else "timeout", self._kind(able), max(r.failed.values(), default=0))
            elif r.alone_since is not None:
                self._finish("no_screen")
            else:
                self.drop()                     # only screens too old to say, so nothing is known
        return changed

    @staticmethod
    def _kind(clients) -> str:
        kinds = set(clients)
        return kinds.pop() if len(kinds) == 1 else "unknown"

    def _finish(self, outcome: str, client: str = "unknown", fetched: int = 0) -> None:
        r, self.now = self.now, None
        self.on_delivery({"client": client, "outcome": outcome, "expected": r.expected, "fetched": fetched,
                          "elapsed_ms": round((clock() - r.started) * 1000)})

    async def _watch(self, r: _Request) -> None:
        while self.now is r:
            if self.tick():
                await self.hub.broadcast()
            await asyncio.sleep(1)
