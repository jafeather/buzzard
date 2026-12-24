"""Wi-Fi networks the hub knows, from the settings page and the MCP tools.

On the Pi this drives NetworkManager with `nmcli` (the app's user is allowed to by the polkit
rule provision/files/buzzard-network.rules). In the simulator, or where nmcli is missing, a
pretend backend keeps networks in memory so the page and tools can be tried anywhere.

Joining a network can cut off the phone doing it (for example a phone on the BuzzardSetup
hotspot), so `connect` runs in the background and its outcome is kept in `job`; if it fails,
the previous connection, or the hotspot, is brought back.
"""
from __future__ import annotations

import asyncio
import logging
import shutil
import time

log = logging.getLogger("buzzard.wifi")

HOTSPOT = "BuzzardSetup"
HOTSPOT_PASSWORD = "buzzard1"   # same on every hub, so no TV is needed; set in provision/files/hotspot.sh
NEW_PRIORITY = 0        # same as the network set up in Raspberry Pi Imager; NetworkManager prefers the last one used


def split_terse(line: str) -> list[str]:
    """Split one line of `nmcli -t` output: fields are ':'-separated, with '\\:' and '\\\\' escaped."""
    out, cur, esc = [], [], False
    for ch in line:
        if esc:
            cur.append(ch)
            esc = False
        elif ch == "\\":
            esc = True
        elif ch == ":":
            out.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
    out.append("".join(cur))
    return out


def validate(ssid: str, password: str | None) -> tuple[str, str]:
    ssid = (ssid or "").strip()
    password = password or ""
    if not ssid or len(ssid.encode()) > 32:
        raise ValueError("network name must be 1 to 32 characters")
    if ssid == HOTSPOT:
        raise ValueError(f"{HOTSPOT} is the hub's own hotspot")
    if password and not 8 <= len(password) <= 63:
        raise ValueError("Wi-Fi passwords are 8 to 63 characters (leave it empty for an open network)")
    return ssid, password


class Job:
    """The latest connect attempt, shown on the settings page and the TV."""

    def __init__(self) -> None:
        self.ssid: str | None = None
        self.state = "idle"            # idle | connecting | connected | failed
        self.error: str | None = None
        self.at = 0.0

    def set(self, ssid, state, error=None):
        self.ssid, self.state, self.error, self.at = ssid, state, error, time.time()

    def view(self) -> dict | None:
        if self.state == "idle":
            return None
        return {"ssid": self.ssid, "state": self.state, "error": self.error, "at": self.at}


