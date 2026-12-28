"""Health stats ("heartbeats") the hub sends through the relay to its owner's dashboard.

Small and content-free: is the hub up, which version, is the hardware OK, how much is it used.
How long read-aloud audio takes to make is in there too (audio_stats.py), without saying for which game.
Never clue text, answers, player names, pictures, scores, network names or addresses.
The relay only stamps the hub id and forwards (docs/fleet-metrics.md has the contract).

Counters are cumulative since install and live in the hub's SQLite database, so a reboot or a
lost heartbeat loses nothing: the dashboard works from differences. The owner can turn the
whole thing off with the `stats_on` setting (settings page, or update_settings over MCP).
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import shutil
import time
from collections import deque
from datetime import datetime, timezone
from pathlib import Path

from . import diag, storage

log = logging.getLogger("buzzard")

VERSION = 1
INTERVAL_S = float(os.environ.get("BUZZARD_STATS_INTERVAL", 300))   # a heartbeat every 5 minutes
MIN_GAP_S = float(os.environ.get("BUZZARD_STATS_MIN_GAP", 31))   # the relay takes one per 30 s
STUCK_AFTER_S = 60        # a button held this long is reported stuck
COUNTERS = ("games_started", "games_finished", "clues_played", "buzzes", "ai_games_saved", "errors")
EVENT_KINDS = {"game_started", "game_finished", "game_ended_early", "update_applied", "update_failed",
               "error", "button_fault", "ring_fault", "boot", "shutdown"}
AUDIO_MAX = 8             # audio records of each kind per heartbeat; the rest goes with the next ones
AUDIO_WAITING_MAX = 100   # records of each kind kept for later heartbeats
DATA_MAX_BYTES = 16 * 1024 - 512    # the relay's limit, less room for the empty fields it adds
REASONS = {"interval", "boot", "game_started", "game_finished", "update", "shutdown", "stats_off"}
UPDATE_DIR = Path(os.environ.get("BUZZARD_UPDATE_DIR", "/var/lib/buzzard-update"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS counters (name TEXT PRIMARY KEY, value INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS kv (key TEXT PRIMARY KEY, value TEXT);
"""


def iso(ts: float | None) -> str | None:
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if ts else None


def _db():
    import sqlite3
    con = sqlite3.connect(storage.data_dir() / "buzzard.db")
    con.executescript(SCHEMA)
    return con


def _get(key: str, default=None):
    with _db() as con:
        row = con.execute("SELECT value FROM kv WHERE key = ?", (key,)).fetchone()
    return json.loads(row[0]) if row else default


def _put(key: str, value) -> None:
    with _db() as con:
        con.execute("INSERT OR REPLACE INTO kv (key, value) VALUES (?, ?)", (key, json.dumps(value)))


