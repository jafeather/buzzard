"""How long until a screen has all of a game's audio (audio_delivery.py)."""
import asyncio
import json
import time

import pytest

from buzzard import audio_delivery, storage, tts
from buzzard.hub import hub
from buzzard.metrics import metrics

GAME = {"title": "Secret Title", "daily_doubles": 0, "categories": [{"name": "Hidden", "clues": [
    {"value": 200, "clue": "Same words", "response": "a"}, {"value": 400, "clue": "Same words", "response": "b"},
    {"value": 600, "clue": "Other words", "response": "c"}]}]}          # 3 readings, 2 files


class Room:
    """The hub with a clock, a queue worked by hand, and screens that come and go."""

    def __init__(self, monkeypatch):
        self.t, self.seen = 100.0, []
        monkeypatch.setattr(audio_delivery, "clock", lambda: self.t)
        monkeypatch.setattr(hub, "tts", tts.Maker(tts.beep_synth, tts.beep_info))
        monkeypatch.setattr(hub, "client_pages", {})
        d = audio_delivery.Deliveries(hub, self.seen.append, lambda: metrics.on)
        monkeypatch.setattr(d, "_watch", self.no_watch)         # tick() by hand
        monkeypatch.setattr(hub, "deliveries", d)
        self.d = d

    async def no_watch(self, request):
        pass

    def screen(self, page="tv", client="web"):
        ws = object()
        hub.client_pages[ws] = page
        if client:
            self.d.clients[ws] = client
        return ws

    def leave(self, ws):
        hub.client_pages.pop(ws, None)
        self.d.clients.pop(ws, None)

    def token(self):
        return hub.state(host=False)["audio"].get("confirm")

    async def make(self):
        while hub.tts.order:
            if await hub.tts.make_game(hub.tts.order[0]):
                hub.tts.order.pop(0)
        await hub.broadcast()

    def wait(self, seconds):
        for _ in range(int(seconds)):
            self.t += 1
            self.d.tick()

    def only(self):
        assert len(self.seen) == 1, self.seen
        r = self.seen.pop()
        assert set(r) == {"client", "outcome", "expected", "fetched", "elapsed_ms"}
        assert self.d.now is None and self.token() is None
        return r["client"], r["outcome"], r["expected"], r["fetched"], r["elapsed_ms"]


@pytest.fixture
def room(monkeypatch):
    settings, game = dict(hub.settings), hub.game
    r = Room(monkeypatch)
    for p in tts.cache_dir().iterdir():
        p.unlink()
    r.gid = storage.save(GAME, "delivery-test", overwrite=True)

    async def ready():
        await hub.tts.connect()
        await hub.do("settings", read_aloud=True)
        hub.tts.forget_queue()
        r.d.drop()
        r.seen.clear()
    asyncio.run(ready())
    yield r
    storage.delete(r.gid)
    hub.game = game
    hub.settings.clear()
    hub.settings.update(settings)
    hub.game.settings = hub.settings
    storage.save_settings(hub.settings)


def run(coro):
    return asyncio.run(coro)


def test_from_choosing_the_game_to_having_it_all(room):
    async def go():
        tv = room.screen()
        await hub.do("load", game_id=room.gid)
        assert room.token() is None                 # not made yet: nothing to confirm
        room.t += 7
        await room.make()
        token = room.token()
        assert token and token not in json.dumps(metrics.audio_view()) and hub.state()["audio"]["confirm"] == token
        room.t += 2
        room.d.confirm(tv, {"token": token, "fetched": 2})
        assert room.only() == ("web", "ready", 2, 2, 9000)
        room.d.confirm(tv, {"token": token, "fetched": 2})      # twice
        assert not room.seen
        await hub.do("load", game_id=room.gid)      # again: all there already
        room.d.confirm(tv, {"token": room.token(), "fetched": 2})
        assert room.only() == ("web", "ready", 2, 2, 0)
    run(go())


def test_wrong_answers_are_ignored(room):
    async def go():
        tv, page, old = room.screen(), room.screen("host", None), room.screen("tv", None)
        await hub.do("load", game_id=room.gid)
        room.d.confirm(tv, {"token": None, "fetched": 2})
        await room.make()
        ok = {"token": room.token(), "fetched": 2}
        for ws, msg in ((page, ok), (old, ok), (object(), ok), (tv, {**ok, "token": "x"}), (tv, {**ok, "fetched": 3}),
                        (tv, {**ok, "fetched": -1}), (tv, {**ok, "fetched": True}), (tv, {**ok, "fetched": "2"}), (tv, []), (tv, None)):
            room.d.confirm(ws, msg)
        assert not room.seen and room.d.now
        # The game changes: the first answer is out of date.
        storage.save({**GAME, "final": {"category": "x", "clue": "y", "response": "z"}}, room.gid, overwrite=True)
        hub.tts.queue(room.gid, front=True)
        await room.make()
        room.d.confirm(tv, ok)
        assert not room.seen and room.token() != ok["token"]
        room.d.confirm(tv, {"token": room.token(), "fetched": 4})
        assert room.only()[:4] == ("web", "ready", 4, 4)
    run(go())


