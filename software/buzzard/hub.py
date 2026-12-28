"""The running hub: current game, connected screens, timers, and every action.

Both the web API (server.py) and the AI interface (mcp_server.py) go through
`do()` and `handle_press()`, so a feature added here is available to both.
When you add an action, add it to ACTIONS and expose it in mcp_server.py;
tests/test_mcp.py fails if the two drift apart.
"""
from __future__ import annotations

import asyncio
import copy
import json
import logging
import os
import secrets
import time
from collections import deque

from . import access, cards, diag, history, maker, player_stats, portal, storage, tts, voices, wifi
from .audio_delivery import Deliveries
from .metrics import metrics
from .base import DEFAULT_SETTINGS, GameBase
from .engine import COLOR_NAMES, COLORS, HOST, PLAYERS
from .buzz_log import BuzzLog
from .fairness import BuzzTest
from .jeopardy import Game
from .ladder import LadderGame, default_pace
from .match import Match, RoundGame
from .progress import Progress, new_id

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
    "final_timer": "Final Jeopardy: start the time to write the answers down, once the clue has been read (the physical host button does this too); again starts it over. Starts by itself when the clue is read aloud.",
    "final_judge": "Final Jeopardy: needs player and correct (true/false). Game ends when all are judged.",
    "adjust": "Change a player's score: needs player and delta (e.g. -200).",
    "name": "Set a player's display name: needs player and name. Loads their saved handicap.",
    "handicap": "Slow a player's buzzer to level the field: needs player and ms (0-500).",
    "catch_up": "Automatic catch-up handicap for the game on the TV (saved with that game): a player far ahead of second place gets a short buzzer delay on top of any manual handicap. Any of: on (true/false), threshold (points of lead where it starts, default 2500), step_ms (delay per 1000 points of lead over that, 10-500, default 100), cap_ms (the most it can reach, 25-500, default 400). During a clue, changes count from the next clue.",
    "clear_audio": "Delete a game's read-aloud audio to free space: needs game_id. The game stays; its audio is made again when it's next put on the TV. Not for the game being played.",
    "clear_all_audio": "Delete the read-aloud audio of every game (except the one on the TV, unless it's over). Each game's audio is made again when it's next put on the TV.",
    "read_replay": "Read the clue on screen aloud again (needs read_aloud on and its audio ready).",
    "read_stop": "Stop reading the clue aloud (also cancels opening buzzing when the reading ends).",
    "birthday": "Save a family birthday, so the birthday theme shows that day with the name on the title screen: needs name and date (month-day, MM-DD); an empty date forgets that name's birthday.",
    "age": "Remember roughly how old a player is, so planning a new game doesn't have to ask: needs name and age (1-120, or adult); an empty age forgets it.",
    "settings": "Change settings (any of): buzz_timeout_s (seconds to buzz in after opening, 0 = no limit), sound_on (TV sound effects on/off), volume (TV sound volume 0-100), cloud_on (allow cloud AI assistants), cloud_can_host (cloud assistants may also run a game), stats_on (send health stats, never game content, to the owner's dashboard through the relay), hub_name (this hub's name for assistants linked to several hubs), theme (auto = by date, or a theme id such as classic, christmas or halloween), read_aloud (read each clue aloud on the TV; buzzing opens by itself when the reading ends), voice (the voice that reads, e.g. en_GB-cori-high; downloaded the first time, then all audio is re-made), voice_speed (normal or slower), open_after_reading (also open buzzing by itself for clues that aren't read aloud, after a time worked out from the clue's length), question_timer_s (quiz ladder: seconds to answer each question, 0 = no limit, up to 120), final_timer_s (Final Jeopardy: seconds to write the answer down, 0 = no timer, up to 300), game_model (which AI model writes games, by id; empty = automatic), games_per_day (how many games a day the hub may make with the owner's AI account, 0-50), pair_to_host (only phones paired with the TV's code can host and change settings).",
    "load": "Load a saved game by game_id (scores reset, names and handicaps kept).",
    "rejudge": "Fix what happened on a clue already played (or the one whose answer is showing): needs category, clue and results ({player: true/false} for everyone who answered, at most one true; {} = nobody). Daily Double: one player, optional amount = corrected wager. Scores move by the difference.",
    "final_rejudge": "After the game: fix one player's Final Jeopardy result. Needs player and correct.",
    "join": "On the title screen: check a player in (as if they pressed their button). Needs player. If anyone checks in, only checked-in players play.",
    "leave": "On the title screen: take a player back out (they sit this game out). Needs player.",
    "answer": "Quiz ladder: choose an answer for the player: needs choice (A, B, C or D). It's not final: lock makes it final, another answer changes it.",
    "lock": "Quiz ladder: lock in the chosen answer. The result shows by itself after a short wait.",
    "next": "Quiz ladder: go on after a result, to the next question or the final screen.",
    "lifeline": "Quiz ladder: use one of the player's three lifelines: needs lifeline: fifty_fifty (takes away two wrong answers), ask_family (45 seconds to talk it over) or swap (another question at the same level).",
    "walk_away": "Quiz ladder: stop here and take home what the last right answer won.",
    "skip": "Quiz ladder: replace a bad question with another at the same level. Doesn't use a lifeline.",
    "accept_answer": "Quiz ladder fix: count the last answer as right after it was marked wrong (or time ran out). The climb goes on.",
    "buzz_test": "Buzzer test on the TV: a countdown, everyone presses at GO, and the TV shows who was first and how far behind each button was. Needs step: open (put the test on the TV), go (start a countdown; also opens the test, and so does the physical host button once it's open), clear (forget the rounds so far) or close (back to the game). Only between clues; the game waits. Handicaps are left out.",
    "show_stats": "Put the player stats on the TV: everyone's games, wins, right answers, streaks and best category, or one player's own page with name (a saved player). on=false takes them off again, and so does the physical host button. Only between clues; the game waits.",
    "next_round": "Multi-round game: once a round is over, put the next one on the TV, with the scores so far and its own host (the physical host button does this too).",
    "round_host": "Multi-round game, on a round's title screen: someone else hosts this round. Needs player, or none for somebody without a buzzer. If that player had a later round to host, the two swap.",
    "start_over": "Multi-round game: back to round 1 with every score at 0.",
    "end": "End the game early: back to the title screen with the same game, fresh. Scores and progress are lost; nothing is added to the history. In a multi-round game only this round starts again, with the scores it began with.",
    "resume": "Go on with an unfinished game, one that was cut off by a crash, a restart or a power cut, or because another game was put on: same scores, names and used clues, at the clue it was at. Optional play_id (from the list of unfinished games); without it, the latest one. A game being played now is kept as unfinished.",
    "forget_unfinished": "Throw away an unfinished game's saved progress: needs play_id. The game itself stays in the library.",
}

