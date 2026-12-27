"""Saved players (name, usual color, handicap) and game results, in SQLite.

Games stay as JSON files (easy for AI and git); people and history live here.
Only named players are saved: default names like "Red" are skipped.
"""
from __future__ import annotations

import datetime as dt
import sqlite3
import threading
import time

from .engine import COLOR_NAMES
from .storage import data_dir

SCHEMA = """
CREATE TABLE IF NOT EXISTS players (
  name TEXT PRIMARY KEY COLLATE NOCASE,
  color TEXT, handicap_ms INTEGER NOT NULL DEFAULT 0, created REAL);
CREATE TABLE IF NOT EXISTS results (
  id INTEGER PRIMARY KEY, ts REAL, game_type TEXT, game_id TEXT, title TEXT,
  name TEXT COLLATE NOCASE, color TEXT, score INTEGER, won INTEGER);
CREATE TABLE IF NOT EXISTS answers (
  id INTEGER PRIMARY KEY, ts REAL, game_type TEXT, game_id TEXT, name TEXT COLLATE NOCASE,
  category TEXT, value INTEGER, kind TEXT, correct INTEGER);
"""


_setup = threading.Lock()       # web requests run in threads: only one may add missing columns at a time


def _db() -> sqlite3.Connection:
    con = sqlite3.connect(data_dir() / "buzzard.db")
    con.row_factory = sqlite3.Row
    with _setup:
        con.executescript(SCHEMA)
        cols = {r["name"] for r in con.execute("PRAGMA table_info(players)")}
        if "avatar" not in cols:                       # added 2026-12: player pictures (avatars.py)
            con.execute("ALTER TABLE players ADD COLUMN avatar TEXT")
            con.execute("ALTER TABLE players ADD COLUMN avatar_v INTEGER")
        if "age" not in cols:                          # added 2026-12: roughly how old, and when we were told
            con.execute("ALTER TABLE players ADD COLUMN age TEXT")       # "9" or "adult"
            con.execute("ALTER TABLE players ADD COLUMN age_on TEXT")    # YYYY-MM-DD
        cols = {r["name"] for r in con.execute("PRAGMA table_info(results)")}
        if "catch_up" not in cols:                     # added 2026-12: played with the catch-up handicap on
            con.execute("ALTER TABLE results ADD COLUMN catch_up INTEGER NOT NULL DEFAULT 0")
    return con


def set_avatar(name: str, filename: str | None, version: int | None) -> None:
    with _db() as con:
        con.execute("UPDATE players SET avatar = ?, avatar_v = ? WHERE name = ?", (filename, version, name))


def is_real_name(name: str) -> bool:
    return bool(name) and name not in COLOR_NAMES.values()


def get_player(name: str) -> dict | None:
    with _db() as con:
        row = con.execute("SELECT * FROM players WHERE name = ?", (name,)).fetchone()
    return dict(row) if row else None


def save_player(name: str, color: str | None = None, handicap_ms: int | None = None) -> None:
    if not is_real_name(name):
        return
    with _db() as con:
        con.execute("INSERT OR IGNORE INTO players (name, created) VALUES (?, ?)", (name, time.time()))
        if color is not None:
            con.execute("UPDATE players SET color = ? WHERE name = ?", (color, name))
        if handicap_ms is not None:
            con.execute("UPDATE players SET handicap_ms = ? WHERE name = ?", (int(handicap_ms), name))


def check_age(name: str | None, age) -> tuple[str, int | str | None]:
    """A name and an age (1-120, "adult", or None/empty: forget it), tidied, or ValueError."""
    name = " ".join((name or "").split())
    if not is_real_name(name) or len(name) > 24:
        raise ValueError("an age needs the player's real name, 24 characters at most")
    text = "" if age is None else str(age).strip().lower()
    if not text:
        return name, None
    if text == "adult":
        return name, text
    if not (text.isascii() and text.isdigit() and 1 <= int(text) <= 120):
        raise ValueError(f"age must be a whole number from 1 to 120, or 'adult', got {age!r}")
    return name, int(text)


def set_age(name: str, age: int | str | None, today: dt.date | None = None) -> None:
    """Remember roughly how old a player is (None forgets it)."""
    if age is not None:
        save_player(name)
    on = (today or dt.date.today()).isoformat() if age is not None else None
    with _db() as con:
        con.execute("UPDATE players SET age = ?, age_on = ? WHERE name = ?",
                    (None if age is None else str(age), on, name))


def ages(today: dt.date | None = None) -> dict[str, int | str]:
    """{name: age now, or "adult"} for the players whose age is saved. An age goes up by one each
    full year after we were told, so it can lag a real birthday by some months but never run ahead."""
    today = today or dt.date.today()
    with _db() as con:
        rows = con.execute("SELECT name, age, age_on FROM players WHERE age IS NOT NULL ORDER BY name").fetchall()
    out: dict[str, int | str] = {}
    for r in rows:
        if r["age"] == "adult":
            out[r["name"]] = "adult"
            continue
        on = dt.date.fromisoformat(r["age_on"])
        years = today.year - on.year - ((today.month, today.day) < (on.month, on.day))
        out[r["name"]] = int(r["age"]) + max(years, 0)
    return out


