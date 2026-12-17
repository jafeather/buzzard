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


DIFFICULTIES = ("easy", "medium", "hard", "mixed")


def _norm(text: str) -> str:
    t = re.sub(r"^(what|who|where|when|which)\s+(is|are|was|were)\s+(an?|the)?\s*", "", str(text).lower())
    return re.sub(r"[^a-z0-9 ]+", "", t).strip()


def duplicates(data: dict, game_id: str | None = None) -> list[str]:
    """Warnings (not errors) for clues that repeat: inside the game, or a clue already in another
    saved game (same clue, or same answer with a very similar clue). Archived games count too."""
    from difflib import SequenceMatcher
    out, seen = [], {}
    clues = [(c["name"], q) for c in data["categories"] for q in c["clues"]]
    if data.get("final"):
        clues.append(("Final", data["final"]))
    for cat, q in clues:
        r = _norm(q["response"])
        if r and r in seen:
            out.append(f"{cat} {q.get('value', '')}: same answer as {seen[r]} in this game ({q['response']})")
        seen.setdefault(r, f"{cat} {q.get('value', '')}".strip())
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
    final = data.get("final")
    if final is not None:
        if not isinstance(final, dict) or not all(str(final.get(k, "")).strip()
                                                  for k in ("category", "clue", "response")):
            raise ValueError("'final' needs 'category', 'clue' and 'response'")
        _validate_refs(final, "final")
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
    return game_id


def delete(game_id: str) -> None:
    path, builtin = find(game_id)
    if builtin:
        raise ValueError("built-in games can't be deleted")
    path.unlink()
    set_star(game_id, False) if game_id in stars() else None