class Nmcli:
    """NetworkManager backend."""
    name = "networkmanager"

    def __init__(self, run=None) -> None:
        self._run = run or self._exec

    @staticmethod
    async def _exec(*args: str, timeout: float = 45) -> tuple[int, str, str]:
        proc = await asyncio.create_subprocess_exec(
            "nmcli", *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        try:
            out, err = await asyncio.wait_for(proc.communicate(), timeout)
        except asyncio.TimeoutError:
            proc.kill()
            return 124, "", "timed out"
        return proc.returncode, out.decode(errors="replace"), err.decode(errors="replace")

    async def run(self, *args: str, timeout: float = 45) -> str:
        code, out, err = await self._run(*args, timeout=timeout)
        if code != 0:
            raise RuntimeError((err or out).strip().removeprefix("Error: ") or f"nmcli failed ({code})")
        return out

    async def saved(self) -> list[dict]:
        """Saved Wi-Fi profiles (not the hotspot): name, ssid, priority, active."""
        out = await self.run("-t", "-f", "NAME,TYPE,AUTOCONNECT-PRIORITY,ACTIVE", "connection", "show")
        nets = []
        for line in out.splitlines():
            f = split_terse(line)
            if len(f) < 4 or f[1] != "802-11-wireless" or f[0] == HOTSPOT:
                continue
            ssid = (await self.run("-g", "802-11-wireless.ssid", "connection", "show", f[0])).strip()
            nets.append({"name": f[0], "ssid": ssid or f[0], "priority": int(f[2] or 0),
                         "active": f[3] == "yes"})
        return sorted(nets, key=lambda n: -n["priority"])

    async def status(self) -> dict:
        out = await self.run("-t", "-f", "TYPE,STATE,CONNECTION", "device", "status")
        wifi = eth = None
        for line in out.splitlines():
            typ, state, conn = (split_terse(line) + ["", "", ""])[:3]
            if typ == "wifi" and wifi is None:
                wifi = {"state": state, "connection": conn or None}
            if typ == "ethernet" and state == "connected":
                eth = conn
        hotspot = bool(wifi and wifi["connection"] == HOTSPOT)
        ssid = signal = None
        if wifi and wifi["state"] == "connected" and not hotspot:
            for n in await self.nearby(rescan=False):
                if n["in_use"]:
                    ssid, signal = n["ssid"], n["signal"]
        return {"wifi_connected": bool(ssid), "ssid": ssid, "signal": signal,
                "ethernet": eth, "hotspot": hotspot}

    async def nearby(self, rescan: bool = True) -> list[dict]:
        out = await self.run("-t", "-f", "IN-USE,SSID,SIGNAL,SECURITY", "device", "wifi", "list",
                             "--rescan", "yes" if rescan else "no", timeout=30)
        best: dict[str, dict] = {}
        for line in out.splitlines():
            use, ssid, sig, sec = (split_terse(line) + ["", "", "", ""])[:4]
            if not ssid or ssid == HOTSPOT:
                continue
            n = {"ssid": ssid, "signal": int(sig or 0), "secure": bool(sec and sec != "--"),
                 "in_use": use.strip() == "*"}
            if ssid not in best or n["signal"] > best[ssid]["signal"] or n["in_use"]:
                best[ssid] = n
        return sorted(best.values(), key=lambda n: -n["signal"])

    async def add(self, ssid: str, password: str) -> str:
        """Create or update the profile for ssid; returns the profile name."""
        existing = next((n for n in await self.saved() if n["ssid"] == ssid), None)
        sec = ["wifi-sec.key-mgmt", "wpa-psk", "wifi-sec.psk", password] if password else []
        if existing:
            args = ["connection", "modify", existing["name"], "connection.autoconnect", "yes"]
            if password:
                args += sec
            await self.run(*args)
            return existing["name"]
        await self.run("connection", "add", "type", "wifi", "con-name", ssid, "ssid", ssid,
                       "connection.autoconnect", "yes",
                       "connection.autoconnect-priority", str(NEW_PRIORITY), *sec)
        return ssid

    async def connect(self, name: str) -> None:
        await self.run("--wait", "40", "connection", "up", name, timeout=50)

    async def disconnect_restore(self, previous: str | None) -> None:
        """After a failed join: back to the previous network, or the hotspot."""
        try:
            await self.run("--wait", "30", "connection", "up", previous or HOTSPOT, timeout=40)
        except RuntimeError as e:
            log.error("couldn't restore %s: %s", previous or HOTSPOT, e)

    async def forget(self, name: str) -> None:
        await self.run("connection", "delete", name)


class Pretend:
    """Simulator backend: nothing touches the computer's real Wi-Fi."""
    name = "simulator"

    def __init__(self) -> None:
        self.nets = [{"name": "preconfigured", "ssid": "Home WiFi", "priority": 0, "active": True},
                     {"name": "Upstairs", "ssid": "Upstairs", "priority": 0, "active": False}]
        self.passwords: dict[str, str] = {}
        self.air = [("Home WiFi", 82, True), ("Upstairs", 74, True), ("Garage", 61, True),
                    ("Neighbors-5G", 38, True), ("CoffeeShop Guest", 20, False)]

    async def saved(self):
        return sorted([dict(n) for n in self.nets], key=lambda n: -n["priority"])

    async def status(self):
        act = next((n for n in self.nets if n["active"]), None)
        return {"wifi_connected": bool(act), "ssid": act and act["ssid"], "signal": 82 if act else None,
                "ethernet": None, "hotspot": False}

    async def nearby(self, rescan=True):
        act = next((n["ssid"] for n in self.nets if n["active"]), None)
        return [{"ssid": s, "signal": sig, "secure": sec, "in_use": s == act} for s, sig, sec in self.air]

    async def add(self, ssid, password):
        n = next((n for n in self.nets if n["ssid"] == ssid), None)
        if not n:
            self.nets.append({"name": ssid, "ssid": ssid, "priority": NEW_PRIORITY, "active": False})
        if password:
            self.passwords[ssid] = password
        return ssid

    async def connect(self, name):
        await asyncio.sleep(0.05)
        if self.passwords.get(name) == "wrongpassword":   # lets you try the failure path
            raise RuntimeError("Secrets were required, but not provided")
        for n in self.nets:
            n["active"] = n["name"] == name

    async def disconnect_restore(self, previous):
        for n in self.nets:
            n["active"] = n["name"] == previous

    async def forget(self, name):
        self.nets = [n for n in self.nets if n["name"] != name]


class WifiManager:
    def __init__(self, backend, on_change=None) -> None:
        self.backend = backend
        self.job = Job()
        self.on_change = on_change          # async callback, e.g. hub.broadcast
        self._lock = asyncio.Lock()

    async def _changed(self):
        if self.on_change:
            await self.on_change()

    async def overview(self, scan: bool = False) -> dict:
        st = await self.backend.status()
        res = {"backend": self.backend.name, **st, "saved": await self.backend.saved(),
               "job": self.job.view(),
               "setup_wifi": {"ssid": HOTSPOT, "password": HOTSPOT_PASSWORD, "url": "http://10.42.0.1/settings"}}
        if scan:
            try:
                res["nearby"] = await self.backend.nearby(rescan=True)
            except RuntimeError as e:      # e.g. can't scan while the hotspot uses the radio
                res["nearby"], res["scan_error"] = [], str(e)
        return res

    async def add(self, ssid: str, password: str | None, connect: bool = True) -> dict:
        ssid, password = validate(ssid, password)
        async with self._lock:
            name = await self.backend.add(ssid, password)
        log.info("Wi-Fi network saved: %s", ssid)
        if connect:
            st = await self.backend.status()
            previous = next((n["name"] for n in await self.backend.saved() if n["active"]), None)
            self.job.set(ssid, "connecting")
            await self._changed()
            asyncio.get_running_loop().create_task(self._join(name, ssid, previous, st["hotspot"]))
        return {"saved": ssid, "connecting": connect, "job": self.job.view()}

    async def _join(self, name, ssid, previous, was_hotspot):
        async with self._lock:
            try:
                await self.backend.connect(name)
                self.job.set(ssid, "connected")
                log.info("joined Wi-Fi %s", ssid)
            except Exception as e:  # wrong password, out of range, timeout
                msg = str(e) or type(e).__name__
                if "secrets" in msg.lower() or "802-1x" in msg.lower():
                    msg = "wrong password?"
                self.job.set(ssid, "failed", msg)
                log.warning("couldn't join Wi-Fi %s: %s", ssid, msg)
                await self.backend.disconnect_restore(None if was_hotspot else previous)
        await self._changed()

    async def forget(self, ssid: str) -> dict:
        async with self._lock:
            n = next((n for n in await self.backend.saved() if n["ssid"] == ssid), None)
            if not n:
                raise ValueError(f"no saved network called {ssid!r}")
            st = await self.backend.status()
            if n["active"] and not st["ethernet"]:
                raise ValueError(f"the hub is using {ssid} right now; join another network first")
            await self.backend.forget(n["name"])
        log.info("Wi-Fi network forgotten: %s", ssid)
        await self._changed()
        return {"forgotten": ssid}


def make(sim: bool, on_change=None) -> WifiManager:
    real = not sim and shutil.which("nmcli")
    return WifiManager(Nmcli() if real else Pretend(), on_change)
