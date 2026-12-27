"""Quiz ladder: one player climbs a ladder of multiple-choice questions. Pure logic, no I/O.

The player presses red, blue, green or yellow for answer A, B, C or D: once to choose, the same
one again to lock it in. The hub knows the right answers, so nobody has to judge. A wrong answer
drops to the last safe level; walking away keeps the last question won.

Phases:
  question -> choosing -> locked -> result -> question ...    (question: the answers appear one by one)
  ... wrong, out of time, walked away, or the top question right: result -> done

Time comes from `clock` (unix seconds) so tests can drive it; the hub sleeps until next_due() and
calls tick(). See docs/plans/quiz-ladder.md.
"""
from __future__ import annotations

import hashlib
import random
import time
from typing import Callable

from .base import GameBase
from .engine import COLORS, PLAYERS
from .refs import refs

CHOICES = ("A", "B", "C", "D")
# Which player button is which answer, until the four-button controller exists
# (docs/plans/host-controller.md uses the same colors for its A, B, C and D).
BUTTON = {"A": "R", "B": "B", "C": "G", "D": "Y"}
CHOICE = {b: c for c, b in BUTTON.items()}
# The answers' colors on screen: the player colors, a little darker so white text reads well.
SCREEN_COLORS = {"A": "#d32f2f", "B": "#1976d2", "C": "#2e8b37", "D": "#fdd835"}

LADDERS = {
    15: (100, 200, 300, 500, 1000, 2000, 4000, 8000, 16000, 32000, 64000, 125000, 250000, 500000, 1000000),
    10: (100, 500, 1000, 5000, 10000, 25000, 50000, 100000, 500000, 1000000),
}
SAFE = {15: (5, 10), 10: (3, 6)}
LIFELINES = ("fifty_fifty", "ask_family", "swap")

LOCK_GAP_NS = 500_000_000      # the locking press must come this long after the choosing one
RESULT_GUARD_S = 1.5           # presses right after a result are ignored, so nobody skips it
FAMILY_S = 45
LOCK_S, LOCK_LATE_S = 2.0, 4.0     # how long a locked answer is held before the result


def question_key(q: dict) -> str:
    """Identifies a question for "already seen", whatever its place in the file."""
    text = " ".join(str(q["question"]).lower().split())
    return hashlib.sha256(text.encode()).hexdigest()[:12]


def default_pace(text: str, step: int) -> float:
    """Seconds before the next thing appears: step 0 is the question, 1-4 the answers."""
    return min(4.0, max(1.5, 0.2 * len(text.split()))) if step == 0 else 0.7


