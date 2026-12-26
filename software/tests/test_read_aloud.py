"""Reading clues aloud (docs/read-aloud.md), with a fake voice that answers with a beep."""
import asyncio
import hashlib
import time
from pathlib import Path

import httpx
import pytest

from buzzard import storage, tailnet, tts, voices
from buzzard.hub import hub

GAME = {"title": "Read Aloud Test", "daily_doubles": 0, "categories": [
    {"name": "Space", "clues": [
        {"value": 200, "clue": "The planet we live on", "response": "What is Earth?"},
        {"value": 400, "clue": "This Greek letter, π, starts 3.14", "response": "What is pi?",
         "say": "This Greek letter, pi, starts three point one four"},
        {"value": 600, "clue": "The closest star", "response": "What is the Sun?", "daily_double": True}]},
    {"name": "Animals", "clues": [
        {"value": 200, "clue": "The largest land animal", "response": "What is the elephant?"}]}],
    "final": {"category": "Oceans", "clue": "The largest ocean", "response": "What is the Pacific?"}}


class CountingVoice:
    def __init__(self):
        self.calls = []

    async def synth(self, text, speed, voice=None):
        self.calls.append((text, speed))
        return tts.beep_wav(text, speed)


@pytest.fixture
def voice():
    """A fresh beep voice on the hub, a saved test game with all its audio made, loaded on the TV."""
    old_tts, old_settings = hub.tts, dict(hub.settings)
    v = CountingVoice()
    hub.tts = tts.Maker(v.synth, tts.beep_info)

    async def setup():
        assert await hub.tts.connect()
        gid = storage.save(dict(GAME), "read-aloud-test", overwrite=True)
        await hub.tts.make_game(gid)
        await hub.do("load", game_id=gid)
        await hub.do("start")
        return gid
    v.gid = asyncio.run(setup())
    hub.tts.order.clear()
    yield v
    hub.tts = old_tts
    hub.settings.clear()
    hub.settings.update(old_settings)
    hub.game.settings = hub.settings
    hub.read = hub.opens_at = None
    storage.save_settings(hub.settings)


def run(coro):
    return asyncio.run(coro)


# --- cache ---------------------------------------------------------------------------------
def test_cache_keys():
    v = {"id": "a", "sha256": "1"}
    assert tts.key(v, 1.0, "Hello.") == tts.key(v, 1.0, "Hello.")
    assert tts.key(v, 1.0, "Hello.") != tts.key(v, 1.0, "Hello!")
    assert tts.key(v, 1.0, "Hello.") != tts.key(v, 1.15, "Hello.")
    assert tts.key(v, 1.0, "Hello.") != tts.key({"id": "b", "sha256": "1"}, 1.0, "Hello.")
    assert tts.key(v, 1.0, "Hello.") != tts.key({"id": "a", "sha256": "2"}, 1.0, "Hello.")


def test_unchanged_clues_are_not_made_again(voice):
    n = len(voice.calls)
    assert n == 6                                   # 4 clues + the final category + the final clue
    assert ("This Greek letter, pi, starts three point one four", 1.0) in voice.calls   # `say`, not the clue
    run(hub.tts.make_game(voice.gid))
    assert len(voice.calls) == n                    # nothing new
    edited = dict(GAME, categories=[dict(GAME["categories"][0]), GAME["categories"][1]])
    edited["categories"][0]["clues"] = [dict(GAME["categories"][0]["clues"][0], clue="Our home planet")] + \
        GAME["categories"][0]["clues"][1:]
    storage.save(edited, voice.gid, overwrite=True)
    run(hub.tts.make_game(voice.gid))
    assert voice.calls[n:] == [("Our home planet.", 1.0)]
    st = hub.tts.status(voice.gid)
    assert st["ready"] == st["total"] == 6


def test_files_are_stored_with_their_length(voice):
    found = hub.tts.find("The planet we live on.")
    assert found and found["ms"] > 400 and found["url"].startswith("/tts/")
    assert tts.file_for(found["url"].rsplit("/", 1)[1]).exists()
    assert tts.file_for("../settings.json") is None and tts.file_for("abc.mp3") is None


def test_queue_order():
    m = tts.Maker(tts.beep_synth, tts.beep_info)
    m.queue("saved-1")
    m.queue("loaded", front=True)
    m.queue("saved-2")                               # after the loaded game, before older ones
    m.queue("saved-1")                               # no duplicates
    assert m.order == ["loaded", "saved-1", "saved-2"]


