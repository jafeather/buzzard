#!/usr/bin/env python3
"""Update Raspberry Pi OS (and every other system package), restart, and check that Buzzard still works.

    os-update.py run      check the hub, install updates, restart       (buzzard-os-update.service)
    os-update.py finish   after the restart: check again and report     (buzzard-os-check.service)
    os-update.py trial    on a hub with two copies of the system: copy the running one to the spare and
                          try it (buzzard-system try). `finish` keeps it, or restarts into the old one
    os-update.py check    print the health check; changes nothing

Runs as root. Started from the settings page or the os_update MCP tool: the app only creates the
REQUEST file, and buzzard-os-update.path starts `run`. Progress and the result are in STATUS, which
the app shows. The result also goes to the owner's inbox (docs/deploy.md §6c).

It updates the system that is running, so a bad update is reported, NOT undone. Undo needs two
copies of the system (docs/deploy.md, "System updates"). The app's own updater is update.sh; the two
share LOCK, and update.sh also waits while PENDING exists.

Standard library only: it must run when the app's own Python packages don't.
"""
from __future__ import annotations

import fcntl
import importlib.machinery
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import time
import traceback
import urllib.request
from pathlib import Path

REQUEST = Path("/var/lib/buzzard/os-update.request")    # made by the app; only its existence matters
STATE = Path("/var/lib/buzzard-os")                     # root's; the app can read it. Both copies share it
STATUS = STATE / "status.json"
PENDING = STATE / "pending.json"                        # an update is under way; survives the restart
LOCK = Path("/run/buzzard-update.lock")                 # shared with update.sh
HOLD = Path("/etc/buzzard/hold")
ALERT = STATE / "alert.json"                             # an alert the app still has to deliver
TAILNET = Path("/opt/buzzard/app/software/buzzard/tailnet.py")
APP = "http://localhost"
NEEDED_FREE = 1_500_000_000
STABLE_S = 180          # the app must have run this long without a restart
TV_S = 60               # and the TV page must have stayed connected this long
GIVE_UP_S = 600
IDLE_S = 1800           # a game nobody touched for this long doesn't count (same as update.sh)

# Buzzard can't run without these, so an update that would remove one is refused (see site.yml).
KEEP = {"chromium", "cage", "python3", "python3-venv", "python3-libgpiod", "python3-spidev", "network-manager",
        "dnsmasq-base", "polkitd", "git", "ansible-core", "jq", "curl", "tailscale", "avahi-daemon", "raspi-firmware",
        "nginx", "certbot", "python3-certbot-dns-cloudflare", "alsa-utils", "ffmpeg", "libcairo2"}

LABELS = {"app": "Buzzard app", "tv": "TV screen", "games": "Saved games", "packages": "System packages",
          "kernel": "New kernel in use", "buttons": "Buttons", "ring": "Light ring", "sound": "TV sound device",
          "voice": "Read-aloud voice", "network": "Network", "tailscale": "Tailscale", "https": "HTTPS",
          "relay": "Cloud AI relay"}
MUST = ("app", "tv", "games", "packages", "kernel")     # the rest fail only if they worked before


class Stop(Exception):
    """A reason to end the update that the owner should read."""


def sh(*cmd: str, timeout: float = 30, env: dict | None = None) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                              env={**os.environ, "LC_ALL": "C", **(env or {})})
    except (OSError, subprocess.TimeoutExpired) as e:
        return subprocess.CompletedProcess(cmd, 124, "", str(e))


def get(path: str, timeout: float = 5) -> dict | None:
    try:
        with urllib.request.urlopen(APP + path, timeout=timeout) as r:
            return json.load(r)
    except (OSError, ValueError):
        return None


