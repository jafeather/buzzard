"""System updates (Raspberry Pi OS): ask for one, and see how it went. Settings page and MCP os_update.

The app may not install anything itself. It creates a request file; systemd then runs
provision/files/os-update.py as root, which writes its progress to status.json. A hub with two copies
of its system also updates itself every month at night (docs/deploy.md §5b).
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

from . import storage

STATE_DIR = Path(os.environ.get("BUZZARD_OS_DIR", "/var/lib/buzzard-os"))
UNIT = Path("/etc/systemd/system/buzzard-os-update.path")
# On a hub with one copy of its system a bad update can leave it unusable, and the people who use it
# can't repair that. So there it's off unless the owner created this file.
ALLOWED = Path("/etc/buzzard/allow-os-update")
HOLD = Path("/etc/buzzard/hold")
IDLE_S = 1800               # same rule as the updaters
OVERDUE_S = 45 * 86400      # updates are monthly; after this long, say that the hub is never on at night


def _request() -> Path:
    return storage.data_dir() / "os-update.request"


def _cut_off(s: dict) -> bool:
    """Did the updater die (power cut) before it installed anything? Afterwards pending.json is
    there and the check at startup finishes the job."""
    try:
        boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    except OSError:
        return False
    return s.get("boot_id") != boot and not (STATE_DIR / "pending.json").exists()


def _two_copies() -> bool:
    """The folder is on the partition both copies share, if there are two (buzzard-system)."""
    return os.path.ismount(STATE_DIR)


def _read(name: str) -> dict:
    try:
        d = json.loads((STATE_DIR / name).read_text())
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def status() -> dict:
    """state: never, running, ok, failed (it was undone, or on a hub with one copy: something isn't
    working) or refused (nothing was changed)."""
    s, two = _read("status.json"), _two_copies()
    spare = _read("spare.json") if two else {}
    if s.get("state") == "running" and _cut_off(s):
        s.update(state="refused", message="The hub was switched off before anything was installed.")
    since = s.get("last_ok") or spare.get("first")
    out = {"available": UNIT.exists() and (two or ALLOWED.exists()), "state": s.get("state", "never"), "message": s.get("message", ""),
           "started_at": s.get("started_at"), "finished_at": s.get("finished_at"), "last_ok": s.get("last_ok"),
           "checks": s.get("checks") or [],
           "can_undo": two, "monthly": two, "can_go_back": bool(spare.get("usable") and not spare.get("same")),
           "overdue": bool(two and since and time.time() - since > OVERDUE_S)}
    if _request().exists():
        out.update(state="running", message="Starting", finished_at=None, checks=[])
    return out


def start(hub, back: bool = False) -> dict:
    """Ask for a system update now, or to go back to the previous system. Raises ValueError with the
    reason if it can't start."""
    s = status()
    if not s["available"]:
        raise ValueError("system updates aren't turned on for this hub (docs/deploy.md, System updates)")
    if s["state"] == "running":
        raise ValueError("a system update is already running")
    if back and not s["can_go_back"]:
        raise ValueError("there's no previous system on this hub to go back to")
    if HOLD.exists():
        raise ValueError("updates are paused on this hub (/etc/buzzard/hold)")
    g = hub.game
    if g.started and g.phase != "done" and time.monotonic() - hub.last_activity < IDLE_S:
        raise ValueError("a game is being played; try again when it's over")
    tmp = _request().with_suffix(".tmp")
    tmp.write_text("back" if back else "")
    tmp.replace(_request())             # complete from the moment systemd sees it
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
