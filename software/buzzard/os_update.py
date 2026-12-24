"""System updates (Raspberry Pi OS): ask for one, and see how it went. Settings page and MCP os_update.

The app may not install anything itself. It creates a request file; systemd then runs
provision/files/os-update.py as root, which writes its progress to os-status.json.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

from . import storage

UPDATE_DIR = Path(os.environ.get("BUZZARD_UPDATE_DIR", "/var/lib/buzzard-update"))
UNIT = Path("/etc/systemd/system/buzzard-os-update.path")
# Until a hub keeps two copies of its system, a bad update can leave it unusable, and the people who
# use it can't repair that. So this is off unless the owner created this file.
ALLOWED = Path("/etc/buzzard/allow-os-update")
HOLD = Path("/etc/buzzard/hold")
IDLE_S = 1800               # same rule as the updaters


def _request() -> Path:
    return storage.data_dir() / "os-update.request"


def _cut_off(s: dict) -> bool:
    """Did the updater die (power cut) before it installed anything? Afterwards os-pending.json is
    there and the check at startup finishes the job."""
    try:
        boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    except OSError:
        return False
    return s.get("boot_id") != boot and not (UPDATE_DIR / "os-pending.json").exists()


def status() -> dict:
    """state: never, running, ok, failed (updates were installed) or refused (nothing was changed)."""
    try:
        s = json.loads((UPDATE_DIR / "os-status.json").read_text())
    except (OSError, ValueError):
        s = {}
    if s.get("state") == "running" and _cut_off(s):
        s.update(state="refused", message="The hub was switched off before anything was installed.")
    out = {"available": UNIT.exists() and ALLOWED.exists(), "state": s.get("state", "never"), "message": s.get("message", ""),
           "started_at": s.get("started_at"), "finished_at": s.get("finished_at"), "last_ok": s.get("last_ok"),
           "checks": s.get("checks") or [], "can_undo": False}
    if _request().exists():
        out.update(state="running", message="Starting", finished_at=None, checks=[])
    return out


def start(hub) -> dict:
    """Ask for a system update now. Raises ValueError with the reason if it can't start."""
    s = status()
    if not s["available"]:
        raise ValueError("system updates aren't turned on for this hub (docs/deploy.md, System updates)")
    if s["state"] == "running":
        raise ValueError("a system update is already running")
    if HOLD.exists():
        raise ValueError("updates are paused on this hub (/etc/buzzard/hold)")
    g = hub.game
    if g.started and g.phase != "done" and time.monotonic() - hub.last_activity < IDLE_S:
        raise ValueError("a game is being played; try again when it's over")
    _request().touch()
    return status()


async def health(hub, sim: bool, voice: bool = False) -> dict:
    """What the updaters check: True works, False doesn't, None isn't set up on this hub."""
    from . import history
    buttons = hub.buttons.status() if hub.buttons else {"error": None if sim else "not started"}
    ring = hub.ring.status() if hub.ring else {"error": "not started"}
    try:
        history.recent(1)
        games = len(storage.list_all(include_archived=True))
    except Exception:                           # noqa: BLE001 - damaged database: say so, don't crash
        games = None
    out = {"tv_connected_s": hub.tv_connected_s(), "games": games,
           "buttons": not buttons.get("error"), "ring": not ring.get("error"),
           "relay": hub.cloud.connected if hub.cloud and hub.cloud.status()["configured"] else None,
           "voice": None}
    if voice and hub.tts:
        try:
            out["voice"] = len(await hub.tts.synth("Buzzard is ready.", 1.0, (hub.tts.voice or {}).get("id"))) > 1000
        except Exception:                       # noqa: BLE001 - service down or broken
            out["voice"] = False
    return out
