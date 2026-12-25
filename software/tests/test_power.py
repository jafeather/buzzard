"""power.py: restart and shut down, with systemctl faked."""
import asyncio
import fcntl
import types

import pytest

from buzzard import power
from buzzard.hub import hub


@pytest.fixture
def pi(tmp_path, monkeypatch):
    """A real hub as far as power.py can tell; returns the commands it ran."""
    calls, answer = [], types.SimpleNamespace(returncode=0, stderr="")
    monkeypatch.setattr(power, "SIM", False)
    monkeypatch.setattr(power, "UPDATE_LOCK", tmp_path / "lock")
    monkeypatch.setattr(power.subprocess, "run", lambda cmd, **kw: calls.append(cmd) or answer)
    monkeypatch.setattr(hub.game, "started", False)
    return types.SimpleNamespace(calls=calls, answer=answer, lock=tmp_path / "lock")


def test_restart_and_shutdown(client, pi):
    r = client.post("/api/power", json={"action": "restart"})
    assert r.status_code == 200 and "about a minute" in r.json()["message"]
    assert client.post("/api/power", json={"action": "shutdown"}).status_code == 200
    assert pi.calls == [["systemctl", "--no-ask-password", "reboot"], ["systemctl", "--no-ask-password", "poweroff"]]
    assert client.post("/api/power", json={"action": "halt"}).status_code == 422


def test_a_game_is_not_lost_by_accident(client, pi, monkeypatch):
    monkeypatch.setattr(hub.game, "started", True)
    monkeypatch.setattr(hub.game, "phase", "board")
    r = client.post("/api/power", json={"action": "restart"})
    assert r.status_code == 409 and "game" in r.json()["detail"] and not pi.calls
    assert client.post("/api/power", json={"action": "restart", "during_game": True}).status_code == 200
    assert len(pi.calls) == 1


def test_never_during_an_update(client, pi):
    with pi.lock.open("w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        assert "update" in client.post("/api/power", json={"action": "shutdown", "during_game": True}).json()["detail"]
        assert not pi.calls
    assert client.post("/api/power", json={"action": "shutdown"}).status_code == 200


def test_says_so_when_the_system_refuses(client, pi):
    pi.answer.returncode, pi.answer.stderr = 1, "Access denied\n"
    r = client.post("/api/power", json={"action": "restart"})
    assert r.status_code == 409 and "Access denied" in r.json()["detail"]


def test_the_simulator_leaves_the_computer_on(client, monkeypatch):
    monkeypatch.setattr(power.subprocess, "run", lambda *a, **k: pytest.fail("ran a real command"))
    monkeypatch.setattr(hub.game, "started", False)
    assert "Simulator" in client.post("/api/power", json={"action": "shutdown"}).json()["message"]


def test_assistants_can_but_not_from_the_cloud(client, pi):
    from tests.test_mcp import call
    from buzzard.mcp_server import CLOUD_HOST_TOOLS, CLOUD_TOOLS, mcp
    assert "hub_power" in {t.name for t in asyncio.run(mcp.list_tools())}
    assert "hub_power" not in CLOUD_TOOLS | CLOUD_HOST_TOOLS
    call("hub_power", action="restart")
    assert pi.calls == [["systemctl", "--no-ask-password", "reboot"]]
