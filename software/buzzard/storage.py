"""Game library: built-in games ship with the code, user/AI games live in the data dir.

Data dir: $BUZZARD_DATA (default ~/.buzzard). On the Pi this is a persistent path
outside the git checkout, so deploys never touch saved games.
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

BUILTIN_DIR = Path(__file__).parent / "games"


def data_dir() -> Path:
    d = Path(os.environ.get("BUZZARD_DATA", Path.home() / ".buzzard"))
    (d / "games").mkdir(parents=True, exist_ok=True)
    return d


def user_dir() -> Path:
    return data_dir() / "games"


def _stars_file() -> Path:
    return data_dir() / "stars.json"


def stars() -> set[str]:
    try:
        return set(json.loads(_stars_file().read_text()))
    except (FileNotFoundError, ValueError):
        return set()


def set_star(game_id: str, starred: bool) -> None:
    find(game_id)  # raises if unknown
    s = stars()
    if not starred and game_id in s:
        _archive_clock(game_id, time.time())    # no longer kept as a favorite: 48 hours from now
    s.add(game_id) if starred else s.discard(game_id)
    _stars_file().write_text(json.dumps(sorted(s)))


def _archive_file() -> Path:
    return data_dir() / "archived.json"


def archived() -> set[str]:
    try:
        return set(json.loads(_archive_file().read_text()))
    except (FileNotFoundError, ValueError):
        return set()


def set_archived(game_id: str, archive: bool) -> None:
    """Archive (hide from the game lists, keep the file) or restore a game. Built-ins too."""
    find(game_id)  # raises if unknown
    a = archived()
    if not archive and game_id in a:
        _archive_clock(game_id, None)           # restored on purpose: stays until it's played again
    a.add(game_id) if archive else a.discard(game_id)
    _archive_file().write_text(json.dumps(sorted(a)))


# --- played games: marked when they end, archived by themselves 48 hours later -----------------
ARCHIVE_AFTER_S = 48 * 3600


def _played_file() -> Path:
    return data_dir() / "played.json"


def played() -> dict[str, dict]:
    """{game id: {"at": when it was last finished, "clock": when its 48 hours began, or None}}.
    Unix times. No clock: the game was restored, so it isn't archived again until it's replayed."""
    try:
        return json.loads(_played_file().read_text())
    except (FileNotFoundError, ValueError):
        return {}


def _save_played(p: dict[str, dict]) -> None:
    _played_file().write_text(json.dumps(p, indent=1, sort_keys=True))


def mark_played(game_id: str, at: float) -> None:
    """A game was played to the end: mark it, and (re)start its 48 hours."""
    try:
        find(game_id)
    except (ValueError, FileNotFoundError):     # deleted while it was on the TV
        return
    _save_played({**played(), game_id: {"at": at, "clock": at}})


def _archive_clock(game_id: str, start: float | None) -> None:
    p = played()
    if game_id in p:
        p[game_id]["clock"] = start
        _save_played(p)


def import_played(last_played: dict[str, float]) -> None:
    """Once, on the first start with this feature: mark the games already in the history. Their
    48 hours begin now, so an update never empties the list at once."""
    if _played_file().exists():
        return
    out = {}
    for game_id, at in last_played.items():
        try:
            find(game_id)
        except (ValueError, FileNotFoundError):
            continue
        out[game_id] = {"at": at, "clock": time.time()}
    _save_played(out)


def _archives_at(entry: dict | None) -> float | None:
    return entry["clock"] + ARCHIVE_AFTER_S if entry and entry["clock"] is not None else None


def archive_played(keep: str | None = None) -> list[str]:
    """Archive the games whose 48 hours are over, except favorites and `keep` (the game on the TV).
    Returns the ids archived now."""
    now, skip = time.time(), stars() | archived() | {keep}
    due = [i for i, e in played().items()
           if i not in skip and (at := _archives_at(e)) is not None and at <= now]
    if due:
        _archive_file().write_text(json.dumps(sorted(archived() | set(due))))
    return due


def _catch_up_file() -> Path:
    return data_dir() / "catch_up.json"


def catch_ups() -> dict[str, dict]:
    """The catch-up handicap settings of every game that has its own, by game id."""
    try:
        return json.loads(_catch_up_file().read_text())
    except (FileNotFoundError, ValueError):
        return {}


def save_catch_up(game_id: str, conf: dict | None) -> None:
    """Save a game's catch-up handicap settings (None forgets them)."""
    c = catch_ups()
    if conf is None:
        c.pop(game_id, None)
    else:
        c[game_id] = conf
    _catch_up_file().write_text(json.dumps(c, indent=2, sort_keys=True))


