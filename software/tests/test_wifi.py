"""Wi-Fi from the host page / MCP: nmcli parsing, the NetworkManager backend against scripted
nmcli replies, the join-or-fall-back flow, and the HTTP + MCP surfaces (simulator backend)."""
import asyncio
import re
import time
from pathlib import Path

import pytest

from buzzard import wifi
from buzzard.wifi import Nmcli, WifiManager, split_terse, validate


def test_split_terse_handles_escapes():
    assert split_terse(r"*:My\:Net:80:WPA2") == ["*", "My:Net", "80", "WPA2"]
    assert split_terse(r"a\\b:c") == ["a\\b", "c"]
    assert split_terse("::") == ["", "", ""]


def test_validate():
    assert validate(" Grandma ", "longenough") == ("Grandma", "longenough")
    assert validate("Cafe", "") == ("Cafe", "")
    for bad in [("", "x" * 8), ("x" * 33, ""), ("ok", "short"), ("BuzzardSetup", "")]:
        with pytest.raises(ValueError):
            validate(*bad)


class FakeNM:
    """Scripted nmcli: records calls, answers like NetworkManager does."""

    def __init__(self, join_ok=True, hotspot=False):
        self.calls = []
        self.join_ok = join_ok
        self.hotspot = hotspot
        self.profiles = {"preconfigured": ("Home WiFi", 30), "Upstairs": ("Upstairs", 20)}

    async def __call__(self, *args, timeout=45):
        self.calls.append(args)
        a = " ".join(args)
        if a.startswith("-t -f NAME,TYPE,AUTOCONNECT-PRIORITY,ACTIVE connection show"):
            rows = [f"{n}:802-11-wireless:{p}:{'yes' if n == 'preconfigured' and not self.hotspot else 'no'}"
                    for n, (_, p) in self.profiles.items()]
            rows += ["Wired connection 1:802-3-ethernet:-999:no", "BuzzardSetup:802-11-wireless:0:" +
                     ("yes" if self.hotspot else "no")]
            return 0, "\n".join(rows) + "\n", ""
        if a.startswith("-g 802-11-wireless.ssid connection show"):
            return 0, self.profiles[args[-1]][0] + "\n", ""
        if a.startswith("-t -f TYPE,STATE,CONNECTION device status"):
            conn = "BuzzardSetup" if self.hotspot else "preconfigured"
            return 0, f"wifi:connected:{conn}\nethernet:unavailable:\nloopback:connected (externally):lo\n", ""
        if "device wifi list" in a:
            use = "" if self.hotspot else "*"
            return 0, (f"{use}:Home WiFi:80:WPA2\n:Home WiFi:40:WPA2\n:Grandma\\:s:55:WPA2\n"
                       ":Open Cafe:30:--\n:BuzzardSetup:99:WPA2\n"), ""
        if a.startswith("connection add"):
            self.profiles[args[args.index("con-name") + 1]] = (args[args.index("ssid") + 1], 5)
            return 0, "Connection added\n", ""
        if a.startswith("--wait 40 connection up"):
            return (0, "ok\n", "") if self.join_ok else (4, "", "Error: Connection activation failed: Secrets were required, but not provided.\n")
        return 0, "", ""


def test_nmcli_backend_reads_status_and_nearby():
    nm = Nmcli(run=FakeNM())

    async def run():
        st = await nm.status()
        assert st == {"wifi_connected": True, "ssid": "Home WiFi", "signal": 80,
                      "ethernet": None, "hotspot": False}
        saved = await nm.saved()
        assert [n["ssid"] for n in saved] == ["Home WiFi", "Upstairs"]      # hotspot hidden
        near = await nm.nearby()
        assert [n["ssid"] for n in near] == ["Home WiFi", "Grandma:s", "Open Cafe"]
        assert near[2]["secure"] is False
    asyncio.run(run())


