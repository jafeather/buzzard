"""All-time stats per player: games, right and wrong answers, streaks, and what they're best at.

Worked out from the history (history.py) each time, over every kind of game. Games and wins go back to
the first game; answers were only saved from 2026-12 on, and count once their game (or round) is over.
"""
from __future__ import annotations

from . import history
from .engine import COLOR_NAMES, COLORS

MIN_ANSWERS = 2         # in a category, before it says anything about a player
MAX_CATEGORIES = 6
TV_PLAYERS = 6          # rows that fit on the TV
_HEX = {name: COLORS[p] for p, name in COLOR_NAMES.items()}


def _streaks(results: list[bool]) -> tuple[int, int]:
    """(right answers in a row up to now, the longest run ever)."""
    now = best = 0
    for ok in results:
        now = now + 1 if ok else 0
        best = max(best, now)
    return now, best


def _best_at(answers: list[dict]) -> list[dict]:
    """The categories answered mostly right, the clearest case first. There's no list of the worst ones
    on purpose: it's discouraging. The same name in two games is one
    category, whatever its capitals. More answers count for more: 5 of 5 comes before 2 of 2."""
    found: dict[str, dict] = {}
    for a in answers:
        name = " ".join(a["category"].split())
        c = found.setdefault(name.casefold(), {"name": name, "right": 0, "wrong": 0})
        c["name"] = name                        # as it was written last
        c["right" if a["correct"] else "wrong"] += 1

    good = [c for c in found.values() if c["right"] + c["wrong"] >= MIN_ANSWERS and c["right"] > c["wrong"]]
    good.sort(key=lambda c: (-(c["right"] + 1) / (c["right"] + c["wrong"] + 2), c["name"].casefold()))
    return good[:MAX_CATEGORIES]


def everyone() -> dict:
    """{games, by_type, answers, answers_since, players}: the players with the most wins first."""
    results, answers, saved = history.for_stats()
    people: dict[str, dict] = {}

    def person(name: str) -> dict:
        return people.setdefault(name.casefold(), {"name": name, "results": [], "answers": []})
    for r in results:
        person(r["name"])["results"].append(r)
    for a in answers:
        person(a["name"])["answers"].append(a)

    players = []
    for key, who in people.items():
        rows, given, info = who["results"], who["answers"], saved.get(key, {})
        right = sum(a["correct"] for a in given)
        streak, best_streak = _streaks([bool(a["correct"]) for a in given])
        best: dict[str, int] = {}
        for r in rows:
            best[r["game_type"]] = max(r["score"], best.get(r["game_type"], r["score"]))

        def tally(kind: str) -> dict:
            hits = [a["correct"] for a in given if a["kind"] == kind]
            return {"right": sum(hits), "wrong": len(hits) - sum(hits)}
        players.append({
            "name": info.get("name") or who["name"], "color": _HEX.get(info.get("color"), "#e5dcf7"),
            "avatar": info.get("avatar"),
            "games": len(rows), "wins": sum(r["won"] for r in rows), "best": best,
            "last_played": max((x["ts"] for x in (*rows, *given)), default=None),
            "right": right, "wrong": len(given) - right,
            "percent": round(100 * right / len(given)) if given else None,
            "streak": streak, "best_streak": best_streak,
            "daily_doubles": tally("daily_double"), "finals": tally("final"),
            "best_at": _best_at(given)})
    players.sort(key=lambda p: (-p["wins"], -(p["percent"] or 0), -p["games"], p["name"].casefold()))

    games = {(r["ts"], r["game_id"]): r["game_type"] for r in results}
    types = list(games.values())
    return {"games": len(games), "by_type": {t: types.count(t) for t in sorted(set(types))},
            "answers": len(answers), "answers_since": min((a["ts"] for a in answers), default=None),
            "players": players}


def find(name: str) -> dict:
    """One player's stats, by name."""
    want = " ".join(str(name).split()).casefold()
    players = everyone()["players"]
    for p in players:
        if p["name"].casefold() == want:
            return p
    raise ValueError(f"no stats for {name!r} yet. " + (
        f"Players with stats: {', '.join(p['name'] for p in players)}" if players
        else "Finish a game with named players first"))


def for_tv(name: str | None) -> dict:
    """What the TV shows: everyone (as many as fit, `more` = how many didn't), or one player's page."""
    out = everyone()
    shown = [p for p in out["players"] if name is None or p["name"].casefold() == name.casefold()]
    return {**out, "player": name, "players": shown[:TV_PLAYERS], "more": max(0, len(shown) - TV_PLAYERS)}