def test_saving_a_game_queues_it(voice):
    hub.tts.queue("x-loaded", front=True)
    gid = storage.save(dict(GAME, title="Queued On Save"))
    assert hub.tts.order[:2] == ["x-loaded", gid]
    storage.delete(gid)


def test_garbage_collection(voice):
    (tts.cache_dir() / ("f" * 40 + ".json")).write_text('{"ms": 1, "ext": "mp3"}')
    (tts.cache_dir() / ("f" * 40 + ".mp3")).write_bytes(b"x")
    assert hub.tts.collect_garbage() >= 1
    assert not (tts.cache_dir() / ("f" * 40 + ".mp3")).exists()
    assert hub.tts.find("The planet we live on.")    # still used: kept


# --- reading during a game ----------------------------------------------------------------
def test_read_only_when_on_and_ready(voice):
    async def go():
        await hub.do("select", category=0, clue=0)
        assert hub.snapshot()["read"] is None        # read_aloud is off
        await hub.do("open")
        await hub.do("reveal")
        await hub.do("board")
        await hub.do("settings", read_aloud=True)
        await hub.do("select", category=1, clue=0)
        r = hub.snapshot()["read"]
        assert r and r["url"] == hub.tts.find("The largest land animal.")["url"] and r["ms"] > 0
        await hub.do("open")                         # phase changes: reading stops
        assert hub.snapshot()["read"] is None
    run(go())


def test_not_ready_plays_silently(voice):
    async def go():
        await hub.do("settings", read_aloud=True)
        for p in tts.cache_dir().glob("*"):
            if p.name != "voice.json":
                p.unlink()
        await hub.do("select", category=0, clue=0)
        assert hub.snapshot()["read"] is None and hub.game.phase == "reading"
    run(go())


def test_stop_replay_and_switching_off(voice):
    async def go():
        await hub.do("settings", read_aloud=True)
        await hub.do("select", category=0, clue=0)
        seq = hub.read["seq"]
        await hub.do("read_replay")
        assert hub.read["seq"] == seq + 1
        await hub.do("read_stop")
        assert hub.read is None
        await hub.do("read_replay")
        assert hub.read
        await hub.do("settings", read_aloud=False)
        assert hub.read is None
        with pytest.raises(ValueError):
            await hub.do("read_replay")
    run(go())


def test_turning_on_mid_clue_waits_for_the_next(voice):
    async def go():
        await hub.do("select", category=0, clue=0)
        await hub.do("settings", read_aloud=True)
        assert hub.read is None                      # not over the host
        await hub.do("reveal")
        await hub.do("board")
        await hub.do("select", category=0, clue=1)
        assert hub.read and hub.read["url"] == hub.tts.find(
            "This Greek letter, pi, starts three point one four")["url"]
    run(go())


def test_daily_double_and_final(voice):
    async def go():
        await hub.do("settings", read_aloud=True)
        await hub.do("select", category=0, clue=2)   # Daily Double: read after the wager
        assert hub.game.phase == "dd_wager" and hub.read is None
        await hub.do("dd_wager", player="red", amount=500)
        assert hub.read and hub.read["url"] == hub.tts.find("The closest star.")["url"]
        await hub.do("correct")
        assert hub.read is None
        await hub.do("board")
        for ci, qi in ((0, 0), (0, 1), (1, 0)):
            await hub.do("select", category=ci, clue=qi)
            await hub.do("reveal")
            await hub.do("board")
        assert hub.game.phase == "final_wager"
        assert hub.read["url"] == hub.tts.find("The final category is: Oceans.")["url"]
        await hub.do("final_clue")
        assert hub.read["url"] == hub.tts.find("The largest ocean.")["url"]
    run(go())


def test_voice_service_down_never_stops_the_game():
    async def go():
        m = tts.Maker()                              # the real socket client, nothing listening
        tts.SOCKET, old = "/nonexistent/tts.sock", tts.SOCKET
        try:
            assert not await m.connect() and "not reachable" in m.error
        finally:
            tts.SOCKET = old
    run(go())


def test_queue_resumes_when_the_service_comes_back(voice):
    async def go():
        up = {"ok": False}

        async def info(voice=None):
            if not up["ok"]:
                raise tts.VoiceDown("not yet")
            return await tts.beep_info()
        m = tts.Maker(voice.synth, info)
        old = tts.RETRY_S
        tts.RETRY_S = 0.05
        try:
            m.queue(voice.gid)
            m.start()
            await asyncio.sleep(0.15)
            assert not m.up and m.order == [voice.gid]
            up["ok"] = True
            for _ in range(50):
                await asyncio.sleep(0.05)
                if not m.order:
                    break
            assert m.up and not m.order
        finally:
            tts.RETRY_S = old
            await m.stop()
    run(go())


