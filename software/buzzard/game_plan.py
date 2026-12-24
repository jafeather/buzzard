"""Planning a new game with the user before writing it (MCP tool plan_game).

"I want to play a new Buzzard game" should be all anyone has to say. plan_game turns that into a
guided conversation, one easy question at a time: which kind of game, who's playing and how old,
pictures, what they're into, the category lineup, and a last check. It takes what the assistant has
learned so far plus the steps already asked, and returns the next question. What the user already
said is never asked again, and a request with enough detail skips straight to writing. When it says
ready, the assistant writes the game (get_game_format, then save_game).

The tool never writes clues or suggests categories itself: the assistant does, from the user's
words. This keeps the hub's part deterministic and testable. The conversation stays in the
assistant's app; nothing here is stored.
"""
from __future__ import annotations

import json
import re

from . import storage

# The conversation, in order. Each step is one short message to the user, asked at most once, and
# skipped when the answer is already known. `asked` (sent back by the assistant) says which are done.
STEPS = ("game", "players", "ages", "seats", "pictures", "topics", "angle", "lineup", "finish")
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


def _angle(categories: list[str]) -> dict | None:
    """The question that narrows the first topic too broad to write good clues for, if any."""
    broad = [c for c in categories if _norm(c) in BROAD]
    if not broad:
        return None
    return {"about": "angle", "category": broad[0],
            "ask": f"'{broad[0]}' is wide open. Which part of it do you like most (a favorite era, team, "
                   "series, part of the world)?",
            "how": "Give 3 or 4 narrower ideas of your own to pick from, right for the players' ages. "
                   "Then replace the broad topic in categories with what they pick; if they'd rather "
                   "keep it general, leave it."}


