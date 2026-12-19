"""Text preparation for reading clues aloud (tts.prepare), with real clues from the starter games."""
import pytest

from buzzard.tts import decade_words, game_texts, prepare, speech_text, year_words


@pytest.mark.parametrize("clue, said", [
    ('This animal says "moo"', "This animal says moo."),
    ("In 1969 he became the first person to walk on the Moon",
     "In nineteen sixty-nine he became the first person to walk on the Moon."),
    ("Adopted on July 4, 1776, this document announced the colonies' break from Britain",
     "Adopted on July 4, seventeen seventy-six, this document announced the colonies' break from Britain."),
    ("The first 10 amendments to the U.S. Constitution are known as this",
     "The first 10 amendments to the U S Constitution are known as this."),
    ("Signed in 1215, this English charter limited the power of the king",
     "Signed in twelve fifteen, this English charter limited the power of the king."),
    ("The Roman numeral for 50", "The Roman numeral for 50."),
    ("H2O is the chemical formula for this", "H2O is the chemical formula for this."),
])
def test_starter_game_clues(clue, said):
    assert prepare(clue) == said


@pytest.mark.parametrize("clue, said", [
    ("Fill in the ____: Peter Piper picked a peck", "Fill in the blank: Peter Piper picked a peck."),
    ("Salt & pepper", "Salt and pepper."),
    ("About 71% of Earth", "About 71 percent of Earth."),
    ("It cost $5 in 1950", "It cost 5 dollars in nineteen fifty."),
    ("A $1 bill", "A 1 dollar bill."),
    ("Sold for $2.5 million", "Sold for 2.5 million dollars."),
    ("The #1 song", "The number 1 song."),
    ("Water boils at 212°F or 100°C", "Water boils at 212 degrees Fahrenheit or 100 degrees Celsius."),
    ("A right angle is 90°", "A right angle is 90 degrees."),
    ("Popular in the 1800s", "Popular in the eighteen hundreds."),
    ("A 1960s dance craze", "A nineteen sixties dance craze."),
    ("Big hair of the '80s", "Big hair of the eighties."),
    ("Released in 2005", "Released in two thousand five."),
    ("The 2024 Olympics", "The twenty twenty-four Olympics."),
    ("Dr. Seuss wrote this", "Doctor Seuss wrote this."),
    ("St. Nick, Mt. Everest, etc.", "Saint Nick, Mount Everest, et cetera."),
    ("Kramer vs. Kramer", "Kramer versus Kramer."),
    ("This *huge* cat (a lion)", "This huge cat, a lion."),
    ("Is it a bird?", "Is it a bird?"),
    ("Pi is about 3.1415", "Pi is about 3.1415."),          # not a year
    ("Over 1,969 miles", "Over 1,969 miles."),             # not a year
    ("Population 12000", "Population 12000."),             # not a year
])
def test_rules(clue, said):
    assert prepare(clue) == said


def test_years_and_decades():
    assert year_words(1900) == "nineteen hundred"
    assert year_words(1205) == "twelve oh five"
    assert year_words(2000) == "two thousand"
    assert year_words(2010) == "twenty ten"
    assert decade_words(1910) == "nineteen tens"
    assert decade_words(2000) == "two thousands"


def test_say_overrides_the_clue():
    q = {"clue": "This Greek letter, π, starts 3.14…", "say": "This Greek letter, pi, starts three point one four"}
    assert speech_text(q) == "This Greek letter, pi, starts three point one four"
    assert speech_text({"clue": "Plain"}) == "Plain."


def test_game_texts():
    data = {"title": "T", "categories": [{"name": "A", "clues": [{"value": 200, "clue": "One", "response": "x"}]}],
            "final": {"category": "Oceans", "clue": "The biggest", "response": "Pacific"}}
    assert game_texts(data) == {"c0-0": "One.", "final_category": "The final category is: Oceans.",
                                "final": "The biggest."}
