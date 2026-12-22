"""Feedback from the family: bug reports, ideas, questions, praise.

Kept on the hub (feedback.jsonl in the data folder) and, when the owner has set one up, pushed to
an ntfy topic (https://ntfy.sh or a self-hosted server) so it reaches their phone. Sent from the
settings page or by an AI assistant (MCP send_feedback). Anything not delivered yet is retried with the
next message and at startup.

Config: /etc/buzzard/feedback.json {"ntfy_url": "https://ntfy.sh/<topic>", "ntfy_token": "..."}
(written by provision/site.yml from secrets.json's feedback_ntfy_url / feedback_ntfy_token), or
the BUZZARD_FEEDBACK_NTFY environment variable. Nothing about players or games is added beyond
what the sender wrote, plus the hub's version and (if given) which game it was about.
"""
from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path

import httpx

from . import diag, storage

KINDS = {"bug": ("Bug report", "bug"), "idea": ("Idea", "bulb"),
         "question": ("Question", "question"), "praise": ("Praise", "tada")}
MAX_LEN = 2000
PER_DAY = 20
CONFIG = Path(os.environ.get("BUZZARD_FEEDBACK_CONFIG", "/etc/buzzard/feedback.json"))
ISSUES = "https://github.com/jafeather/buzzard/issues"
_lock = threading.Lock()


def _file() -> Path:
    return storage.data_dir() / "feedback.jsonl"


def config() -> dict:
    url = os.environ.get("BUZZARD_FEEDBACK_NTFY", "")
    token = os.environ.get("BUZZARD_FEEDBACK_NTFY_TOKEN", "")
    if not url:
        try:
            c = json.loads(CONFIG.read_text())
            url, token = c.get("ntfy_url", ""), c.get("ntfy_token", "")
        except (OSError, ValueError):
            pass
    return {"ntfy_url": url, "ntfy_token": token} if url.startswith("https://") else {}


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


def _push(item: dict, cfg: dict) -> bool:
    title, tag = KINDS[item["kind"]]
    lines = [item["message"], "", f"from: {item['from']}", f"hub: {item.get('hub') or '-'} · {item.get('version') or '?'}"]
    if item.get("game"):
        lines.append(f"game: {item['game']}")
    headers = {"Title": f"Buzzard: {title}", "Tags": tag}
    if cfg.get("ntfy_token"):
        headers["Authorization"] = f"Bearer {cfg['ntfy_token']}"
    try:
        r = httpx.post(cfg["ntfy_url"], content="\n".join(lines).encode("utf-8"), headers=headers, timeout=10)
        return r.status_code < 300
    except httpx.HTTPError:
        return False


def flush() -> int:
    """Send anything not delivered yet. Returns how many went out."""
    cfg = config()
    if not cfg:
        return 0
    with _lock:
        items, sent = _all(), 0
        for it in items:
            if not it.get("sent") and _push(it, cfg):
                it["sent"] = True
                sent += 1
        if sent:
            _write(items)
    return sent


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
    cfg = config()
    if cfg:
        flush()
    delivered = any(i.get("sent") for i in _all() if i.get("at") == item["at"])
    out = {"saved": True, "delivered": delivered}
    if not cfg:
        out["note"] = ("Saved on the hub. No feedback channel is set up on this hub, so it didn't go "
                       f"anywhere else; bugs and ideas can also go to {ISSUES}")
    elif not delivered:
        out["note"] = "Saved on the hub; it couldn't reach the feedback channel right now and will retry."
    return out