def plan(request: str = "", audience: str | None = None, categories: list[str] | None = None,
         difficulty: str | None = None, size: str | None = None, final: bool | None = None,
         notes: str | None = None, you_choose: bool = False, asked: list[str] | None = None,
         seats: list[dict] | None = None, can_set_players: bool = True,
         game_type: str | None = None, regulars: list[str] | None = None) -> dict:
    """See mcp_server.plan_game for the meaning of each argument. seats and regulars (saved players'
    names) come from the hub."""
    done = {a.strip().lower() for a in asked or []} & set(STEPS)
    ladder = game_type == "ladder"
    categories = [c.strip() for c in (categories or []) if c and c.strip()]
    dupes = sorted({c for c in categories if sum(_norm(c) == _norm(x) for x in categories) > 1})
    categories = list({_norm(c): c for c in reversed(categories)}.values())[::-1]   # first spelling wins
    shape = QUICK if (size or "").lower() in ("quick", "short", "small") else STANDARD
    levels = 10 if shape is QUICK else 15
    want = 1 if ladder else shape["categories"]          # a ladder can mix topics freely; one is enough
    if difficulty and difficulty not in storage.DIFFICULTIES:
        difficulty = None
    audience = (audience or "").strip() or None
    notes = (notes or "").strip() or None
    known = {"game_type": "ladder" if ladder else "jeopardy", "request": request.strip(), "audience": audience,
             "categories": categories, "difficulty": difficulty,
             **({"levels": levels, "questions": f"{levels * 2} (two for each of the {levels} levels)"} if ladder else
                {"board": f"{shape['categories']} categories x {shape['clues']} clues",
                 "final": True if final is None else bool(final)}),
             "notes": notes}
    recent = _recent_categories()
    repeats = [c for c in categories if _norm(c) in {_norm(r) for r in recent}]
    ages_known = has_ages(audience)

    # seats: [{"color": "red", "name": "Dad", "named": True, "avatar": False}, ...] from the hub
    seats = seats or []
    named = [s for s in seats if s.get("named")]
    no_pic = [s["name"] for s in named if not s.get("avatar")]
    seated = ", ".join(f"{s['name']} on {s['color']}" for s in named)
    set_names = ("Save the names with set_players before you call plan_game again."
                 if can_set_players else
                 "Tell them to type the names on the host page (Players): this connection can't change them.")
    colors = "red, green, blue, yellow"

    # The essentials came with the request (or have been asked): no guided extras, just what's missing.
    detailed = (bool(audience) and (ages_known or "ages" in done) and len(categories) >= want
                and done <= {"ages", "angle", "lineup"})

    todo: list[dict] = []           # the steps still to ask, in order; only the first is asked now

    def step(about: str, ask: str, how: str = "", **extra) -> None:
        if about not in done:
            todo.append({"about": about, "ask": ask, **extra, **({"how": how} if how else {})})

    if not (game_type or size or audience or categories):
        step("game", "What kind of game: the full board (6 categories, everyone buzzes in), a quick board "
             "(3 categories), or a Quiz Ladder (one player at a time, multiple choice, going for the top)?",
             "Pass game_type and size from the answer.",
             options=["Full board", "Quick board", "Quiz Ladder"])
    if not audience:
        if named:
            ask = f"Who's playing? The buzzers have {seated}: same again? And roughly how old is everyone?"
        else:
            ask = f"Who's playing, roughly how old are they, and who wants which color ({colors})?"
            if regulars:
                ask += f" I remember {', '.join(regulars)}."
        step("players", ask, "Pass who's playing with their ages as audience. If the names or colors "
             f"change: {set_names}", seats=not named)
    # Asked by itself when the ages are missing from what they said about the players.
    if not ages_known:
        step("ages", "Roughly how old are the players (for example 'kids 5 and 6' or 'ages 8-12 plus "
             "parents')? I'll pitch the questions to match.", "Add the ages to audience.")
    if not detailed:
        if seats and not named and "players" not in done and audience:
            step("seats", f"Who's on which color ({colors})? The names go on the buzzers and the TV.", set_names)
        if no_pic:
            step("pictures", f"Want a picture on the TV for {', '.join(no_pic)}? Describe one, like 'a dinosaur "
                 "in a party hat', and I'll draw it. Or skip this.",
                 "Draw each one they describe as an SVG and call set_player_avatar with it, then go on. "
                 "Skipping is fine: don't bring it up again.")
    if not categories:
        step("topics", "What is everyone into right now? Shows, hobbies, places, school subjects, anything. "
             "Or say 'surprise us'.",
             "Offer 4 ideas of your own to spark theirs, right for their ages and not in "
             "avoid_categories. Pass the topics they name as categories.", offer_suggestions=4)
    if not ladder and (angle := _angle(categories)):
        step(**angle)
    if not ladder and (len(categories) < want or (repeats and not detailed)):
        need = max(want - len(categories), 0)
        if need:
            how = (f"Show a numbered lineup of {want} short, specific categories: the ones they chose, plus "
                   f"{need} of your own related to what they said (same interests, era or theme) and not in "
                   "avoid_categories, each with a few words on what it covers. Add 2 spares to swap in. "
                   "Pass the ones they agree to as categories.")
        else:
            how = "Show the categories as a numbered list. Pass the ones they agree to as categories."
        if repeats:
            how += (f" Mention that the library already has {', '.join(repeats)}: new clues on the same "
                    "topic, or something else?")
        step("lineup", "Here's a lineup. Happy with it, or swap any?", how,
             offer_suggestions=need + 2 if need else 0, repeats=repeats)
    if not detailed and not (difficulty and notes):
        asks = []
        if not difficulty:
            asks.append("How hard should it be: easy, medium, hard, or a mix that gets harder as it goes?")
        if not notes:
            asks.append("Anything personal to work in (a pet, a trip, an inside joke) or to stay away from?")
        step("finish", "Last one! " + " ".join(asks) + " Or just say 'go' and I'll write it.",
             "Pass difficulty and notes from the answer. 'Go' means write it now.",
             **({} if difficulty else {"options": ["Easy", "Medium", "Hard", "Mixed", "Go"]}))

    ready = you_choose or not todo
    assumed: dict = {}
    if ready:
        if not audience:
            assumed["audience"] = "family, mixed ages (easy clues for kids, hard ones for adults)"
        elif not ages_known:
            assumed["ages"] = "mixed ages (easy clues for the youngest, hard ones for adults)"
        if not difficulty:
            assumed["difficulty"] = "mixed (level 1 is easy for the youngest, the top level hard)" if ladder else "mixed"
        if ladder and not categories:
            assumed["categories"] = "you pick a mix of topics, related to the request"
        elif len(categories) < want:
            assumed["categories"] = (f"you pick the other {want - len(categories)}, related to the "
                                     "request and the categories given, and not in avoid_categories")
    out: dict = {
        "ready": ready,
        "brief": {**known, "ages_known": ages_known},
        "seats": seats,
        "assumed": assumed,
        "avoid_categories": recent,
        "duplicates_in_request": dupes,
    }
    if ready:
        avatars = ""
        if "pictures" not in done:
            avatars = (" Mention once, as optional: "
                       + (f"no picture yet for {', '.join(no_pic)}; " if no_pic else "")
                       + "anyone can get a picture for the TV by describing it; draw it as an SVG and call "
                       "set_player_avatar.")
        out["next"] = (f"Write the game now: get_game_format{' with game_type=ladder' if ladder else ''}, then "
                       "save_game with audience and "
                       "difficulty set (load=true if they want to play now). Tell the user the title "
                       f"and {'topics' if ladder else 'categories'}, and mention any assumptions, but never the answers."
                       + (f" The library already has {', '.join(repeats)}: write new clues there." if repeats else "")
                       + avatars)
    else:
        now = todo[0]
        after = [s for s in STEPS if s in done or s == now["about"]]
        out["ask_user"] = [now]
        out["still_to_come"] = [q["about"] for q in todo[1:]]
        out["next"] = (
            "Ask the user only this one question, in a short, friendly message in your own words, following "
            "its 'how'. React to what they just told you first, don't mention later steps or tools, and if your app can "
            "show choices to tap, use it for 'options' and your suggestions. Wait for the answer; don't write "
            f"clues yet. Then call plan_game again with everything you know so far and asked={json.dumps(after)}. "
            "If they skip a question, or leave that one to you, just go on: leave it blank and keep it in "
            "asked. If they answer more than you asked, pass that too. If they're done with questions ('just "
            "make it'), call it with you_choose=true.")
    return out
