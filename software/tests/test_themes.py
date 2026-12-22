"""Themes: date windows, choosing, and what the screens and ring get."""
import asyncio
import datetime as dt

import pytest

from buzzard import lights, storage, themes
from buzzard.hub import hub


def test_christmas_by_date():
    pick = lambda d: themes.for_date(dt.date.fromisoformat(d))["id"]
    assert [pick(d) for d in ("2026-11-30", "2026-12-01", "2026-12-25", "2026-12-26", "2026-12-27")] == \
        ["classic", "christmas", "christmas", "christmas", "classic"]


def test_new_year_by_date():
    pick = lambda d: themes.for_date(dt.date.fromisoformat(d))["id"]
    assert [pick(d) for d in ("2026-12-26", "2026-12-30", "2026-12-31", "2027-01-01", "2027-01-02")] == \
        ["christmas", "classic", "newyear", "newyear", "winter"]


def test_windows_can_wrap_the_new_year():
    assert themes.in_window(dt.date(2027, 1, 1), "12-28", "01-02")
    assert themes.in_window(dt.date(2026, 12, 30), "12-28", "01-02")
    assert not themes.in_window(dt.date(2026, 7, 4), "12-28", "01-02")


def test_calendar():
    pick = lambda d: themes.for_date(dt.date.fromisoformat(d))["id"]
    for first, last, theme in [
            ("2027-01-02", "2027-01-31", "winter"), ("2027-02-10", "2027-02-14", "valentines"),
            ("2027-03-14", "2027-03-17", "stpatricks"), ("2027-03-21", "2027-03-28", "easter"),
            ("2027-07-01", "2027-07-05", "july4"), ("2027-07-06", "2027-08-31", "summer"),
            ("2027-10-20", "2027-10-31", "halloween"), ("2027-11-22", "2027-11-28", "thanksgiving")]:
        assert (pick(first), pick(last)) == (theme, theme)
        assert pick(str(dt.date.fromisoformat(first) - dt.timedelta(days=1))) != theme
        assert pick(str(dt.date.fromisoformat(last) + dt.timedelta(days=1))) != theme
    assert pick("2008-03-17") == "stpatricks"            # Easter was March 23: the holiday itself wins


def test_moving_holidays():
    assert [str(themes.easter(y)) for y in (2024, 2025, 2026, 2027, 2038)] == \
        ["2024-03-31", "2025-04-20", "2026-04-05", "2027-03-28", "2038-04-25"]
    assert [themes.thanksgiving(y).day for y in (2025, 2026, 2027, 2029)] == [27, 26, 25, 22]
    dates = {t["id"]: t["dates"] for t in themes.public_list(dt.date(2027, 6, 1))}
    assert dates["easter"] == [{"from": "03-21", "to": "03-28"}]


def test_birthdays(client):
    act = lambda **kw: client.post("/api/action", json={"action": "birthday", **kw})
    show = lambda d, **s: themes.active(s, dt.date.fromisoformat(d))
    try:
        for name, date in [("Emma", "12-25"), ("Leo", "02-29"), ("Ana", "12-25")]:
            assert act(name=name, date=date).status_code == 200
        assert show("2026-12-25")["id"] == "birthday"    # even at Christmas
        assert show("2026-12-25")["banner"] == "Happy Birthday, Ana & Emma!"
        assert show("2026-12-25", theme="christmas")["id"] == "christmas"       # unless the host picked
        assert show("2026-12-24", theme="birthday")["banner"] == "Happy Birthday!"
        assert show("2027-02-28")["id"] == "birthday" and show("2028-02-28")["id"] != "birthday"
        assert show("2028-02-29")["id"] == "birthday"
        assert client.get("/api/state").json()["birthdays"][0] == {"name": "Leo", "date": "02-29"}
        act(name="emma", date="06-01")                   # same person, new date
        assert [b["name"] for b in storage.birthdays()] == ["Leo", "emma", "Ana"]
        for bad in ({"name": "X", "date": "02-30"}, {"name": "X", "date": "3-4"}, {"name": " ", "date": "03-04"},
                    {"name": "X" * 25, "date": "03-04"}):
            assert act(**bad).status_code == 400
    finally:
        for name in ("Emma", "Leo", "Ana"):
            act(name=name, date="")
    assert storage.birthdays() == []


def test_every_theme_folder_is_valid():
    """Each folder in static/themes loads, and the files it names exist."""
    found = themes.all_themes()
    assert {"classic", "christmas", "newyear", "valentines", "stpatricks", "july4", "halloween", "thanksgiving",
            "birthday", "winter", "easter", "summer"} == set(found) == {f.parent.name for f in themes.FOLDER.glob("*/theme.json")}
    for t in found.values():
        assert t["ring"].get("idle", "rainbow") in lights.IDLES, t["id"]
        for url in [t["css"], t["js"], *t["bits"], *t["assets"].values()]:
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
    assert themes.active({"theme": "auto"}, dt.date(2026, 3, 1))["id"] == "classic"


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


def test_heartbeat_and_march():
    ring = themes.all_themes()["valentines"]["ring"]
    level = lambda t: max(lights.idle(ring, t)[0])
    assert level(0.4) > level(0.85) > level(1.8) > 0      # a strong beat, a softer one, then rest
    ring = themes.all_themes()["july4"]["ring"]
    px = lights.idle(ring, 0.0)
    assert len(px) == lights.N and lights.idle(ring, lights.N / 2) == px      # once round in 8 s
    assert any(r > 2 * b for r, g, b in px) and any(b > 2 * r for r, g, b in px)