def _birthdays_file() -> Path:
    return data_dir() / "birthdays.json"


def birthdays() -> list[dict]:
    """The family's birthdays, [{"name", "date": "MM-DD"}], in calendar order."""
    try:
        return json.loads(_birthdays_file().read_text())
    except (FileNotFoundError, ValueError):
        return []


def save_birthday(name: str, date: str | None) -> None:
    """Save one birthday (None forgets it). One per name, ignoring case."""
    days = [b for b in birthdays() if b["name"].lower() != name.lower()]
    if date:
        days.append({"name": name, "date": date})
    days.sort(key=lambda b: (b["date"], b["name"].lower()))
    _birthdays_file().write_text(json.dumps(days, indent=2))


def _ladder_seen_file() -> Path:
    return data_dir() / "ladder_seen.json"


def ladder_seen(game_id: str | None = None) -> dict:
    """Which quiz ladder questions have been shown, and when: {question key: unix time} for one
    game (all games by id without one)."""
    try:
        every = json.loads(_ladder_seen_file().read_text())
    except (FileNotFoundError, ValueError):
        every = {}
    return every if game_id is None else every.get(game_id, {})


def save_ladder_seen(game_id: str, seen: dict[str, float] | None) -> None:
    every = ladder_seen()
    if seen is None:
        every.pop(game_id, None)
    else:
        every[game_id] = seen
    _ladder_seen_file().write_text(json.dumps(every))


def _matches_file() -> Path:
    return data_dir() / "matches.json"


def _matches() -> dict:
    try:
        return json.loads(_matches_file().read_text())
    except (FileNotFoundError, ValueError):
        return {}


def match_state(match_id: str) -> dict | None:
    """Where an unfinished multi-round game was left, between two rounds (match.Match.after, plus the
    players' names), or None."""
    return _matches().get("states", {}).get(match_id)


def save_match_state(match_id: str, state: dict | None) -> None:
    m = _matches()
    states = {i: s for i, s in m.get("states", {}).items() if i != match_id}
    if state is not None:
        states[match_id] = state
    _matches_file().write_text(json.dumps({**m, "states": states}, indent=1))


def match_on_tv() -> str | None:
    """The unfinished multi-round game that was on the TV, for after a restart."""
    m = _matches()
    return m.get("on_tv") if m.get("on_tv") in m.get("states", {}) else None


def set_match_on_tv(match_id: str | None) -> None:
    m = _matches()
    if m.get("on_tv") != match_id:
        _matches_file().write_text(json.dumps({**m, "on_tv": match_id}, indent=1))


def _audio_cleared_file() -> Path:
    return data_dir() / "audio_cleared.json"


def audio_cleared() -> set[str]:
    """Games whose read-aloud audio the host cleared: not made again until the game is played."""
    try:
        return set(json.loads(_audio_cleared_file().read_text()))
    except (FileNotFoundError, ValueError):
        return set()


def save_audio_cleared(game_ids: set[str]) -> None:
    _audio_cleared_file().write_text(json.dumps(sorted(game_ids)))


def _valid_id(game_id: str) -> str:
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", game_id or ""):
        raise ValueError("game_id must be lowercase letters, digits and dashes")
    return game_id


def slugify(title: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:48]
    return s or "game"


def find(game_id: str) -> tuple[Path, bool]:
    """Returns (path, is_builtin). User games shadow built-ins with the same id."""
    _valid_id(game_id)
    for d, builtin in ((user_dir(), False), (BUILTIN_DIR, True)):
        p = d / f"{game_id}.json"
        if p.exists():
            return p, builtin
    raise FileNotFoundError(f"no game with id {game_id!r}")


_URL = re.compile(r"^https?://[^\s<>\"']{3,500}$")


def _validate_refs(q: dict, where: str) -> None:
    """Optional fact-check material for the host: sources (links), image (URL), note (text)."""
    src = q.get("sources")
    if src is not None:
        if not isinstance(src, list) or len(src) > 6:
            raise ValueError(f"{where}: 'sources' must be a list of up to 6 links")
        for s in src:
            url = s.get("url") if isinstance(s, dict) else s
            if not isinstance(url, str) or not _URL.match(url):
                raise ValueError(f"{where}: each source needs an http(s) 'url' (got {str(url)[:60]!r})")
            if isinstance(s, dict) and len(str(s.get("title", ""))) > 120:
                raise ValueError(f"{where}: source titles must be under 120 characters")
    img = q.get("image")
    if img is not None and (not isinstance(img, str) or not _URL.match(img)):
        raise ValueError(f"{where}: 'image' must be an http(s) URL")
    note = q.get("note")
    if note is not None and (not isinstance(note, str) or len(note) > 600):
        raise ValueError(f"{where}: 'note' must be text under 600 characters")