def list_players() -> list[dict]:
    with _db() as con:
        return [dict(r) for r in con.execute(
            "SELECT name, color, handicap_ms, avatar IS NOT NULL AS has_avatar FROM players ORDER BY name")]


def record(game_type: str, game_id: str, title: str, rows: list[tuple[str, str, int, bool]],
           ts: float | None = None, replace: bool = False, catch_up: bool = False) -> int:
    """rows: (name, color, score, won). Returns how many rows were saved.
    ts identifies the game's results; replace=True swaps out an earlier save with the same ts and
    game (used when the host fixes a result after the game ended).
    catch_up: the automatic catch-up handicap was on during this game."""
    rows = [r for r in rows if is_real_name(r[0])]
    now = ts if ts is not None else time.time()
    with _db() as con:
        if replace:
            con.execute("DELETE FROM results WHERE ts = ? AND game_id = ?", (now, game_id))
        con.executemany(
            "INSERT INTO results (ts, game_type, game_id, title, name, color, score, won, catch_up) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [(now, game_type, game_id, title, n, c, int(s), int(w), int(catch_up)) for n, c, s, w in rows])
    for n, c, _, _ in rows:
        save_player(n, color=c)
    return len(rows)


def _avatar_url(filename: str | None, version: int | None) -> str | None:
    return f"/avatars/{filename}?v={version or 0}" if filename else None


def record_answers(game_type: str, game_id: str, rows: list[tuple[str, str, int, str, bool]], ts: float) -> None:
    """Every answer given in a finished game (or round), in the order they were given, for the player
    stats. rows: (name, category, value, kind, correct). Replaces an earlier save with the same ts and game."""
    with _db() as con:
        con.execute("DELETE FROM answers WHERE ts = ? AND game_id = ?", (ts, game_id))
        con.executemany(
            "INSERT INTO answers (ts, game_type, game_id, name, category, value, kind, correct) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [(ts, game_type, game_id, n, c, int(v), k, int(ok)) for n, c, v, k, ok in rows if is_real_name(n)])


def leaderboard(game_type: str | None = "jeopardy") -> list[dict]:
    """All-time standings: games played, wins, best score (per game type), and how many of the
    games had the catch-up handicap on. A quiz ladder ranks by best climb, then by wins (climbs to
    the top); other games by wins, then best score."""
    order = "best DESC, wins DESC" if game_type == "ladder" else "wins DESC, best DESC"
    where, args = ("WHERE game_type = ?", (game_type,)) if game_type else ("", ())
    with _db() as con:
        rows = con.execute(
            f"SELECT r.name AS name, COUNT(*) AS games, SUM(r.won) AS wins, MAX(r.score) AS best, "
            f"SUM(r.catch_up) AS catch_up_games, "
            f"p.avatar AS avatar_file, p.avatar_v AS avatar_v "
            f"FROM results r LEFT JOIN players p ON p.name = r.name COLLATE NOCASE {where.replace('game_type', 'r.game_type')} "
            f"GROUP BY r.name COLLATE NOCASE ORDER BY {order}", args).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["avatar"] = _avatar_url(d.pop("avatar_file"), d.pop("avatar_v"))
        out.append(d)
    return out


def last_played() -> dict[str, float]:
    """{game id: when it was last finished} (games with at least one named player)."""
    with _db() as con:
        return {r["game_id"]: r["ts"] for r in con.execute(
            "SELECT game_id, MAX(ts) AS ts FROM results GROUP BY game_id")}


def recent(limit: int = 10) -> list[dict]:
    with _db() as con:
        rows = con.execute(
            "SELECT ts, game_type, title, name, score, won, catch_up FROM results "
            "ORDER BY ts DESC, score DESC LIMIT ?", (limit * 4,)).fetchall()
    return [{**dict(r), "catch_up": bool(r["catch_up"])} for r in rows]


def for_stats() -> tuple[list[dict], list[dict], dict[str, dict]]:
    """What player_stats.py works from: (results, answers in the order given, {name in lower case:
    {name, color, avatar}} of the saved players)."""
    with _db() as con:
        results = [dict(r) for r in con.execute(
            "SELECT ts, game_type, game_id, name, score, won FROM results ORDER BY ts, id")]
        answers = [dict(r) for r in con.execute(
            "SELECT ts, name, category, kind, correct FROM answers ORDER BY ts, id")]
        players = {r["name"].casefold(): {"name": r["name"], "color": r["color"],
                                          "avatar": _avatar_url(r["avatar"], r["avatar_v"])}
                   for r in con.execute("SELECT name, color, avatar, avatar_v FROM players")}
    return results, answers, players
