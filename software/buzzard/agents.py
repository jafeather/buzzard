"""Paired AI assistants: each one gets its own long-lived key, so it keeps working after the
hub restarts (the TV's PIN changes every start and is only used to pair).

Keys look like `bz_<random>`; only their SHA-256 is stored, in $BUZZARD_DATA/agents.json.
The settings page lists them and can remove any; so can the MCP tools.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import threading
import time

from . import storage

_lock = threading.Lock()
_TOUCH_EVERY = 300          # write "last used" at most every 5 minutes per assistant
PREFIX = "bz_"


def _file():
    return storage.data_dir() / "agents.json"


def _load() -> list[dict]:
    try:
        return json.loads(_file().read_text())
    except (OSError, ValueError):
        return []


def _save(items: list[dict]) -> None:
    p = _file()
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(items, indent=2))
    tmp.chmod(0o600)
    tmp.replace(p)


def _hash(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def pair(name: str) -> tuple[dict, str]:
    """New assistant: returns (public record, key). The key is shown once and never stored."""
    name = " ".join((name or "").split())[:60] or "AI assistant"
    key = PREFIX + secrets.token_urlsafe(24)
    rec = {"id": secrets.token_hex(4), "name": name, "hash": _hash(key),
           "created": int(time.time()), "last_used": None}
    with _lock:
        items = _load()
        items.append(rec)
        _save(items)
    return public(rec), key


def public(rec: dict) -> dict:
    return {k: rec[k] for k in ("id", "name", "created", "last_used")}


def list_all() -> list[dict]:
    return [public(r) for r in _load()]


def remove(agent_id: str) -> dict:
    with _lock:
        items = _load()
        keep = [r for r in items if r["id"] != agent_id]
        if len(keep) == len(items):
            raise ValueError(f"no AI assistant with id {agent_id!r}")
        _save(keep)
    return {"removed": agent_id}


def check(key: str) -> dict | None:
    """The assistant this key belongs to, or None. Records when it was last used."""
    if not key.startswith(PREFIX):
        return None
    h = _hash(key)
    items = _load()
    for r in items:
        if hmac.compare_digest(r["hash"], h):
            now = int(time.time())
            if not r.get("last_used") or now - r["last_used"] > _TOUCH_EVERY:
                with _lock:
                    fresh = _load()
                    for f in fresh:
                        if f["id"] == r["id"]:
                            f["last_used"] = now
                    _save(fresh)
            return public(r)
    return None


class PairLimiter:
    """Slows down guessing the 6-digit code: 5 wrong tries, then 10 minutes' wait."""

    def __init__(self, tries: int = 5, window: float = 600) -> None:
        self.tries, self.window = tries, window
        self.fails: list[float] = []

    def blocked(self) -> bool:
        now = time.monotonic()
        self.fails = [t for t in self.fails if now - t < self.window]
        return len(self.fails) >= self.tries

    def fail(self) -> None:
        self.fails.append(time.monotonic())

    def reset(self) -> None:
        self.fails.clear()


limiter = PairLimiter()