def _validate_say(q: dict, where: str) -> None:
    """Optional `say`: what to read aloud instead of the clue (pronunciation fixes)."""
    say = q.get("say")
    if say is not None and (not isinstance(say, str) or not say.strip() or len(say) > 500):
        raise ValueError(f"{where}: 'say' must be text under 500 characters (what to read aloud "
                         "instead of the clue, e.g. numbers and symbols spelled out)")


DIFFICULTIES = ("easy", "medium", "hard", "mixed")


def _norm(text: str) -> str:
    t = re.sub(r"^(what|who|where|when|which)\s+(is|are|was|were)\s+(an?|the)?\s*", "", str(text).lower())
    return re.sub(r"[^a-z0-9 ]+", "", t).strip()


# Words too common to say two clues are about the same thing.
_STOP = set("""a an the and or of to in on at by for with from as is are was were be been this that these
those it its it's his her their they them he she you your we our who what where when which why how
not no but than then so if into out up down over under about after before during between also one
two three first last new old many much more most some any all each very only just called known
name named famous often used use made make year years time like""".split())


def _stem(w: str) -> str:
    for suf in ("ies", "es", "s"):
        if len(w) > 4 and w.endswith(suf):
            return w[: -len(suf)] + ("y" if suf == "ies" else "")
    return w


def _terms(text: str) -> list[str]:
    """Content words, lightly stemmed: 'What are floppy disks?' -> ['floppy', 'disk']."""
    return [_stem(w) for w in _norm(text).split() if len(w) > 2 and w not in _STOP]


def _similar(a: dict, b: dict, common: frozenset = frozenset()) -> str | None:
    """Why two clues in one game are too alike (the same answer, nearly the same answer, or one
    clue's answer is what the other is about), or None. common: words found all over this game
    (like "christmas" in a Christmas game), which don't make two clues the same subject."""
    from difflib import SequenceMatcher
    ra, rb = _norm(a["response"]), _norm(b["response"])
    ta, tb = _terms(a["response"]), _terms(b["response"])
    if ra and ra == rb:
        return f"same answer ({b['response']})"
    if ta and tb and (ta == tb or SequenceMatcher(None, " ".join(ta), " ".join(tb)).ratio() >= 0.85):
        return f"nearly the same answer ({a['response']} / {b['response']})"
    for x, y in ((a, b), (b, a)):              # one answer is in the other clue ("floppy disk")
        key = [k for k in _terms(x["response"]) if k not in common]
        if len(key) < 2:                       # one common word ("Earth", "water") is too weak
            continue
        other = set(_terms(y["clue"])) | set(_terms(y["response"]))
        need = key if len(key) <= 2 else key[-2:]   # the answer's last words are usually its core
        if all(k in other for k in need):
            return f"both about \"{' '.join(need)}\""
    ca = (set(_terms(a["clue"])) | set(ta)) - common
    cb = (set(_terms(b["clue"])) | set(tb)) - common
    if len(ca) >= 4 and len(cb) >= 4 and len(ca & cb) / len(ca | cb) >= 0.5:
        return "very similar wording"
    return None


def _words(text: str) -> list[str]:
    """Content words, splitting on hyphens and punctuation: "tattoo-like" -> ["tattoo", "like"]."""
    return [_stem(w) for w in re.findall(r"[a-z0-9]+", str(text).lower()) if w not in _STOP]


def _answers(response: str) -> list[str]:
    """The response and any alternatives written into it: "What are baggy jeans (or JNCO jeans)?"
    -> ["baggy jeans", "JNCO jeans"]."""
    r = re.sub(r"^\s*(what|who|where|when|which)\s+(is|are|was|were)\s+", "", str(response), flags=re.I)
    r = r.strip().rstrip("?").strip()
    parts = re.split(r"\(\s*or\s+|\s+or\s+|\s*/\s*|\)", r, flags=re.I)
    return [p.strip(" ,.") for p in parts if p and p.strip(" ,.")]


