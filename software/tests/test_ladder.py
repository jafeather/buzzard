"""The quiz ladder's rules (buzzard/ladder.py): pure logic with a fake clock."""
import copy

import pytest

from buzzard import storage
from buzzard.ladder import BUTTON, CHOICES, LADDERS, LadderGame, question_key

MS = 1_000_000


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def data(levels=15, per_level=2) -> dict:
    return {"game_type": "ladder", "title": "Test Climb", "levels": levels, "questions": [
        {"level": n, "question": f"Test number {n} version {v}?", "correct": f"yes {n}.{v}",
         "wrong": [f"no {n}.{v}.{i}" for i in range(3)]}
        for n in range(1, levels + 1) for v in range(per_level)]}


def game(levels=15, per_level=2, seat="R", start=True, **kw) -> LadderGame:
    settings = kw.pop("settings", None)
    g = LadderGame(data(levels, per_level), "t", settings, seed=1, clock=Clock(), **kw)
    if seat:
        g.join(seat)
    if start:
        g.start()
        settle(g)
    return g


def wait(g, seconds):
    """Let time pass, running every step that comes due on the way."""
    end = g.clock.t + seconds
    while (due := g.next_due()) is not None and due <= end:
        g.clock.t = max(g.clock.t, due)
        assert g.tick()
    g.clock.t = end


def settle(g):
    """Wait until all four answers are showing."""
    while g.phase == "question":
        g.clock.t = g.next_due()
        g.tick()


def give(g, right=True):
    """Answer, lock and wait for the result."""
    g.answer(g.right if right else next(c for c in CHOICES if c != g.right))
    g.lock()
    wait(g, 5)
    assert g.phase == "result"


def climb(g, n):
    for _ in range(n):
        give(g)
        g.next()
        settle(g)


# --- the title screen -----------------------------------------------------------
def test_one_player_in_the_hot_seat():
    g = game(seat=None, start=False)
    assert g.press("R", 1000 * MS) == "joined" and g.joined == {"R"}
    assert g.press("B", 2000 * MS) == "joined" and g.joined == {"B"}     # replaces red
    assert g.press("B", 2100 * MS) == "ignored"                          # bounce
    assert g.press("B", 3000 * MS) == "left" and g.joined == set()
    g.press("G", 4000 * MS)
    g.host_button()
    assert g.started and g.seat == "G" and g.active == ("G",)


def test_nobody_seated_can_play_but_has_no_results():
    g = game(seat=None)
    give(g, right=False)
    g.next()
    assert g.phase == "done" and g.results() == [] and g.active == ()


# --- a question ---------------------------------------------------------------------
def test_answers_appear_one_by_one_and_presses_wait_for_them():
    g = game(start=False)
    g.start()
    seen = [g.shown]
    while g.phase == "question":
        assert g.press("R", 5 * MS) == "ignored"
        g.clock.t = g.next_due()
        g.tick()
        seen.append(g.shown)
    assert seen == [0, 1, 2, 3, 4] and g.phase == "choosing"


def test_the_four_answers_are_shuffled_and_mapped_to_buttons():
    rights = set()
    for seed in range(20):
        g = LadderGame(data(), "t", seed=seed, clock=Clock())
        g.start()
        assert sorted(g.choices.values()) == sorted([g.question["correct"], *g.question["wrong"]])
        assert g.choices[g.right] == g.question["correct"]
        rights.add(g.right)
    assert rights == set(CHOICES)
    assert BUTTON == {"A": "R", "B": "B", "C": "G", "D": "Y"}


def test_choose_change_and_lock_with_the_same_button():
    g = game()
    assert g.press("R", 1000 * MS) == "selected" and g.selected == "A"
    assert g.press("R", 1300 * MS) == "ignored"                 # too soon to be a second thought
    assert g.press("G", 1400 * MS) == "selected" and g.selected == "C"
    assert g.press("G", 1850 * MS) == "ignored"
    assert g.press("G", 1901 * MS) == "locked" and g.phase == "locked"
    assert g.press("R", 3000 * MS) == "ignored"                 # locked is locked


