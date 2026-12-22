"""Themes: how the TV, host page and lid ring look and sound. Each theme is a folder under
static/themes/<id>/ with a theme.json:

  {"id": "christmas", "label": "Christmas",
   "dates": [{"from": "12-01", "to": "12-26"}],   # month-day windows, inclusive; may wrap the year,
                                                   # or {"rule": "easter", "before": 7, "after": 0}
   "banner": "Christmas Edition",                  # optional line under the title screen's logo
   "priority": 10,                                 # when windows overlap, the higher one wins
   "css": "theme.css", "js": "effects.js",         # optional, inside the folder
   "assets": {"stage": "stage.jpg", "mascot": "mascot.webp", "logo": "logo.webp"},
   "ring": {"idle": "twinkle", "colors": ["#ff1a1a", "#00c853", "#ffffff"]}}

"classic" has no dates: it's the fallback. "birthday" has none either: it shows on the days saved
with the `birthday` action, whatever else is on. Setting "theme" picks one: "auto" (by date, the default)
or a theme id. Adding a theme = adding a folder (docs/themes.md).
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import re
from pathlib import Path

from . import storage

log = logging.getLogger("buzzard.themes")

FOLDER = Path(__file__).parent / "static" / "themes"
DEFAULT = "classic"
BIRTHDAY = "birthday"
CLASSIC_ASSETS = {"stage": "/static/img/stage.jpg", "mascot": "/static/img/mascot.webp",
                  "logo": "/static/img/logo.webp"}


def easter(year: int) -> dt.date:
    """Western Easter Sunday (the anonymous Gregorian computus)."""
    a, b, c = year % 19, year // 100, year % 100
    h = (19 * a + b - b // 4 - (b - (b + 8) // 25 + 1) // 3 + 15) % 30
    k = (32 + 2 * (b % 4) + 2 * (c // 4) - h - c % 4) % 7
    m = (a + 11 * h + 22 * k) // 451
    month, day = divmod(h + k - 7 * m + 114, 31)
    return dt.date(year, month, day + 1)


def thanksgiving(year: int) -> dt.date:
    """US Thanksgiving: the 4th Thursday of November."""
    first = dt.date(year, 11, 1)
    return first + dt.timedelta(days=(3 - first.weekday()) % 7 + 21)


# Holidays that move: {"rule": name, "before": days, "after": days}.
RULES = {"easter": easter, "thanksgiving": thanksgiving}
_MD = re.compile(r"^(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])$")


def _load_one(folder: Path) -> dict | None:
    try:
        t = json.loads((folder / "theme.json").read_text())
    except (OSError, ValueError) as e:
        log.warning("theme %s: unreadable theme.json (%s)", folder.name, e)
        return None
    if t.get("id") != folder.name:
        log.warning("theme %s: id must match the folder name", folder.name)
        return None
    for w in t.get("dates", []):
        if not (w.get("rule") in RULES or
                _MD.match(str(w.get("from", ""))) and _MD.match(str(w.get("to", "")))):
            log.warning("theme %s: dates need MM-DD from/to or a known rule, got %r", folder.name, w)
            return None
    base = f"/static/themes/{folder.name}/"
    assets = dict(CLASSIC_ASSETS)
    assets.update({k: base + v for k, v in (t.get("assets") or {}).items()})
    return {"id": t["id"], "label": t.get("label", t["id"]), "description": t.get("description", ""),
            "dates": t.get("dates", []), "priority": int(t.get("priority", 0)),
            "css": base + t["css"] if t.get("css") else None, "js": base + t["js"] if t.get("js") else None,
            "banner": t.get("banner"), "bits": [base + b for b in t.get("bits") or []],
            "assets": assets, "ring": t.get("ring") or {"idle": "rainbow"}}


def all_themes() -> dict[str, dict]:
    out = {}
    for folder in sorted(FOLDER.iterdir()) if FOLDER.exists() else []:
        if folder.is_dir() and (folder / "theme.json").exists():
            t = _load_one(folder)
            if t:
                out[t["id"]] = t
    out.setdefault(DEFAULT, {"id": DEFAULT, "label": "Classic", "description": "", "dates": [], "priority": 0,
                             "banner": None, "bits": [], "css": None, "js": None, "assets": dict(CLASSIC_ASSETS), "ring": {"idle": "rainbow"}})
    return out


def in_window(day: dt.date, start: str, end: str) -> bool:
    """MM-DD windows, inclusive; 12-26 to 01-02 wraps the new year."""
    md = day.strftime("%m-%d")
    return start <= md <= end if start <= end else (md >= start or md <= end)


def window(w: dict, year: int) -> dict:
    """A theme's window as MM-DD from/to, with a moving holiday worked out for that year."""
    if "rule" not in w:
        return {"from": w["from"], "to": w["to"]}
    day = RULES[w["rule"]](year)
    first, last = day - dt.timedelta(days=w.get("before", 0)), day + dt.timedelta(days=w.get("after", 0))
    return {"from": first.strftime("%m-%d"), "to": last.strftime("%m-%d")}


def check_birthday(name: str | None, date: str | None) -> tuple[str, str | None]:
    """A name and MM-DD (None or empty: forget this birthday), tidied, or ValueError."""
    name = " ".join((name or "").split())
    if not name or len(name) > 24:
        raise ValueError("birthday needs a name, 24 characters at most")
    if not date:
        return name, None
    try:
        dt.datetime.strptime(f"2000-{date}", "%Y-%m-%d")       # 2000: a leap year, so 02-29 is fine
        if not _MD.match(date):
            raise ValueError
    except ValueError:
        raise ValueError(f"date must be a month and day like 03-14, got {date!r}") from None
    return name, date


def birthday_names(day: dt.date) -> list[str]:
    """Whose birthday it is. February 29 counts as February 28 in other years."""
    md = {day.strftime("%m-%d")}
    if md == {"02-28"} and (day + dt.timedelta(days=1)).month == 3:
        md.add("02-29")
    return [b["name"] for b in storage.birthdays() if b["date"] in md]


def for_date(day: dt.date, themes: dict | None = None) -> dict:
    themes = themes or all_themes()
    if BIRTHDAY in themes and birthday_names(day):
        return themes[BIRTHDAY]
    hits = [t for t in themes.values()
            if any(in_window(day, w["from"], w["to"]) for w in (window(x, day.year) for x in t["dates"]))]
    return max(hits, key=lambda t: t["priority"]) if hits else themes[DEFAULT]


def active(settings: dict, today: dt.date | None = None) -> dict:
    """The theme to show: the one the host picked, or by date ("auto")."""
    themes = all_themes()
    today = today or dt.date.today()
    choice = settings.get("theme") or "auto"
    if choice != "auto" and choice in themes:
        t = dict(themes[choice])
    else:
        t = dict(for_date(today, themes))
    if t["id"] == BIRTHDAY and (names := birthday_names(today)):
        t["banner"] = f"Happy Birthday, {' & '.join(names)}!"
    t["choice"] = choice if choice in themes else "auto"
    return t


def public_list(today: dt.date | None = None) -> list[dict]:
    """Every theme, with its dates as MM-DD windows (this year's, for holidays that move)."""
    year = (today or dt.date.today()).year
    return [{"id": t["id"], "label": t["label"], "description": t["description"],
             "dates": [window(w, year) for w in t["dates"]]} for t in all_themes().values()]