# Clues are heard, not just read: the TV (or the host) says them out loud.
_SOUND_CUE = re.compile(r"\b(sounds? (just )?like|sound-?alike|homophones?|pronounced( like| the same)?)\b", re.I)
_SPELLING = re.compile(r"\b(spell(ed|s|ing)?|silent letters?|anagrams?)\b"
                       r"|\b(starts?|begins?|ends?) with the letter\b", re.I)


def _sound(word: str) -> str:
    """A rough sound key, so words that are said the same match: "knight" and "night" -> "nti",
    "phone" and "foan" -> "fno". Silent letters go, spellings of one sound merge, and only the first
    vowel is kept (vowels are spelled too many ways to compare more)."""
    w = re.sub(r"[^a-z]", "", word.lower())
    w = re.sub(r"^(kn|gn|pn)", "n", w)
    w = re.sub(r"^wr", "r", w)
    w = re.sub(r"^wh", "w", w)
    w = re.sub(r"^ps", "s", w)
    w = re.sub(r"^x", "s", w)
    for a, b in (("tch", "ch"), ("sch", "sk"), ("ph", "f"), ("ck", "k"), ("dg", "j"), ("igh", "i"),
                 ("gh", ""), ("mb$", "m"), ("c(?=[eiy])", "s"), ("c", "k"), ("q", "k"), ("x", "ks"),
                 ("z", "s"), ("(?<=[^aeiou])h", ""), ("w(?![aeiou])", ""), ("y(?![aeiou])", "")):
        w = re.sub(a, b, w)
    w = re.sub(r"(.)\1+", r"\1", w)                  # "ll" -> "l"
    first = "a" if w[:1] in ("a", "e", "i", "o", "u") else w[:1]   # a leading vowel still counts
    vowel = re.search(r"[aeiouy]", w[1:])          # the first vowel, so "mouse" and "mice" differ
    return first + re.sub(r"[aeiouy]", "", w[1:]) + (vowel.group() if vowel else "")


MAX_HEARD_WORDS = 30       # the advice is under 25; warn only when a clue is clearly too long


def read_aloud_problems(data: dict) -> tuple[list[str], list[str]]:
    """Clues that don't work when they're heard. Returns (errors, warnings).

    Error: the clue says a word that sounds like the answer and points at how it sounds
    ("A word that sounds like 'knight' but means after dark" -> night): out loud, the clue just
    says the answer. Warning: a different word that sounds like the answer is in the clue, or the
    clue depends on spelling or letters, which listeners can't see.
    """
    errors, warnings = [], []
    for cat, q in entries(data):
        where = f"{cat} {q.get('value', '')}".strip()
        clue = str(q.get("clue", ""))
        heard = {_sound(w): w for w in re.findall(r"[a-z]+", clue.lower()) if len(w) >= 3}
        hit = None
        for alt in q.get("answers") or _answers(q.get("response", "")):
            words = [w for w in re.findall(r"[a-z]+", alt.lower()) if w not in _STOP and len(w) >= 3]
            if words and all(_sound(w) in heard for w in words):
                said = [heard[_sound(w)] for w in words]
                if said != words:                    # the same spelling is giveaways()' job
                    hit = (alt, " ".join(said))
                    break
        if hit and _SOUND_CUE.search(clue):
            errors.append(f"{where}: read aloud, the clue says the answer: \"{hit[1]}\" sounds just like "
                          f"\"{hit[0]}\" (\"{clue[:80]}\"). Clues are heard, not seen: describe the answer "
                          "instead of naming a word that sounds like it")
        elif hit:
            warnings.append(f"{where}: \"{hit[1]}\" in the clue sounds like the answer \"{hit[0]}\", so "
                            "hearing the clue gives it away")
        elif _SPELLING.search(clue) or _SOUND_CUE.search(clue):
            warnings.append(f"{where}: the clue depends on spelling or how a word looks (\"{clue[:80]}\"), "
                            "which doesn't work read aloud. Rewrite it so it makes sense heard once")
    return errors, warnings


def game_type(data: dict) -> str:
    """"jeopardy" (also for files from before there were other types), "ladder", or "match": a
    multi-round game, which points at boards (match.py)."""
    return data.get("game_type") or "jeopardy"


def entries(data: dict) -> list[tuple[str, dict]]:
    """Every clue or question as (category, {clue, response, ...}), whatever the game type, for the
    checks below. A ladder's "answers" is its exact answer: "1/2" isn't two alternatives."""
    if game_type(data) == "ladder":
        return [(f"Level {q['level']}", {"clue": str(q["question"]), "response": str(q["correct"]),
                                         "answers": [str(q["correct"])]}) for q in data["questions"]]
    clues = [(c["name"], q) for c in data.get("categories", []) for q in c.get("clues", [])]
    if data.get("final"):
        clues.append((data["final"].get("category", "Final"), data["final"]))
    return clues