def test_choice_from_the_phone_never_locks_but_the_button_can():
    g = game()
    g.answer("b")
    g.answer("B")
    assert g.phase == "choosing" and g.selected == "B"
    assert g.press("B", 1 * MS) == "locked"


def test_lock_needs_a_choice_and_the_wait_is_longer_near_the_top():
    g = game()
    with pytest.raises(ValueError, match="choose an answer"):
        g.lock()
    with pytest.raises(ValueError, match="A, B, C or D"):
        g.answer("E")
    g.answer(g.right)
    g.lock()
    assert g.next_due() - g.clock.t == 2.0
    g = game()
    climb(g, 9)
    g.answer(g.right); g.lock()
    assert g.level == 10 and g.next_due() - g.clock.t == 2.0
    wait(g, 2); g.next(); settle(g)
    g.answer(g.right); g.lock()
    assert g.level == 11 and g.next_due() - g.clock.t == 4.0


def test_presses_right_after_a_result_are_ignored():
    g = game()
    g.answer(g.right); g.lock(); wait(g, 2)
    assert g.phase == "result" and g.press("R", 1) == "ignored"
    g.host_button()
    assert g.phase == "result"
    wait(g, 1.5)
    assert g.press("Y", 2) == "next" and g.phase == "question" and g.level == 2


# --- money ------------------------------------------------------------------------------
@pytest.mark.parametrize("levels, right, expected", [
    (15, 0, 0), (15, 4, 0), (15, 5, 1000), (15, 9, 1000), (15, 10, 32000), (15, 14, 32000),
    (10, 2, 0), (10, 3, 1000), (10, 6, 25000), (10, 9, 25000)])
def test_wrong_answer_drops_to_the_safe_amount(levels, right, expected):
    g = game(levels)
    climb(g, right)
    give(g, right=False)
    assert g.outcome == "wrong" and g.take_home == expected
    g.next()
    assert g.phase == "done" and g.results() == [("R", expected, False)] and g.scores["R"] == expected


@pytest.mark.parametrize("right, expected", [(0, 0), (1, 100), (7, 4000), (14, 500000)])
def test_walking_away_keeps_the_last_amount(right, expected):
    g = game()
    climb(g, right)
    g.walk_away()
    assert g.outcome == "walked" and g.take_home == expected
    g.next()
    assert g.results() == [("R", expected, False)]


@pytest.mark.parametrize("levels", [15, 10])
def test_all_the_way_up(levels):
    g = game(levels)
    climb(g, levels - 1)
    give(g)
    assert g.event["type"] == "top" and g.take_home == 1_000_000 == LADDERS[levels][-1]
    g.next()
    assert g.phase == "done" and g.results() == [("R", 1_000_000, True)] and g.played == levels


def test_safe_levels_have_their_own_event():
    g = game()
    events = []
    for _ in range(6):
        give(g)
        events.append(g.event["type"])
        g.next(); settle(g)
    assert events == ["correct"] * 4 + ["safe", "correct"]


# --- lifelines ------------------------------------------------------------------------------
def test_fifty_fifty():
    g = game()
    wrong = next(c for c in CHOICES if c != g.right)
    g.answer(wrong)
    g.lifeline("fifty_fifty")
    assert len(g.gone) == 2 and g.right not in g.gone
    assert g.selected == (None if wrong in g.gone else wrong)
    gone = next(iter(g.gone))
    assert g.press(BUTTON[gone], 1) == "ignored"
    with pytest.raises(ValueError, match="taken away"):
        g.answer(gone)
    with pytest.raises(ValueError, match="has been used"):
        g.lifeline("fifty_fifty")
    climb(g, 1)
    assert g.gone == set() and not g.lifelines["fifty_fifty"]


