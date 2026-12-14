from buzzard.engine import MS, Buzzer
from buzzard import storage
from buzzard.jeopardy import Game


def test_first_press_wins():
    b = Buzzer()
    b.open()
    assert b.press("G", 100 * MS) == "accepted"
    assert b.press("R", 101 * MS) == "accepted"
    assert b.resolve(101 * MS) == "G"


def test_order_by_timestamp_not_arrival():
    b = Buzzer()
    b.open()
    b.press("R", 105 * MS)   # handled first, but pressed later
    b.press("B", 100 * MS)
    assert b.resolve(200 * MS) == "B"


def test_early_press_penalty():
    b = Buzzer(early_penalty_ms=250)
    assert b.press("Y", 0) == "early"
    b.open()
    assert b.press("Y", 100 * MS) == "ignored"   # still locked out
    assert b.press("Y", 300 * MS) == "accepted"


def test_duplicate_presses_ignored():
    b = Buzzer()
    b.open()
    assert b.press("R", 1) == "accepted"
    assert b.press("R", 2) == "ignored"


def test_wrong_answer_excludes_and_reopens():
    b = Buzzer()
    b.open()
    b.press("R", 1)
    b.resolve(10)
    assert b.wrong() is True
    assert b.state == "open"
    assert b.press("R", 20) == "ignored"
    assert b.press("G", 21) == "accepted"


def test_handicap_waits_and_adjusts():
    b = Buzzer()
    b.set_handicap("R", 150)          # strongest player slowed by 150 ms
    b.open()
    b.press("R", 0)
    b.press("Y", 100 * MS)            # 100 ms later, but R's effective time is 150 ms
    assert b.resolve(50 * MS) is None  # still inside the arbitration window
    assert b.resolve(150 * MS) == "Y"


def test_game_scoring_flow():
    g = Game(storage.load("family-starter"))
    g.select(0, 0)
    assert g.press("R", 0) == "early"      # buzzed while host reading
    g.host_button()
    assert g.phase == "open"
    g.press("G", 1_000 * MS)
    g.resolve(1_000 * MS)
    g.judge(False)                          # G wrong: -200, buzzing reopens
    assert g.scores["G"] == -200 and g.phase == "open"
    g.press("B", 2_000 * MS)
    g.resolve(2_000 * MS)
    g.judge(True)
    assert g.scores["B"] == 200 and g.phase == "reveal"
    g.back_to_board()
    assert g.phase == "board" and (0, 0) in g.used
