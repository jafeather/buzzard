"""Restart or shut down the hub: the settings page and the MCP tool hub_power.

systemctl asks logind, which lets the app's user do only this (provision/files/buzzard-power.rules).
"""
from __future__ import annotations

import fcntl
import logging
import subprocess
from pathlib import Path

from .hub import SIM

log = logging.getLogger("buzzard")

COMMANDS = {"restart": "reboot", "shutdown": "poweroff"}
UPDATE_LOCK = Path("/run/buzzard-update.lock")      # both updaters hold it while they work

MESSAGES = {
    "restart": "Restarting. The hub is back in about a minute.",
    "shutdown": "Shutting down. Wait 15 seconds before you unplug it. To turn it on again, press the hub's "
                "power button, or unplug the power and plug it back in.",
}


def _updating() -> bool:
    try:
        with UPDATE_LOCK.open() as f:
            fcntl.flock(f, fcntl.LOCK_SH | fcntl.LOCK_NB)       # let go again when f closes
    except BlockingIOError:
        return True
    except OSError:                                             # no update since the hub started
        pass
    return False


def run(hub, action: str, during_game: bool = False) -> dict:
    """Restart or shut down now. Raises ValueError with the reason if it can't."""
    if action not in COMMANDS:
        raise ValueError("action must be restart or shutdown")
    g = hub.game
    if g.started and g.phase != "done" and not during_game:
        raise ValueError("a game is being played (it can be resumed on the host page afterwards)")
    if _updating():
        raise ValueError("the hub is installing an update; try again in a few minutes")
    if SIM:
        return {"action": action, "message": f"Simulator: a real hub would {action.replace('shutdown', 'shut down')} now."}
    log.warning("%s asked for", action)
    try:
        r = subprocess.run(["systemctl", "--no-ask-password", COMMANDS[action]],
                           capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError) as e:
        raise ValueError(f"the hub couldn't {action.replace('shutdown', 'shut down')}: {e}") from e
    if r.returncode:
        log.error("%s failed: %s", action, r.stderr.strip())
        raise ValueError(f"the hub couldn't {action.replace('shutdown', 'shut down')}: {r.stderr.strip()}")
    return {"action": action, "message": MESSAGES[action]}