def test_ask_the_family_runs_45_seconds_and_ends_with_an_answer():
    g = game()
    g.lifeline("ask_family")
    assert g.family and g.deadline == g.clock.t + 45 and g.deadline_s == 45
    wait(g, 45)
    assert g.phase == "choosing" and not g.family and g.deadline is None
    g = game()
    g.lifeline("ask_family")
    g.lifeline("fifty_fifty")
    assert g.family                                    # they can keep talking
    g.answer(g.right); g.lock()
    assert not g.family and g.deadline is None


def test_swap_asks_another_question_at_the_same_level():
    g = game()
    first, asked = g.question, g.asked
    g.lifeline("swap")
    assert g.question is not first and g.level == 1 and g.phase == "question" and g.asked == asked + 1
    g = game(per_level=1)
    assert not g.can_swap()
    with pytest.raises(ValueError, match="no spare question"):
        g.lifeline("swap")
    assert g.lifelines["swap"]                          # not used up


def test_menu_with_the_buttons():
    g = game()
    g.host_button()
    assert g.menu
    g.host_button()
    assert not g.menu
    g.host_button()
    assert g.press("R", 1000 * MS) == "fifty_fifty" and not g.menu and len(g.gone) == 2
    g.host_button()
    assert g.press("R", 2000 * MS) == "ignored" and g.menu           # used
    assert g.press("B", 3000 * MS) == "ask_family" and g.family
    g.host_button()
    assert g.menu and g.family                                       # the talking time goes on
    assert g.press("G", 4000 * MS) == "swap" and g.phase == "question" and not g.family


def test_walk_away_needs_two_presses():
    g = game()
    g.host_button()
    assert g.press("Y", 1000 * MS) == "walk away?" and g.phase == "choosing"
    assert g.press("Y", 1200 * MS) == "ignored"
    assert g.press("Y", 1600 * MS) == "walked" and g.outcome == "walked"
    g = game()
    g.host_button(); g.press("Y", 1000 * MS); g.host_button(); g.host_button()
    assert g.press("Y", 9000 * MS) == "walk away?"                   # closing the menu forgets it


# --- the question timer ------------------------------------------------------------------------
def test_time_out_is_like_walking_away():
    g = game(settings={"question_timer_s": 30})
    climb(g, 3)
    assert g.deadline == g.clock.t + 30 and g.deadline_s == 30
    wait(g, 30)
    assert g.outcome == "timeout" and g.take_home == 300


def test_timer_stops_during_the_menu_and_the_family():
    g = game(settings={"question_timer_s": 30})
    wait(g, 10)
    g.host_button()
    assert g.deadline is None
    wait(g, 100)
    g.host_button()
    assert g.deadline == g.clock.t + 20
    g.host_button()
    g.press("B", 1)
    wait(g, 46)
    assert g.phase == "choosing" and g.deadline == pytest.approx(g.clock.t + 19)
    wait(g, 20)
    assert g.outcome == "timeout"


def test_no_timer_by_default():
    g = game()
    assert g.next_due() is None
    wait(g, 10_000)
    assert g.phase == "choosing"


# --- fixes ---------------------------------------------------------------------------------------
def test_skip_a_bad_question():
    g = game()
    first = g.question
    g.skip()
    assert g.question is not first and all(g.lifelines.values()) and g.level == 1
    with pytest.raises(ValueError, match="count it as right"):
        g.skip()


@pytest.mark.parametrize("on_done", [False, True])
def test_count_as_right_goes_on_with_the_climb(on_done):
    g = game()
    climb(g, 2)
    give(g, right=False)
    if on_done:
        g.next()
        assert g.take_home == 0
    g.accept_answer()
    assert g.revision == 1 and g.outcome == "right" and g.take_home == 300 == g.scores["R"]
    g.next(); settle(g)
    assert g.level == 4 and g.phase == "choosing"
    with pytest.raises(ValueError, match="marked wrong"):
        g.accept_answer()