def read(path: Path) -> dict:
    try:
        d = json.loads(path.read_text())
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def write(path: Path, data: dict) -> None:
    """Whole file or nothing, and on the card before we go on (a restart may follow)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w") as f:
        json.dump(data, f)
        f.flush()
        os.fsync(f.fileno())
    os.chmod(tmp, 0o644)
    os.replace(tmp, path)


def say(state: str, message: str, **more) -> None:
    """state: running, ok, failed or refused (nothing was changed)."""
    print(f"[{state}] {message}", flush=True)
    write(STATUS, {**read(STATUS), "state": state, "message": message, "at": time.time(), **more})


def boot_id() -> str:
    try:
        return Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    except OSError:
        return ""


# --- the health check ---------------------------------------------------------------------------
def app_running_s() -> float:
    """Seconds since the app's process last started; 0 if it isn't running."""
    out = sh("systemctl", "show", "buzzard.service", "-p", "ActiveState", "-p", "ActiveEnterTimestampMonotonic").stdout
    v = dict(line.split("=", 1) for line in out.splitlines() if "=" in line)
    if v.get("ActiveState") != "active":
        return 0
    return max(0.0, time.monotonic() - int(v.get("ActiveEnterTimestampMonotonic") or 0) / 1e6)


def kernel_ok(running: str, images: list[str]) -> bool | None:
    """Is the newest installed kernel of the running kind (…-v8, …-2712) the one running?"""
    kind = re.search(r"-rpi-\w+$", running)
    if not kind:
        return None
    same = [i.removeprefix("vmlinuz-") for i in images if i.endswith(kind.group())]
    if not same:
        return None
    return max(same, key=_version) == running


def _version(name: str) -> list[int]:
    return [int(n) for n in re.findall(r"\d+", name)]


def collect(voice: bool = True) -> dict:
    """What works now: {"app": True, "ring": False, "https": None, ...}. None = not set up here."""
    h = get("/api/health" + ("?voice=1" if voice else ""), timeout=90) or {}
    audit = sh("dpkg", "--audit", timeout=60)
    route = sh("ip", "route", "show", "default").stdout.strip()
    out = {
        "app": bool(h) and app_running_s() >= STABLE_S,
        "tv": (h.get("tv_connected_s") or 0) >= TV_S,
        "games": h.get("games") is not None,
        "packages": audit.returncode == 0 and not audit.stdout.strip(),
        "kernel": kernel_ok(os.uname().release, [p.name for p in Path("/boot").glob("vmlinuz-*")]),
        "buttons": h.get("buttons"), "ring": h.get("ring"), "voice": h.get("voice"), "relay": h.get("relay"),
        "sound": "vc4hdmi0" in _text("/proc/asound/cards"),
        "network": bool(route),
        "tailscale": None, "https": None,
    }
    if shutil.which("tailscale"):
        try:
            out["tailscale"] = json.loads(sh("tailscale", "status", "--json").stdout).get("BackendState") == "Running"
        except (ValueError, AttributeError):
            out["tailscale"] = False
    if sh("systemctl", "is-enabled", "-q", "nginx.service").returncode == 0:
        out["https"] = sh("systemctl", "is-active", "-q", "nginx.service").returncode == 0
    return {"ok": out, "games_count": h.get("games")}


def _text(path: str) -> str:
    try:
        return Path(path).read_text()
    except OSError:
        return ""


def judge(before: dict, after: dict) -> list[dict]:
    """The checks for the settings page. MUST ones have to pass; others only if they passed before."""
    b, a = before.get("ok", {}), after["ok"]
    n0, n1 = before.get("games_count"), after.get("games_count")
    rows = []
    for k, label in LABELS.items():
        now, was = a.get(k), b.get(k)
        if k == "games" and now and n0 is not None and n1 < n0:
            now = False
        if now is None and not was:             # not set up on this hub
            continue
        failed = not now and (k in MUST or bool(was))
        rows.append({"id": k, "label": label, "result": "ok" if now else "failed" if failed else "same",
                     **({} if now or failed else {"note": "wasn't working before the update either"})})
    return rows


def bad(rows: list[dict]) -> str:
    return ", ".join(r["label"] for r in rows if r["result"] == "failed")


def wait_healthy(before: dict, give_up_s: float = GIVE_UP_S) -> list[dict]:
    """Check until everything passes, or for at most give_up_s."""
    end = time.monotonic() + give_up_s
    while True:
        rows = judge(before, collect())
        if not bad(rows) or time.monotonic() >= end:
            return rows
        time.sleep(15)


# --- telling the owner --------------------------------------------------------------------------
def alert(title: str, text: str, tag: str, tries: int = 6) -> bool:
    """Send to the owner's inbox on Tailscale (tailnet.py). It may still be connecting, so try for a minute;
    after that the app keeps trying (feedback.py)."""
    ALERT.unlink(missing_ok=True)               # an older one no longer matters
    try:
        spec = importlib.util.spec_from_file_location("tailnet", TAILNET)
        m = importlib.util.module_from_spec(spec)
        sys.dont_write_bytecode = True
        spec.loader.exec_module(m)
        for i in range(tries):
            if not (why := m.send(title, text, tag)):
                return True
            if why == m.NO_INBOX:
                break
            if i + 1 < tries:
                time.sleep(10)
    except Exception:                           # noqa: BLE001 - never let an alert stop an update or an undo
        traceback.print_exc()
    write(ALERT, {"at": time.time(), "title": title, "text": text, "tag": tag})
    return False


# --- the update ----------------------------------------------------------------------------------
APT = ("apt-get", "-y", "-q", "-o", "DPkg::Lock::Timeout=600",
       "-o", "Dpkg::Options::=--force-confdef", "-o", "Dpkg::Options::=--force-confold")
APT_ENV = {"DEBIAN_FRONTEND": "noninteractive", "APT_LISTCHANGES_FRONTEND": "none", "NEEDRESTART_SUSPEND": "1"}


def apt(*args: str, timeout: float = 7200) -> subprocess.CompletedProcess:
    p = sh(*APT, *args, timeout=timeout, env=APT_ENV)
    if "-s" not in args:
        print(p.stdout[-4000:], p.stderr[-4000:], sep="\n", flush=True)
    return p


def plan(simulated: str) -> tuple[list[str], list[str]]:
    """(packages to install or upgrade, packages to remove) from `apt-get -s full-upgrade`."""
    return re.findall(r"^Inst (\S+)", simulated, re.M), re.findall(r"^Remv (\S+)", simulated, re.M)


def playing() -> bool:
    s = get("/api/state")
    g = (s or {}).get("game") or {}
    return bool(g.get("started") and g.get("phase") != "done" and (s.get("idle_s") or 0) < IDLE_S)


def under_voltage() -> bool:
    out = sh("vcgencmd", "get_throttled").stdout.strip()
    try:
        return bool(int(out.split("=")[1], 16) & 1)
    except (IndexError, ValueError):
        return False


def reason_not_to() -> str:
    if HOLD.exists():
        return "Updates are paused on this hub (/etc/buzzard/hold)."
    if playing():
        return "A game is being played. Try again when it's over."
    if shutil.disk_usage("/").free < NEEDED_FREE:
        return "The microSD card is too full: updating needs 1.5 GB free. See Storage on the diagnostics page."
    if under_voltage():
        return "The power supply is too weak right now (under-voltage), so updating isn't safe."
    return ""


def run() -> int:
    REQUEST.unlink(missing_ok=True)         # first, or the .path unit would start this again
    started = time.time()
    write(STATUS, {"started_at": started, "boot_id": boot_id(), "last_ok": read(STATUS).get("last_ok")})
    say("running", "Waiting for another update to finish")
    lock = open(LOCK, "w")
    for _ in range(150):                    # Buzzard's own update takes a few minutes
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            break
        except OSError:
            time.sleep(10)
    else:
        say("refused", "Another update is still running. Try again later.")
        return 1
    changed = False
    try:
        if why := reason_not_to():
            raise Stop(why)
        say("running", "Checking that Buzzard works now")
        before = collect()
        if problems := bad([r for r in judge({}, before) if r["id"] != "kernel"]):
            raise Stop(f"Not updated, because something needs fixing first: {problems}. "
                       "If the hub was just switched on, wait a few minutes and try again.")
        if sh("systemctl", "start", "buzzard-backup.service", timeout=600).returncode:
            raise Stop("Not updated: the backup of your games failed.")

        say("running", "Looking for updates")
        if apt("update").returncode:
            raise Stop("Couldn't get the list of updates. Is the hub online?")
        # The Pi's boot chip firmware can't be put back by reinstalling the card: leave it alone.
        held = "rpi-eeprom" in sh("apt-mark", "showhold").stdout.split()
        if not held:
            sh("apt-mark", "hold", "rpi-eeprom")
        try:
            sim = apt("-s", "full-upgrade")
            if sim.returncode:
                raise Stop("The updates don't fit together right now. Try again in a few days.")
            new, gone = plan(sim.stdout)
            if lost := KEEP & {g.split(":")[0] for g in gone}:
                raise Stop(f"Not updated: it would remove something Buzzard needs ({', '.join(sorted(lost))}).")
            if not new and not gone:
                say("ok", "Already up to date.", finished_at=time.time(), last_ok=time.time(), packages=0, checks=[])
                return 0
            say("running", f"Downloading {len(new)} updates", packages=len(new))
            if apt("--download-only", "full-upgrade").returncode:
                raise Stop("The download failed. Nothing was installed.")
            if playing():
                raise Stop("A game started, so nothing was installed. Try again when it's over.")
            pending = {"boot_id": boot_id(), "before": before, "packages": len(new), "phase": "installing"}
            write(PENDING, pending)
            changed = True
            say("running", f"Installing {len(new)} updates. Don't unplug the hub.")
            if apt("full-upgrade").returncode and not repair():
                raise Stop("Some updates didn't install. The hub wasn't restarted.")
        finally:
            if not held:
                sh("apt-mark", "unhold", "rpi-eeprom")
        apt("clean")

        while playing():
            say("running", "Installed. The hub restarts when the game is over.")
            time.sleep(60)
        write(PENDING, {**pending, "phase": "restarting"})
        say("running", "Restarting")
        os.sync()
        if sh("systemctl", "reboot").returncode:
            raise Stop("The updates are installed, but the hub couldn't restart itself. Restart it.")
        time.sleep(300)                     # keep the lock until the restart stops us
        raise Stop("The updates are installed, but the hub didn't restart. Restart it.")
    except Stop as e:
        return end_badly(str(e), changed)
    except Exception as e:                  # noqa: BLE001 - never leave the page on "running"
        traceback.print_exc()
        return end_badly(f"The update stopped unexpectedly ({type(e).__name__}).", changed)


def repair() -> bool:
    """Finish a half-done install."""
    sh("dpkg", "--force-confdef", "--force-confold", "--configure", "-a", timeout=1800, env=APT_ENV)
    return apt("-f", "install").returncode == 0 and apt("full-upgrade").returncode == 0


def end_badly(message: str, changed: bool) -> int:
    if changed:                             # a later restart by hand still gets the health check
        say("failed", message, finished_at=time.time(), checks=[])
        alert("Buzzard: system update failed", message, "warning")
    else:
        say("refused", message, finished_at=time.time(), checks=[])
    return 1


def card():
    """buzzard-system as a module, or None on a hub with one copy of the system."""
    path = Path("/usr/local/bin/buzzard-system")
    if not path.exists():
        return None
    loader = importlib.machinery.SourceFileLoader("buzzard_system", str(path))
    m = importlib.util.module_from_spec(importlib.util.spec_from_loader("buzzard_system", loader))
    sys.dont_write_bytecode = True
    loader.exec_module(m)
    return m if m.two_copies(m.layout()) else None


def trial() -> int:
    """Copy the running system to the spare copy, and try that one."""
    lock = open(LOCK, "w")
    fcntl.flock(lock, fcntl.LOCK_EX)
    write(STATUS, {"started_at": time.time(), "boot_id": boot_id(), "last_ok": read(STATUS).get("last_ok")})
    try:
        if not (c := card()):
            raise Stop("This hub has only one copy of the system.")
        if why := reason_not_to():
            raise Stop(why)
        say("running", "Checking that Buzzard works now")
        before = collect()
        if problems := bad(judge({}, before)):
            raise Stop(f"Not started, because something needs fixing first: {problems}. "
                       "If the hub was just switched on, wait a few minutes and try again.")
        say("running", "Copying the system")
        c.copy(c.layout())
        if playing():
            raise Stop("A game started, so the hub wasn't restarted.")
        say("running", "Restarting into the other copy")
        c.try_spare(c.layout(), before)
        time.sleep(300)                     # keep the lock until the restart stops us
        raise Stop("The hub didn't restart. Restart it.")
    except Exception as e:                  # noqa: BLE001
        PENDING.unlink(missing_ok=True)
        say("refused", str(e) or type(e).__name__, finished_at=time.time(), checks=[])
        return 1


def finish_trial(pending: dict) -> int:
    """Running after a trial start (keep this copy, or go back), or after going back (say so)."""
    c = card()
    d = c.layout()
    now, _ = c.slots(d)
    if now[0] == pending["trial"]:
        say("running", "Checking that Buzzard works on the new copy")
        rows = wait_healthy(pending.get("before") or {})
        if problems := bad(rows):
            say("running", "Something isn't working. Going back to the old copy", checks=rows)
            write(PENDING, {**pending, "boot_id": boot_id(), "problems": problems, "checks": rows})
            c.restart(trial=False)          # a normal start still uses the old copy
            time.sleep(300)
            return 1
        c.make_default(d, now)
        done, checks = True, rows
    else:
        done, checks = False, pending.get("checks") or []
    PENDING.unlink(missing_ok=True)
    if done:
        say("ok", "The new copy of the system works, and the hub now uses it.", finished_at=time.time(),
            last_ok=time.time(), checks=checks)
        alert("Buzzard: system updated", "The new copy of the system works.", "white_check_mark")
        return 0
    why = f"not working: {pending['problems']}" if pending.get("problems") else "the new copy didn't start"
    say("failed", f"Undone ({why}). The hub is back on the old copy.", finished_at=time.time(), checks=checks)
    alert("Buzzard: system update undone", f"The hub went back to the old copy; {why}.", "warning")
    return 1


def finish() -> int:
    """After the restart. Also after a power cut partway through installing."""
    pending = read(PENDING)
    if pending.get("boot_id") == boot_id():     # not restarted yet
        return 0
    lock = open(LOCK, "w")
    fcntl.flock(lock, fcntl.LOCK_EX)
    if pending.get("trial"):
        return finish_trial(pending)
    try:
        if pending.get("phase") == "installing":
            say("running", "The hub restarted during the update; finishing it")
            repair()
        say("running", "Checking that Buzzard works after the update")
        rows = wait_healthy(pending.get("before") or {})
        n = pending.get("packages", 0)
        if problems := bad(rows):
            say("failed", f"Installed {n} updates, but this isn't working: {problems}.",
                finished_at=time.time(), checks=rows)
            alert("Buzzard: problem after the system update", f"Not working: {problems}.\n"
                  "This hub can't undo a system update. Open /diag, or see docs/deploy.md.", "warning")
            return 1
        say("ok", f"Installed {n} updates. Buzzard is working.", finished_at=time.time(), last_ok=time.time(), checks=rows)
        alert("Buzzard: system updated", f"Installed {n} updates. Buzzard is working.\n"
              "Software can't press the buttons or hear the TV: open /diag for a quick look.", "white_check_mark")
        return 0
    except Exception as e:                  # noqa: BLE001
        traceback.print_exc()
        say("failed", f"The check after the update stopped unexpectedly ({type(e).__name__}).", finished_at=time.time())
        return 1
    finally:
        PENDING.unlink(missing_ok=True)


def main() -> int:
    cmd = sys.argv[1] if len(sys.argv) == 2 else ""
    if cmd == "check":
        rows = judge({}, collect())
        print(json.dumps(rows, indent=2))
        return 1 if bad(rows) else 0
    if cmd in ("run", "finish", "trial"):
        return {"run": run, "finish": finish, "trial": trial}[cmd]()
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