class LadderGame(GameBase):
    game_type = "ladder"
    actions = {"answer", "lock", "next", "lifeline", "walk_away", "skip", "accept_answer"}

    def __init__(self, data: dict, game_id: str = "", settings: dict | None = None,
                 seed: int | None = None, seen: dict[str, float] | None = None,
                 clock: Callable[[], float] = time.time):
        super().__init__(data, game_id, settings)
        self.clock = clock
        self.rng = random.Random(seed)
        self.pace: Callable[[str, int], float] = default_pace   # the hub's version waits for read-aloud
        self.levels = int(data.get("levels", 15))
        self.prizes, self.safe = LADDERS[self.levels], SAFE[self.levels]
        self.active = ()
        self.seat: str | None = None            # who's playing (their color); None = nobody said
        self.phase = "question"
        self.level = 1                          # the question being played for, from 1
        self.won = 0                            # questions right so far
        self.take_home = 0
        self.lifelines = {k: True for k in LIFELINES}
        self.seen: dict[str, float] = dict(seen or {})      # question key -> when last shown
        self._used: set[str] = set()            # shown in this climb
        self.asked = 0
        self.question: dict | None = None
        self.choices: dict[str, str] = {}
        self.right: str | None = None           # the right letter
        self.gone: set[str] = set()             # taken away by 50:50
        self.shown = 0                          # answers on screen (0-4)
        self.selected: str | None = None
        self._selected_ts: int | None = None
        self.menu = False                       # the lifeline menu is up
        self._walk_ts: int | None = None        # first "walk away" press, waiting for the second
        self.outcome: str | None = None         # right, wrong, timeout, walked
        self.answered: list[list] = []          # [level, right] for every question answered in this climb
        self.family = False                     # deadline is the family's talking time
        self.deadline_s = 0.0                   # how long the countdown on screen lasts in all
        self._left: float | None = None         # question time left while its clock is stopped
        self._due: float | None = None          # next step of the show (answers appearing, the lock)
        self._result_at = 0.0

    # --- questions ---------------------------------------------------------------
    def _pool(self, level: int) -> list[dict]:
        """This level's questions not yet shown in this climb."""
        return [q for q in self.data["questions"]
                if int(q["level"]) == level and question_key(q) not in self._used]

    def can_swap(self) -> bool:
        return self.lifelines["swap"] and bool(self._pool(self.level))

    def _ask(self) -> None:
        """Put a question for the current level on screen: one nobody has seen, else the one
        seen longest ago. The answers are shuffled every time."""
        pool = self._pool(self.level)
        fresh = [q for q in pool if question_key(q) not in self.seen]
        q = self.rng.choice(fresh) if fresh else min(pool, key=lambda x: self.seen[question_key(x)])
        key = question_key(q)
        self._used.add(key)
        self.seen[key] = self.clock()
        self.question = q
        self.asked += 1
        answers = [str(q["correct"]), *(str(w) for w in q["wrong"])]
        order = self.rng.sample(range(4), 4)
        self.choices = {c: answers[i] for c, i in zip(CHOICES, order)}
        self.right = CHOICES[order.index(0)]
        self.gone, self.selected, self._selected_ts = set(), None, None
        self.menu, self._walk_ts, self.outcome = False, None, None
        self._stop_clock()
        self._left = None
        self.phase, self.shown = "question", 0
        self.message = f"Question {self.level}: for ${self.prizes[self.level - 1]:,}"
        self._due = self.clock() + self.pace(str(q["question"]), 0)
        self._event("question")

    # --- money ---------------------------------------------------------------------
    def banked(self) -> int:
        """What walking away now takes home."""
        return self.prizes[self.won - 1] if self.won else 0

    def safe_amount(self) -> int:
        """What a wrong answer takes home."""
        passed = [n for n in self.safe if n <= self.won]
        return self.prizes[passed[-1] - 1] if passed else 0

    # --- the clock -------------------------------------------------------------------
    def _stop_clock(self) -> None:
        self.deadline, self.family = None, False

    def _run_clock(self) -> None:
        """Start (or go on with) the question timer, if there is one."""
        self._stop_clock()
        limit = float(self.settings.get("question_timer_s") or 0)
        if self._left is None and limit > 0:
            self._left = limit
        if self._left is not None and self.phase == "choosing" and not self.menu:
            self.deadline_s = max(limit, self._left)
            self.deadline = self.clock() + self._left

    def _pause_clock(self) -> None:
        if self.deadline is not None and not self.family:
            self._left = max(0.0, self.deadline - self.clock())
        self._stop_clock()

    def next_due(self) -> float | None:
        if not self.started:
            return None
        return self._due if self._due is not None else self.deadline

    def tick(self) -> bool:
        now, due = self.clock(), self.next_due()
        if due is None or now < due:
            return False
        if self.phase == "question":
            self.shown += 1
            if self.shown < 4:
                self._due = now + self.pace(self.choices[CHOICES[self.shown - 1]], self.shown)
            else:
                self._due = None
                self.phase = "choosing"
                self.message = "Press the color of your answer"
                self._run_clock()
        elif self.phase == "locked":
            self._due = None
            self._judge()
        elif self.phase == "choosing" and self.family:
            self.message = "Time's up, family! What's your answer?"
            self._run_clock()
            self._event("family_over")
        elif self.phase == "choosing":
            self._end("timeout")
        else:
            self._due = None
            self._stop_clock()
        return True

    # --- playing ----------------------------------------------------------------------
    def join(self, player: str, on: bool = True) -> bool:
        """Take (or leave) the hot seat on the title screen. Only one player at a time."""
        if self.started or player not in PLAYERS or (player in self.joined) == on:
            return False
        self.joined = {player} if on else set()
        self.message = f"{self.names[player]} is in the hot seat!" if on else "Who's playing?"
        self._event("joined" if on else "left", player)
        return True

    def start(self) -> None:
        if self.started:
            return
        self.started = True
        self.seat = next(iter(self.joined), None)
        self.active = (self.seat,) if self.seat else ()
        self._event("start")
        self._ask()

    def host_button(self) -> None:
        """Title: start. Question: open or close the lifeline menu. Result: next."""
        if not self.started:
            self.start()
        elif self.phase == "choosing":
            self._menu(not self.menu)
        elif self.phase == "result" and self._result_settled():
            self.next()

    def _who(self) -> str:
        return self.names[self.seat] if self.seat else "You"

    def _menu(self, on: bool) -> None:
        self.menu, self._walk_ts = on, None
        if on and not self.family:
            self._pause_clock()
        elif not on and not self.family:
            self._run_clock()

    def _choosing(self) -> None:
        if not self.started or self.phase != "choosing":
            raise ValueError("no question is waiting for an answer right now")

    def answer(self, choice: str, ts: int | None = None) -> None:
        """Choose A, B, C or D (or change the choice). It isn't final until lock()."""
        self._choosing()
        choice = str(choice).strip().upper()
        if choice not in CHOICES:
            raise ValueError("choice must be A, B, C or D")
        if choice in self.gone:
            raise ValueError(f"{choice} was taken away by 50:50")
        if self.menu:
            self._menu(False)
        if choice != self.selected:
            self.selected, self._selected_ts = choice, ts
            self.message = f"{choice}: final answer?"
            self._event("select", BUTTON[choice])

    def lock(self) -> None:
        """Final answer. The result shows after a short, dramatic wait."""
        self._choosing()
        if not self.selected:
            raise ValueError("choose an answer first")
        self.menu = False
        self._stop_clock()
        self.phase = "locked"
        late = self.level > self.levels * 2 // 3
        self._due = self.clock() + (LOCK_LATE_S if late else LOCK_S)
        self.message = f"{self.selected}, locked in…"
        self._event("lock", BUTTON[self.selected])

    def _judge(self) -> None:
        if self.selected == self.right:
            self._win()
        else:
            self._end("wrong")

    def _win(self) -> None:
        self.won = self.level
        self.outcome, self.phase = "right", "result"
        self.answered.append([self.level, True])
        self.take_home = self.banked()
        self._show_score(self.take_home)
        self._result_at = self.clock()
        top, safe = self.won == self.levels, self.won in self.safe
        self.message = f"Yes! ${self.banked():,}" + ("!" if top else ", and that's safe!" if safe else "")
        self._event("top" if top else "safe" if safe else "correct", self.seat)

    def _end(self, outcome: str) -> None:
        """The climb is over: wrong, timeout or walked."""
        self.menu = False
        self._stop_clock()
        self._due = None
        self.outcome, self.phase = outcome, "result"
        if outcome != "walked":
            self.answered.append([self.level, False])
        self.take_home = self.safe_amount() if outcome == "wrong" else self.banked()
        self._show_score(self.take_home)
        self._result_at = self.clock()
        it_was = f"It was {self.right}, {self.choices[self.right]}."
        self.message = {"wrong": it_was, "timeout": f"Time's up! {it_was}",
                        "walked": f"{self._who()} walked away. {it_was}"}[outcome]
        self._event({"wrong": "wrong", "timeout": "timeout", "walked": "walked"}[outcome], self.seat)

    def _show_score(self, amount: int) -> None:
        if self.seat:
            self.scores[self.seat] = amount

    def _result_settled(self) -> bool:
        return self.clock() - self._result_at >= RESULT_GUARD_S

    def next(self) -> None:
        """After a result: the next question, or the end of the climb."""
        if not self.started or self.phase != "result":
            raise ValueError("there's no result on screen to go on from")
        if self.outcome == "right" and self.won < self.levels:
            self.level = self.won + 1
            self._ask()
            return
        self.phase = "done"
        self._result_at = self.clock()
        self.message = f"{self._who()} {'goes' if self.seat else 'go'} home with ${self.take_home:,}"
        self._event("done" if self.take_home else "over", self.seat)

    def lifeline(self, kind: str) -> None:
        self._choosing()
        if kind not in LIFELINES:
            raise ValueError(f"lifeline must be one of {', '.join(LIFELINES)}")
        if not self.lifelines[kind]:
            raise ValueError("that lifeline has been used")
        if kind == "swap" and not self.can_swap():
            raise ValueError("this game has no spare question at this level to swap in")
        self.lifelines[kind] = False
        if kind == "swap":
            self._ask()
            self.message = "A new question!"
            self._event("lifeline")
            return
        if self.family and kind == "fifty_fifty":
            self.menu = False                   # the family keeps talking
        elif kind == "fifty_fifty":
            self._menu(False)
        if kind == "fifty_fifty":
            self.gone = set(self.rng.sample([c for c in CHOICES if c != self.right], 2))
            if self.selected in self.gone:
                self.selected, self._selected_ts = None, None
            self.message = "Two wrong answers are gone"
        else:
            self.menu = False
            self._pause_clock()
            self.family = True
            self.deadline_s = float(FAMILY_S)
            self.deadline = self.clock() + FAMILY_S
            self.message = "Ask the family! Talk it over"
        self._event("lifeline")

    def walk_away(self) -> None:
        """Stop and keep the last question won."""
        self._choosing()
        self._end("walked")

    def skip(self) -> None:
        """Host: throw out a bad question and ask another at the same level. No lifeline used."""
        if not self.started or self.phase not in ("question", "choosing"):
            raise ValueError("there's no question on screen to skip")
        if not self._pool(self.level):
            raise ValueError("there's no spare question at this level. Lock in any answer; if it's marked "
                             "wrong, count it as right and the climb goes on")
        self._ask()

    def accept_answer(self) -> None:
        """Fix: count the last answer as right (a bad question, or a mis-press) and carry on."""
        if not self.started or self.phase not in ("result", "done") or self.outcome not in ("wrong", "timeout"):
            raise ValueError("only an answer that was just marked wrong, or ran out of time, can be counted as right")
        self.revision += 1
        self.answered = self.answered[:-1]      # it wasn't wrong after all
        self._win()

    # --- buttons --------------------------------------------------------------------------
    def press(self, player: str, ts: int) -> str:
        if player not in PLAYERS:
            return "ignored"
        if not self.started:
            return self._title_press(player, ts)
        if self.phase == "done":                # the next player takes the seat (the hub reloads the game)
            return "again" if self._result_settled() else "ignored"
        if self.phase == "result":
            if not self._result_settled():
                return "ignored"
            self.next()
            return "next"
        if self.phase != "choosing":
            return "ignored"
        choice = CHOICE[player]
        if self.menu:
            return self._menu_press(choice, ts)
        if choice in self.gone:
            return "ignored"
        if choice != self.selected:
            self.answer(choice, ts)
            return "selected"
        if self._selected_ts is not None and ts - self._selected_ts < LOCK_GAP_NS:
            return "ignored"
        self.lock()
        return "locked"

    def _menu_press(self, choice: str, ts: int) -> str:
        if choice == "D":
            if self._walk_ts is None:
                self._walk_ts = ts
                return "walk away?"
            if ts - self._walk_ts < LOCK_GAP_NS:
                return "ignored"
            self.walk_away()
            return "walked"
        self._walk_ts = None
        kind = LIFELINES["ABC".index(choice)]
        if not self.lifelines[kind] or (kind == "swap" and not self.can_swap()):
            return "ignored"
        self.lifeline(kind)
        return kind

    # --- saving and going on (progress.py) -----------------------------------------------------
    def progress(self) -> dict:
        left = self._left
        if self.deadline is not None and not self.family:
            left = max(0.0, self.deadline - self.clock())
        return {**super().progress(),
                "phase": self.phase, "seat": self.seat, "level": self.level, "won": self.won,
                "take_home": self.take_home, "lifelines": dict(self.lifelines), "used": sorted(self._used),
                "asked": self.asked, "question": self.question and question_key(self.question),
                "choices": dict(self.choices), "right": self.right, "gone": sorted(self.gone),
                "selected": self.selected, "outcome": self.outcome, "family": self.family, "left": left,
                "answered": [list(a) for a in self.answered]}

    def resume(self, s: dict) -> None:
        """The question's answers appear again one by one if they were still doing that; a locked answer
        is held again. The question timer goes on with the time that was left at the last change, and
        the family gets its talking time again."""
        super().resume(s)
        for k in ("phase", "seat", "level", "won", "take_home", "asked", "right", "selected", "outcome"):
            setattr(self, k, s[k])
        self.answered = [list(a) for a in s.get("answered", [])]    # not in progress saved before 2026-12-27
        self.lifelines, self.choices = dict(s["lifelines"]), dict(s["choices"])
        self._used, self.gone, self._left = set(s["used"]), set(s["gone"]), s["left"]
        self.question = next(q for q in self.data["questions"] if question_key(q) == s["question"])
        now = self._result_at = self.clock()
        self.shown = 0 if self.phase == "question" else 4
        if self.phase == "question":
            self._due = now + self.pace(str(self.question["question"]), 0)
        elif self.phase == "locked":
            self._due = now + LOCK_S
        elif self.phase == "choosing" and s["family"]:
            self.family, self.deadline_s, self.deadline = True, float(FAMILY_S), now + FAMILY_S
        elif self.phase == "choosing":
            self._run_clock()

    # --- for the hub ------------------------------------------------------------------------
    @property
    def played(self) -> int:
        return self.asked

    def results(self) -> list[tuple[str, int, bool]]:
        return [(self.seat, self.take_home, self.won == self.levels)] if self.seat else []

    def answers(self) -> list[tuple[str, str, int, str, bool]]:
        """A ladder has no categories: its title stands in for one."""
        return [(self.seat, self.data["title"], self.prizes[level - 1], "ladder", ok)
                for level, ok in self.answered] if self.seat else []

    def reading(self) -> tuple[tuple, str] | None:
        """(what, text) the TV reads aloud at this moment: the question, then each answer."""
        if not self.started or not self.question or self.phase not in ("question", "choosing"):
            return None
        text = self.choices[CHOICES[self.shown - 1]] if self.shown else None
        return (self.asked, self.shown), text or str(self.question["question"])

    # --- views --------------------------------------------------------------------------------
    def ring(self) -> dict:
        if not self.started:
            return {"mode": "off", "color": "#000000"}
        if self.phase == "done":
            return {"mode": "pulse", "color": COLORS[self.seat] if self.seat else "#ffffff"}
        if self.phase == "locked":
            return {"mode": "pulse", "color": COLORS[BUTTON[self.selected]]}
        if self.phase == "result":
            return {"mode": "solid", "color": COLORS[BUTTON[self.right]]}
        if self.deadline is not None:
            return {"mode": "pulse", "color": COLORS[BUTTON[self.selected]] if self.selected else "#ffffff"}
        if self.selected:
            return {"mode": "solid", "color": COLORS[BUTTON[self.selected]]}
        return {"mode": "dim", "color": "#ffffff"}

    def for_players(self, snap: dict) -> dict:
        hide = {"sources", "image"} | (set() if self.phase in ("result", "done") else {"note"})
        lad = {k: v for k, v in snap["ladder"].items() if k not in hide}
        if self.phase not in ("result", "done"):
            lad["correct"] = None
        return {**snap, "ladder": lad}

    def snapshot(self) -> dict:
        q = self.question
        return {
            "game_type": self.game_type,
            "game_id": self.game_id,
            "title": self.data["title"],
            "phase": self.phase,
            "started": self.started,
            "message": self.message,
            "settings": self.settings,
            "categories": [],
            "players": [{"id": p, "name": self.names[p], "color": COLORS[p], "score": self.scores[p],
                         "handicap_ms": self.buzzer.handicap_ns[p] // 1_000_000,
                         "joined": p in self.joined, "playing": p in self.active} for p in PLAYERS],
            "deadline": self.deadline,
            "leaders": [self.seat] if self.phase == "done" and self.seat else [],
            "event": self.event,
            "ring": self.ring(),
            "ladder": {
                "level": self.level, "levels": self.levels, "won": self.won,
                "prizes": list(self.prizes), "safe": list(self.safe),
                "prize": self.prizes[self.level - 1], "banked": self.banked(),
                "safe_amount": self.safe_amount(), "take_home": self.take_home,
                "seat": self.seat,
                "asked": self.asked,
                "question": q and str(q["question"]),
                "choices": [{"id": c, "button": BUTTON[c], "color": SCREEN_COLORS[c],
                             "text": self.choices[c], "gone": c in self.gone} for c in CHOICES] if q else [],
                "shown": self.shown, "selected": self.selected,
                "correct": self.right, "outcome": self.outcome,
                "lifelines": dict(self.lifelines), "can_swap": self.can_swap(),
                "spare": bool(self._pool(self.level)),
                "menu": self.menu, "walk_armed": self._walk_ts is not None,
                "family": self.family, "deadline_s": self.deadline_s if self.deadline else None,
                **(refs(q) if q else {}),
            },
        }