# --- picking the voice ----------------------------------------------------------------------
def switcher(voice, install=tts.beep_install, info=tts.beep_info):
    said = []

    async def synth(text, speed, v=None):
        said.append(v)
        return tts.beep_wav(text, speed)
    return tts.Maker(synth, info, install=install), said


async def settle(m, done):
    for _ in range(100):
        if done():
            return
        await asyncio.sleep(0.02)
    raise AssertionError(m.view())


def test_picking_a_voice_remakes_the_audio(voice):
    async def go():
        m, said = switcher(voice)
        m.choose("en_GB-cori-high")
        m.queue(voice.gid, front=True)
        m.start()
        try:
            await settle(m, lambda: m.voice["id"] == "en_GB-cori-high" and m.status(voice.gid)["ready"] == 6)
            assert m.view()["voice"] == "en_GB-cori-high" and not m.switching
            assert set(said) == {"en_GB-cori-high"}      # named in every request
        finally:
            await m.stop()
    run(go())


def test_failed_download_keeps_the_old_voice_and_can_be_retried(voice):
    async def go():
        broken = {"yes": True}

        async def install(v, progress):
            if broken["yes"]:
                raise RuntimeError("no internet")
        m, _ = switcher(voice, install)
        m.choose("en_GB-cori-high")
        m.start()
        try:
            await settle(m, lambda: m.voice_error)
            await settle(m, lambda: m.up and not m.switching)
            assert m.voice["id"] == "beep" and m.voice_error == "no internet"
            broken["yes"] = False
            m.choose("en_GB-cori-high")
            await settle(m, lambda: m.voice["id"] == "en_GB-cori-high")
            assert not m.voice_error
        finally:
            await m.stop()
    run(go())


def test_picking_another_voice_stops_the_first_download(voice):
    async def go():
        async def install(v, progress):
            if v == "en_GB-cori-high":
                while True:                              # a slow download
                    await progress(1)
                    await asyncio.sleep(0.01)
        m, _ = switcher(voice, install)
        m.choose("en_GB-cori-high")
        m.start()
        try:
            await settle(m, lambda: m.percent == 1)
            m.choose("en_GB-alba-medium")
            await settle(m, lambda: m.voice["id"] == "en_GB-alba-medium")
            assert not m.switching and not m.voice_error and m.percent is None
        finally:
            await m.stop()
    run(go())


def test_voice_setting(client, voice):
    ids = {v["id"]: v for v in client.get("/api/voices").json()["voices"]}
    assert "en_GB-cori-high" in ids and "en_US-norman-medium" in ids
    r = client.post("/api/action", json={"action": "settings", "voice": "../evil"})
    assert r.status_code == 400 and "en_GB-cori-high" in r.json()["detail"]
    assert client.post("/api/action", json={"action": "settings", "voice": "en_GB-cori-high"}).status_code == 200
    assert hub.settings["voice"] == hub.tts.choice == "en_GB-cori-high"


def test_voices_come_from_the_same_revision_everywhere():
    site = Path(__file__).resolve().parents[2] / "provision" / "site.yml"
    assert f"tts_revision: {voices.REVISION}" in site.read_text()


def test_voice_download_is_checked(tmp_path, monkeypatch):
    good, seen = b"model" * 1000, []
    entry = {**voices.CATALOG["en_GB-cori-high"], "sha256": hashlib.sha256(good).hexdigest(), "mb": 1}
    monkeypatch.setitem(voices.CATALOG, "en_GB-cori-high", entry)
    monkeypatch.setenv("BUZZARD_VOICES", str(tmp_path / "v"))
    monkeypatch.setattr(voices, "PROVISIONED", tmp_path / "none")
    body = {"model": b"tampered"}

    def reply(req):
        assert "/en/en_GB/cori/high/en_GB-cori-high.onnx" in str(req.url)
        if req.url.path.endswith(".json"):
            return httpx.Response(200, json={"phoneme_id_map": {}})
        return httpx.Response(200, content=body["model"])

    async def progress(pct):
        seen.append(pct)

    async def get():
        async with httpx.AsyncClient(transport=httpx.MockTransport(reply)) as c:
            await voices.install("en_GB-cori-high", progress, c)
    with pytest.raises(RuntimeError, match="checksum"):
        run(get())
    assert not voices.installed("en_GB-cori-high") and not list((tmp_path / "v").iterdir())
    body["model"] = good
    run(get())
    assert voices.installed("en_GB-cori-high") and seen
    assert (tmp_path / "v" / "en_GB-cori-high.onnx").read_bytes() == good


