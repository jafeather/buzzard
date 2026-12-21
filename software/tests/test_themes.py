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


def test_new_year_by_date():
    pick = lambda d: themes.for_date(dt.date.fromisoformat(d))["id"]
    assert [pick(d) for d in ("2026-12-26", "2026-12-30", "2026-12-31", "2027-01-01", "2027-01-02")] == \
        ["christmas", "classic", "newyear", "newyear", "classic"]


def test_windows_can_wrap_the_new_year():
    assert themes.in_window(dt.date(2027, 1, 1), "12-28", "01-02")
    assert themes.in_window(dt.date(2026, 12, 30), "12-28", "01-02")
    assert not themes.in_window(dt.date(2026, 7, 4), "12-28", "01-02")


def test_every_theme_folder_is_valid():
    """Each folder in static/themes loads, and the files it names exist."""
    found = themes.all_themes()
    assert {"classic", "christmas", "newyear"} <= set(found)
    for t in found.values():
        assert t["ring"].get("idle", "rainbow") in lights.IDLES, t["id"]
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


def test_new_year_ring_counts_down_then_bursts():
    ny = themes.all_themes()["newyear"]["ring"]
    gold = lights.hex_rgb(ny["colors"][0])
    lit = lambda t: sum(1 for c in lights.frame({"mode": "off"}, False, None, 9, t, {}, theme_ring=ny) if max(c) > 0)
    assert lit(0.0) == lights.N                          # full at the start of the countdown
    assert lit(lights.COUNTDOWN_S / 2) == lights.N // 2  # half way: half the LEDs
    assert lit(lights.COUNTDOWN_S - 0.01) <= 1           # nearly out at zero
    first = lights.countdown([gold], 0.0)[0]
    assert first[0] > first[2]                            # gold, not white or blue
    burst = lights.countdown([lights.hex_rgb(c) for c in ny["colors"]], lights.COUNTDOWN_S + 0.2)
    assert len({c for c in burst if max(c) > 0}) > 2      # many colours in the burst