class Metrics:
    def __init__(self) -> None:
        self.events: deque = deque(maxlen=20)      # since the last heartbeat
        self.audio_jobs: deque = deque()            # records not sent yet, oldest first
        self.audio_deliveries: deque = deque()
        # Numbers each kind from app start, also over opt-outs.
        self.audio_seq = {"audio_jobs": 0, "audio_deliveries": 0}
        self.audio_dropped = 0                      # records that didn't fit there, since start or opt-in
        self._audio_last: dict = {}                 # the newest one of each kind
        self.seq = int(_safe(lambda: _get("seq", 0), 0))
        self._wake = asyncio.Event()
        self._reason = "boot"
        self._last_sent = 0.0
        self._held: dict[str, float] = {}           # button -> when it went down (stuck check)
        self._faults: set[str] = set()              # faults already reported as events
        self._boot_checked = False
        self.pressed: set[str] = set()              # buttons pressed since the app started
        self.on = True                              # the owner's stats_on setting (hub sets it)
        # Opt-out generation: +1 on every on/off change. The relay ignores anything older than the
        # newest generation it has seen, so a late heartbeat can never switch collection back on.
        self.gen = int(_safe(lambda: _get("stats_gen", 0), 0))

    # --- counting (called from the hub) -----------------------------------------------------------
    def bump(self, name: str, n: int = 1) -> None:
        if name not in COUNTERS:
            raise ValueError(f"unknown counter {name}")
        try:
            with _db() as con:
                con.execute("INSERT INTO counters (name, value) VALUES (?, ?) "
                            "ON CONFLICT(name) DO UPDATE SET value = value + excluded.value", (name, n))
        except Exception:                           # stats must never break a game
            pass

    def counters(self) -> dict:
        out = dict.fromkeys(COUNTERS, 0)
        with _db() as con:
            out.update({k: v for k, v in con.execute("SELECT name, value FROM counters") if k in out})
        return out

    def event(self, kind: str, detail: str = "", send: str | None = None) -> None:
        """Note something that happened. send: a heartbeat reason to send one right away."""
        if kind not in EVENT_KINDS:
            raise ValueError(f"unknown event {kind}")
        if not self.on:                             # opted out: nothing is collected
            return
        self.events.append({"at": iso(time.time()), "kind": kind, "detail": str(detail)[:120]})
        if send:
            self.nudge(send)

    def audio_job(self, job: dict) -> None:
        """One game's audio is done (audio_stats.py). It goes with the next heartbeats, 8 at a time."""
        self._add_record("audio_jobs", job)

    def audio_delivery(self, delivery: dict) -> None:
        """A screen has all of a game's audio, or won't get it (audio_delivery.py)."""
        self._add_record("audio_deliveries", delivery)

    def _add_record(self, kind: str, record: dict) -> None:
        if not self.on:
            return
        self.audio_seq[kind] += 1
        at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
        self._audio_last[kind] = {"seq": self.audio_seq[kind], "at": at, **record}
        self._waiting(kind).append(self._audio_last[kind])
        self._trim_audio()

    def _waiting(self, kind: str) -> deque:
        return getattr(self, kind)

    def _trim_audio(self) -> None:
        for kind in self.audio_seq:
            while len(self._waiting(kind)) > AUDIO_WAITING_MAX:
                self._waiting(kind).popleft()
                self.audio_dropped += 1

    def _add_audio(self, data: dict, queued: int) -> None:
        """Put the waiting records that fit into a heartbeat."""
        data |= {"audio_jobs": [], "audio_deliveries": [], "audio_queue": queued, "audio_dropped": self.audio_dropped}
        room = DATA_MAX_BYTES - _size(data)
        for kind in ("audio_deliveries", "audio_jobs"):     # the small ones first
            waiting = self._waiting(kind)
            while waiting and len(data[kind]) < AUDIO_MAX:
                size = _size(waiting[0]) + 1
                if size > room:
                    break
                room -= size
                data[kind].append(waiting.popleft())

    def audio_view(self) -> dict:
        """For cloud_assistants (stats) over MCP."""
        return {"waiting": len(self.audio_jobs) + len(self.audio_deliveries), "dropped": self.audio_dropped,
                "records": self.audio_seq["audio_jobs"], "last": self._audio_last.get("audio_jobs"),
                "deliveries": self.audio_seq["audio_deliveries"],
                "last_delivery": self._audio_last.get("audio_deliveries")}

    def nudge(self, reason: str) -> None:
        """Send a heartbeat now (or as soon as the relay allows) instead of waiting."""
        self._reason = reason if reason in REASONS else "interval"
        self._wake.set()

    # --- opt-out ---------------------------------------------------------------------------------------
    def set_on(self, on: bool) -> None:
        """The owner switched stats on or off (settings page / MCP). Off: drop what's waiting, send one
        final stats_off marker (no measurements) until the relay acknowledges it, then nothing."""
        on = bool(on)
        if on == self.on:
            return
        self.on = on
        self.gen += 1
        _safe(lambda: _put("stats_gen", self.gen), None)
        self.events.clear()
        self.audio_jobs.clear()
        self.audio_deliveries.clear()
        self.audio_dropped, self._audio_last = 0, {}
        self.nudge("interval" if on else "stats_off")

    def state(self) -> dict:
        """For the relay's hello: whether stats are on, and the generation that says so."""
        return {"on": self.on, "gen": self.gen}

    def acked(self, gen: int) -> None:
        """The relay has the stats_off marker for this generation (queued for delivery)."""
        if int(gen) > int(_safe(lambda: _get("stats_off_acked", -1), -1)):
            _safe(lambda: _put("stats_off_acked", int(gen)), None)

    def marker_due(self) -> bool:
        return not self.on and int(_safe(lambda: _get("stats_off_acked", -1), -1)) < self.gen

    def marker(self) -> dict:
        self.seq += 1
        _safe(lambda: _put("seq", self.seq), None)
        return {"seq": self.seq, "sent_at": iso(time.time()), "reason": "stats_off", "stats_gen": self.gen}

    def on_connect(self) -> None:
        """Just (re)connected to the relay: say hello's state, then catch up."""
        if self.marker_due():
            self.nudge("stats_off")
        elif self.on:
            self.nudge("boot" if not self._last_sent else "interval")

    # hub hooks -----------------------------------------------------------------------------------
    def game_started(self) -> None:
        self.bump("games_started")
        _safe(lambda: _put("game_started_at", time.time()), None)
        self.event("game_started", send="game_started")

    def game_finished(self, players: int, clues: int) -> None:
        self.bump("games_finished")
        now = time.time()
        started = _safe(lambda: _get("game_started_at"), None)
        _safe(lambda: _put("last_game", {"started_at": iso(started), "finished_at": iso(now),
                                         "players": players, "clues": clues}))
        self.event("game_finished", send="game_finished")

    def game_ended_early(self, clues: int) -> None:
        self.event("game_ended_early", f"clues={clues}")

    # --- the heartbeat --------------------------------------------------------------------------------
    def check_boot(self) -> None:
        """Once per app start: was there an update since last time, or a failed one?"""
        if self._boot_checked:
            return
        self._boot_checked = True
        ver = version()
        last = _safe(lambda: _get("last_version"), None)
        if last and ver and last != ver:
            self.event("update_applied", f"{last}->{ver}")
        failed = UPDATE_DIR / "failed"
        try:
            st = failed.stat()
            if st.st_mtime > float(_get("failed_seen", 0) or 0):
                self.event("update_failed", failed.read_text().strip()[:7])
                _put("failed_seen", st.st_mtime)
        except OSError:
            pass
        _safe(lambda: _put("last_version", ver), None)
        self.event("boot")

    def hardware(self, hub) -> dict:
        """Buttons and ring now: ok / missing (not pressed since start) / stuck / error."""
        from .engine import COLOR_NAMES, HOST, PLAYERS
        names = {HOST: "host", **{p: COLOR_NAMES[p].lower() for p in PLAYERS}}
        out: dict = {}
        if hub.buttons is None:
            out["buttons"] = {n: ("ok" if os.environ.get("BUZZARD_SIM", "1") == "1" else "error")
                              for n in names.values()}
        else:
            st = _safe(hub.buttons.status, {"error": "status failed", "buttons": {}})
            now = time.monotonic()
            buttons = {}
            for b, n in names.items():
                info = (st.get("buttons") or {}).get(b) or {}
                if info.get("pressed"):
                    self._held.setdefault(b, now)
                else:
                    self._held.pop(b, None)
                if st.get("error"):
                    buttons[n] = "error"
                elif now - self._held.get(b, now) >= STUCK_AFTER_S:
                    buttons[n] = "stuck"
                elif b not in self.pressed:
                    buttons[n] = "missing"
                else:
                    buttons[n] = "ok"
            out["buttons"] = buttons
        ring = hub.ring.status() if hub.ring else None
        out["ring"] = "ok" if ring and not ring.get("error") else ("error" if ring else "missing")
        for n, s in {**out["buttons"], "ring": out["ring"]}.items():
            if s in ("stuck", "error") and n not in self._faults:
                self._faults.add(n)
                self.event("ring_fault" if n == "ring" else "button_fault", f"{n}:{s}")
            elif s not in ("stuck", "error"):
                self._faults.discard(n)
        return out

    def heartbeat(self, hub, reason: str = "interval", calls: int = 0) -> dict:
        """One heartbeat's data (the contract's `data`). Also clears the events it carries."""
        from . import themes
        from .hub import BOOT_ID, SIM
        g = hub.game
        hw = self.hardware(hub)
        thr = _safe(diag.throttled, None)
        self.seq += 1
        _safe(lambda: _put("seq", self.seq), None)
        events, self.events = list(self.events), deque(maxlen=20)
        sys_ = system_stats()
        return {
            "seq": self.seq,
            "sent_at": iso(time.time()),
            "reason": reason,
            "stats_gen": self.gen,
            "hub": {"version": version(),
                    "updated_at": iso(_safe(lambda: (UPDATE_DIR / "deployed").stat().st_mtime, None)),
                    "boot_id": BOOT_ID, "uptime_s": int(time.time() - diag._START),
                    "theme": _safe(lambda: themes.active(hub.settings)["id"], None), "sim": SIM},
            "system": {**sys_, "throttled": thr["raw"] if thr else None},
            "app": {"tv_screens": sum(1 for p in hub.client_pages.values() if p == "tv"),
                    "host_pages": sum(1 for p in hub.client_pages.values() if p == "host"),
                    "phase": g.phase if g.started else "title",
                    **hw, "cloud_calls_since_boot": calls},
            "counters": _safe(self.counters, dict.fromkeys(COUNTERS, 0)),
            "last_game": _safe(lambda: _get("last_game"), None),
            "events": events,
        }

    async def run(self, hub, send) -> None:
        """Send heartbeats while the app runs. send(data) -> bool: True if it went out."""
        while True:
            try:
                await asyncio.wait_for(self._wake.wait(), timeout=INTERVAL_S)
            except asyncio.TimeoutError:
                self._reason = self._reason if self._reason != "boot" else "interval"
            self._wake.clear()
            gap = MIN_GAP_S - (time.monotonic() - self._last_sent)
            if gap > 0:                         # several things at once: one heartbeat
                await asyncio.sleep(gap)
                self._wake.clear()
            try:
                await self.send_now(hub, send, self._reason)
            except Exception as e:              # never let stats stop for good
                log.warning("health stats: %s: %s", type(e).__name__, e)

    async def send_now(self, hub, send, reason: str) -> bool:
        if not self.on:
            if self.marker_due():               # opted out: only the final marker, until acknowledged
                ok = await send(self.marker())
                if ok:
                    self._last_sent = time.monotonic()
                return ok
            return False
        if reason == "stats_off":
            return False
        self.check_boot()
        gen, ok = self.gen, False
        data = await asyncio.to_thread(self.heartbeat, hub, reason, hub.cloud.calls if hub.cloud else 0)
        if gen != self.gen:                     # switched off meanwhile: nothing goes out
            return False
        self._add_audio(data, hub.tts.queued() if hub.tts else 0)
        try:
            ok = await send(data)
        finally:
            if not ok and gen == self.gen:      # not connected: keep them for next time
                self.events.extendleft(reversed(data["events"]))
                for kind in self.audio_seq:
                    self._waiting(kind).extendleft(reversed(data[kind]))
                self._trim_audio()
        if ok:
            self._last_sent = time.monotonic()
            self._reason = "interval"
        return ok