def giveaways(data: dict) -> tuple[list[str], list[str]]:
    """Clues that give their answer away. Returns (errors, warnings).

    Error: every word of the answer (or of one of its alternatives) is in the clue or the category
    name, e.g. "These baggy jeans..." -> "baggy jeans". Warning: the answer's main word is in the
    clue ("This Jurassic sequel..." -> "Jurassic Park"), or alternatives are written into the
    response instead of the note. Also includes read_aloud_problems(): clues that say the answer
    when heard, or only work on screen.
    """
    errors, warnings = [], []
    for cat, q in entries(data):
        where = f"{cat} {q.get('value', '')}".strip()
        clue_w, cat_w = set(_words(q.get("clue", ""))), set(_words(cat))
        alts = q.get("answers") or _answers(q.get("response", ""))
        hit = None
        for alt in alts:
            key = _words(alt)
            if key and all(k in clue_w for k in key):
                hit = (alt, "clue")
                break
            if key and "answers" not in q and all(k in cat_w for k in key):
                hit = (alt, "category name")
                break
        if hit:
            errors.append(f"{where}: the answer \"{hit[0]}\" is in the {hit[1]} (\"{q.get('clue', '')[:80]}\"). "
                          "Rewrite the clue so it describes the answer without using its words")
            continue
        for alt in alts:
            key = _words(alt)
            main = max(key, key=len) if len(key) >= 2 else None
            if main and len(main) >= 4 and main in clue_w:
                warnings.append(f"{where}: the clue uses \"{main}\" from the answer \"{alt}\", which "
                                "gives most of it away")
                break
        if len(alts) > 1:
            warnings.append(f"{where}: the response lists alternatives (\"{q.get('response', '')}\"). Give one "
                            "response, and put other answers to accept in the note (\"Accept ...\")")
    heard_bad, heard_hints = read_aloud_problems(data)
    if game_type(data) == "ladder":
        warnings += _longest_answer(data)
    warnings += _hard_to_play(data)
    return errors + heard_bad, warnings + heard_hints


def _hard_to_play(data: dict) -> list[str]:
    """Clues that are true and fair in writing but play badly: the answer is just a year, or the
    clue is too long to take in by ear."""
    out = []
    for cat, q in entries(data):
        where = f"{cat} {q.get('value', '')}".strip()
        clue = str(q.get("clue", ""))
        answer = " ".join(_answers(q.get("response", ""))).strip(" .?!")
        if re.fullmatch(r"(in )?(1\d{3}|20\d{2})", answer, re.I):
            out.append(f"{where}: the answer is just a year (\"{answer}\"). Players know it or they don't, and "
                       "near misses feel unfair. Put the year in the clue and ask for the event, person or place")
        if len(clue.split()) > MAX_HEARD_WORDS:
            out.append(f"{where}: the clue is {len(clue.split())} words long (\"{clue[:80]}\"), too much to take in "
                       "by ear. Cut it to under 25 words")
    return out


def _longest_answer(data: dict) -> list[str]:
    """Quiz ladder: when the right answer is usually the longest one, players learn to pick it."""
    qs = data["questions"]
    n = sum(len(str(q["correct"])) > max(len(str(w)) for w in q["wrong"]) for q in qs)
    if len(qs) < 6 or n * 2 <= len(qs):
        return []
    return [f"the right answer is the longest one in {n} of {len(qs)} questions, which gives it away. "
            "Make the wrong answers as long and as detailed as the right ones"]


def problems(data: dict, game_id: str | None = None) -> list[str]:
    """Everything wrong with one saved game, worst first: give-aways, then hints and repeats."""
    bad, hints = giveaways(data)
    return bad + hints + duplicates(data, game_id, library=False)