def test_say_is_validated():
    bad = dict(GAME, categories=[{"name": "A", "clues": [{"value": 1, "clue": "c", "response": "r", "say": 5}]}])
    with pytest.raises(ValueError, match="say"):
        storage.validate(bad)
    with pytest.raises(ValueError, match="say"):
        storage.validate(dict(GAME, final={**GAME["final"], "say": "x" * 501}))


# --- opening buzzing when the reading ends (phase 7) -------------------------------------------
def test_buzzing_opens_when_the_reading_ends(voice):
    """Reading aloud alone is enough: no open_after_reading needed."""
    async def go():
        await hub.do("settings", read_aloud=True)
        await hub.do("select", category=0, clue=0)
        ms = hub.read["ms"]
        snap = hub.snapshot()
        assert abs(snap["opens_at"] - (hub.read["started"] + ms / 1000 + 0.3)) < 0.05
        await asyncio.sleep(ms / 1000)
        assert hub.game.phase == "reading"           # not yet: +0.3 s
        for _ in range(40):                          # then by itself (polled, for slow CI machines)
            await asyncio.sleep(0.05)
            if hub.game.phase == "open":
                break
        assert hub.game.phase == "open"
        assert hub.snapshot()["opens_at"] is None
        assert hub.snapshot()["deadline"]           # the buzz-in timer started, as with the host button
    run(go())


def test_the_final_timer_starts_when_the_reading_ends(voice):
    async def go():
        g = hub.game
        g.finalists, g.phase = ["R"], "final_wager"
        await hub.do("settings", read_aloud=True)
        await hub.do("final_clue")
        assert hub.read and g.snapshot()["final"]["timer"] == "ready"
        await asyncio.sleep(hub.read["ms"] / 1000)
        assert g.snapshot()["final"]["timer"] == "ready"
        for _ in range(40):
            await asyncio.sleep(0.05)
            if g.snapshot()["final"]["timer"] == "running":
                break
        assert g.snapshot()["final"]["timer"] == "running" and hub.snapshot()["opens_at"] is None
    run(go())


def test_the_host_starts_the_final_timer_without_reading(voice):
    async def go():
        g = hub.game
        g.finalists, g.phase = ["R"], "final_wager"
        await hub.do("settings", read_aloud=False, open_after_reading=False)
        await hub.do("final_clue")
        assert hub.opens_at is None
        await hub.handle_press("H", 1)
        assert g.snapshot()["final"]["timer"] == "running"
    run(go())


def test_no_auto_open_without_reading(voice):
    async def go():
        await hub.do("select", category=0, clue=0)   # reading off, open_after_reading off
        assert hub.snapshot()["opens_at"] is None
    run(go())


def test_open_after_reading_cancelled(voice):
    async def go():
        await hub.do("settings", read_aloud=True)
        await hub.do("select", category=0, clue=0)
        await hub.do("read_stop")                    # Stop cancels the timer
        await asyncio.sleep(hub.tts.find("The planet we live on.")["ms"] / 1000 + 0.5)
        assert hub.game.phase == "reading"
        await hub.do("open")                         # the host's Open still works
        assert hub.game.phase == "open"
    run(go())


def test_open_after_reading_without_audio_uses_the_clue_length(voice):
    async def go():
        await hub.do("settings", open_after_reading=True)       # read_aloud off
        t = time.time()
        await hub.do("select", category=0, clue=0)
        assert hub.read is None
        assert 3.55 <= hub.snapshot()["opens_at"] - t <= 3.65     # 5 words x 0.35 s + 1.5 s, + 0.3 s
        await hub.do("settings", open_after_reading=False)
        assert hub.snapshot()["opens_at"] is None
    run(go())