def _size(data: dict) -> int:
    """Bytes of UTF-8 JSON, as the relay counts them."""
    return len(json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode())


def version() -> str | None:
    v = diag._version()["commit"]
    return None if v == "unknown" else v.split()[0]


def system_stats() -> dict:
    out: dict = {"cpu_temp_c": None, "load1": None, "mem_used_pct": None, "disk_used_pct": None,
                 "net": None, "wifi_rssi_dbm": None}
    t = diag._read("/sys/class/thermal/thermal_zone0/temp")
    if t:
        out["cpu_temp_c"] = round(int(t) / 1000, 1)
    try:
        out["load1"] = round(os.getloadavg()[0], 2)
    except OSError:
        pass
    mem = diag._read("/proc/meminfo")
    if mem:
        kv = {l.split(":")[0]: int(l.split()[1]) for l in mem.splitlines() if l.split()[1:2]}
        if kv.get("MemTotal"):
            out["mem_used_pct"] = round(100 * (1 - kv.get("MemAvailable", 0) / kv["MemTotal"]))
    try:
        du = shutil.disk_usage(storage.data_dir())
        out["disk_used_pct"] = round(100 * du.used / du.total)
    except OSError:
        pass
    wl = diag._read("/proc/net/wireless")
    lines = wl.splitlines()[2:] if wl else []
    if lines:
        out["net"] = "wifi"
        try:
            out["wifi_rssi_dbm"] = int(float(lines[0].split()[3]))
        except (IndexError, ValueError):
            pass
    elif any(Path(f"/sys/class/net/{i}/carrier").exists() and diag._read(f"/sys/class/net/{i}/carrier") == "1"
             for i in ("eth0", "end0")):
        out["net"] = "ethernet"
    return out


def _safe(fn, default=None):
    try:
        return fn()
    except Exception:
        return default


class ErrorCounter(logging.Handler):
    """Counts errors the app logs (as the `errors` counter and an `error` event: the exception's
    type or the logger's name, never the message text)."""

    def __init__(self, metrics: Metrics) -> None:
        super().__init__(logging.ERROR)
        self.metrics = metrics

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self.metrics.bump("errors")
            code = record.exc_info[0].__name__ if record.exc_info and record.exc_info[0] else record.name
            self.metrics.event("error", f"{record.module}:{code}")
        except Exception:
            pass


metrics = Metrics()
