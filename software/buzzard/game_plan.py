"""Planning a new game with the user before writing it (MCP tool plan_game).

An assistant asked "make us a game" often doesn't know enough yet: who's playing, which
categories, how hard. plan_game takes what the assistant has learned so far and says what's still
missing, which questions to ask the user next (a few at a time, most useful first), how many
categories to suggest and what to avoid repeating from the hub's library. When it says ready, the
assistant writes the game (get_game_format, then save_game).

The tool never writes clues or suggests categories itself: the assistant does, from the user's
words. This keeps the hub's part deterministic and testable. The conversation stays in the
assistant's app; nothing here is stored.
"""
from __future__ import annotations

import re

from . import storage

MAX_QUESTIONS = 3          # per round: one short message the user can answer at once
MAX_ROUNDS = 2             # after two rounds of questions, fill gaps with sensible defaults
STANDARD = {"categories": 6, "clues": 5}
QUICK = {"categories": 3, "clues": 5}

# One-word topics too broad to write good clues for without an angle.
BROAD = {"science", "history", "sports", "music", "movies", "films", "geography", "animals", "food",
         "books", "literature", "art", "tv", "television", "math", "maths", "nature", "technology",
         "games", "video games", "pop culture", "religion", "space", "cars", "travel", "words"}


# Words that pin down an age: numbers, school years, life stages ("kids 5 and 7", "1st grade",
# "teens", "middle school"). Adult words alone count too, but not next to kids/family/class, where
# the youngest players' ages still matter most.
_AGE = re.compile(r"\d|\b(one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|"
                  r"fourteen|fifteen|sixteen|seventeen|eighteen|first|second|third|fourth|fifth|sixth|"
                  r"grade|graders?|kindergarten\w*|kinder|pre-?k|pre-?school\w*|nursery|toddlers?|"
                  r"bab(y|ies)|teens?|teenagers?|tweens?|elementary|primary|middle school|high school|"
                  r"secondary|college|university|year-?olds?|yo)\b", re.I)
_ADULT = re.compile(r"\b(adults?|grown-?ups?|parents?|grandparents?|grandma|grandpa|seniors?|mom|dad|"
                    r"mum|aunts?|uncles?|coworkers?|colleagues?)\b", re.I)
_YOUNG = re.compile(r"\b(kids?|child|children|famil(y|ies)|class|students?|pupils?|little|"
                    r"grandkids?|grandchildren|sons?|daughters?|boys?|girls?|cousins?|scouts?)\b", re.I)


def has_ages(audience: str | None) -> bool:
    """True when the audience says roughly how old the players are, so clues can be pitched."""
    a = audience or ""
    return bool(_AGE.search(a) or (_ADULT.search(a) and not _YOUNG.search(a)))


def _norm(s: str) -> str:
    return " ".join(s.lower().replace("&", "and").split())


def _recent_categories(limit_games: int = 8) -> list[str]:
    seen, out = set(), []
    try:
        games = storage.list_all()
    except Exception:
        return []
    for g in games[:limit_games]:
        for c in g.get("categories") or []:
            name = c if isinstance(c, str) else (c or {}).get("name", "")
            if name and _norm(name) not in seen:
                seen.add(_norm(name))
                out.append(name)
    return out


