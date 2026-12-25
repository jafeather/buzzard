"""Long-lived keys given to paired AI assistants (agents.py) and to paired phones (hosts.py).

A key is shown once, to whoever paired; only its SHA-256 is stored, in a file in $BUZZARD_DATA.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import threading
import time

from . import storage

_TOUCH_EVERY = 300          # write "last used" at most every 5 minutes per key


class KeyStore:
    def __init__(self, file: str, prefix: str, what: str) -> None:
        self.file, self.prefix, self.what = file, prefix, what      # what: "AI assistant", for unnamed ones
        self._lock = threading.Lock()

    def _path(self):
        return storage.data_dir() / self.file

    def _load(self) -> list[dict]:
        try:
            return json.loads(self._path().read_text())
        except (OSError, ValueError):
            return []

    def _save(self, items: list[dict]) -> None:
        p = self._path()
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(items, indent=2))
        tmp.chmod(0o600)
        tmp.replace(p)

    @staticmethod
    def _hash(key: str) -> str:
        return hashlib.sha256(key.encode()).hexdigest()

    @staticmethod
    def _public(rec: dict) -> dict:
        return {k: rec[k] for k in ("id", "name", "created", "last_used")}

    def pair(self, name: str) -> tuple[dict, str]:
        """A new key: returns (public record, key). The key is shown once and never stored."""
        name = " ".join((name or "").split())[:60] or self.what
        key = self.prefix + secrets.token_urlsafe(24)
        rec = {"id": secrets.token_hex(4), "name": name, "hash": self._hash(key),
               "created": int(time.time()), "last_used": None}
        with self._lock:
            self._save(self._load() + [rec])
        return self._public(rec), key

    def list_all(self) -> list[dict]:
        return [self._public(r) for r in self._load()]

    def remove(self, key_id: str) -> dict:
        with self._lock:
            items = self._load()
            keep = [r for r in items if r["id"] != key_id]
            if len(keep) == len(items):
                raise ValueError(f"no {self.what} with id {key_id!r}")
            self._save(keep)
        return {"removed": key_id}

    def check(self, key: str) -> dict | None:
        """Whose key this is, or None. Records when it was last used."""
        if not key.startswith(self.prefix):
            return None
        h = self._hash(key)
        for r in self._load():
            if hmac.compare_digest(r["hash"], h):
                now = int(time.time())
                if not r.get("last_used") or now - r["last_used"] > _TOUCH_EVERY:
                    with self._lock:
                        fresh = self._load()
                        for f in fresh:
                            if f["id"] == r["id"]:
                                f["last_used"] = now
                        self._save(fresh)
                return self._public(r)
        return None
