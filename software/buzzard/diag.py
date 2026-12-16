"""Diagnostics for bench-testing the hub: buttons, ring, system health.

Shared by the /diag page (server.py) and the get_diagnostics MCP tool.
"""
from __future__ import annotations

import os
import socket
import subprocess
import time
from pathlib import Path

from . import storage

_START = time.time()
APP_DIR = Path(__file__).resolve().parents[2]


def _read(path: str) -> str | None:
    try:
        return Path(path).read_text().strip()
    except OSError:
        return None


def _version() -> dict:
    try:
        out = subprocess.run(["git", "-C", str(APP_DIR), "log", "-1", "--format=%h (%cs)"],
                             capture_output=True, text=True, timeout=2).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        out = ""
    return {"commit": out or "unknown"}


# Bits of the firmware's get_throttled value (Raspberry Pi docs).
THROTTLE_BITS = {0: "under-voltage now", 1: "ARM frequency capped now", 2: "throttled now",
                 3: "soft temperature limit now", 16: "under-voltage has occurred",
                 17: "frequency capping has occurred", 18: "throttling has occurred",
                 19: "soft temperature limit has occurred"}


def throttled() -> dict | None:
    raw = _read("/sys/devices/platform/soc/soc:firmware/get_throttled")
    if raw is None:
        try:
            out = subprocess.run(["vcgencmd", "get_throttled"], capture_output=True, text=True,
                                 timeout=2).stdout
            raw = out.strip().split("=")[-1] if "=" in out else None
        except (OSError, subprocess.SubprocessError):
            raw = None
    if raw is None:
        return None
    v = int(raw, 16)   # both sources give hex ("50005" or "0x50005")
    return {"raw": hex(v), "ok": v == 0, "flags": [m for b, m in THROTTLE_BITS.items() if v >> b & 1]}


def addresses() -> list[str]:
    try:
        out = subprocess.run(["hostname", "-I"], capture_output=True, text=True, timeout=2).stdout
        return out.split()
    except (OSError, subprocess.SubprocessError):
        return []


def system() -> dict:
    temp = _read("/sys/class/thermal/thermal_zone0/temp")
    up = _read("/proc/uptime")
    return {
        "hostname": socket.gethostname(),
        "addresses": addresses(),
        "cpu_temp_c": round(int(temp) / 1000, 1) if temp else None,
        "throttled": throttled(),
        "system_uptime_s": int(float(up.split()[0])) if up else None,
        "app_uptime_s": int(time.time() - _START),
        "version": _version(),
        "data_dir": str(storage.data_dir()),
    }


def report(hub, sim: bool) -> dict:
    now_ns = time.monotonic_ns()
    presses = [{**p, "ago_s": round((now_ns - p["ts"]) / 1e9, 2)} for p in reversed(hub.press_log)]
    buttons = hub.buttons.status() if hub.buttons else {
        "driver": "simulator" if sim else "none",
        "error": None if sim else "button reader not started",
        "buttons": {}}
    ring = hub.ring.status() if hub.ring else {"driver": "none", "error": "ring driver not started"}
    return {"mode": "simulator" if sim else "hardware", "buttons": buttons, "ring": ring,
            "presses": presses, "system": system(), "phase": hub.game.phase}
