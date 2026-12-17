"""Themes: date windows, choosing, and what the screens and ring get."""
import asyncio
import datetime as dt

import pytest

from buzzard import lights, themes
from buzzard.hub import hub


def test_christmas_by_date():
    pick = lambda d: themes.for_date(dt.date.fromisoformat(d))["id"]
    assert [pick(d) for d in ("2026-11-30", "2026-12-01", "2026-12-25", "2026-12-26", "2026-12-27")] == \
        ["classic", "christmas", "christmas", "christmas", "classic"]


def test_windows_can_wrap_the_new_year():
    assert themes.in_window(dt.date(2027, 1, 1), "12-28", "01-02")
    assert themes.in_window(dt.date(2026, 12, 30), "12-28", "01-02")
    assert not themes.in_window(dt.date(2026, 7, 4), "12-28", "01-02")


def test_every_theme_folder_is_valid():
    """Each folder in static/themes loads, and the files it names exist."""
    found = themes.all_themes()
    assert {"classic", "christmas"} <= set(found)
    for t in found.values():
        for url in [t["css"], t["js"], *t["assets"].values()]:
            if url:
                assert (themes.FOLDER.parent / url.removeprefix("/static/")).exists(), url


def test_host_can_pin_a_theme(client):
    async def run(**kw):
        await hub.do("settings", **kw)
    try:
        asyncio.run(run(theme="christmas"))
        assert client.get("/api/state").json()["theme"]["id"] == "christmas"
        asyncio.run(run(theme="classic"))
        assert client.get("/api/state").json()["theme"]["id"] == "classic"
        with pytest.raises(ValueError):
            asyncio.run(run(theme="halloween-that-isnt-there"))
    finally:
        asyncio.run(run(theme="auto"))
    assert themes.active({"theme": "auto"}, dt.date(2026, 12, 10))["id"] == "christmas"
    assert themes.active({"theme": "auto"}, dt.date(2026, 3, 10))["id"] == "classic"


def test_ring_idle_follows_the_theme():
    xmas = themes.all_themes()["christmas"]["ring"]
    px = lights.frame({"mode": "off"}, False, None, 9, 1.0, {}, theme_ring=xmas)
    assert len(px) == lights.N and all(c in ((0, 0, 0),) or max(c) > 0 for c in px)
    # mostly the theme's colours, not a rainbow: red-ish first LED
    assert px[0][0] > px[0][1] and px[0][0] > px[0][2]
    assert lights.frame({"mode": "off"}, False, None, 9, 1.0, {}, theme_ring={"idle": "rainbow"}) == lights.rainbow(1.0, 0.35)
