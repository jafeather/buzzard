"""How narrow a game topic should be, and how to help the user narrow one (used by plan_game).

"Fifth grade" or "Science" is too broad: clues come out random, and players can't tell what might
come up. This module spots such topics and says what to ask. It does no I/O and never picks for the
user: the examples are starting points for the assistant's own suggestions.
"""
from __future__ import annotations

import re

# Broad subject -> a few topics of about the right size for one category.
SUBJECTS: dict[str, tuple[str, ...]] = {
    "science": ("the human body", "weather and the water cycle", "magnets and electricity"),
    "history": ("the American Revolution", "ancient Egypt", "the space race"),
    "social studies": ("the 13 colonies", "how a law is made", "explorers"),
    "geography": ("U.S. state capitals", "rivers and mountains", "countries of Europe"),
    "math": ("fractions", "shapes and angles", "money and making change"),
    "english": ("figures of speech", "opposites", "characters from books you've read"),
    "words": ("opposites", "idioms", "words from other languages"),
    "books": ("one series you all know", "fairy tales", "Roald Dahl"),
    "sports": ("one team you follow", "the Olympics", "the rules of basketball"),
    "music": ("Disney songs", "instruments of the orchestra", "one band or decade"),
    "movies": ("Pixar films", "one film series", "movie villains"),
    "tv": ("one show you all watch", "cartoons", "cooking shows"),
    "animals": ("ocean animals", "baby animals", "animals of Africa"),
    "nature": ("trees and flowers", "volcanoes and earthquakes", "rainforests"),
    "food": ("pizza and pasta", "desserts", "foods and where they come from"),
    "art": ("famous paintings", "colors and mixing them", "one artist"),
    "technology": ("famous inventions", "the parts of a computer", "robots"),
    "video games": ("Minecraft", "Mario and friends", "one game you all play"),
    "games": ("board games", "card games", "one game you all play"),
    "pop culture": ("one decade", "superheroes", "one show or band you all like"),
    "religion": ("one set of stories you know", "holidays around the world", "famous buildings"),
    "space": ("the planets", "astronauts and Moon landings", "stars and constellations"),
    "cars": ("car makers", "race cars", "the parts of a car"),
    "travel": ("famous landmarks", "places you've been together", "national parks"),
}
_SAME = {"maths": "math", "mathematics": "math", "films": "movies", "television": "tv",
         "literature": "books", "reading": "books", "language arts": "english", "ela": "english",
         "tech": "technology", "world history": "history", "us history": "history",
         "american history": "history", "gaming": "video games", "sport": "sports"}
# Topics with no subject at all.
_ANYTHING = {"", "everything", "anything", "knowledge", "school", "school subjects",
             "homework", "random", "a bit everything"}

_ORDINAL = ("first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|eleventh|twelfth|"
            r"\d{1,2}(?:st|nd|rd|th)")
_NUMBER = r"one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|\d{1,2}"
_GRADE = re.compile(rf"\b(?:(?:{_ORDINAL})[ -]grade(?:rs?)?|(?:grade|year) (?:{_NUMBER})|"
                    r"kindergarten(?:ers?)?|pre-?k|pre-?school(?:ers?)?|"
                    r"(?:elementary|primary|middle|high|secondary) school(?:ers?)?)\b")
# Words that don't narrow a topic: "all of fifth grade", "general science facts".
_FILLER = re.compile(r"\b(?:all|of|the|stuff|things?|facts?|trivia|questions?|topics?|subjects?|general|basic|"
                     r"basics|curriculum|material|level|about|for|in|from|my|our|kids?|class|whole|entire)\b")

GUIDE = {
    "right_size": "A category is the right size when players can guess what might come up, and you can "
                  "list at least eight different answers for it, from easy to hard, before writing.",
    "too_broad": "A whole subject or school grade ('Science', 'fifth grade'). Ask what they're studying or "
                 "like within it, and offer three or four narrower topics to pick from. For a whole game on "
                 "a broad theme, give each category its own slice of it.",
    "too_narrow": "You run out of different answers, or need obscure details to fill the high values "
                  "('Quidditch positions': there are only four). Widen it one step ('Quidditch').",
    "examples": [
        {"asked_for": "Fifth grade", "size": "too broad",
         "offer": ["fractions", "the American Revolution", "ecosystems", "the solar system"]},
        {"asked_for": "Science", "size": "too broad", "offer": list(SUBJECTS["science"])},
        {"asked_for": "The American Revolution", "size": "about right"},
        {"asked_for": "Weather and the water cycle", "size": "about right"},
        {"asked_for": "Harry Potter", "size": "about right"},
        {"asked_for": "Quidditch positions", "size": "too narrow", "offer": ["Quidditch"]},
    ],
}


def _split(topic: str) -> tuple[str | None, str]:
    """(school grade or None, what's left without filler words): "5th grade science facts" ->
    ("5th grade", "science")."""
    t = " ".join(re.sub(r"[^\w -]+", "", str(topic).lower().replace("&", " and ")).split())
    m = _GRADE.search(t)
    grade = m.group() if m else None
    if m:
        t = t[:m.start()] + " " + t[m.end():]
    rest = " ".join(_FILLER.sub(" ", t).split()).strip(" -")
    return grade, _SAME.get(rest, rest)


def too_broad(topic: str) -> bool:
    """True for a whole subject, a whole school grade, or a grade's whole subject."""
    _, rest = _split(topic)
    return rest in _ANYTHING or rest in SUBJECTS


def narrowing(topic: str) -> dict | None:
    """What to ask about a topic that's too broad: {topic, kind ("grade", "subject" or
    "open"), why, ask, examples}, or None if it's fine."""
    if not too_broad(topic):
        return None
    grade, rest = _split(topic)
    if grade:
        what = f"in {rest} " if rest in SUBJECTS else ""
        return {"topic": topic, "kind": "grade",
                "why": "It covers a whole school year, so clues would jump around and players couldn't "
                       "guess what might come up.",
                "ask": f"'{topic}' covers a lot. What are they learning {what}right now, or what do they "
                       "like best? A unit or two is perfect.",
                "examples": list(SUBJECTS.get(rest, ("fractions", "the American Revolution", "ecosystems")))}
    if rest in SUBJECTS:
        ex = list(SUBJECTS[rest])
        return {"topic": topic, "kind": "subject",
                "why": "It's a whole subject, so clues would jump around and players couldn't guess what "
                       "might come up.",
                "ask": f"'{topic}' is wide open. Which part would you like: {', '.join(ex[:-1])}, {ex[-1]}, "
                       "or something else?",
                "examples": ex}
    return {"topic": topic, "kind": "open", "why": "It doesn't name a subject.",
            "ask": "What are the players into or learning about right now? A few specific topics make a "
                   "better game than a bit of everything.",
            "examples": ["one book or film series", "an animal group", "a place you've been together"]}
