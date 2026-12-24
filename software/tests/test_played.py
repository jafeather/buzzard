"""Played games are marked, and archived by themselves 48 hours later."""
import asyncio
import time

import pytest

from buzzard import game_plan, storage
from buzzard.hub import Hub

H = 3600


def small(title):
    return {"title": title, "categories": [{"name": f"{title} things", "clues": [
        {"value": 200, "clue": "c1", "response": "r1"}, {"value": 400, "clue": "c2", "response": "r2"}]}]}


@pytest.fixture(autouse=True)
def own_library(tmp_path, monkeypatch):
    # A hub of its own: the shared one may be broadcasting from the test server's thread, and a game
    # that ends just then is marked as played twice.
    monkeypatch.setenv("BUZZARD_TTS", "off")
    monkeypatch.setitem(globals(), "hub", Hub())
    monkeypatch.setenv("BUZZARD_DATA", str(tmp_path))


def item(gid):
    return next(g for g in storage.list_all(include_archived=True) if g["id"] == gid)


def listed(gid):
    return gid in [g["id"] for g in storage.list_all()]


def later(monkeypatch, hours):
    now = time.time() + hours * H
    monkeypatch.setattr(storage.time, "time", lambda: now)


async def play(gid):
    await hub.do("load", game_id=gid)
    for clue in (0, 1):
        await hub.do("select", category=0, clue=clue)
        await hub.do("reveal")
        await hub.do("board")
    assert hub.game.phase == "done"


def test_a_finished_game_is_marked_then_archived_after_48_hours(monkeypatch):
    gid = storage.save(small("Finished"))
    assert item(gid)["played_at"] is None and item(gid)["archives_at"] is None

    async def run():
        await play(gid)                                    # nobody has a name: still played
        g = item(gid)
        assert g["archives_at"] == g["played_at"] + 48 * H
        await hub.do("rejudge", category=0, clue=0, results={"red": True})
        assert item(gid)["played_at"] == g["played_at"]    # a fix isn't another play
        with monkeypatch.context() as m:
            later(m, 47)
            await hub.archive_played()
            assert listed(gid)
        with monkeypatch.context() as m:
            later(m, 49)
            await hub.archive_played()
        assert not listed(gid) and item(gid)["archived"] and item(gid)["archives_at"] is None
        await play(gid)                                    # replayed from the archive
        assert item(gid)["played_at"] > g["played_at"]
    asyncio.run(run())


def test_ending_early_is_not_played():
    gid = storage.save(small("Early"))

    async def run():
        await hub.do("load", game_id=gid)
        await hub.do("start")
        await hub.do("end")
        assert item(gid)["played_at"] is None
    asyncio.run(run())


def test_the_game_on_the_tv_waits(monkeypatch):
    gid, other = storage.save(small("On TV")), storage.save(small("Other"))

    async def run():
        await play(gid)
        await hub.do("load", game_id=gid)                  # up for a replay
        later(monkeypatch, 49)
        await hub.archive_played()
        assert listed(gid)
        await hub.do("start")
        await hub.archive_played()
        assert listed(gid)
        await hub.do("load", game_id=other)
        await hub.archive_played()
        assert not listed(gid)
    asyncio.run(run())


def test_starred_and_restored_games_stay(monkeypatch):
    star, back = storage.save(small("Star")), storage.save(small("Back"))
    for gid in (star, back):
        storage.mark_played(gid, time.time())
    storage.set_star(star, True)
    assert item(star)["archives_at"] is None
    later(monkeypatch, 49)
    assert storage.archive_played() == [back]
    storage.set_archived(back, False)
    assert storage.archive_played() == [] and listed(back) and item(back)["played_at"]
    storage.set_star(star, False)                          # 48 hours from now, not at once
    assert storage.archive_played() == [] and listed(star)
    storage.mark_played(back, storage.time.time())         # played again: counts again
    later(monkeypatch, 49)
    assert set(storage.archive_played()) == {star, back}


def test_games_from_before_get_48_hours_from_the_update(monkeypatch):
    gid = storage.save(small("Old"))
    long_ago = time.time() - 1000 * H
    storage.import_played({gid: long_ago, "deleted-since": long_ago})
    assert item(gid)["played_at"] == long_ago and storage.archive_played() == []
    storage.import_played({gid: 5.0})                      # only once
    assert item(gid)["played_at"] == long_ago
    later(monkeypatch, 49)
    assert storage.archive_played() == [gid]


def test_a_deleted_game_leaves_nothing_for_the_next_one_with_its_id(monkeypatch):
    gid = storage.save(small("Again"))
    storage.mark_played(gid, time.time() - 49 * H)
    storage.archive_played()
    storage.delete(gid)
    assert storage.save(small("Again")) == gid
    assert listed(gid) and item(gid)["played_at"] is None
    storage.mark_played("no-such-game", time.time())
    assert "no-such-game" not in storage.played()


def test_the_hub_starts_with_every_game_archived():
    for g in storage.list_all():
        storage.set_archived(g["id"], True)
    assert storage.list_all() == [] and Hub().game.data["title"]


def test_planning_still_knows_archived_categories():
    gid = storage.save(small("Volcano"))
    storage.set_archived(gid, True)
    assert "Volcano things" in game_plan._recent_categories()


def test_mcp_and_web_show_it(client):
    from buzzard import mcp_server
    gid = storage.save(small("Shown"))
    storage.mark_played(gid, 1000.0)
    row = next(g for g in client.get("/api/games").json() if g["id"] == gid)
    assert row["played_at"] == 1000.0 and row["archives_at"] == 1000.0 + 48 * H
    assert next(g for g in mcp_server.list_games() if g["id"] == gid) == row


def test_a_new_database_opened_by_many_threads_at_once(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from buzzard import history
    for i in range(20):
        (tmp_path / str(i)).mkdir()
        monkeypatch.setenv("BUZZARD_DATA", str(tmp_path / str(i)))
        with ThreadPoolExecutor(8) as pool:
            assert list(pool.map(lambda _: history.list_players(), range(8))) == [[]] * 8
