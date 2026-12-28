"""System updates: the app's side (request, status, health) and the root script, with apt faked."""
import asyncio
import contextlib
import importlib.util
import json
import re
import subprocess
import types
from pathlib import Path

import pytest

from buzzard import os_update
from buzzard.hub import hub

PROVISION = Path(__file__).resolve().parents[2] / "provision"


@pytest.fixture
def script(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("os_update_script", PROVISION / "files/os-update.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    for name, f in {"REQUEST": "request", "STATUS": "state/status.json", "PENDING": "state/pending.json",
                    "LOCK": "lock", "HOLD": "hold", "ALERT": "state/alert.json"}.items():
        monkeypatch.setattr(m, name, tmp_path / f)
    monkeypatch.setattr(m.time, "sleep", lambda s: None)
    m.alerts, m.real_alert = [], m.alert
    monkeypatch.setattr(m, "alert", lambda title, text, tag, tries=6: m.alerts.append((title, text)))
    monkeypatch.setattr(m, "boot_id", lambda: m.boot)
    m.boot = "one"
    m.now = {"ok": {k: True for k in m.LABELS}, "games_count": 5}
    monkeypatch.setattr(m, "collect", lambda voice=True: json.loads(json.dumps(m.now)))
    monkeypatch.setattr(m, "playing", lambda: m.game)
    m.game = False
    monkeypatch.setattr(m, "under_voltage", lambda: False)
    monkeypatch.setattr(m.shutil, "disk_usage", lambda p: types.SimpleNamespace(free=9e9))
    m.calls, m.fail, m.sim = [], set(), "Inst chromium [1] (2)\nInst linux-image-rpi-v8 [1] (2)\nConf chromium\n"

    def sh(*cmd, timeout=30, env=None):
        line = " ".join(c for c in cmd if not c.startswith(("-o", "DPkg", "Dpkg", "-y", "-q")))
        m.calls.append(line)
        return subprocess.CompletedProcess(cmd, int(line in m.fail), m.sim if "-s" in cmd else "", "")
    monkeypatch.setattr(m, "sh", sh)
    return m


def status(m):
    return json.loads(m.STATUS.read_text())


def installed(m):
    return "apt-get full-upgrade" in m.calls


def test_update_restarts_then_reports_success(script):
    script.REQUEST.touch()
    script.run()
    assert not script.REQUEST.exists()
    assert installed(script) and "systemctl reboot" in script.calls
    assert script.calls.index("systemctl start buzzard-backup.service") < script.calls.index("apt-get full-upgrade")
    script.boot = "two"
    assert script.finish() == 0
    s = status(script)
    assert s["state"] == "ok" and s["last_ok"] and "2 updates" in s["message"]
    assert not script.PENDING.exists() and script.alerts[-1][0] == "Buzzard: system updated"


@pytest.mark.parametrize("part", ["app", "tv", "games", "packages", "kernel", "ring", "voice"])
def test_something_broke(script, monkeypatch, part):
    script.run()
    script.boot, script.now["ok"][part] = "two", False
    monkeypatch.setattr(script, "GIVE_UP_S", 0)
    monkeypatch.setattr(script.wait_healthy, "__defaults__", (0,))
    assert script.finish() == 1
    s = status(script)
    assert s["state"] == "failed" and script.LABELS[part] in s["message"] and script.LABELS[part] in script.alerts[-1][1]
    assert not script.PENDING.exists()


def test_broken_before_is_not_the_updates_fault(script):
    script.now["ok"].update(ring=False, relay=None)
    script.run()
    script.boot = "two"
    assert script.finish() == 0
    rows = {r["id"]: r["result"] for r in status(script)["checks"]}
    assert rows["ring"] == "same" and "relay" not in rows


def test_lost_games_fail_the_check(script, monkeypatch):
    script.run()
    script.boot, script.now["games_count"] = "two", 4
    monkeypatch.setattr(script.wait_healthy, "__defaults__", (0,))
    assert script.finish() == 1 and "Saved games" in status(script)["message"]


def test_refused_without_touching_anything(script):
    def refused(text):
        script.calls.clear()
        script.run()
        s = status(script)
        assert s["state"] == "refused" and text in s["message"] and not installed(script)
        assert not script.PENDING.exists() and not script.alerts
    script.HOLD.touch(); refused("paused"); script.HOLD.unlink()
    script.game = True; refused("game"); script.game = False
    script.now["ok"]["tv"] = False; refused("TV screen"); script.now["ok"]["tv"] = True
    script.sim = "Remv chromium [1]\n"; refused("chromium"); script.sim = "Inst a [1]\n"
    for cmd, text in {"apt-get update": "online", "apt-get --download-only full-upgrade": "download",
                      "systemctl start buzzard-backup.service": "backup"}.items():
        script.fail = {cmd}
        refused(text)
    assert script.calls.count("apt-mark hold rpi-eeprom") == script.calls.count("apt-mark unhold rpi-eeprom")


def test_nothing_to_update_means_no_restart(script):
    script.sim = ""
    assert script.run() == 0
    assert status(script)["message"] == "Already up to date." and "systemctl reboot" not in script.calls


def test_failed_install_is_reported_and_not_restarted(script):
    script.fail = {"apt-get full-upgrade"}
    assert script.run() == 1
    assert status(script)["state"] == "failed" and script.alerts and "systemctl reboot" not in script.calls


def test_power_cut_while_installing_is_finished_at_startup(script):
    script.PENDING.parent.mkdir(parents=True)
    script.PENDING.write_text(json.dumps({"boot_id": "one", "before": script.now, "packages": 2, "phase": "installing"}))
    script.boot = "two"
    assert script.finish() == 0
    assert any("--configure -a" in c for c in script.calls) and status(script)["state"] == "ok"


def test_check_does_nothing_before_the_restart(script):
    script.PENDING.parent.mkdir(parents=True)
    script.PENDING.write_text(json.dumps({"boot_id": "one", "phase": "installing"}))
    assert script.finish() == 0 and script.PENDING.exists()


def test_newest_kernel_must_be_running(script):
    images = ["vmlinuz-6.12.9+rpt-rpi-v8", "vmlinuz-6.12.47+rpt-rpi-v8", "vmlinuz-6.18.1+rpt-rpi-2712"]
    assert script.kernel_ok("6.12.47+rpt-rpi-v8", images) is True
    assert script.kernel_ok("6.12.9+rpt-rpi-v8", images) is False
    assert script.kernel_ok("6.8.0-generic", images) is None


def test_packages_buzzard_installs_are_protected(script):
    text = (PROVISION / "site.yml").read_text().split("packages:", 1)[1].split("# Piper", 1)[0]
    wanted = set(re.findall(r"^      - ([\w.-]+)", text, re.M)) - {"cec-utils", "fonts-noto-color-emoji"}
    assert len(wanted) > 8 and wanted <= script.KEEP


# --- the app's side ------------------------------------------------------------------------------
@pytest.fixture
def on_pi(tmp_path, monkeypatch):
    unit = tmp_path / "unit"
    unit.touch()
    monkeypatch.setattr(os_update, "UNIT", unit)
    monkeypatch.setattr(os_update, "ALLOWED", unit)
    monkeypatch.setattr(os_update, "STATE_DIR", tmp_path)
    monkeypatch.setattr(os_update, "HOLD", tmp_path / "hold")
    yield tmp_path
    os_update._request().unlink(missing_ok=True)


def test_simulator_cannot_update(client):
    assert client.get("/api/os-update").json()["available"] is False
    assert client.post("/api/os-update", json={"confirm": True}).status_code == 409


def test_off_until_the_owner_allows_it(client, on_pi, monkeypatch):
    monkeypatch.setattr(os_update, "ALLOWED", on_pi / "allow")
    assert client.get("/api/os-update").json()["available"] is False
    assert client.post("/api/os-update", json={"confirm": True}).status_code == 409
    assert not os_update._request().exists()


def test_request_once_and_only_when_confirmed(client, on_pi, monkeypatch):
    monkeypatch.setattr(hub.game, "started", False)
    assert client.post("/api/os-update").status_code == 422
    assert client.post("/api/os-update", json={"confirm": False}).status_code == 400
    assert not os_update._request().exists()
    assert client.post("/api/os-update", json={"confirm": True}).json()["state"] == "running"
    assert os_update._request().exists()
    assert client.post("/api/os-update", json={"confirm": True}).status_code == 409


def test_not_during_a_game(client, on_pi, monkeypatch):
    monkeypatch.setattr(hub.game, "started", True)
    monkeypatch.setattr(hub.game, "phase", "board")
    monkeypatch.setattr(hub, "last_activity", os_update.time.monotonic())
    r = client.post("/api/os-update", json={"confirm": True})
    assert r.status_code == 409 and "game" in r.json()["detail"]


def test_power_cut_before_installing_does_not_block_forever(on_pi):
    (on_pi / "status.json").write_text(json.dumps({"state": "running", "message": "Downloading", "boot_id": "old"}))
    assert os_update.status()["state"] == "refused"
    (on_pi / "pending.json").touch()
    assert os_update.status()["state"] == "running"


def test_two_copies_need_no_permission_and_can_go_back(client, on_pi, monkeypatch):
    monkeypatch.setattr(os_update, "ALLOWED", on_pi / "allow")
    monkeypatch.setattr(os_update, "_two_copies", lambda: True)
    monkeypatch.setattr(hub.game, "started", False)
    s = client.get("/api/os-update").json()
    assert s["available"] and s["can_undo"] and s["monthly"] and not s["can_go_back"] and not s["overdue"]
    back = {"confirm": True, "action": "back"}
    assert client.post("/api/os-update", json=back).status_code == 409
    old = os_update.time.time() - 46 * 86400
    (on_pi / "spare.json").write_text(json.dumps({"usable": True, "same": False, "first": old}))
    s = client.get("/api/os-update").json()
    assert s["can_go_back"] and s["overdue"]
    assert client.post("/api/os-update", json=back).status_code == 200
    assert os_update._request().read_text() == "back"


def test_health_sees_the_hubs_own_tv_only(client):
    assert client.get("/api/health").json()["tv_connected_s"] == 0
    with client.websocket_connect("/ws?page=tv") as ws:
        ws.receive_text()
        assert len(hub.local_tvs) == 1
    with client.websocket_connect("/ws?page=tv", headers={"x-forwarded-for": "10.0.0.2"}) as ws:
        ws.receive_text()
        assert not hub.local_tvs
    h = asyncio.run(os_update.health(hub, sim=True))
    assert h["games"] > 0 and h["voice"] is None


def test_cloud_assistants_cannot_update():
    from buzzard.mcp_server import CLOUD_HOST_TOOLS, CLOUD_TOOLS, mcp
    assert "os_update" in {t.name for t in asyncio.run(mcp.list_tools())}
    assert "os_update" not in CLOUD_TOOLS | CLOUD_HOST_TOOLS


# --- two copies of the system: trying the spare one ----------------------------------------------
@pytest.fixture
def two(script, monkeypatch, tmp_path):
    """A hub running copy A. `two.root` is the root partition of the running copy."""
    c = types.SimpleNamespace(root=4, default="A", trial=[], copied=0, log=[], info={}, Stop=type("Stop", (Exception,), {}),
                              SPARE_INFO=tmp_path / "state/spare.json", check_spare=lambda d: None)
    spec = {4: ("A", 2, 4), 5: ("B", 3, 5)}
    c.layout = lambda: None
    c.slots = lambda d: (spec[c.root], spec[9 - c.root])
    c.make_default = lambda d, slot: setattr(c, "default", slot[0])
    c.restart = lambda trial: c.trial.append(trial)

    def copy(d):
        c.copied += 1

    def try_spare(d, before, packages=0, kind="try"):
        now, spare = c.slots(d)
        script.write(script.PENDING, {"phase": "trial", "trial": spare[0], "from": now[0], "before": before,
                                      "packages": packages, "kind": kind})
        c.log.append(f"try {kind}")
        c.restart(True)
        raise Restarted

    @contextlib.contextmanager
    def inside_spare(d):
        c.log.append("inside")
        yield lambda *cmd: ("chroot", "/spare", *cmd)
        c.log.append("outside")
    c.copy, c.try_spare, c.inside_spare = copy, try_spare, inside_spare
    c.note_spare = lambda usable, same=False: c.info.update(usable=usable, same=same)
    c.spare_info = lambda: c.info
    c.take_settings = lambda d: c.log.append("settings")
    monkeypatch.setattr(script, "card", lambda: c)
    monkeypatch.setattr(script.wait_healthy, "__defaults__", (0,))
    with pytest.raises(Restarted):
        script.trial()
    script.boot = "two"
    return c


class Restarted(BaseException):
    """The hub went off here."""


def test_a_working_copy_is_kept(script, two):
    assert two.copied == 1 and two.trial == [True] and two.default == "A"
    script.write(script.PENDING, {"phase": "trial", "trial": "B", "from": "A", "before": script.now})
    two.root = 5
    assert script.finish() == 0
    assert two.default == "B" and status(script)["state"] == "ok" and not script.PENDING.exists()


def test_a_broken_copy_is_undone(script, two):
    script.write(script.PENDING, {"phase": "trial", "trial": "B", "from": "A", "before": script.now})
    two.root, script.now["ok"]["tv"] = 5, False
    assert script.finish() == 1
    assert two.trial == [True, False] and two.default == "A"        # a normal start: back to A
    two.root, script.boot = 4, "three"
    assert script.finish() == 1
    s = status(script)
    assert s["state"] == "failed" and "TV screen" in s["message"] and script.alerts[-1][0].endswith("undone")
    assert not script.PENDING.exists() and two.default == "A"


def test_a_copy_that_never_started_is_reported(script, two):
    script.write(script.PENDING, {"phase": "trial", "trial": "B", "from": "A", "before": script.now})
    assert script.finish() == 1                                     # still A
    assert "didn't start" in status(script)["message"]


def test_nothing_is_tried_on_a_broken_hub(script, two):
    script.now["ok"]["app"] = False
    assert script.trial() == 1
    assert two.copied == 1 and status(script)["state"] == "refused"


def test_an_update_goes_to_the_spare_copy_only(script, two):
    script.PENDING.unlink()
    script.calls.clear()
    two.log.clear()
    with pytest.raises(Restarted):
        script.run()
    assert not installed(script)                                    # the running system stays as it is
    assert "chroot /spare apt-get --no-download full-upgrade" in script.calls
    assert two.log == ["inside", "outside", "settings", "try update"] and two.info["usable"]
    assert script.calls.index("apt-get --download-only full-upgrade") < len(script.calls) - 1
    assert "apt-mark unhold rpi-eeprom" in script.calls and "chroot /spare apt-mark unhold rpi-eeprom" in script.calls
    two.root, script.boot = 5, "three"
    assert script.finish() == 0
    assert status(script)["message"] == "Installed 2 updates. Buzzard is working." and two.default == "B"
    assert two.info == {"usable": True, "same": False}              # the old system can be gone back to


def test_a_bad_update_is_undone_and_said_so(script, two):
    script.PENDING.unlink()
    with pytest.raises(Restarted):
        script.run()
    two.root, script.boot, script.now["ok"]["app"] = 5, "three", False
    assert script.finish() == 1
    two.root, script.boot = 4, "four"
    assert script.finish() == 1
    s = status(script)
    assert "undone" in s["message"] and "Buzzard app" in s["message"] and two.default == "A" and not two.info["usable"]


def test_an_install_that_fails_changes_nothing(script, two):
    script.PENDING.unlink()
    script.fail = {"chroot /spare apt-get --no-download full-upgrade"}
    assert script.run() == 1
    s = status(script)
    assert s["state"] == "refused" and "still runs" in s["message"] and s["last_try"] and script.alerts
    assert not script.PENDING.exists() and "try update" not in two.log


def test_go_back_on_request(script, two):
    script.PENDING.unlink()
    script.REQUEST.write_text("back")
    assert script.run() == 1 and "no previous system" in status(script)["message"]      # only a plain copy there
    two.info = {"usable": True, "same": False}
    two.log.clear()
    script.REQUEST.write_text("back")
    with pytest.raises(Restarted):
        script.run()
    assert two.log == ["settings", "try back"] and two.copied == 1 and not script.REQUEST.exists()
    two.root, script.boot = 5, "three"
    assert script.finish() == 0 and "previous system" in status(script)["message"]


def test_a_crash_in_the_check_goes_back_once(script, two, monkeypatch):
    two.root = 5
    monkeypatch.setattr(script, "wait_healthy", lambda before: 1 / 0)
    assert script.finish() == 1
    assert script.calls[-1] == "systemctl reboot" and two.default == "A" and script.PENDING.exists()
    two.root, script.boot = 4, "three"
    assert script.finish() == 1 and "ZeroDivisionError" in status(script)["message"] and not script.PENDING.exists()


def test_a_request_file_is_not_trusted(script, tmp_path):
    (tmp_path / "secret").write_text("back")
    script.REQUEST.symlink_to(tmp_path / "secret")
    assert script.take_request() == "update" and not script.REQUEST.is_symlink() and (tmp_path / "secret").exists()


def test_monthly_only_at_night_and_only_when_due(script, two, monkeypatch):
    script.PENDING.unlink()
    ran, day, synced = [], 86400, ["yes"]
    real = script.sh
    monkeypatch.setattr(script, "run", lambda: ran.append(1) or 0)
    monkeypatch.setattr(script, "sh", lambda *c, **k: types.SimpleNamespace(stdout=synced[0], returncode=0)
                        if c[0] == "timedatectl" else real(*c, **k))

    def at(hour, **s):
        ran.clear()
        monkeypatch.setattr(script.time, "localtime", lambda *a: types.SimpleNamespace(tm_hour=hour))
        now = script.time.time()
        script.write(script.STATUS, {k: now - v * day for k, v in s.items()})
        script.monthly()
        return bool(ran)
    assert at(4, last_ok=31) and not at(4, last_ok=29) and not at(17, last_ok=99)
    assert not at(4, last_ok=40, last_try=2) and at(4, last_ok=40, last_try=8)
    assert not at(4)                                                # a new hub: starts counting now
    assert json.loads(two.SPARE_INFO.read_text())["first"]
    two.info = {"first": script.time.time() - 31 * day}
    assert at(4)
    synced[0] = "no"
    assert not at(4, last_ok=31)
    synced[0] = "yes"
    monkeypatch.setattr(script, "card", lambda: None)
    assert not at(4, last_ok=31)


def test_an_undelivered_alert_waits_for_the_app(script, monkeypatch, tmp_path):
    monkeypatch.setattr(script, "TAILNET", PROVISION.parent / "software/buzzard/tailnet.py")
    monkeypatch.setenv("PATH", str(tmp_path))                       # no tailscale here
    script.real_alert("Buzzard: system updated", "It works", "bug")
    assert json.loads(script.ALERT.read_text())["title"] == "Buzzard: system updated"
    monkeypatch.setattr(script, "TAILNET", tmp_path / "missing.py")  # a broken release must not stop an undo
    assert script.real_alert("t", "x", "bug") is False
