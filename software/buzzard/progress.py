"""Games in progress, kept on the card so a crash, an update or a pulled plug doesn't lose them.

The hub saves the game on the TV after every change, each play of a game in a file of its own
($BUZZARD_DATA/progress/<id>.json) with everything needed to go on: the board itself (also if the
saved game is edited or deleted meanwhile), scores, names, used clues and the moment it was at. When
the game ends, or the host ends it, the file goes. What's left after a restart is an unfinished game
the host can resume.

Writing happens on a thread, because a card can take a moment and buzzes shouldn't wait for it. A file
is written next to the old one and then takes its place, so losing power halfway keeps the old one.
"""
from __future__ import annotations

import json
import logging
import os
import re
import secrets
import threading
import time
from pathlib import Path

from . import storage

log = logging.getLogger("buzzard")

VERSION = 1             # of the files; others are left out of the list
KEEP = 3                # unfinished games kept, the newest ones
KEEP_S = 7 * 86400


def _dir() -> Path:
    return storage.data_dir() / "progress"


def new_id() -> str:
    return secrets.token_hex(6)


def _write(path: Path, text: str | None) -> None:
    if text is None:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with tmp.open("w") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)
    d = os.open(path.parent, os.O_RDONLY)       # the new name must survive a power cut too
    try:
        os.fsync(d)
    finally:
        os.close(d)


class Progress:
    def __init__(self) -> None:
        self.saved: dict[str, dict] = {}        # id -> what's in its file
        self._waiting: dict[Path, str | None] = {}      # file -> its new text, or None to delete it
        self._lock = threading.Condition()
        self._writing = False
        for f in _dir().glob("*.json"):
            try:
                r = json.loads(f.read_text())
                if r["v"] == VERSION and re.fullmatch(r"[0-9a-f]{12}", f.stem):
                    r["at"] + 0, r["title"], r["summary"], r["data"], r["state"]      # all there
                    self.saved[f.stem] = r
            except (OSError, ValueError, KeyError, TypeError):
                log.warning("can't read the unfinished game %s", f.name)
        self._drop_old()

    def save(self, sid: str, record: dict) -> None:
        old = self.saved.get(sid)
        if old and all(old.get(k) == v for k, v in record.items()):
            return
        self.saved[sid] = r = {"v": VERSION, "at": time.time(), **record}
        self._put(sid, json.dumps(r))
        if not old:
            self._drop_old()

    def forget(self, sid: str | None) -> None:
        if sid and self.saved.pop(sid, None):
            self._put(sid, None)

    def newest_first(self) -> list[tuple[str, dict]]:
        return sorted(self.saved.items(), key=lambda x: x[1]["at"], reverse=True)

    def _drop_old(self) -> None:
        for i, (sid, r) in enumerate(self.newest_first()):
            if i >= KEEP or r["at"] < time.time() - KEEP_S:
                self.forget(sid)

    # --- writing, on a thread that lasts as long as there's something to write -----------------
    def _put(self, sid: str, text: str | None) -> None:
        with self._lock:
            self._waiting[_dir() / f"{sid}.json"] = text      # only the latest counts
            if not self._writing:
                self._writing = True
                threading.Thread(target=self._work, name="progress", daemon=True).start()

    def _work(self) -> None:
        while True:
            with self._lock:
                if not self._waiting:
                    self._writing = False
                    self._lock.notify_all()
                    return
                path = next(iter(self._waiting))
                text = self._waiting.pop(path)
            try:
                _write(path, text)
            except OSError:                     # e.g. a full card: the game goes on, the next change tries again
                log.exception("couldn't save the game in progress")

    def flush(self, timeout: float = 5.0) -> bool:
        """Wait until everything is on the card."""
        with self._lock:
            return self._lock.wait_for(lambda: not self._writing, timeout)