GAMES = {cls.game_type: cls for cls in (Game, LadderGame)}
GAME_NAMES = {"jeopardy": "Jeopardy-style game", "ladder": "quiz ladder"}
# Actions that only some game types have (each game class lists its own).
GAME_ACTIONS = set().union(*(cls.actions for cls in GAMES.values()))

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
        storage.import_played(history.last_played())
        storage.archive_played()
        # a starred game if there is one, else a board (from the archive if everything is there)
        games = storage.list_all() or storage.list_all(include_archived=True)
        first = next((x for x in games if x["starred"] and x["game_type"] != "match" or x["game_type"] == "jeopardy"),
                     games[0])["id"]
        self.game = self._new_game(first)
        self.progress = Progress()                 # the game being played, and unfinished ones
        self.clients: set = set()
        self.client_pages: dict = {}               # websocket -> "tv" / "host" / … (health stats)
        self.local_tvs: dict = {}                  # websocket -> when the hub's own TV browser connected
        self._started_for = None                   # the Game counted as started (health stats)
        self._timer_key = None
        self._tick_key = None                      # (game, unix time) of the next tick already planned
        self._asked = (None, 0)                    # quiz ladder: (game, questions shown) last saved
        self._recorded: tuple = (None, -1, 0.0)    # (game, revision, ts) last saved to history
        self.buzz_log = BuzzLog()                  # who buzzed when on this clue, for the TV
        self.buzz_test: BuzzTest | None = None     # the buzzer test, while it's on the TV
        self.stats_tv: dict | None = None          # the player stats, while they're on the TV: {"name": who or None}
        self.press_log: deque = deque(maxlen=40)   # every press and what the game did with it (/diag)
        self.last_activity = time.monotonic()      # any press or host action (updates wait for idle games)
        self.buttons = None                        # gpio.ButtonReader when running on the Pi
        self.ring = None                           # ring.RingDriver (NullStrip in the simulator)
        self.nfc = None                            # nfc.CardReader when a card reader is set up
        self.card_log: deque = deque(maxlen=20)    # every card tap and what came of it (/diag)
        self.cloud = None                          # cloud.CloudLink (cloud AI assistants via the relay)
        self.maker = maker.Maker(lambda: self.settings, self.broadcast)   # writes new games (docs/make-a-game.md)
        self.wifi = wifi.make(SIM, on_change=self._wifi_changed)
        # Read clues aloud (docs/read-aloud.md). BUZZARD_TTS=beep: a test tone instead of a voice
        # (simulator), off: no read-aloud at all.
        mode = os.environ.get("BUZZARD_TTS", "voice")
        self.tts = None if mode == "off" else tts.Maker(
            *((tts.beep_synth, tts.beep_info) if mode == "beep" else (tts.socket_synth, tts.socket_info)),
            paused=lambda: self.game.phase in ("open", "answering"),
            install=tts.beep_install if mode == "beep" else voices.install,
            computer=None if mode == "beep" else tts.VoiceComputer(),
            on_job=metrics.audio_job, measuring=lambda: metrics.on)
        if self.tts:
            self.tts.set_speed(self.settings.get("voice_speed"))
            if self.settings.get("voice") in voices.CATALOG:    # else the installed default
                self.tts.choose(self.settings["voice"])
            self.tts.forget_queue()
            storage.on_save(self._make_audio)
        self.deliveries = Deliveries(self, metrics.audio_delivery, lambda: metrics.on)
        self._audio_trigger = "startup"            # why audio is made (audio_stats.TRIGGERS)
        self._resume_match()
        self._audio_trigger = "request"
        self.read: dict | None = None              # the clue the TV is reading aloud right now
        self.opens_at: float | None = None         # open_after_reading: when buzzing opens by itself
        self._read_target = None                   # what's on screen that could be read
        self._read_seq = 0

    def _make_audio(self, game_id: str, front: bool = False) -> None:
        """Make a game's audio, also if the host cleared it before."""
        if self.tts:
            self.tts.restore(game_id)
            self.tts.queue(game_id, front=front, trigger=self._audio_trigger)

    def _resume_match(self) -> None:
        """After a restart: a multi-round game that was between two rounds goes on."""
        match_id = storage.match_on_tv()
        if match_id:
            try:
                self._load(match_id)
            except (ValueError, FileNotFoundError):     # a round's board is gone
                log.exception("couldn't go on with the multi-round game %s", match_id)

    def _round(self, match: Match) -> RoundGame:
        """The board of the round a multi-round game is at."""
        game_id = match.data["rounds"][match.round]["game_id"]
        try:
            data = storage.load(game_id)
        except (ValueError, FileNotFoundError) as e:
            raise ValueError(f"can't play round {match.round + 1}: {e}")
        g = getattr(self, "game", None)
        return RoundGame(data, game_id, self.settings, match, dict(g.names if g else COLOR_NAMES),
                         catch_up=storage.catch_ups().get(game_id))

    def _new_game(self, game_id: str) -> GameBase:
        data = storage.load(game_id)
        if storage.game_type(data) == "match":
            return self._round(Match(data, game_id, storage.match_state(game_id)))
        return self._game(data, game_id)

    def _game(self, data: dict, game_id: str) -> GameBase:
        if storage.game_type(data) == "ladder":
            g = LadderGame(data, game_id, self.settings, seen=storage.ladder_seen(game_id))
            g.pace = lambda text, step: self._pace(g, text, step)
            return g
        return Game(data, game_id, self.settings, catch_up=storage.catch_ups().get(game_id))

    def _load(self, game_id: str) -> None:
        """Put a game on the TV's title screen, keeping names, handicaps and who's playing."""
        state = storage.match_state(game_id)
        if state:                                       # goes on where it was left, with the same people
            for p, name in state["names"].items():
                self._set_name(self.game, p, name)
        self._put_on(self._new_game(game_id))

    def _put_on(self, new: GameBase) -> None:
        g, m = self.game, new.match
        new.names = g.names
        new.buzzer.handicap_ns = g.buzzer.handicap_ns
        # The same people usually play the next game. Not across game types: one has a team of
        # players, the other a single hot seat.
        if m and m.people:
            new.joined = set(m.people)
        elif g.match and g.match.people and new.game_type == g.game_type:  # whoever hosted the last round plays again too
            new.joined = set(g.match.people) if set(g.match.people) != set(PLAYERS) else set()
        elif new.game_type == g.game_type:
            new.joined = set(g.active if g.started and set(g.active) != set(PLAYERS) else g.joined)
        if m:
            new.seat_host()
        self.game = new
        storage.set_match_on_tv(m.id if m else None)
        if m:                                           # the later rounds' audio, after this one's
            for r in reversed(m.data["rounds"][m.round + 1:]):
                self._make_audio(r["game_id"], front=True)
        self._make_audio(new.game_id, front=True)       # its audio first
        if self._audio_trigger == "request":            # somebody chose it (not a restart)
            self.deliveries.start()

    def _next_round(self) -> None:
        g = self.game
        if not g.match:
            raise ValueError("the game on the TV has only one round")
        if g.phase != "done":
            raise ValueError("this round isn't over yet")
        if g.match.last:
            raise ValueError("that was the last round")
        self._put_on(self._round(Match(g.match.data, g.match.id, g.match.after(g))))

    @staticmethod
    def _set_name(g: GameBase, p: str, name: str) -> None:
        g.set_name(p, name)
        saved = history.get_player(g.names[p])
        if saved:
            g.buzzer.set_handicap(p, saved["handicap_ms"])

    # --- games in progress (progress.py) ---------------------------------------
    def _save_progress(self) -> None:
        g, m = self.game, self.game.match
        if g.phase == "done":                       # its results are in the history now
            self.progress.forget(g.play_id)
            g.play_id = None
        elif g.under_way:
            g.play_id = g.play_id or new_id()
            clues = None if g.game_type == "ladder" else sum(len(c["clues"]) for c in g.data["categories"])
            self.progress.save(g.play_id, {
                "game_id": g.game_id, "game_type": g.game_type, "title": f"{m.data['title']}, round {m.round + 1}: {g.data['title']}" if m else g.data["title"],
                "match": m and {"id": m.id, "data": m.data, "state": m.state()},
                "summary": {"played": g.played, "clues": clues, "players": [
                    {"id": p, "name": g.names[p], "color": COLORS[p], "score": g.scores[p]} for p in (g.standing() if m else g.active)]},
                # when its results were saved, if it was over before (a fix made it go on)
                "recorded": self._recorded[2] if self._recorded[0] is g else None,
                "data": g.data, "state": g.progress()})

    def _forget_rounds(self, match_id: str, upto: int) -> None:
        """Throw away a multi-round game's unfinished rounds up to this one: they'd bring old scores back."""
        for i, r in self.progress.newest_first():
            m = r.get("match")
            if m and m["id"] == match_id and m["state"]["round"] <= upto and i != self.game.play_id:
                self.progress.forget(i)

    def unfinished(self) -> list[dict]:
        """Games that were cut off and can be resumed, the latest first. Not the one on the TV."""
        return [{"play_id": i, "at": r["at"], **{k: r[k] for k in ("game_id", "game_type", "title")}, **r["summary"]}
                for i, r in self.progress.newest_first() if i != self.game.play_id]

    def _resume(self, play_id: str | None) -> None:
        found = self.unfinished()
        if not found:
            raise ValueError("there's no unfinished game to go on with")
        play_id = play_id or found[0]["play_id"]
        if play_id not in [x["play_id"] for x in found]:
            raise ValueError("no unfinished game with that play_id")
        r = copy.deepcopy(self.progress.saved[play_id])     # the game changes its own copy, not the saved one
        try:
            m = r.get("match")
            g = RoundGame(r["data"], r["game_id"], self.settings, Match(m["data"], m["id"], m["state"]),
                          r["state"]["names"]) if m else self._game(r["data"], r["game_id"])
            g.resume(r["state"])
        except (KeyError, IndexError, TypeError, AttributeError, StopIteration) as e:
            log.exception("couldn't resume %s", r["title"])
            raise ValueError("this game's saved progress is damaged, so it can't go on") from e
        g.play_id = play_id
        self.game = g
        storage.set_match_on_tv(g.match.id if m else None)
        self._started_for = g                       # counted when it began
        self._asked = (g, getattr(g, "asked", 0))
        if r["recorded"]:
            self._recorded = (g, -1, r["recorded"])     # over before: replace those results
        self._make_audio(g.game_id, front=True)
        self.deliveries.start()
        log.info("resumed %s", r["title"])

    # --- views ---------------------------------------------------------------
    def snapshot(self) -> dict:
        """The game as the screens see it: the game's own snapshot plus player pictures."""
        from . import avatars
        snap = self.game.snapshot()
        buzzes = self.buzz_log.view(self.game)
        for p in snap["players"]:
            p["buzz"] = buzzes[p["id"]]
            p["avatar"] = avatars.url_for(p["name"])
        snap["read"] = self.read
        snap["opens_at"] = self.opens_at if self.game.phase == "reading" else None
        return snap

    # --- buzzer test (fairness.py) ---------------------------------------------
    def buzz_test_view(self) -> dict | None:
        """The buzzer test as the screens see it, or None when it isn't on the TV."""
        if not self.buzz_test:
            return None
        view = self.buzz_test.view(time.monotonic_ns(), time.time())
        shown = {p["id"]: p for p in self.snapshot()["players"]}
        for p in view["players"]:
            p.update({k: shown[p["id"]][k] for k in ("name", "color", "avatar")},
                     handicap_ms=round(self.game.buzzer.delay_ns(p["id"]) / 1e6))
        return view

    def _between_clues(self) -> bool:
        return not self.game.started or self.game.phase in ("board", "done")

    def _buzz_test_step(self, step: str) -> None:
        now = time.monotonic_ns()
        if step not in ("open", "go", "clear", "close"):
            raise ValueError("step must be open, go, clear or close")
        if step == "close":
            self.buzz_test = None
            return
        if not self._between_clues():
            raise ValueError("finish what's on the TV first: the buzzer test works on the title screen, "
                             "on the board and after the game")
        if not self.buzz_test:
            self.buzz_test = BuzzTest(now)
            asyncio.get_running_loop().create_task(self._run_buzz_test(self.buzz_test))
        if step == "go":
            self.buzz_test.go(now)
        elif step == "clear":
            self.buzz_test.clear(now)

    # --- player stats (player_stats.py) ----------------------------------------
    def _show_stats(self, on: bool, name: str | None) -> None:
        if not on:
            self.stats_tv = None
            return
        if not self._between_clues():
            raise ValueError("finish what's on the TV first: the player stats can be shown on the title "
                             "screen, on the board and after the game")
        if name:
            name = player_stats.find(name)["name"]
        self.buzz_test, self.stats_tv = None, {"name": name or None}

    async def _run_buzz_test(self, test: BuzzTest) -> None:
        """End each round in time, and take a forgotten test off the TV."""
        while self.buzz_test is test:
            now = time.monotonic_ns()
            if test.idle(now):
                self.buzz_test = None
                await self.broadcast()
            elif test.tick(now):
                await self.broadcast()
            await asyncio.sleep(0.05)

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

    def state(self, host: bool = True) -> dict:
        """Everything a host needs, or (host=False) only what a TV shows: no birthdays, no game list,
        and no answer before it's on the screen. Only that one says "host", so pages know to pair."""
        from . import themes
        test = self.buzz_test_view()
        test = {"buzz_test": test} if test else {}
        if self.stats_tv:
            test["player_stats"] = player_stats.for_tv(self.stats_tv["name"])
        if not host:
            audio = self.audio_state()
            return {"host": False, "theme": themes.active(self.settings), "birthdays": [], "cloud": None,
                    "game": self.game.for_players(self.snapshot()), "unfinished": [], "games": [], "sim": SIM, "boot": BOOT_ID,
                    "network": diag.network(), "wifi_job": self.wifi.job.view(),
                    "idle_s": int(time.monotonic() - self.last_activity),
                    "leaderboard": history.leaderboard("match" if self.game.match else self.game.game_type),
                    "audio": {k: audio[k] for k in ("available", "urls", "confirm") if k in audio}, "maker": None, **test}
        return {"theme": themes.active(self.settings), "birthdays": storage.birthdays(), "cloud": self.cloud.status() if self.cloud else None,
                "game": self.snapshot(), "unfinished": self.unfinished(), "games": storage.list_all(), "sim": SIM, "boot": BOOT_ID,
                "network": diag.network(), "wifi_job": self.wifi.job.view(),
                "idle_s": int(time.monotonic() - self.last_activity),
                "leaderboard": history.leaderboard("match" if self.game.match else self.game.game_type),
                "audio": self.audio_state(), "maker": self.maker.view(), **test}

    def audio_state(self) -> dict:
        """Read-aloud: the voice service, and how much of each game's audio is ready."""
        if not self.tts:
            return {"available": False}
        g = self.game
        out = {"available": True, **self.tts.view(),
               "game": self.tts.status(g.game_id),
               "games": {x["id"]: self.tts.status(x["id"]) for x in storage.list_all()}}
        if g.settings.get("read_aloud"):                       # the TV fetches these ahead of time
            out["urls"] = self.tts.urls(g.game_id)
            if self.deliveries.token:                          # "tell me when you have them all"
                out["confirm"] = self.deliveries.token
        return out

    def tv_connected_s(self) -> int:
        """How long the hub's own TV screen has had its page open; 0 if it hasn't."""
        since = min(self.local_tvs.values(), default=None)
        return 0 if since is None else int(time.monotonic() - since)

    async def _wifi_changed(self) -> None:
        diag.forget_network_cache()
        portal.forget_phones()
        await self.broadcast()

    async def watch_network(self, every: float = 15.0) -> None:
        """Re-check the hub's address and tell the screens when it changes. At boot the app is
        up before Wi-Fi has an address, so the TV would otherwise keep showing only
        buzzard.local (no IP, no HTTPS QR) until something else happened."""
        from . import themes
        last = diag.network()
        showing = lambda: [themes.active(self.settings)[k] for k in ("id", "banner")]
        last_theme = showing()
        while True:
            await asyncio.sleep(every)
            diag.forget_network_cache()
            now = await asyncio.to_thread(diag.network)
            theme = showing()                               # e.g. Dec 1st: Christmas starts by itself
            if now != last or theme != last_theme:
                last, last_theme = now, theme
                await self.broadcast()

    async def archive_played(self) -> None:
        """Archive the games finished 48 hours ago. Not the one on the TV, unless it's over."""
        g = self.game
        gone = storage.archive_played(keep=None if g.phase == "done" else g.game_id)
        if gone:
            log.info("archived 48 hours after they were played: %s", ", ".join(gone))
            await self.broadcast()

    async def watch_played(self, every: float = 60.0) -> None:
        while True:
            await asyncio.sleep(every)
            try:
                await self.archive_played()
            except Exception:                               # e.g. a full card: try again next time
                log.exception("archiving played games failed")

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
        self.deliveries.refresh()
        full, shown = json.dumps(self.state()), None
        for ws in list(self.clients):
            # Asked every time, so a phone that's removed stops getting answers at once.
            host = access.may_host(ws, self.settings)
            if not host:
                shown = shown or json.dumps(self.state(host=False))
            try:
                await ws.send_text(full if host else shown)
            except Exception:
                self.clients.discard(ws)

    # --- reading clues aloud (docs/read-aloud.md) ------------------------------
    def _read_now(self) -> tuple | None:
        """(target, text) for what's on screen and could be read aloud, or None.
        Target identifies the moment, so a reading starts once per clue, not on every change."""
        g = self.game
        if g.game_type == "ladder":
            now = g.reading()
            return now and ((g, *now[0]), self._ladder_text(g, now[1], now[0][1]))
        final = g.data.get("final")
        if g.phase == "reading" and g.current:
            return (g, "clue", tuple(g.current)), tts.speech_text(g.clue())
        if g.phase == "answering" and g.current in g.daily_doubles and g.wager is not None:
            return (g, "clue", tuple(g.current)), tts.speech_text(g.clue())
        if g.phase == "final_wager" and final:
            return (g, "final_category"), tts.final_category_text(final)
        if g.phase == "final_clue" and final:
            return (g, "final"), tts.speech_text(final)
        return None

    @staticmethod
    def _ladder_text(g: LadderGame, text: str, step: int) -> str:
        return tts.prepare(text) if step else tts.question_text(g.question)

    def _pace(self, g: LadderGame, text: str, step: int) -> float:
        """Quiz ladder: how long the question (step 0) or an answer (1-4) has the screen before the
        next thing appears: as long as it takes to read it aloud, when that's on."""
        found = self.tts.find(self._ladder_text(g, text, step)) \
            if self.tts and self.settings.get("read_aloud") else None
        return found["ms"] / 1000 + 0.35 if found else default_pace(text, step)

    def _start_read(self, text: str) -> bool:
        found = self.tts.find(text) if self.tts else None
        if not found:
            self.read = None
            return False
        self._read_seq += 1
        self.read = {"key": found["key"], "url": found["url"], "ms": found["ms"],
                     "seq": self._read_seq, "started": time.time()}
        return True

    def _schedule_open(self, text: str) -> None:
        """Open buzzing (in the final: start the timer) by itself, as if the host pressed the host
        button, 0.3 s after the clue has been read aloud. With open_after_reading, also for a clue that isn't read aloud, after
        a time worked out from its length. Before buzzing opens, the TV
        and the LED ring show nothing: a countdown would let players time their press."""
        g = self.game
        if not (self._awaits_host(g) and (self.read or self.settings.get("open_after_reading"))):
            self.opens_at = None
            return
        if self.read:
            secs = self.read["ms"] / 1000
        else:
            words = len(text.split())
            secs = min(10.0, max(3.0, 0.35 * words + 1.5)) * tts.SPEEDS.get(
                self.settings.get("voice_speed") or "normal", 1.0)
        self.opens_at = time.time() + secs + 0.3
        target, at = self._read_target, self.opens_at
        asyncio.get_running_loop().create_task(self._auto_open(g, target, at))

    @staticmethod
    def _awaits_host(g: GameBase) -> bool:
        """A clue is being read out, and the host button is next: opens buzzing, or starts the final's timer."""
        return g.phase == "reading" or g.phase == "final_clue" and g.snapshot()["final"]["timer"] == "ready"

    async def _auto_open(self, game: Game, target, at: float) -> None:
        await asyncio.sleep(max(0.0, at - time.time()))
        if (game is self.game and self._read_target == target and self.opens_at == at
                and self._awaits_host(game)):
            self.opens_at = None
            game.host_button()
            await self.broadcast()

    def _update_read(self) -> None:
        now = self._read_now()
        target = now and now[0]
        if target == self._read_target:
            return
        self._read_target, self.read, self.opens_at = target, None, None
        if now:
            if self.settings.get("read_aloud"):
                self._start_read(now[1])
            self._schedule_open(now[1])

    def _after_change(self) -> None:
        """Start the buzz-in timer when buzzing opens; save results when a game ends."""
        self._update_read()
        g = self.game
        if g.started and self._started_for is not g:
            self._started_for = g
            if g.match:
                g.match.started(g.active, g.names)
            metrics.game_started()
            if g.game_id in storage.audio_cleared():    # cleared while it was on the title screen
                self._make_audio(g.game_id, front=True)
                self.deliveries.start()
        due = g.next_due()
        if due is None:
            self._tick_key = None
        elif self._tick_key != (g, due):
            self._tick_key = (g, due)
            asyncio.get_running_loop().create_task(self._tick(g, due))
        if g.game_type == "ladder" and self._asked != (g, g.asked):
            self._asked = (g, g.asked)
            if g.asked:                                 # a new question: don't pick it again soon
                metrics.bump("clues_played")
                storage.save_ladder_seen(g.game_id, g.seen)
        limit = float(self.settings.get("buzz_timeout_s") or 0)
        if g.phase == "open" and limit > 0 and self._timer_key != (g, g.open_seq):
            self._timer_key = (g, g.open_seq)
            g.deadline = time.time() + limit
            asyncio.get_running_loop().create_task(self._expire(g, g.open_seq, limit))
        if g.phase == "done" and not (self._recorded[0] is g and self._recorded[1] == g.revision):
            # First time: save the results. After a fix to a finished game: replace them.
            first = self._recorded[0] is not g
            ts = self._recorded[2] if not first else time.time()
            if first:
                metrics.game_finished(len(g.active), g.played)
                storage.mark_played(g.game_id, ts)
            self._recorded = (g, g.revision, ts)
            m = g.match
            if m and not m.last:                        # the results count once, after the last round
                storage.save_match_state(m.id, {**m.after(g), "names": g.names})
                log.info("round %d of %d over: %s", m.round + 1, m.rounds, m.data["title"])
            elif m and first:
                storage.save_match_state(m.id, None)
                storage.mark_played(m.id, ts)
            if m:                                       # this round was cut off before, and played again
                self._forget_rounds(m.id, m.round)
            n = 0 if m and not m.last else history.record("match" if m else g.game_type, m.id if m else g.game_id,
                               m.data["title"] if m else g.data["title"],
                               [(g.names[p], COLOR_NAMES[p], score, won) for p, score, won in g.results()],
                               ts=ts, replace=True, catch_up=g.catch_up_used or bool(m and m.catch_up_used))
            history.record_answers(g.game_type, g.game_id, [(g.names[p], *rest) for p, *rest in g.answers()], ts)
            log.info("game over: %s, saved %d player results (revision %d)",
                     g.data["title"], n, g.revision)
        self._save_progress()

    async def _expire(self, game: Game, seq: int, limit: float) -> None:
        await asyncio.sleep(limit)
        if game is self.game and game.phase == "open" and game.open_seq == seq:
            game.timeout()
            await self.broadcast()

    async def _tick(self, game: GameBase, due: float) -> None:
        """Wait until a game's next step is due, then let it take it (unless things moved on)."""
        while (wait := due - time.time()) > 0:
            await asyncio.sleep(wait)
        if game is self.game and game.next_due() == due and game.tick():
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
        if self.buzz_test:                              # the game behind it doesn't see these
            entry["phase"] = "buzzer test"
            if button != HOST:
                entry["result"] = self.buzz_test.press(button, ts)
                self.buzz_test.tick(time.monotonic_ns())
            elif self.buzz_test.running:
                entry["result"] = "host (no effect)"
            else:
                self.buzz_test.go(time.monotonic_ns())
                entry["result"] = "host"
        elif self.stats_tv:                             # nor these: the host button goes back to the game
            entry["phase"] = "player stats"
            entry["result"] = "host" if button == HOST else "ignored"
            if button == HOST:
                self.stats_tv = None
        elif button == HOST:
            g = self.game
            before = (g, g.phase, g.started)
            if g.match and g.phase == "done" and not g.match.last:
                self._next_round()
            else:
                g.host_button()
            changed = (self.game, g.phase, g.started) != before
            entry["result"] = "host" if changed else "host (no effect)"
        else:
            result = self.game.press(button, ts)
            entry["result"] = result
            self.buzz_log.press(self.game, button, ts, result)
            if result == "accepted":
                metrics.bump("buzzes")
                wait_ns = self.game.buzzer.delay_ns(button)
                if wait_ns:
                    await asyncio.sleep(wait_ns / 1e9)
                self.game.resolve(time.monotonic_ns())
                winner = self.game.buzzer.winner
                if winner:
                    entry["result"] = "won" if winner == button else "lost"
            elif result == "again":                      # the final screen: this player goes next
                self._load(self.game.game_id)
                self.game.join(button)
        await self.broadcast()

    # --- NFC cards (docs/nfc.md) -----------------------------------------------
    async def handle_card(self, card: str, ts: int, source: str = "sim") -> dict:
        """Single entry point for every card tap (simulated or the reader), like handle_press.

        ts: when the card was seen, monotonic ns. Returns the log entry.
        """
        cid = cards.card_id(card)
        saved = cards.get(cid)
        self.last_activity = time.monotonic()
        entry = {"card": cid, "name": saved["name"] if saved else None, "source": source, "ts": ts,
                 "at": time.time(), "phase": self.game.phase,
                 "result": await self._card_tapped(saved) if saved else "new card"}
        self.card_log.append(entry)
        log.info("card %s (%s): %s", cid, entry["name"] or "not saved", entry["result"])
        return entry

    async def _card_tapped(self, card: dict) -> str:
        """What a saved card does. Nothing yet: features go here, going through do() so the game's
        rules apply. Returns what happened, for the log."""
        return "recognised"

    def cards_status(self) -> dict:
        """The reader, the last taps (newest first) and the saved cards."""
        now = time.monotonic_ns()
        reader = self.nfc.status() if self.nfc else {
            "driver": "simulator" if SIM else "none", "connected": False, "error": None, "card": None}
        return {"reader": reader, "cards": cards.list_all(),
                "taps": [{**t, "ago_s": round((now - t["ts"]) / 1e9, 2)} for t in reversed(self.card_log)]}

    # --- actions -------------------------------------------------------------
    async def do(self, action: str, category: int | None = None, clue: int | None = None,
                 player: str | None = None, name: str | None = None, delta: int | None = None,
                 amount: int | None = None, correct: bool | None = None, ms: int | None = None,
                 buzz_timeout_s: float | None = None, game_id: str | None = None,
                 results: dict | None = None, sound_on: bool | None = None,
                 volume: int | None = None, cloud_on: bool | None = None,
                 cloud_can_host: bool | None = None, hub_name: str | None = None,
                 theme: str | None = None, stats_on: bool | None = None,
                 read_aloud: bool | None = None, voice: str | None = None, voice_speed: str | None = None,
                 open_after_reading: bool | None = None, on: bool | None = None,
                 threshold: int | None = None, step_ms: int | None = None,
                 cap_ms: int | None = None, choice: str | None = None, lifeline: str | None = None,
                 question_timer_s: int | None = None, date: str | None = None,
                 age: int | str | None = None, game_model: str | None = None,
                 games_per_day: int | None = None, pair_to_host: bool | None = None,
                 step: str | None = None, final_timer_s: int | None = None,
                 play_id: str | None = None) -> None:
        self.last_activity = time.monotonic()
        g = self.game

        def need(**kw):
            missing = [k for k, v in kw.items() if v is None]
            if missing:
                raise ValueError(f"{action} needs {' and '.join(missing)}")

        if action not in ACTIONS:
            raise ValueError(f"unknown action {action!r}; valid: {', '.join(ACTIONS)}")
        if action in GAME_ACTIONS and action not in g.actions:
            raise ValueError(f"{action!r} doesn't work in a {GAME_NAMES[g.game_type]}, which is what's on "
                             f"the TV; it has: {', '.join(a for a in ACTIONS if a in g.actions)}")
        if action == "start":
            g.start()
        elif action == "answer":
            need(choice=choice)
            g.answer(choice)
        elif action == "lock":
            g.lock()
        elif action == "next":
            g.next()
        elif action == "lifeline":
            need(lifeline=lifeline)
            g.lifeline(lifeline)
        elif action == "walk_away":
            g.walk_away()
        elif action == "skip":
            g.skip()
        elif action == "accept_answer":
            g.accept_answer()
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
        elif action == "final_timer":
            g.final_timer()
        elif action == "final_judge":
            need(player=player, correct=correct)
            g.final_judge(player_id(player), bool(correct))
        elif action in ("join", "leave"):
            need(player=player)
            if g.started:
                raise ValueError("players join on the title screen, before the game starts")
            if g.match and action == "join" and player_id(player) == g.host:
                raise ValueError(f"{g.names[g.host]} hosts this round; round_host changes that")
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
            self._set_name(g, p, name or "")
            if g.match:
                g.seat_host()                           # a round's host can be given by name
            history.save_player(g.names[p], color=COLOR_NAMES[p])
        elif action == "handicap":
            need(player=player, ms=ms)
            p, ms = player_id(player), int(ms)
            if not 0 <= ms <= 500:
                raise ValueError("handicap must be 0 to 500 ms")
            g.buzzer.set_handicap(p, ms)
            history.save_player(g.names[p], handicap_ms=ms)
        elif action == "catch_up":
            if all(v is None for v in (on, threshold, step_ms, cap_ms)):
                raise ValueError("catch_up needs on, threshold, step_ms or cap_ms")
            storage.save_catch_up(g.game_id, g.set_catch_up(
                on=on, threshold=threshold, step_ms=step_ms, cap_ms=cap_ms))
        elif action in ("read_replay", "read_stop"):
            now = self._read_now()
            if now and g.game_type == "ladder":          # again = the question, not the last answer
                now = now[0], tts.question_text(g.question)
            if action == "read_stop":
                self.read, self.opens_at = None, None
            elif not now:
                raise ValueError("there's no clue on screen to read")
            elif not self.settings.get("read_aloud"):
                raise ValueError("reading clues aloud is off (settings: read_aloud)")
            elif not self._start_read(now[1]):
                raise ValueError("this clue's audio isn't ready yet")
            elif self.opens_at:
                self._schedule_open(now[1])
        elif action in ("clear_audio", "clear_all_audio"):
            if not self.tts:
                raise ValueError("read-aloud is turned off on this hub (BUZZARD_TTS=off)")
            if action == "clear_audio":
                need(game_id=game_id)
                storage.find(game_id)                   # raises if unknown
                if game_id == g.game_id and g.started and g.phase != "done":
                    raise ValueError("this game is being played: clear its audio when it's over")
                self.tts.clear({game_id})
            else:
                on_tv = set() if g.phase == "done" else {g.game_id}
                self.tts.clear({x["id"] for x in storage.list_all(include_archived=True)} - on_tv)
                self.tts.collect_garbage()              # also what no game uses any more
        elif action == "buzz_test":
            need(step=step)
            self._buzz_test_step(step)
            if self.buzz_test:
                self.stats_tv = None
        elif action == "show_stats":
            self._show_stats(on is not False, name)
        elif action == "birthday":
            from . import themes
            storage.save_birthday(*themes.check_birthday(name, date))
        elif action == "age":
            history.set_age(*history.check_age(name, age))
        elif action == "settings":
            vals = (buzz_timeout_s, sound_on, volume, cloud_on, cloud_can_host, hub_name, theme, stats_on,
                    read_aloud, voice, voice_speed, open_after_reading, question_timer_s, game_model, games_per_day,
                    pair_to_host, final_timer_s)
            if all(v is None for v in vals):
                raise ValueError("settings needs buzz_timeout_s, sound_on, volume, cloud_on, cloud_can_host, "
                                 "hub_name, theme, stats_on, read_aloud, voice, voice_speed, open_after_reading, "
                                 "question_timer_s, final_timer_s, game_model, games_per_day or pair_to_host")
            if pair_to_host is not None:
                self.settings[access.SETTING] = bool(pair_to_host)
            if games_per_day is not None:
                if not 0 <= int(games_per_day) <= 50:
                    raise ValueError("games_per_day must be 0 to 50")
                self.settings["games_per_day"] = int(games_per_day)
            if game_model is not None:
                if len(game_model) > 80:
                    raise ValueError("game_model: 80 characters at most")
                self.settings["game_model"] = game_model.strip()
            if voice is not None:
                self.settings["voice"] = voices.check(voice)
                if self.tts:
                    self.tts.choose(voice)
                    self.tts.queue(g.game_id, front=True, trigger="settings")
            if voice_speed is not None:
                if voice_speed not in tts.SPEEDS:
                    raise ValueError(f"voice_speed must be one of {', '.join(tts.SPEEDS)}")
                self.settings["voice_speed"] = voice_speed
                if self.tts:
                    self.tts.set_speed(voice_speed)
                    self.tts.queue(g.game_id, front=True, trigger="settings")
            if read_aloud is not None:
                # On: from the next clue (not the one on screen). Off: stop at once.
                asked = read_aloud and not self.settings.get("read_aloud")
                self.settings["read_aloud"] = bool(read_aloud)
                if asked:
                    self.deliveries.start()
                if not read_aloud:
                    self.read = None
                    if not self.settings.get("open_after_reading"):
                        self.opens_at = None             # the host opens this one
            if open_after_reading is not None:
                self.settings["open_after_reading"] = bool(open_after_reading)
                if not open_after_reading and not self.read:
                    self.opens_at = None
            if stats_on is not None and bool(stats_on) != self.settings.get("stats_on", True):
                self.settings["stats_on"] = bool(stats_on)
                metrics.set_on(bool(stats_on))
                self.deliveries.drop()
                if self.tts and not stats_on:
                    self.tts.forget_jobs()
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
            if question_timer_s is not None:
                if not 0 <= int(question_timer_s) <= 120:
                    raise ValueError("question_timer_s must be 0 to 120 (0 = no limit)")
                self.settings["question_timer_s"] = int(question_timer_s)
            if final_timer_s is not None:
                if not 0 <= int(final_timer_s) <= 300:
                    raise ValueError("final_timer_s must be 0 to 300 (0 = no timer)")
                self.settings["final_timer_s"] = int(final_timer_s)
            if sound_on is not None:
                self.settings["sound_on"] = bool(sound_on)
            if volume is not None:
                if not 0 <= int(volume) <= 100:
                    raise ValueError("volume must be 0 to 100")
                self.settings["volume"] = int(volume)
            g.settings = self.settings
            storage.save_settings(self.settings)
        elif action == "next_round":
            self._next_round()
        elif action == "round_host":
            need(player=player)
            if not g.match:
                raise ValueError("only a multi-round game has a host for each round")
            if g.started:
                raise ValueError("change the host on the title screen, before the round starts")
            before = g.host
            g.match.set_host(None if player.strip().lower() == "none" else player_id(player), g.names)
            g.seat_host()
            if before and before != g.host and g.joined:
                g.join(before)                          # they have a buzzer again
        elif action == "start_over":
            if not g.match:
                raise ValueError("only a multi-round game can start over from round 1 (end or load restarts a game)")
            storage.save_match_state(g.match.id, None)
            self.progress.forget(g.play_id)
            self._forget_rounds(g.match.id, g.match.rounds)
            self._load(g.match.id)
        elif action == "end" and g.match:
            if not g.started:
                raise ValueError("no game in progress (the TV is on the title screen)")
            metrics.game_ended_early(g.played)
            self.progress.forget(g.play_id)             # ended on purpose
            m = g.match
            if m.round:                                 # also when it was over: this round is played again
                storage.save_match_state(m.id, {**m.state(), "names": g.names})
            else:
                storage.save_match_state(m.id, None)
            self._put_on(self._round(m))
        elif action == "resume":
            self._resume(play_id)
        elif action == "forget_unfinished":
            need(play_id=play_id)
            if play_id not in [x["play_id"] for x in self.unfinished()]:
                raise ValueError("no unfinished game with that play_id")
            self.progress.forget(play_id)
        elif action in ("load", "end"):
            if action == "end":
                if not g.started:
                    raise ValueError("no game in progress (the TV is on the title screen)")
                game_id = g.game_id
                metrics.game_ended_early(g.played)
                self.progress.forget(g.play_id)     # ended on purpose
            need(game_id=game_id)
            self._load(game_id)
        if self.game is not g or not self._between_clues() or g.started and action == "start":
            self.buzz_test = self.stats_tv = None       # the host went on with a game
        await self.broadcast()


hub = Hub()
__all__ = ["hub", "Hub", "ACTIONS", "PIN", "SIM", "player_id", "COLORS"]