def test_several_screens_one_record(room):
    async def go():
        web, apple = room.screen(), room.screen("tv", "apple")
        await hub.do("load", game_id=room.gid)
        await room.make()
        t = room.token()
        room.d.confirm(web, {"token": t, "fetched": 1})         # this one couldn't get them all
        assert not room.seen
        room.d.confirm(apple, {"token": t, "fetched": 2})
        assert room.only()[:4] == ("apple", "ready", 2, 2)
        await hub.do("load", game_id=room.gid)
        for ws in (web, apple):
            room.d.confirm(ws, {"token": room.token(), "fetched": 1})
        assert room.only()[:4] == ("unknown", "failed", 2, 1)
    run(go())


def test_timeout_no_screen_and_old_screens(room):
    async def go():
        tv = room.screen()
        await hub.do("load", game_id=room.gid)
        await room.make()
        room.wait(59)
        assert not room.seen
        room.wait(1)
        assert room.only() == ("web", "timeout", 2, 0, 60000)
        await hub.do("load", game_id=room.gid)
        room.wait(5)
        room.leave(tv)                              # switched off
        room.wait(5)
        back = room.screen()                        # and on again
        room.wait(2)
        room.leave(back)
        room.wait(30)
        assert not room.seen
        room.wait(1)
        assert room.only()[:4] == ("unknown", "no_screen", 2, 0)
        for page, client in (("tv", None), ("host", "apple")):      # can't say, or maybe not showing the game
            ws = room.screen(page, client)
            await hub.do("load", game_id=room.gid)
            room.wait(100)
            assert not room.seen and room.d.now is None
            room.leave(ws)
    run(go())


def test_audio_that_never_comes(room):
    async def go():
        room.screen()
        await hub.do("load", game_id=room.gid)      # the voice service is down: it stays in the queue
        room.wait(3599)
        assert not room.seen
        room.wait(1)
        assert room.only()[:4] == ("web", "timeout", 2, 0)
        await hub.do("load", game_id=room.gid)
        hub.tts.forget_queue()                      # what a failure leaves behind
        room.wait(1)
        assert room.only()[:4] == ("unknown", "failed", 2, 0)
    run(go())


def test_nothing_is_measured_unless_asked_for(room):
    async def go():
        room.screen()
        await hub.do("load", game_id=room.gid)
        first = room.d.now
        await hub.do("load", game_id=room.gid)      # chosen again: only the last one counts
        assert room.d.now is not first
        await hub.do("settings", read_aloud=False)
        assert room.d.now is None
        await hub.do("load", game_id=room.gid)
        assert room.d.now is None
        await hub.do("settings", read_aloud=True)   # that's a request too
        assert room.d.now
        await hub.do("settings", volume=50, read_aloud=True)
        one = room.d.now
        await hub.do("settings", stats_on=False)
        assert one and room.d.now is None
        await hub.do("load", game_id=room.gid)
        assert room.d.now is None
        await hub.do("settings", stats_on=True)
        await hub.do("load", game_id=room.gid)
        await hub.do("clear_audio", game_id=room.gid)
        assert room.d.now is None and not room.seen
    run(go())


def test_over_the_socket(room, client, monkeypatch):
    """The page's own words, through /ws, with the real watcher."""
    hub.tts.queue(room.gid)
    asyncio.run(room.make())
    monkeypatch.setattr(audio_delivery, "clock", time.monotonic)
    monkeypatch.delattr(room.d, "_watch")
    got = room.seen
    with client.websocket_connect("/ws?page=tv&audio=web") as ws:
        ws.receive_json()
        assert client.post("/api/action", json={"action": "settings", "read_aloud": True}).status_code == 200
        assert client.post("/api/action", json={"action": "load", "game_id": "delivery-test"}).status_code == 200
        end, token = time.time() + 20, None
        while not token and time.time() < end:
            s = ws.receive_json()
            token = s["audio"].get("confirm") if s["game"]["title"] == "Secret Title" else None
        n = len(set(s["audio"]["urls"].values()))
        ws.send_text(json.dumps({"audio": {"token": token, "fetched": n}}))
        while not got and time.time() < end:
            time.sleep(0.05)
    assert got[0]["outcome"] == "ready" and got[0]["client"] == "web" and got[0]["fetched"] == n
    assert not hub.deliveries.clients