def duplicates(data: dict, game_id: str | None = None, library: bool = True) -> list[str]:
    """Warnings (not errors) for clues that repeat: inside the game (same or nearly the same answer,
    the same subject, very similar wording), or a clue already in another saved game (same clue, or
    same answer with a very similar clue). Archived games count too."""
    from difflib import SequenceMatcher
    out = []
    clues = entries(data)
    where = lambda cat, q: f"{cat} {q.get('value', '')}".strip()
    from collections import Counter
    df = Counter(t for _, q in clues for t in set(_terms(q["clue"])) | set(_terms(q["response"])))
    common = frozenset(t for t, n in df.items() if n >= max(4, len(clues) // 5))
    for i, (cat, q) in enumerate(clues):
        for cat2, q2 in clues[:i]:
            why = _similar(q2, q, common)
            if why:
                out.append(f"{where(cat, q)} and {where(cat2, q2)} in this game are too alike: {why}. "
                           "Change one so the board doesn't ask the same thing twice")
                break
    if not library:                             # just this game's own repeats
        return out
    others = []
    for item in list_all(include_archived=True):
        if item["id"] == game_id:
            continue
        try:
            g = load(item["id"])
        except (ValueError, FileNotFoundError):
            continue
        others += [(item["title"], _norm(q["clue"]), _norm(q["response"])) for _, q in entries(g)]
    for cat, q in clues:
        cl, r = _norm(q["clue"]), _norm(q["response"])
        for title, ocl, orr in others:
            if cl == ocl or (r == orr and SequenceMatcher(None, cl, ocl).ratio() > 0.75):
                out.append(f"{where(cat, q)}: \"{q['clue'][:60]}\" is already in \"{title}\"")
                break
    return out


GAME_TYPES = ("jeopardy", "ladder", "match")
MAX_QUESTION, MAX_CHOICE = 140, 40          # what fits on the TV, readable from the couch
# Answers that only make sense in a fixed order: the hub shuffles them every time.
_ORDER_BOUND = re.compile(r"\b(all|none|both|neither|either|any) of (the )?(above|below|these|those)\b"
                          r"|^(both |neither |either )?[a-d]\)? ?(and|or|nor|&|,) ?[a-d]\)?$"
                          r"|\b(answers?|options?|choices?) [a-d]\b", re.I)


def _validate_ladder(data: dict) -> None:
    levels = data.get("levels", 15)
    if levels not in (10, 15) or isinstance(levels, bool):
        raise ValueError("'levels' must be 15 or 10")
    qs = data.get("questions")
    if not isinstance(qs, list) or not qs:
        raise ValueError("a ladder game needs 'questions': a list with at least one for every level")
    if len(qs) > 150:
        raise ValueError("a ladder game can have at most 150 questions")
    have = set()
    for i, q in enumerate(qs):
        where = f"question {i + 1}"
        if not isinstance(q, dict):
            raise ValueError(f"{where}: must be an object with level, question, correct and wrong")
        lv = q.get("level")
        if not isinstance(lv, int) or isinstance(lv, bool) or not 1 <= lv <= levels:
            raise ValueError(f"{where}: 'level' must be a whole number from 1 to {levels}")
        where = f"question {i + 1} (level {lv})"
        text = q.get("question")
        if not isinstance(text, str) or not text.strip():
            raise ValueError(f"{where}: needs 'question'")
        if len(text) > MAX_QUESTION:
            raise ValueError(f"{where}: the question is {len(text)} characters; at most {MAX_QUESTION} fit on the TV")
        wrong = q.get("wrong")
        if not isinstance(wrong, list) or len(wrong) != 3:
            raise ValueError(f"{where}: 'wrong' must be exactly three wrong answers")
        answers = [q.get("correct"), *wrong]
        for a in answers:
            if isinstance(a, bool) or not isinstance(a, (str, int, float)) or not str(a).strip():
                raise ValueError(f"{where}: needs 'correct' and three 'wrong' answers, all text")
            if len(str(a)) > MAX_CHOICE:
                raise ValueError(f"{where}: the answer {str(a)[:50]!r} is too long; at most {MAX_CHOICE} characters")
            if _ORDER_BOUND.search(str(a).strip()):
                raise ValueError(f"{where}: {str(a)!r} depends on the order of the answers, and the hub "
                                 "shuffles them. Use four answers that stand on their own")
        if len({" ".join(str(a).lower().split()) for a in answers}) < 4:
            raise ValueError(f"{where}: two of the four answers are the same")
        _validate_refs(q, where)
        _validate_say(q, where)
        have.add(lv)
    missing = [str(n) for n in range(1, levels + 1) if n not in have]
    if missing:
        raise ValueError(f"no question for level {', '.join(missing)}: every level from 1 to {levels} needs one")
    texts = [" ".join(q["question"].lower().split()) for q in qs]
    twice = next((t for t in texts if texts.count(t) > 1), None)
    if twice:
        raise ValueError(f"the same question is in the game twice: {twice[:80]!r}")


def _validate_match(data: dict) -> None:
    from .match import FINALS
    rounds = data.get("rounds")
    if not isinstance(rounds, list) or len(rounds) < 2:
        raise ValueError("a multi-round game needs 'rounds': at least 2 saved boards")
    for i, r in enumerate(rounds):
        if not isinstance(r, dict) or not isinstance(r.get("game_id"), str):
            raise ValueError(f"round {i + 1}: needs 'game_id', the id of a saved board")
        _valid_id(r["game_id"])
        if r.get("host") is not None and (not isinstance(r["host"], str) or len(r["host"]) > 20):
            raise ValueError(f"round {i + 1}: 'host' must be a name of at most 20 characters or a button color")
    ids = [r["game_id"] for r in rounds]
    if len(set(ids)) < len(ids):
        raise ValueError("the same board is in there twice: every round needs its own, or people know the answers")
    if data.get("finals", "each") not in FINALS:
        raise ValueError(f"'finals' must be one of {', '.join(FINALS)}")


def _check_boards(data: dict) -> None:
    """Every round's board has to be in the library, and be a board. The most rounds is checked here,
    on saving only, so a longer game saved under an earlier limit can still be played."""
    from .match import MAX_ROUNDS
    if len(data["rounds"]) > MAX_ROUNDS:
        raise ValueError(f"a multi-round game has 2 to {MAX_ROUNDS} rounds, not {len(data['rounds'])}")
    for i, r in enumerate(data["rounds"]):
        try:
            board = json.loads(find(r["game_id"])[0].read_text())
        except FileNotFoundError:
            raise ValueError(f"round {i + 1}: there's no saved game {r['game_id']!r}. Save its board first")
        if game_type(board) != "jeopardy":
            raise ValueError(f"round {i + 1}: {r['game_id']!r} isn't a board of clues. A multi-round game is "
                             "made of Jeopardy-style boards")


def validate(data: dict) -> None:
    if not isinstance(data, dict) or not str(data.get("title", "")).strip():
        raise ValueError("game needs a title")
    if data.get("difficulty") is not None and data["difficulty"] not in DIFFICULTIES:
        raise ValueError(f"'difficulty' must be one of {', '.join(DIFFICULTIES)}")
    if game_type(data) not in GAME_TYPES:
        raise ValueError(f"'game_type' must be one of {', '.join(GAME_TYPES)}")
    if game_type(data) == "ladder":
        return _validate_ladder(data)
    if game_type(data) == "match":
        return _validate_match(data)
    cats = data.get("categories")
    if not cats and data.get("questions"):
        raise ValueError("this has 'questions' instead of 'categories': for a Quiz Ladder, add "
                         "\"game_type\": \"ladder\" (see get_game_format with game_type=\"ladder\")")
    if not isinstance(cats, list) or not 1 <= len(cats) <= 6:
        raise ValueError("game needs 1 to 6 categories")
    for c in cats:
        if not str(c.get("name", "")).strip():
            raise ValueError("every category needs a name")
        clues = c.get("clues")
        if not isinstance(clues, list) or not 1 <= len(clues) <= 10:
            raise ValueError(f"category {c['name']!r} needs 1 to 10 clues")
        for i, q in enumerate(clues):
            if not str(q.get("clue", "")).strip() or not str(q.get("response", "")).strip():
                raise ValueError(f"{c['name']!r} clue {i + 1}: needs 'clue' and 'response'")
            try:
                if int(q.get("value", 0)) <= 0:
                    raise ValueError
            except (TypeError, ValueError):
                raise ValueError(f"{c['name']!r} clue {i + 1}: 'value' must be a positive number")
            _validate_refs(q, f"{c['name']!r} clue {i + 1}")
            _validate_say(q, f"{c['name']!r} clue {i + 1}")
    final = data.get("final")
    if final is not None:
        if not isinstance(final, dict) or not all(str(final.get(k, "")).strip()
                                                  for k in ("category", "clue", "response")):
            raise ValueError("'final' needs 'category', 'clue' and 'response'")
        _validate_refs(final, "final")
        _validate_say(final, "final")
    dd = data.get("daily_doubles", 1)
    if not isinstance(dd, int) or not 0 <= dd <= 3:
        raise ValueError("'daily_doubles' must be 0 to 3")


def load_settings() -> dict:
    try:
        return json.loads((data_dir() / "settings.json").read_text())
    except (FileNotFoundError, ValueError):
        return {}


def save_settings(settings: dict) -> None:
    (data_dir() / "settings.json").write_text(json.dumps(settings, indent=2))


def load(game_id: str) -> dict:
    path, _ = find(game_id)
    data = json.loads(path.read_text())
    validate(data)
    return data


def list_all(include_archived: bool = False) -> list[dict]:
    """Games for the lists. Archived games only with include_archived (marked archived: true).
    played_at: when it was last finished; archives_at: when it goes to the archive by itself."""
    starred, hidden, done, out, seen = stars(), archived(), played(), [], set()
    boards, matches, waiting = {}, {}, _matches().get("states", {})
    for d, builtin in ((user_dir(), False), (BUILTIN_DIR, True)):
        for f in sorted(d.glob("*.json")):
            if f.stem in seen:
                continue
            try:
                data = json.loads(f.read_text())
                validate(data)
            except (ValueError, KeyError, AttributeError, TypeError):
                continue
            ladder, match = game_type(data) == "ladder", game_type(data) == "match"
            seen.add(f.stem)
            if match:
                matches[f.stem] = data["rounds"]
            else:
                boards[f.stem] = (data["title"], len(entries(data)))
            if f.stem in hidden and not include_archived:
                continue
            out.append({
                "id": f.stem, "title": data["title"], "builtin": builtin,
                "starred": f.stem in starred,
                "game_type": game_type(data),
                "categories": [] if ladder or match else [c["name"] for c in data["categories"]],
                **({"levels": data.get("levels", 15)} if ladder else {}),
                "audience": data.get("audience", ""),
                "made_by": data.get("made_by", ""),
                "difficulty": data.get("difficulty", ""),
                "archived": f.stem in hidden,
                "played_at": done.get(f.stem, {}).get("at"),
                "archives_at": None if f.stem in hidden | starred else _archives_at(done.get(f.stem)),
                "clues": len(entries(data)),
                "has_sources": any(q.get("sources") for q in data["questions"]) if ladder else
                any(q.get("sources") for c in data.get("categories", []) for q in c["clues"]),
            })
    for g in out:
        if g["id"] in matches:                  # its boards may come after it in the folder
            found = [boards.get(r["game_id"]) for r in matches[g["id"]]]
            g["clues"] = sum(b[1] for b in found if b)
            g["rounds"] = [{"game_id": r["game_id"], "host": r.get("host") or "",
                            "title": b[0] if b else None} for r, b in zip(matches[g["id"]], found)]
            # the round it goes on with, when it was left between two rounds
            g["next_round"] = waiting[g["id"]]["round"] + 1 if g["id"] in waiting else None
    out.sort(key=lambda g: (not g["starred"], g["title"].lower()))
    return out


def save(data: dict, game_id: str | None = None, overwrite: bool = False) -> str:
    validate(data)
    if game_type(data) == "match":
        _check_boards(data)
    game_id = _valid_id(game_id) if game_id else slugify(data["title"])
    path = user_dir() / f"{game_id}.json"
    if not overwrite:
        base, n = game_id, 2
        while path.exists() or (BUILTIN_DIR / f"{game_id}.json").exists():
            game_id = f"{base}-{n}"
            path, n = user_dir() / f"{game_id}.json", n + 1
    path.write_text(json.dumps(data, indent=2))
    if game_id in _matches().get("states", {}):  # its rounds may have changed: start over
        save_match_state(game_id, None)
    for fn in list(_on_save):
        try:
            fn(game_id)
        except Exception:                       # noqa: BLE001 - a listener never stops a save
            pass
    return game_id


# Called with the game id after every save (MCP save_game, the host page's import, edits).
# The read-aloud queue (tts.py) listens here.
_on_save: list = []


def on_save(fn) -> None:
    _on_save.append(fn)


def delete(game_id: str) -> None:
    path, builtin = find(game_id)
    if builtin:
        raise ValueError("built-in games can't be deleted")
    for g in list_all(include_archived=True):
        if any(r["game_id"] == game_id for r in g.get("rounds", [])):
            raise ValueError(f"it's a round of {g['title']!r}: delete that multi-round game first")
    path.unlink()
    if game_id in stars() | archived() | set(played()):     # a later game may get the same id
        _stars_file().write_text(json.dumps(sorted(stars() - {game_id})))
        _archive_file().write_text(json.dumps(sorted(archived() - {game_id})))
        _save_played({i: e for i, e in played().items() if i != game_id})
    save_catch_up(game_id, None) if game_id in catch_ups() else None
    save_match_state(game_id, None) if match_state(game_id) else None
    save_ladder_seen(game_id, None) if game_id in ladder_seen() else None
    save_audio_cleared(audio_cleared() - {game_id}) if game_id in audio_cleared() else None
