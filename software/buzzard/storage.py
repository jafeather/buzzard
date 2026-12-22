"""Game library: built-in games ship with the code, user/AI games live in the data dir.

Data dir: $BUZZARD_DATA (default ~/.buzzard). On the Pi this is a persistent path
outside the git checkout, so deploys never touch saved games.
"""
from __future__ import annotations

import json
import os
import re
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
    a.add(game_id) if archive else a.discard(game_id)
    _archive_file().write_text(json.dumps(sorted(a)))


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


def read_aloud_problems(data: dict) -> tuple[list[str], list[str]]:
    """Clues that don't work when they're heard. Returns (errors, warnings).

    Error: the clue says a word that sounds like the answer and points at how it sounds
    ("A word that sounds like 'knight' but means after dark" -> night): out loud, the clue just
    says the answer. Warning: a different word that sounds like the answer is in the clue, or the
    clue depends on spelling or letters, which listeners can't see.
    """
    errors, warnings = [], []
    clues = [(c["name"], q) for c in data.get("categories", []) for q in c.get("clues", [])]
    if data.get("final"):
        clues.append((data["final"].get("category", "Final"), data["final"]))
    for cat, q in clues:
        where = f"{cat} {q.get('value', '')}".strip()
        clue = str(q.get("clue", ""))
        heard = {_sound(w): w for w in re.findall(r"[a-z]+", clue.lower()) if len(w) >= 3}
        hit = None
        for alt in _answers(q.get("response", "")):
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


def giveaways(data: dict) -> tuple[list[str], list[str]]:
    """Clues that give their answer away. Returns (errors, warnings).

    Error: every word of the answer (or of one of its alternatives) is in the clue or the category
    name, e.g. "These baggy jeans..." -> "baggy jeans". Warning: the answer's main word is in the
    clue ("This Jurassic sequel..." -> "Jurassic Park"), or alternatives are written into the
    response instead of the note. Also includes read_aloud_problems(): clues that say the answer
    when heard, or only work on screen.
    """
    errors, warnings = [], []
    clues = [(c["name"], q) for c in data.get("categories", []) for q in c.get("clues", [])]
    if data.get("final"):
        clues.append((data["final"].get("category", "Final"), data["final"]))
    for cat, q in clues:
        where = f"{cat} {q.get('value', '')}".strip()
        clue_w, cat_w = set(_words(q.get("clue", ""))), set(_words(cat))
        alts = _answers(q.get("response", ""))
        hit = None
        for alt in alts:
            key = _words(alt)
            if key and all(k in clue_w for k in key):
                hit = (alt, "clue")
                break
            if key and all(k in cat_w for k in key):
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
    return errors + heard_bad, warnings + heard_hints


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
    clues = [(c["name"], q) for c in data["categories"] for q in c["clues"]]
    if data.get("final"):
        clues.append(("Final", data["final"]))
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
        for c in g["categories"]:
            others += [(item["title"], _norm(q["clue"]), _norm(q["response"])) for q in c["clues"]]
        if g.get("final"):
            others.append((item["title"], _norm(g["final"]["clue"]), _norm(g["final"]["response"])))
    for cat, q in clues:
        cl, r = _norm(q["clue"]), _norm(q["response"])
        for title, ocl, orr in others:
            if cl == ocl or (r == orr and SequenceMatcher(None, cl, ocl).ratio() > 0.75):
                out.append(f"{cat} {q.get('value', '')}: \"{q['clue'][:60]}\" is already in \"{title}\"")
                break
    return out


def validate(data: dict) -> None:
    if not isinstance(data, dict) or not str(data.get("title", "")).strip():
        raise ValueError("game needs a title")
    if data.get("difficulty") is not None and data["difficulty"] not in DIFFICULTIES:
        raise ValueError(f"'difficulty' must be one of {', '.join(DIFFICULTIES)}")
    cats = data.get("categories")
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
    """Games for the lists. Archived games only with include_archived (marked archived: true)."""
    starred, hidden, out, seen = stars(), archived(), [], set()
    for d, builtin in ((user_dir(), False), (BUILTIN_DIR, True)):
        for f in sorted(d.glob("*.json")):
            if f.stem in seen:
                continue
            try:
                data = json.loads(f.read_text())
                validate(data)
            except (ValueError, KeyError, AttributeError):
                continue
            seen.add(f.stem)
            if f.stem in hidden and not include_archived:
                continue
            out.append({
                "id": f.stem, "title": data["title"], "builtin": builtin,
                "starred": f.stem in starred,
                "categories": [c["name"] for c in data["categories"]],
                "audience": data.get("audience", ""),
                "made_by": data.get("made_by", ""),
                "difficulty": data.get("difficulty", ""),
                "archived": f.stem in hidden,
                "clues": sum(len(c["clues"]) for c in data["categories"]) + (1 if data.get("final") else 0),
                "has_sources": any(q.get("sources") for c in data["categories"] for q in c["clues"]),
            })
    out.sort(key=lambda g: (not g["starred"], g["title"].lower()))
    return out


def save(data: dict, game_id: str | None = None, overwrite: bool = False) -> str:
    validate(data)
    game_id = _valid_id(game_id) if game_id else slugify(data["title"])
    path = user_dir() / f"{game_id}.json"
    if not overwrite:
        base, n = game_id, 2
        while path.exists() or (BUILTIN_DIR / f"{game_id}.json").exists():
            game_id = f"{base}-{n}"
            path, n = user_dir() / f"{game_id}.json", n + 1
    path.write_text(json.dumps(data, indent=2))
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
    path.unlink()
    set_star(game_id, False) if game_id in stars() else None
    save_catch_up(game_id, None) if game_id in catch_ups() else None
    save_audio_cleared(audio_cleared() - {game_id}) if game_id in audio_cleared() else None
