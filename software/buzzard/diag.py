"""Diagnostics for bench-testing the hub: buttons, ring, system health.

Shared by the /diag page (server.py) and the get_diagnostics MCP tool.
"""
from __future__ import annotations

import os
import shutil
import socket
import subprocess
import time
from pathlib import Path

from . import history, storage

_START = time.time()
APP_DIR = Path(__file__).resolve().parents[2]


def _read(path: str) -> str | None:
    try:
        return Path(path).read_text().strip()
    except OSError:
        return None


def _version() -> dict:
    try:
        out = subprocess.run(["git", "-c", "safe.directory=*", "-C", str(APP_DIR), "log", "-1", "--format=%h (%cs)"],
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


HOTSPOT_INFO = Path("/run/buzzard/hotspot.json")
DEVICE_INFO = Path("/etc/buzzard/device.json")     # {"id": ..., "fqdn": ...} written by site.yml
CERT_FILE = Path("/etc/buzzard/tls/cert.pem")       # public half of the hub's certificate
DNS_STATUS = Path("/run/buzzard/dns.json")          # written by dns-update.py


def https_info() -> dict | None:
    """The hub's HTTPS name and certificate state, or None when HTTPS isn't set up."""
    import json
    try:
        fqdn = json.loads(DEVICE_INFO.read_text()).get("fqdn")
    except (OSError, ValueError):
        return None
    if not fqdn:
        return None
    info = {"fqdn": fqdn, "url": f"https://{fqdn}", "cert_expires": None, "days_left": None,
            "ok": False, "dns": None}
    try:
        import ssl
        from email.utils import parsedate_to_datetime
        cert = ssl._ssl._test_decode_cert(str(CERT_FILE))        # stdlib; no extra packages
        expires = parsedate_to_datetime(cert["notAfter"])
        info["cert_expires"] = expires.isoformat()
        info["days_left"] = int((expires.timestamp() - time.time()) // 86400)
        info["ok"] = info["days_left"] >= 0
    except (OSError, KeyError, ValueError, ssl.SSLError):
        pass
    try:
        info["dns"] = json.loads(DNS_STATUS.read_text())
    except (OSError, ValueError):
        pass
    return info
_net_cache: dict = {"at": 0.0, "value": None}


def network() -> dict:
    """How phones reach the hub, for the TV (which itself loads http://localhost).

    {"host": "buzzard.local", "ip": "192.168.1.23", "hotspot": {ssid, password, url} or None}
    Cached for 15 s because the state is sent on every change.
    """
    now = time.monotonic()
    if _net_cache["value"] is None or now - _net_cache["at"] > 15:
        hotspot = None
        try:
            import json
            hotspot = json.loads(HOTSPOT_INFO.read_text())
            if not hotspot_active():         # the file stays after the hub joins a network
                hotspot = None
        except (OSError, ValueError):
            pass
        ips = [a for a in addresses() if ":" not in a and not a.startswith("100.")]  # skip IPv6 + Tailscale
        https = https_info()
        _net_cache.update(at=now, value={"host": f"{socket.gethostname()}.local",
                                         "ip": ips[0] if ips else None, "hotspot": hotspot,
                                         "https": https["url"] if https and https["ok"] else None})
    return _net_cache["value"]


def hotspot_active() -> bool:
    """Is NetworkManager running the BuzzardSetup hotspot? (True if nmcli can't tell us.)"""
    try:
        out = subprocess.run(["nmcli", "-t", "-f", "NAME", "connection", "show", "--active"],
                             capture_output=True, text=True, timeout=3)
    except (OSError, subprocess.SubprocessError):
        return True
    return out.returncode != 0 or "BuzzardSetup" in out.stdout.splitlines()


def forget_network_cache() -> None:
    _net_cache["value"] = None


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


def _size(path: Path, skip: tuple[Path, ...] = ()) -> int:
    """Bytes a folder takes on the disk (whole blocks, like the disk's own total)."""
    total = 0
    for root, dirs, files in os.walk(path):
        dirs[:] = [d for d in dirs if Path(root, d) not in skip]
        for f in files:
            try:
                total += os.lstat(os.path.join(root, f)).st_blocks * 512
            except OSError:                     # deleted meanwhile
                pass
    return total


def storage_use(hub) -> dict:
    """What fills the microSD card, in bytes: game, voice and system data, and each game's audio.

    Reads every file's size, so it's not part of report(), which /diag asks for 4 times a second.
    System = everything that isn't Buzzard's own data: the OS, the app, its logs.
    """
    data = storage.data_dir()
    disk = shutil.disk_usage(data)
    audio_dir, backups, logs = data / "tts", data / "backups", data / "logs"
    voices = Path(os.environ.get("BUZZARD_VOICES") or data / "voices")      # downloaded voices
    audio = _size(audio_dir)
    models = _size(voices) + _size(Path("/opt/buzzard/voices"))             # and the installed one
    library, saved = _size(data, skip=(audio_dir, voices, backups, logs)), _size(backups)
    tts = getattr(hub, "tts", None)
    per_game = tts.usage() if tts else {}
    cleared, played = storage.audio_cleared(), history.last_played()
    g = hub.game
    games = [{"id": x["id"], "title": x["title"], "archived": x["archived"], "bytes": per_game.get(x["id"], 0),
              "cleared": x["id"] in cleared, "last_played": played.get(x["id"]),
              "in_play": x["id"] == g.game_id and g.started and g.phase != "done"}
             for x in storage.list_all(include_archived=True)]
    return {"total": disk.total, "used": disk.used, "free": disk.free,
            "game": {"bytes": library + saved, "library": library, "backups": saved},
            "voice": {"bytes": audio + models, "audio": audio, "voices": models, "unused": per_game.get("", 0)},
            "system": {"bytes": max(0, disk.used - library - saved - audio - models)},
            "read_aloud_available": bool(tts),
            "games": sorted(games, key=lambda x: (-x["bytes"], x["title"].lower()))}


def report(hub, sim: bool) -> dict:
    now_ns = time.monotonic_ns()
    presses = [{**p, "ago_s": round((now_ns - p["ts"]) / 1e9, 2)} for p in reversed(hub.press_log)]
    buttons = hub.buttons.status() if hub.buttons else {
        "driver": "simulator" if sim else "none",
        "error": None if sim else "button reader not started",
        "buttons": {}}
    ring = hub.ring.status() if hub.ring else {"driver": "none", "error": "ring driver not started"}
    return {"mode": "simulator" if sim else "hardware", "buttons": buttons, "ring": ring,
            "nfc": hub.cards_status(), "presses": presses, "system": system(), "network": network(), "https": https_info(),
            "cloud": hub.cloud.status() if getattr(hub, "cloud", None) else None,
            "voice": hub.tts.view() if getattr(hub, "tts", None) else None,
            "phase": hub.game.phase,
            "buzz_test": hub.buzz_test_view() if getattr(hub, "buzz_test", None) else None}
