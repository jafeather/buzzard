import asyncio

import pytest

from buzzard.hub import hub


def test_sound_settings():
    async def run():
        await hub.do("settings", sound_on=False, volume=35)
        assert hub.game.snapshot()["settings"]["sound_on"] is False
        assert hub.settings["volume"] == 35
        await hub.do("settings", buzz_timeout_s=5)          # others untouched
        assert hub.settings["volume"] == 35 and hub.settings["sound_on"] is False
        with pytest.raises(ValueError):
            await hub.do("settings", volume=101)
        with pytest.raises(ValueError):
            await hub.do("settings")
        await hub.do("settings", sound_on=True, volume=80)
    asyncio.run(run())


def test_cloud_page_works_when_the_relay_is_unreachable(client, monkeypatch):
    """The host page's Cloud AI section still shows the address (and Copy) with the relay down."""
    monkeypatch.setenv("BUZZARD_RELAY_URL", "http://127.0.0.1:9")
    monkeypatch.setenv("BUZZARD_RELAY_ENROLL", "x")
    r = client.get("/api/cloud")
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["status"]["mcp_url"] == "http://127.0.0.1:9/mcp" and "unreachable" in j["error"]
