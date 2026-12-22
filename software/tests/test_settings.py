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
    """The settings page's Cloud AI section still shows the address (and Copy) with the relay down."""
    monkeypatch.setenv("BUZZARD_RELAY_URL", "http://127.0.0.1:9")
    monkeypatch.setenv("BUZZARD_RELAY_ENROLL", "x")
    r = client.get("/api/cloud")
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["status"]["mcp_url"] == "http://127.0.0.1:9/mcp" and "unreachable" in j["error"]


def test_host_pages_link_and_every_id_used_exists(client):
    """The host's two pages: play (/host) and setup (/settings). Each links to the other, and each
    script only touches elements on its own page (moving a section without its code breaks a page)."""
    import re
    host, setup = client.get("/host").text, client.get("/settings").text
    assert 'href="/settings"' in host and 'href="/host"' in setup and 'href="/diag"' in setup
    for page in (host, setup):
        ids = set(re.findall(r'id="([\w-]+)"', page))
        assert set(re.findall(r'\$\("([\w-]+)"\)', page)) <= ids
        assert set(re.findall(r'href="#([\w-]+)"', page)) <= ids
