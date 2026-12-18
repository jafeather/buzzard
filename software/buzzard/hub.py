"""The running hub: current game, connected screens, timers, and every action.

Both the web API (server.py) and the AI interface (mcp_server.py) go through
`do()` and `handle_press()`, so a feature added here is available to both.
When you add an action, add it to ACTIONS and expose it in mcp_server.py;
tests/test_mcp.py fails if the two drift apart.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import secrets
import time
from collections import deque

from . import diag, history, storage, wifi
from .metrics import metrics
from .engine import COLOR_NAMES, COLORS, HOST, PLAYERS
from .jeopardy import DEFAULT_SETTINGS, Game

log = logging.getLogger("buzzard")

SIM = os.environ.get("BUZZARD_SIM", "1") == "1"
# New 6-digit PIN every start (decided). BUZZARD_PIN pins it for development.
PIN = os.environ.get("BUZZARD_PIN") or f"{secrets.randbelow(1_000_000):06d}"

# Every action the host (web or AI) can take, with a one-line description.
ACTIONS = {
    "start": "Leave the title screen and show the board (the host button does this too).",
    "select": "Show a clue: needs category (0-based column) and clue (0-based row). Only from the board.",
    "open": "Open buzzing after reading the clue (same as the physical host button).",
    "correct": "Mark the answering player right: adds the clue value (or Daily Double wager).",
    "wrong": "Mark the answering player wrong: subtracts it; on a normal clue buzzing reopens for the others.",
    "reveal": "Show the correct response on the TV (ends the clue if still live). After a timeout the answer stays hidden until this.",
    "board": "Return to the board after a clue. After the last clue: Final Jeopardy (if any) or game over.",
    "dd_wager": "Daily Double: needs player and amount (5 up to max(score, top clue value)).",
    "final_wager": "Final Jeopardy: record a wager, needs player and amount (0 up to their score).",
    "final_clue": "Final Jeopardy: show the final clue (missing wagers count as 0).",
    "final_judge": "Final Jeopardy: needs player and correct (true/false). Game ends when all are judged.",
    "adjust": "Change a player's score: needs player and delta (e.g. -200).",
    "name": "Set a player's display name: needs player and name. Loads their saved handicap.",
    "handicap": "Slow a player's buzzer to level the field: needs player and ms (0-500).",
    "settings": "Change settings (any of): buzz_timeout_s (seconds to buzz in after opening, 0 = no limit), sound_on (TV sound effects on/off), volume (TV sound volume 0-100), cloud_on (allow cloud AI assistants), cloud_can_host (cloud assistants may also run a game), stats_on (send health stats, never game content, to the owner's dashboard through the relay), hub_name (this hub's name for assistants linked to several hubs), theme (auto = by date, or a theme id such as classic or christmas).",
    "load": "Load a saved game by game_id (scores reset, names and handicaps kept).",
    "rejudge": "Fix what happened on a clue already played (or the one whose answer is showing): needs category, clue and results ({player: true/false} for everyone who answered, at most one true; {} = nobody). Daily Double: one player, optional amount = corrected wager. Scores move by the difference.",
    "final_rejudge": "After the game: fix one player's Final Jeopardy result. Needs player and correct.",
    "join": "On the title screen: check a player in (as if they pressed their button). Needs player. If anyone checks in, only checked-in players play.",
    "leave": "On the title screen: take a player back out (they sit this game out). Needs player.",
    "end": "End the game early: back to the title screen with the same game, fresh. Scores and progress are lost; nothing is added to the history.",
}

PLAYER_ALIASES = {**{p.lower(): p for p in PLAYERS},
                  **{COLOR_NAMES[p].lower(): p for p in PLAYERS}}


def player_id(value) -> str:
    try:
        return PLAYER_ALIASES[str(value).strip().lower()]
    except KeyError:
        raise ValueError(f"unknown player {value!r}: use red, green, blue, yellow (or R G B Y)")


# Changes every time the app starts; pages reload when it does, so an update shows up
# on the TV (and phones) without anyone touching them.
BOOT_ID = __import__("secrets").token_hex(4)


class Hub:
    def __init__(self) -> None:
        self.settings = {**DEFAULT_SETTINGS, **storage.load_settings()}
        metrics.on = bool(self.settings.get("stats_on", True))
        first = storage.list_all()[0]["id"]
        self.game = Game(storage.load(first), first, self.settings)
        self.clients: set = set()
        self.client_pages: dict = {}               # websocket -> "tv" / "host" / … (health stats)
        self._started_for = None                   # the Game counted as started (health stats)
        self._timer_key = None
        self._recorded: tuple = (None, -1, 0.0)    # (game, revision, ts) last saved to history
        self.press_log: deque = deque(maxlen=40)   # every press and what the game did with it (/diag)
        self.last_activity = time.monotonic()      # any press or host action (updates wait for idle games)
        self.buttons = None                        # gpio.ButtonReader when running on the Pi
        self.ring = None                           # ring.RingDriver (NullStrip in the simulator)
        self.cloud = None                          # cloud.CloudLink (cloud AI assistants via the relay)
        self.wifi = wifi.make(SIM, on_change=self._wifi_changed)

    # --- views ---------------------------------------------------------------
    def snapshot(self) -> dict:
        """The game as the screens see it: the game's own snapshot plus player pictures."""
        from . import avatars
        snap = self.game.snapshot()
        for p in snap["players"]:
            p["avatar"] = avatars.url_for(p["name"])
        return snap

    async def set_avatar(self, player: str, image: bytes | None = None, svg: str | None = None,
                         url: str | None = None, remove: bool = False) -> dict:
        """Set (or remove) a player's picture. player: a color (red, R…) for whoever plays it now,
        or a saved player's name. Exactly one of image / svg / url, unless remove."""
        from . import avatars
        try:
            name = self.game.names[player_id(player)]
        except ValueError:
            name = (player or "").strip()
        if not history.is_real_name(name):
            raise ValueError("give this player a name first (pictures are saved with the player's name)")
        if remove:
            avatars.remove(name)
            out = {"name": name, "avatar": None}
        else:
            if sum(x is not None for x in (image, svg, url)) != 1:
                raise ValueError("send exactly one of: a picture, an SVG drawing, or a picture link")
            if url is not None:
                image = await avatars.fetch(url)
            pic = await asyncio.to_thread(avatars.render_svg, svg) if svg is not None else \
                await asyncio.to_thread(avatars.process_image, image)
            out = {"name": name, "avatar": avatars.save(name, pic)}
        await self.broadcast()
        return out

    def state(self) -> dict:
        from . import themes
        return {"theme": themes.active(self.settings), "cloud": self.cloud.status() if self.cloud else None,
                "game": self.snapshot(), "games": storage.list_all(), "sim": SIM, "boot": BOOT_ID,
                "network": diag.network(), "wifi_job": self.wifi.job.view(),
                "idle_s": int(time.monotonic() - self.last_activity),
                "leaderboard": history.leaderboard(self.game.game_type)}

    async def _wifi_changed(self) -> None:
        diag.forget_network_cache()
        await self.broadcast()

    async def watch_network(self, every: float = 15.0) -> None:
        """Re-check the hub's address and tell the screens when it changes. At boot the app is
        up before Wi-Fi has an address, so the TV would otherwise keep showing only
        buzzard.local (no IP, no HTTPS QR) until something else happened."""
        from . import themes
        last = diag.network()
        last_theme = themes.active(self.settings)["id"]
        while True:
            await asyncio.sleep(every)
            diag.forget_network_cache()
            now = await asyncio.to_thread(diag.network)
            theme = themes.active(self.settings)["id"]      # e.g. Dec 1st: Christmas starts by itself
            if now != last or theme != last_theme:
                last, last_theme = now, theme
                await self.broadcast()

    def calibrate_ring(self, colors: dict | None = None, gamma: float | None = None,
                       balance: list | None = None, reset: bool = False) -> dict:
        """Change the LED ring's colour calibration (saved with the settings); applies at once."""
        from . import ringcal
        cal = ringcal.update(self.settings, {player_id(p): c for p, c in (colors or {}).items()},
                             gamma, balance, reset)
        self.game.settings = self.settings
        storage.save_settings(self.settings)
        return cal

    async def broadcast(self) -> None:
        self._after_change()
        msg = json.dumps(self.state())
        for ws in list(self.clients):
            try:
                await ws.send_text(msg)
            except Exception:
                self.clients.discard(ws)

    def _after_change(self) -> None:
        """Start the buzz-in timer when buzzing opens; save results when a game ends."""
        g = self.game
        if g.started and self._started_for is not g:
            self._started_for = g
            metrics.game_started()
        limit = float(self.settings.get("buzz_timeout_s") or 0)
        if g.phase == "open" and limit > 0 and self._timer_key != (id(g), g.open_seq):
            self._timer_key = (id(g), g.open_seq)
            g.deadline = time.time() + limit
            asyncio.get_running_loop().create_task(self._expire(g, g.open_seq, limit))
        if g.phase == "done" and not (self._recorded[0] is g and self._recorded[1] == g.revision):
            # First time: save the results. After a fix to a finished game: replace them.
            first = self._recorded[0] is not g
            ts = self._recorded[2] if not first else time.time()
            if first:
                metrics.game_finished(len(g.active), len(g.used))
            self._recorded = (g, g.revision, ts)
            lead = set(g.leaders())
            n = history.record(g.game_type, g.game_id, g.data["title"],
                               [(g.names[p], COLOR_NAMES[p], g.scores[p], p in lead) for p in g.active],
                               ts=ts, replace=True)
            log.info("game over: %s, saved %d player results (revision %d)",
                     g.data["title"], n, g.revision)

    async def _expire(self, game: Game, seq: int, limit: float) -> None:
        await asyncio.sleep(limit)
        if game is self.game and game.phase == "open" and game.open_seq == seq:
            game.timeout()
            await self.broadcast()

    # --- buttons -------------------------------------------------------------
    async def handle_press(self, button: str, ts: int, source: str = "sim") -> None:
        """Single entry point for every button press (simulated or GPIO).

        ts: when the press happened, monotonic ns (the kernel's edge timestamp on the Pi).
        """
        button = button.upper()
        self.last_activity = time.monotonic()
        entry = {"button": button, "source": source, "ts": ts, "at": time.time(),
                 "phase": self.game.phase, "lag_ms": round((time.monotonic_ns() - ts) / 1e6, 2)}
        self.press_log.append(entry)
        metrics.pressed.add(button)
        if button == HOST:
            before = (self.game.phase, self.game.started)
            self.game.host_button()
            changed = (self.game.phase, self.game.started) != before
            entry["result"] = "host" if changed else "host (no effect)"
        else:
            result = self.game.press(button, ts)
            entry["result"] = result
            if result == "accepted":
                metrics.bump("buzzes")
                wait_ns = self.game.buzzer.arbitration_ns()
                if wait_ns:
                    await asyncio.sleep(wait_ns / 1e9)
                self.game.resolve(time.monotonic_ns())
                winner = self.game.buzzer.winner
                if winner:
                    entry["result"] = "won" if winner == button else "lost"
        await self.broadcast()

    # --- actions -------------------------------------------------------------
    async def do(self, action: str, category: int | None = None, clue: int | None = None,
                 player: str | None = None, name: str | None = None, delta: int | None = None,
                 amount: int | None = None, correct: bool | None = None, ms: int | None = None,
                 buzz_timeout_s: float | None = None, game_id: str | None = None,
                 results: dict | None = None, sound_on: bool | None = None,
                 volume: int | None = None, cloud_on: bool | None = None,
                 cloud_can_host: bool | None = None, hub_name: str | None = None,
                 theme: str | None = None, stats_on: bool | None = None) -> None:
        self.last_activity = time.monotonic()
        g = self.game

        def need(**kw):
            missing = [k for k, v in kw.items() if v is None]
            if missing:
                raise ValueError(f"{action} needs {' and '.join(missing)}")

        if action not in ACTIONS:
            raise ValueError(f"unknown action {action!r}; valid: {', '.join(ACTIONS)}")
        if action == "start":
            g.start()
        elif action == "select":
            need(category=category, clue=clue)
            g.select(int(category), int(clue))
            metrics.bump("clues_played")
        elif action == "open":
            g.open_buzzers()
        elif action in ("correct", "wrong"):
            g.judge(action == "correct")
        elif action == "reveal":
            g.reveal()
        elif action == "board":
            g.back_to_board()
        elif action == "dd_wager":
            need(player=player, amount=amount)
            g.daily_double_wager(player_id(player), amount)
        elif action == "final_wager":
            need(player=player, amount=amount)
            g.final_wager(player_id(player), amount)
        elif action == "final_clue":
            g.final_clue()
        elif action == "final_judge":
            need(player=player, correct=correct)
            g.final_judge(player_id(player), bool(correct))
        elif action in ("join", "leave"):
            need(player=player)
            if g.started:
                raise ValueError("players join on the title screen, before the game starts")
            g.join(player_id(player), on=action == "join")
        elif action == "rejudge":
            need(category=category, clue=clue, results=results)
            g.rejudge(int(category), int(clue),
                      {player_id(p): bool(c) for p, c in results.items()}, wager=amount)
        elif action == "final_rejudge":
            need(player=player, correct=correct)
            g.final_rejudge(player_id(player), bool(correct))
        elif action == "adjust":
            need(player=player, delta=delta)
            g.adjust(player_id(player), int(delta))
        elif action == "name":
            need(player=player)
            p = player_id(player)
            g.set_name(p, name or "")
            saved = history.get_player(g.names[p])
            if saved:
                g.buzzer.set_handicap(p, saved["handicap_ms"])
            history.save_player(g.names[p], color=COLOR_NAMES[p])
        elif action == "handicap":
            need(player=player, ms=ms)
            p, ms = player_id(player), int(ms)
            if not 0 <= ms <= 500:
                raise ValueError("handicap must be 0 to 500 ms")
            g.buzzer.set_handicap(p, ms)
            history.save_player(g.names[p], handicap_ms=ms)
        elif action == "settings":
            if all(v is None for v in (buzz_timeout_s, sound_on, volume, cloud_on, cloud_can_host, hub_name, theme, stats_on)):
                raise ValueError("settings needs buzz_timeout_s, sound_on, volume, cloud_on, cloud_can_host, hub_name, theme or stats_on")
            if stats_on is not None and bool(stats_on) != self.settings.get("stats_on", True):
                self.settings["stats_on"] = bool(stats_on)
                metrics.set_on(bool(stats_on))
            if theme is not None:
                from . import themes
                if theme != "auto" and theme not in themes.all_themes():
                    raise ValueError(f"unknown theme {theme!r}: use auto or one of {', '.join(themes.all_themes())}")
                self.settings["theme"] = theme
            if hub_name is not None:
                if len(hub_name.strip()) > 40:
                    raise ValueError("hub_name: 40 characters at most")
                self.settings["hub_name"] = hub_name.strip()
            if cloud_on is not None:
                self.settings["cloud_on"] = bool(cloud_on)
            if cloud_can_host is not None:
                self.settings["cloud_can_host"] = bool(cloud_can_host)
            if buzz_timeout_s is not None:
                t = float(buzz_timeout_s)
                if not 0 <= t <= 60:
                    raise ValueError("buzz_timeout_s must be 0 to 60 (0 = no limit)")
                self.settings["buzz_timeout_s"] = t
            if sound_on is not None:
                self.settings["sound_on"] = bool(sound_on)
            if volume is not None:
                if not 0 <= int(volume) <= 100:
                    raise ValueError("volume must be 0 to 100")
                self.settings["volume"] = int(volume)
            g.settings = self.settings
            storage.save_settings(self.settings)
        elif action in ("load", "end"):
            if action == "end":
                if not g.started:
                    raise ValueError("no game in progress (the TV is on the title screen)")
                game_id = g.game_id
                metrics.game_ended_early(len(g.used))
            need(game_id=game_id)
            new = Game(storage.load(game_id), game_id, self.settings)
            new.names = g.names
            new.buzzer.handicap_ns = g.buzzer.handicap_ns
            # Keep who's playing: the same people usually play the next game.
            new.joined = set(g.active if g.started and set(g.active) != set(PLAYERS) else g.joined)
            self.game = new
        await self.broadcast()


hub = Hub()
__all__ = ["hub", "Hub", "ACTIONS", "PIN", "SIM", "player_id", "COLORS"]