def test_ring_is_dark_until_buzzing_opens_then_all_white(voice):
    from buzzard import lights, ring

    async def go():
        drv = ring.RingDriver(hub, ring.NullStrip())
        drv._t0 -= 10                                # past the boot sweep
        dark, white = lights.fill(lights.OFF), lights.fill((255, 255, 255))

        await hub.do("settings", read_aloud=True)
        await hub.do("select", category=0, clue=0)
        for _ in range(100):                         # nothing leads up to it, then it opens by itself
            drv.render()
            if hub.game.phase == "open":
                break
            assert hub.game.phase == "reading" and drv.pixels == dark
            await asyncio.sleep(0.05)
        drv.render()
        assert hub.game.phase == "open" and drv.pixels == white

        await hub.do("reveal")
        await hub.do("board")
        await hub.do("select", category=0, clue=1)
        await hub.do("read_stop")                    # the host opens this one: the same light
        drv.render()
        assert drv.pixels == dark
        await hub.handle_press("R", time.monotonic_ns())     # an early press blinks, but never hides the white
        drv.render()
        assert drv.pixels == lights.fill(lights.hex_rgb(drv._led["R"]))
        await hub.do("open")
        drv.render()
        assert drv.pixels == white
    run(go())


# --- web ------------------------------------------------------------------------------------
def test_audio_routes(client, voice):
    found = hub.tts.find("The planet we live on.")
    r = client.get(found["url"])
    assert r.status_code == 200 and "immutable" in r.headers["cache-control"]
    assert r.headers["content-type"] in ("audio/mpeg", "audio/wav")
    assert client.get("/tts/" + "0" * 40 + ".mp3").status_code == 404
    j = client.get(f"/api/games/{voice.gid}/audio").json()
    assert j["ready"] == j["total"] == 6 and j["voice"] == "beep"
    assert client.get("/api/games/nope-not-here/audio").status_code == 404
    s = client.get("/api/state").json()
    assert s["audio"]["available"] and s["audio"]["games"][voice.gid]["ready"] == 6
    r = client.post("/api/action", json={"action": "settings", "voice_speed": "fast"})
    assert r.status_code == 400


# --- clearing audio (/diag) --------------------------------------------------------------------
def _files():
    return {p.name for p in tts.cache_dir().iterdir() if p.name != "voice.json"}


@pytest.fixture
def cleared_reset():
    yield
    storage.save_audio_cleared(set())


def test_clearing_a_game_keeps_shared_readings_and_stays_cleared(voice, cleared_reset):
    async def go():
        other = dict(GAME, title="Shares A Clue", categories=[{"name": "Space", "clues": [
            GAME["categories"][0]["clues"][0], {"value": 400, "clue": "Our moon's name", "response": "What is Luna?"}]}])
        other.pop("final")
        gid = storage.save(other, "shares-a-clue", overwrite=True)
        await hub.tts.make_game(gid)
        assert hub.tts.usage()[gid] > 0
        await hub.do("clear_audio", game_id=gid)
        assert hub.tts.find("The planet we live on.")               # the other game uses it too
        assert not hub.tts.find("Our moon's name.")
        assert hub.tts.status(gid)["cleared"] and storage.load(gid)  # the game itself stays
        # A restart, a new speed or a new voice queues every game, but not this one.
        hub.tts.order.clear()
        hub.tts.queue_all()
        hub.tts.queue(gid, front=True)
        assert gid not in hub.tts.order and voice.gid in hub.tts.order
        n = len(voice.calls)
        await hub.tts.make_game(gid)
        assert len(voice.calls) == n
        await hub.do("load", game_id=gid)                            # played again: made again
        assert hub.tts.order[0] == gid and not hub.tts.status(gid)["cleared"]
        await hub.tts.make_game(gid)
        assert hub.tts.find("Our moon's name.")
        await hub.do("load", game_id=voice.gid)
        storage.delete(gid)
    run(go())


def test_the_game_being_played_keeps_its_audio(voice, cleared_reset):
    async def go():
        with pytest.raises(ValueError, match="being played"):
            await hub.do("clear_audio", game_id=voice.gid)
        with pytest.raises(ValueError, match="game_id"):
            await hub.do("clear_audio")
        await hub.do("clear_all_audio")
        assert hub.tts.status(voice.gid)["ready"] == 6 and "family-starter" in storage.audio_cleared()
        hub.game.phase = "done"
        await hub.do("clear_all_audio")
        assert not _files()
    run(go())


def test_starting_a_cleared_game_makes_its_audio(voice, cleared_reset):
    async def go():
        await hub.do("load", game_id=voice.gid)
        await hub.do("clear_audio", game_id=voice.gid)               # waiting on the title screen: fine
        hub.tts.order.clear()
        await hub.handle_press("H", time.monotonic_ns())             # the physical host button starts it
        assert hub.game.started and hub.tts.order == [voice.gid]
    run(go())