def plan(request: str = "", audience: str | None = None, categories: list[str] | None = None,
         difficulty: str | None = None, size: str | None = None, final: bool | None = None,
         notes: str | None = None, you_choose: bool = False, rounds_asked: int = 0,
         seats: list[dict] | None = None, can_set_players: bool = True,
         game_type: str | None = None) -> dict:
    """See mcp_server.plan_game for the meaning of each argument."""
    ladder = game_type == "ladder"
    categories = [c.strip() for c in (categories or []) if c and c.strip()]
    dupes = sorted({c for c in categories if sum(_norm(c) == _norm(x) for x in categories) > 1})
    categories = list({_norm(c): c for c in reversed(categories)}.values())[::-1]   # first spelling wins
    shape = QUICK if (size or "").lower() in ("quick", "short", "small") else STANDARD
    levels = 10 if shape is QUICK else 15
    want = 1 if ladder else shape["categories"]          # a ladder can mix topics freely; one is enough
    if difficulty and difficulty not in storage.DIFFICULTIES:
        difficulty = None
    known = {"game_type": "ladder" if ladder else "jeopardy", "request": request.strip(), "audience": (audience or "").strip() or None,
             "categories": categories, "difficulty": difficulty,
             **({"levels": levels, "questions": f"{levels * 2} (two for each of the {levels} levels)"} if ladder else
                {"board": f"{shape['categories']} categories x {shape['clues']} clues",
                 "final": True if final is None else bool(final)}),
             "notes": (notes or "").strip() or None}
    recent = _recent_categories()
    repeats = [c for c in categories if _norm(c) in {_norm(r) for r in recent}]
    broad = [c for c in categories if _norm(c) in BROAD]
    out_of_questions = you_choose or rounds_asked >= MAX_ROUNDS

    # seats: [{"color": "red", "name": "Dad", "named": True, "avatar": False}, ...] from the hub
    seats = seats or []
    named = [s for s in seats if s.get("named")]
    seated = ", ".join(f"{s['name']} on {s['color']}" for s in named)
    questions: list[dict] = []
    pitch = "I'll pitch every clue to their ages (easy ones for the youngest)."
    if not known["audience"]:
        if named:
            ask = (f"Who's playing, and how old is each of them, roughly? The buzzers have {seated}: "
                   f"still right? {pitch}")
        else:
            ask = ("Who's playing, and how old is each of them, roughly? And who has which color "
                   f"(red, green, blue, yellow)? {pitch}")
        questions.append({"about": "audience", "ask": ask, "seats": not named})
    else:
        if not has_ages(known["audience"]):
            questions.append({"about": "ages", "ask": f"How old are the players, roughly (for example "
                              f"'kids 5 and 6' or 'ages 8-12 plus parents')? {pitch}"})
        if seats and not named:
            questions.append({"about": "seats", "ask": "Who's on which color (red, green, blue, "
                              "yellow)? I'll put the names on the buzzers and the TV."})
    if ladder and not categories:
        questions.append({"about": "categories", "ask": "What should the questions be about? Name a few "
                          "topics or a theme, or say 'a bit of everything'.", "offer_suggestions": 4})
    elif len(categories) < want:
        need = want - len(categories)
        if categories:
            ask = (f"You've picked {len(categories)} of {want} categories. Want to name the other "
                   f"{need}, or pick from my suggestions?")
        else:
            ask = (f"What should the {want} categories be? Name a few, give me a theme, or pick "
                   "from my suggestions.")
        questions.append({"about": "categories", "ask": ask, "offer_suggestions": need + 2})
    if broad and not ladder:
        c = broad[0]
        questions.append({"about": "angle", "category": c,
                          "ask": f"'{c}' is wide open: any angle you'd like (a favorite era, team, "
                                 "series, part of the world), or keep it general?"})
    if repeats:
        questions.append({"about": "repeats", "categories": repeats,
                          "ask": f"Your library already has {', '.join(repeats)}. New clues on the same "
                                 "topic, or a different category?"})
    if not difficulty and not ladder and not out_of_questions:
        questions.append({"about": "difficulty", "ask": "Easy, medium, hard, or mixed (easy at the "
                          "low values, hard at the top)?"})
    if not known["notes"] and rounds_asked == 0 and not you_choose:
        questions.append({"about": "personal", "ask": "Anything personal to work in (a trip, a pet, "
                          "a favorite show, an inside joke), or anything to stay away from?"})

    must = {"audience", "ages", "categories"}
    blocking = [q for q in questions if q["about"] in must]
    ready = not blocking or out_of_questions

    assumed: dict = {}
    if ready:
        if not known["audience"]:
            assumed["audience"] = "family, mixed ages (easy clues for kids, hard ones for adults)"
        elif not has_ages(known["audience"]):
            assumed["ages"] = "mixed ages (easy clues for the youngest, hard ones for adults)"
        if not difficulty:
            assumed["difficulty"] = "mixed (level 1 is easy for the youngest, the top level hard)" if ladder else "mixed"
        if ladder and not categories:
            assumed["categories"] = "you pick a mix of topics, related to the request"
        elif len(categories) < want:
            assumed["categories"] = (f"you pick the other {want - len(categories)}, related to the "
                                     "request and the categories given, and not in avoid_categories")
    no_pic = [s["name"] for s in named if not s.get("avatar")]
    out: dict = {
        "ready": ready,
        "brief": {**known, "ages_known": has_ages(known["audience"])},
        "seats": seats,
        "assumed": assumed,
        "avoid_categories": recent,
        "duplicates_in_request": dupes,
    }
    set_names = ("When the user says who has which color, call set_players with those names."
                 if can_set_players else
                 "When the user says who has which color, tell them to type the names on the host "
                 "page (Players): this connection can't change them.")
    avatars = ""
    if rounds_asked == 0 or ready:
        avatars = (" Also mention, once and as optional: "
                   + (f"no picture yet for {', '.join(no_pic)}; " if no_pic else "")
                   + "anyone can get a picture for the buzzers and scoreboard (or change theirs) by "
                   "describing it, like 'a dinosaur in a party hat'; draw it as an SVG and call "
                   "set_player_avatar.")
    out["offer_avatars"] = {"without_picture": no_pic,
                            "how": "describe one; you draw an SVG and call set_player_avatar"}
    if ready:
        out["next"] = (f"Write the game now: get_game_format{' with game_type=ladder' if ladder else ''}, then "
                       "save_game with audience and "
                       "difficulty set (load=true if they want to play now). Tell the user the title "
                       f"and {'topics' if ladder else 'categories'}, and mention any assumptions, but never the answers." + avatars)
    else:
        ask = questions[:MAX_QUESTIONS]
        out["ask_user"] = ask
        sug = next((q.get("offer_suggestions") for q in ask if q.get("offer_suggestions")), 0)
        out["next"] = (
            "Ask these in ONE short, friendly message (a numbered list is fine) and wait for the "
            "answer; don't write clues yet."
            + (f" With the categories question, offer {sug} category ideas of your own, related to "
               "what they asked for and the categories they gave (same interests, era or theme), "
               "each with a few words on what it would cover; leave out avoid_categories." if sug else "")
            + f" Then call plan_game again with everything you know and rounds_asked={rounds_asked + 1}."
            " If the user says 'you choose' or 'surprise us', call it with you_choose=true. "
            + set_names + avatars)
    return out