def test_final_screen_press_means_the_next_player():
    g = game()
    g.walk_away(); g.next()
    assert g.press("B", 1) == "ignored"
    wait(g, 2)
    assert g.press("B", 1) == "again"


@pytest.mark.parametrize("call", ["lock", "walk_away"])
def test_nothing_to_answer_yet(call):
    g = game(start=False)
    with pytest.raises(ValueError):
        getattr(g, call)()


# --- which question -----------------------------------------------------------------------------
def test_new_questions_first_then_the_longest_ago():
    d = data(per_level=3)
    keys = [question_key(q) for q in d["questions"][:3]]
    for seed in range(5):
        g = LadderGame(d, "t", seed=seed, seen={keys[0]: 5.0, keys[2]: 9.0}, clock=Clock())
        g.start()
        assert question_key(g.question) == keys[1] and g.seen[keys[1]] == 1000.0
        g = LadderGame(d, "t", seed=seed, seen={keys[0]: 5.0, keys[1]: 3.0, keys[2]: 9.0}, clock=Clock())
        g.start()
        assert question_key(g.question) == keys[1]


# --- what the screens get -------------------------------------------------------------------------
def test_snapshot_and_ring():
    g = game()
    s = g.snapshot()
    assert s["game_type"] == "ladder" and s["categories"] == [] and len(s["players"]) == 4
    lad = s["ladder"]
    assert lad["prize"] == 100 and lad["banked"] == 0 and lad["safe"] == [5, 10] and len(lad["choices"]) == 4
    assert g.ring() == {"mode": "dim", "color": "#ffffff"}
    g.answer("A")
    assert g.ring()["mode"] == "solid"
    g.lock()
    assert g.ring()["mode"] == "pulse"


# --- the game file -------------------------------------------------------------------------------------
@pytest.mark.parametrize("change, error", [
    (lambda d: d["questions"].pop(0) and d["questions"].pop(0), "no question for level 1"),
    (lambda d: d.update(levels=12), "15 or 10"),
    (lambda d: d["questions"][0].update(level=16), "from 1 to 15"),
    (lambda d: d["questions"][0].update(wrong=["a", "b"]), "exactly three"),
    (lambda d: d["questions"][0].update(wrong=["same", "Same ", "b"]), "the same"),
    (lambda d: d["questions"][0].update(question="x" * 141), "at most 140"),
    (lambda d: d["questions"][0].update(correct="x" * 41), "too long"),
    (lambda d: d["questions"][0].update(correct="All of the above"), "order"),
    (lambda d: d["questions"][0].update(correct="Both A and B"), "order"),
    (lambda d: d["questions"][0].pop("correct"), "all text"),
    (lambda d: d["questions"][1].update(question=d["questions"][0]["question"]), "twice"),
    (lambda d: d.update(questions=[]), "at least one"),
    (lambda d: d.update(game_type="bingo"), "game_type"),
])
def test_bad_games_are_refused(change, error):
    d = copy.deepcopy(data())
    change(d)
    with pytest.raises(ValueError, match=error):
        storage.validate(d)


def test_good_games_and_warnings():
    storage.validate(data())
    storage.validate(data(10, 1))
    d = data()
    d["questions"][0].update(question="Which fruit is an orange?", correct="orange")
    assert "orange" in storage.giveaways(d)[0][0]
    d = data()
    for q in d["questions"]:
        q["correct"] += " which is much longer"
    assert any("longest" in w for w in storage.giveaways(d)[1])


def test_the_built_in_ladder_is_clean():
    g = storage.load("family-quiz-ladder")
    assert storage.problems(g, "family-quiz-ladder") == []
    per_level = [sum(q["level"] == n for q in g["questions"]) for n in range(1, 16)]
    assert per_level == [2] * 15 and all(q.get("sources") and q.get("note") for q in g["questions"])
