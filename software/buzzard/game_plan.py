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

from . import storage

MAX_QUESTIONS = 3          # per round: one short message the user can answer at once
MAX_ROUNDS = 2             # after two rounds of questions, fill gaps with sensible defaults
STANDARD = {"categories": 6, "clues": 5}
QUICK = {"categories": 3, "clues": 5}

# One-word topics too broad to write good clues for without an angle.
BROAD = {"science", "history", "sports", "music", "movies", "films", "geography", "animals", "food",
         "books", "literature", "art", "tv", "television", "math", "maths", "nature", "technology",
         "games", "video games", "pop culture", "religion", "space", "cars", "travel", "words"}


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
         seats: list[dict] | None = None, can_set_players: bool = True) -> dict:
    """See mcp_server.plan_game for the meaning of each argument."""
    categories = [c.strip() for c in (categories or []) if c and c.strip()]
    dupes = sorted({c for c in categories if sum(_norm(c) == _norm(x) for x in categories) > 1})
    categories = list({_norm(c): c for c in reversed(categories)}.values())[::-1]   # first spelling wins
    shape = QUICK if (size or "").lower() in ("quick", "short", "small") else STANDARD
    want = shape["categories"]
    if difficulty and difficulty not in storage.DIFFICULTIES:
        difficulty = None
    known = {"request": request.strip(), "audience": (audience or "").strip() or None,
             "categories": categories, "difficulty": difficulty,
             "board": f"{shape['categories']} categories x {shape['clues']} clues",
             "final": True if final is None else bool(final), "notes": (notes or "").strip() or None}
    recent = _recent_categories()
    repeats = [c for c in categories if _norm(c) in {_norm(r) for r in recent}]
    broad = [c for c in categories if _norm(c) in BROAD]
    out_of_questions = you_choose or rounds_asked >= MAX_ROUNDS

    # seats: [{"color": "red", "name": "Dad", "named": True, "avatar": False}, ...] from the hub
    seats = seats or []
    named = [s for s in seats if s.get("named")]
    seated = ", ".join(f"{s['name']} on {s['color']}" for s in named)
    questions: list[dict] = []
    if not known["audience"]:
        if named:
            ask = (f"Who's playing, and roughly how old? The buzzers have {seated}: still right? "
                   "I'll pitch the easy clues to the youngest and the hard ones to the adults.")
        else:
            ask = ("Who's playing, and who has which color (red, green, blue, yellow)? And roughly "
                   "how old? I'll pitch the easy clues to the youngest and the hard ones to the adults.")
        questions.append({"about": "audience", "ask": ask, "seats": not named})
    elif seats and not named:
        questions.append({"about": "seats", "ask": "Who's on which color (red, green, blue, yellow)? "
                          "I'll put the names on the buzzers and the TV."})
    if len(categories) < want:
        need = want - len(categories)
        if categories:
            ask = (f"You've picked {len(categories)} of {want} categories. Want to name the other "
                   f"{need}, or pick from my suggestions?")
        else:
            ask = (f"What should the {want} categories be? Name a few, give me a theme, or pick "
                   "from my suggestions.")
        questions.append({"about": "categories", "ask": ask, "offer_suggestions": need + 2})
    if broad:
        c = broad[0]
        questions.append({"about": "angle", "category": c,
                          "ask": f"'{c}' is wide open: any angle you'd like (a favorite era, team, "
                                 "series, part of the world), or keep it general?"})
    if repeats:
        questions.append({"about": "repeats", "categories": repeats,
                          "ask": f"Your library already has {', '.join(repeats)}. New clues on the same "
                                 "topic, or a different category?"})
    if not difficulty and not out_of_questions:
        questions.append({"about": "difficulty", "ask": "Easy, medium, hard, or mixed (easy at the "
                          "low values, hard at the top)?"})
    if not known["notes"] and rounds_asked == 0 and not you_choose:
        questions.append({"about": "personal", "ask": "Anything personal to work in (a trip, a pet, "
                          "a favorite show, an inside joke), or anything to stay away from?"})

    must = {"audience", "categories"}
    blocking = [q for q in questions if q["about"] in must]
    ready = not blocking or out_of_questions

    assumed: dict = {}
    if ready:
        if not known["audience"]:
            assumed["audience"] = "family, mixed ages (easy clues for kids, hard ones for adults)"
        if not difficulty:
            assumed["difficulty"] = "mixed"
        if len(categories) < want:
            assumed["categories"] = (f"you pick the other {want - len(categories)}, related to the "
                                     "request and the categories given, and not in avoid_categories")
    no_pic = [s["name"] for s in named if not s.get("avatar")]
    out: dict = {
        "ready": ready,
        "brief": known,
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
        out["next"] = ("Write the game now: get_game_format, then save_game with audience and "
                       "difficulty set (load=true if they want to play now). Tell the user the title "
                       "and categories, and mention any assumptions, but never the answers." + avatars)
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
