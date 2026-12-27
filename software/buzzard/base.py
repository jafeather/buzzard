"""What every kind of game shares: who's playing, the title screen, settings and events.

A game type is a subclass with its own rules (jeopardy.py, ladder.py). Pure logic, no I/O. The
hub (hub.py) picks the class from the game file's "game_type" and runs the timers; a game only
says when it next needs one (next_due) and what happens then (tick).
"""
from __future__ import annotations

from .engine import COLOR_NAMES, PLAYERS, Buzzer

DEFAULT_SETTINGS = {"buzz_timeout_s": 5, "sound_on": True, "volume": 80,
                    # Quiz ladder: seconds to answer a question, 0 = no limit.
                    "question_timer_s": 0,
                    # Final round: seconds to write the answer down, 0 = no timer. 30 is how long the
                    # show's thinking music lasts.
                    "final_timer_s": 30,
                    # Read clues aloud on the TV (docs/read-aloud.md); off until the host turns it on.
                    "read_aloud": False, "voice": None, "voice_speed": "normal", "open_after_reading": False}


class GameBase:
    game_type = ""
    actions: set[str] = set()       # the hub actions that only some game types have (hub.GAME_ACTIONS)
    match = None                    # the multi-round game this is a round of (match.py)
    catch_up_used = False           # the automatic handicap was on (kept in the history)

    def __init__(self, data: dict, game_id: str = "", settings: dict | None = None):
        self.data = data
        self.phase = ""
        self.play_id: str | None = None         # this play's saved progress (progress.py)
        self.game_id = game_id
        self.settings = {**DEFAULT_SETTINGS, **(settings or {})}
        self.buzzer = Buzzer()                  # also holds the players' handicaps, from game to game
        self.names = dict(COLOR_NAMES)
        self.scores = {p: 0 for p in PLAYERS}
        self.message = ""
        # Press your button to join: on the title screen players press their button to check in.
        # If anyone checked in, only they play (the others sit out); if nobody did, everyone plays.
        self.joined: set[str] = set()
        self._join_ts: dict[str, int] = {}      # last title-screen press per player (bounce guard)
        self.active: tuple[str, ...] = PLAYERS
        self.started = False                    # False = TV shows the title screen
        self.deadline: float | None = None      # when the countdown on screen ends (unix time)
        self.event = {"seq": 0, "type": "", "player": None}
        self.revision = 0                       # bumps on every fix (the hub re-saves results)

    def _event(self, kind: str, player: str | None = None) -> None:
        self.event = {"seq": self.event["seq"] + 1, "type": kind, "player": player}

    def set_name(self, player: str, name: str) -> None:
        if player in PLAYERS:
            self.names[player] = (name or COLOR_NAMES[player]).strip()[:20]

    # --- title screen ----------------------------------------------------------
    JOIN_TOGGLE_NS = 400_000_000   # a press within 0.4 s of the last one is a bounce, not a change of mind

    def join(self, player: str, on: bool = True) -> bool:
        raise NotImplementedError

    def _title_press(self, player: str, ts: int) -> str:
        """Each press on the title screen toggles the player in or out."""
        last = self._join_ts.get(player)
        if last is not None and 0 <= ts - last < self.JOIN_TOGGLE_NS:
            return "ignored"
        self._join_ts[player] = ts
        on = player not in self.joined
        if not self.join(player, on):
            return "ignored"
        return "joined" if on else "left"

    # --- timers (the hub sleeps, the game decides) -------------------------------
    def next_due(self) -> float | None:
        """Unix time when tick() should run next, or None."""
        return None

    def tick(self) -> bool:
        """Do what was due. True if anything changed."""
        return False

    # --- for the hub -------------------------------------------------------------
    def for_players(self, snap: dict) -> dict:
        """A snapshot without what players shouldn't see yet, for screens that aren't the host's."""
        return snap

    @property
    def played(self) -> int:
        """How many clues or questions have been played."""
        return 0

    # Saving a game in progress and going on with it later, on another start of the hub (progress.py).
    def progress(self) -> dict:
        """Everything about this play of the game that isn't in the game file, as plain JSON. Moments
        that can't be picked up exactly (a running timer, a race to buzz) are saved as the step before."""
        return {"names": dict(self.names), "scores": dict(self.scores), "joined": sorted(self.joined),
                "active": list(self.active), "message": self.message, "revision": self.revision,
                "handicap_ns": dict(self.buzzer.handicap_ns), "catch_up_ns": dict(self.buzzer.catch_up_ns)}

    def resume(self, s: dict) -> None:
        """Go on from what progress() returned. Only on a game that hasn't started."""
        self.names, self.scores = dict(s["names"]), dict(s["scores"])
        self.joined, self.active = set(s["joined"]), tuple(s["active"])
        self.message, self.revision = s["message"], s["revision"]
        self.buzzer.handicap_ns, self.buzzer.catch_up_ns = dict(s["handicap_ns"]), dict(s["catch_up_ns"])
        self.started = True

    @property
    def under_way(self) -> bool:
        """Something has happened that would be a pity to lose."""
        return self.started and self.phase != "done"

    def results(self) -> list[tuple[str, int, bool]]:
        """(player, score, won) for everyone whose result counts, once the game is done."""
        return []

    def answers(self) -> list[tuple[str, str, int, str, bool]]:
        """Every answer given so far, in order, for the player stats: (player, category, points at
        stake, kind, correct). kind: clue, daily_double, final or ladder."""
        return []
