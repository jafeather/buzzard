"""Feedback from the family: bug reports, ideas, questions, praise.

Kept on the hub (feedback.jsonl in the data folder) and sent to the owner's inbox, a machine on their
Tailscale network (tailnet.py). It never goes anywhere else. Sent from the settings page or by an AI
assistant (MCP send_feedback). Anything not delivered yet is retried every few minutes, and so is a
system update alert that os-update.py couldn't deliver. Nothing about players or games is added beyond
what the sender wrote, plus the hub's version and (if given) which game it was about.
"""
from __future__ import annotations

import asyncio
import json
import os
import threading
import time
from pathlib import Path

from . import diag, storage, tailnet

KINDS = {"bug": ("Bug report", "bug"), "idea": ("Idea", "bulb"),
         "question": ("Question", "question"), "praise": ("Praise", "tada")}
MAX_LEN = 2000
PER_DAY = 20
ALERT = Path(os.environ.get("BUZZARD_OS_DIR", "/var/lib/buzzard-os")) / "alert.json"      # root writes it
RETRY_S = 600
ISSUES = "https://github.com/jafeather/buzzard/issues"
_lock = threading.Lock()


def _file() -> Path:
    return storage.data_dir() / "feedback.jsonl"


def _all() -> list[dict]:
    try:
        return [json.loads(l) for l in _file().read_text().splitlines() if l.strip()]
    except OSError:
        return []


def _write(items: list[dict]) -> None:
    p = _file()
    tmp = p.with_suffix(".tmp")
    tmp.write_text("".join(json.dumps(i) + "\n" for i in items))
    os.replace(tmp, p)


def recent(limit: int = 20) -> list[dict]:
    return list(reversed(_all()))[:limit]


def _push(item: dict) -> str:
    title, tag = KINDS[item["kind"]]
    lines = [item["message"], "", f"from: {item['from']}", f"hub: {item.get('hub') or '-'} · {item.get('version') or '?'}"]
    if item.get("game"):
        lines.append(f"game: {item['game']}")
    return tailnet.send(f"Buzzard: {title}", "\n".join(lines), tag)


def flush() -> str:
    """Send anything not delivered yet. "" when nothing is left, else why not."""
    why = ""
    with _lock:
        items, sent = _all(), 0
        for it in items:
            if not it.get("sent"):
                if why := _push(it):
                    break                       # the rest wouldn't arrive either
                it["sent"] = True
                sent += 1
        if sent:
            _write(items)
        return why or _flush_alert()


def _flush_alert() -> str:
    """The last system update alert, if os-update.py couldn't deliver it (at night the inbox may be off)."""
    seen = storage.data_dir() / "alert_sent"
    try:
        a = json.loads(ALERT.read_text())
        if seen.exists() and seen.read_text() == str(a["at"]):
            return ""
        if not (why := tailnet.send(a["title"], a["text"], a["tag"])):
            seen.write_text(str(a["at"]))
        return why
    except (OSError, ValueError, KeyError, TypeError):
        return ""                               # none waiting


async def keep_trying() -> None:
    while True:
        await asyncio.to_thread(flush)
        await asyncio.sleep(RETRY_S)


def submit(kind: str, message: str, sender: str, game: str | None = None, hub_name: str = "") -> dict:
    """Keep a piece of feedback and try to deliver it. Raises ValueError for bad input."""
    kind = (kind or "").lower().strip()
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {', '.join(KINDS)}")
    message = " ".join(str(message or "").split()) if "\n" not in str(message) else str(message).strip()
    if not message:
        raise ValueError("message is empty")
    if len(message) > MAX_LEN:
        raise ValueError(f"message is too long ({len(message)} characters; at most {MAX_LEN})")
    day = time.time() - 86400
    with _lock:
        items = _all()
        if sum(1 for i in items if i.get("at", 0) > day) >= PER_DAY:
            raise ValueError(f"that's {PER_DAY} messages today already; try again tomorrow")
        v = diag._version()["commit"]
        item = {"at": time.time(), "kind": kind, "message": message, "from": sender[:80],
                "game": game, "hub": hub_name[:40], "version": None if v == "unknown" else v.split()[0],
                "sent": False}
        items.append(item)
        _write(items[-500:])
    why = flush()
    delivered = any(i.get("sent") for i in _all() if i.get("at") == item["at"])
    out = {"saved": True, "delivered": delivered}
    if not delivered:
        out["note"] = f"Saved on the hub, not sent yet: {why}. It tries again every few minutes."
        if why in (tailnet.NO_TAILSCALE, tailnet.NO_INBOX):
            out["note"] += f" Bugs and ideas can also go to {ISSUES}"
    return out