def test_clearing_while_audio_is_being_made(voice, cleared_reset):
    async def go():
        storage.save_audio_cleared({g["id"] for g in storage.list_all()} - {voice.gid})   # nothing shared
        for p in _files():
            (tts.cache_dir() / p).unlink()
        gate, asked = asyncio.Event(), asyncio.Event()

        async def slow(text, speed, *a):
            asked.set()
            await gate.wait()
            return tts.beep_wav(text, speed)
        m = tts.Maker(slow, tts.beep_info)
        m.queue(voice.gid)
        m.start()
        try:
            await asked.wait()
            m.clear({voice.gid})
            gate.set()
            for _ in range(100):                     # polled, for slow CI machines
                await asyncio.sleep(0.05)
                if m.current is None:
                    break
            assert m.current is None and not m.order and not _files()
        finally:
            await m.stop()
    run(go())


def test_storage_report(voice, client):
    s = client.get("/api/diag/storage").json()
    assert s["game"]["bytes"] > 0 and s["voice"]["audio"] > 0
    assert s["system"]["bytes"] + s["game"]["bytes"] + s["voice"]["bytes"] == pytest.approx(s["used"], rel=0.01)
    g = next(x for x in s["games"] if x["id"] == voice.gid)
    assert g["bytes"] > 0 and g["in_play"] and not g["cleared"]
    page = client.get("/diag").text
    assert "/api/diag/storage" in page and 'href="/host"' in page
    assert 'href="/diag"' in client.get("/host").text


def test_an_app_can_keep_a_games_readings(client, voice):
    """The iPad app copies a game with its audio, to play it without the hub."""
    j = client.get(f"/api/games/{voice.gid}/readings").json()["readings"]
    assert set(j) == set(tts.game_texts(storage.load(voice.gid)))
    for r in j.values():
        assert r["ms"] > 0 and client.get(r["url"]).status_code == 200
    assert client.get("/api/games/nope-not-here/readings").status_code == 404


# --- the voice computer (buzzard-voice) ----------------------------------------------------
def test_voice_computer_first_then_the_hub(voice, monkeypatch):
    """Each reading comes from buzzard-voice while it answers, and from the hub when it doesn't."""
    asked, on = [], [True]

    async def ask(req, timeout, tcp):
        asked.append(req.get("text"))
        if not on[0] or len(asked) > 2:
            raise tts.VoiceDown("gone")
        return {"ok": True, "id": "beep", "sha256": "0"}, tts.beep_wav(req["text"])
    monkeypatch.setattr(tts, "_ask", ask)
    monkeypatch.setattr(tailnet, "find", lambda status, name: ("100.64.0.1", "100.64.0.5", ""))
    for p in tts.cache_dir().glob("*.*"):
        if p.name != "voice.json":
            p.unlink()
    voice.calls.clear()
    m = tts.Maker(voice.synth, tts.beep_info, computer=tts.VoiceComputer())
    assert run(m.connect()) and run(m.make_game(voice.gid))
    st = m.status(voice.gid)
    assert st["ready"] == st["total"] == 6           # it went away halfway: nothing is missing
    assert m.made == 6 and m.computer.made == 2 and len(voice.calls) == 4
    assert len(asked) == 3                           # not asked again for every clue
    assert m.view()["computer"] == {"name": "buzzard-voice", "up": False, "note": "gone", "made": 2}


@pytest.mark.parametrize("wav", [b"", b"not a recording"])
def test_a_broken_recording_is_not_kept(monkeypatch, wav):
    async def ask(req, timeout, tcp):
        return {"ok": True, "id": "beep", "sha256": "0"}, wav
    monkeypatch.setattr(tts, "_ask", ask)
    monkeypatch.setattr(tailnet, "find", lambda status, name: ("100.64.0.1", "100.64.0.5", ""))
    pc = tts.VoiceComputer()
    assert run(pc.synth("Hello.", 1.0, {"id": "beep", "sha256": "0"})) is None and "broken" in pc.note


def test_no_voice_computer(monkeypatch):
    """Most hubs: no such machine, or no Tailscale. The hub's own voice, and a calm note."""
    monkeypatch.setattr(tailnet, "_status", lambda: {})
    pc = tts.VoiceComputer()
    assert run(pc.synth("Hello.", 1.0, {"id": "beep", "sha256": "0"})) is None
    assert pc.view()["note"] == tailnet.NO_TAILSCALE