def wait_for(cond, timeout=2.0):
    async def go():
        t = time.monotonic()
        while not cond():
            if time.monotonic() - t > timeout:
                raise AssertionError("timed out")
            await asyncio.sleep(0.01)
    return go()


def test_add_and_join_from_hotspot_falls_back_on_failure():
    fake = FakeNM(join_ok=False, hotspot=True)
    mgr = WifiManager(Nmcli(run=fake))

    async def run():
        res = await mgr.add("Grandma", "cookies123", connect=True)
        assert res["connecting"] and mgr.job.state == "connecting"
        await wait_for(lambda: mgr.job.state != "connecting")
        assert mgr.job.state == "failed" and mgr.job.error == "wrong password?"
    asyncio.run(run())
    add = next(c for c in fake.calls if c[:2] == ("connection", "add"))
    assert "cookies123" in add and str(wifi.NEW_PRIORITY) in add
    # after the failure the hotspot is brought back
    assert fake.calls[-1] == ("--wait", "30", "connection", "up", "BuzzardSetup")


def test_existing_network_is_updated_not_duplicated():
    fake = FakeNM()
    mgr = WifiManager(Nmcli(run=fake))

    async def run():
        await mgr.add("Upstairs", "newpassword", connect=False)
    asyncio.run(run())
    assert not any(c[:2] == ("connection", "add") for c in fake.calls)
    mod = next(c for c in fake.calls if c[:2] == ("connection", "modify"))
    assert mod[2] == "Upstairs" and "newpassword" in mod


def test_cannot_forget_network_in_use():
    mgr = WifiManager(Nmcli(run=FakeNM()))
    with pytest.raises(ValueError, match="using"):
        asyncio.run(mgr.forget("Home WiFi"))


def test_setup_wifi_matches_the_hotspot_script(client):
    # The settings page and wifi_status say what to join; hotspot.sh is what really sets it.
    script = (Path(__file__).parents[2] / "provision/files/hotspot.sh").read_text()
    assert re.findall(r"^SSID=(.*)$", script, re.M) == [wifi.HOTSPOT]
    assert re.findall(r"^\s*PASS=(.*)$", script, re.M) == [wifi.HOTSPOT_PASSWORD]
    assert 8 <= len(wifi.HOTSPOT_PASSWORD) <= 63      # what WPA2 allows
    setup = client.get("/api/wifi").json()["setup_wifi"]
    assert setup == {"ssid": "BuzzardSetup", "password": "buzzard1", "url": "http://10.42.0.1/settings"}


def test_wifi_page_api_and_mcp(client):
    from tests.test_mcp import call, tool_names
    assert {"wifi_status", "add_wifi", "forget_wifi"} <= tool_names()
    ov = client.get("/api/wifi?scan=true").json()
    assert ov["backend"] == "simulator" and ov["ssid"] == "Home WiFi"
    assert any(n["ssid"] == "Garage" for n in ov["nearby"])
    assert client.post("/api/wifi", json={"ssid": "Garage", "password": "short"}).status_code == 400
    r = client.post("/api/wifi", json={"ssid": "Garage", "password": "goodpassword", "connect": True})
    assert r.status_code == 200
    for _ in range(100):
        job = client.get("/api/wifi").json()["job"]
        if job["state"] != "connecting":
            break
        time.sleep(0.02)
    assert job == {**job, "ssid": "Garage", "state": "connected"}
    assert client.get("/api/state").json()["wifi_job"]["state"] == "connected"
    assert client.get("/api/wifi").json()["ssid"] == "Garage"
    # passwords never come back out
    assert "goodpassword" not in client.get("/api/wifi?scan=true").text
    assert client.delete("/api/wifi/Garage").status_code == 400      # in use
    assert client.delete("/api/wifi/Upstairs").status_code == 200
    call("add_wifi", ssid="Grandma", password="cookies123", connect_now=False)
    with pytest.raises(Exception):
        call("forget_wifi", ssid="Nobody")
    call("forget_wifi", ssid="Grandma")
    assert call("wifi_status") is not None
