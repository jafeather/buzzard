"""How long making a game's audio takes (audio_stats.py), and how it goes out with the health stats."""
import asyncio
import json

import pytest

from buzzard import audio_stats, storage, tailnet, tts
from buzzard import metrics as M
from buzzard.hub import hub
from buzzard.metrics import metrics

BOARD = {"title": "Secret Title", "daily_doubles": 0, "categories": [{"name": "Hidden", "clues": [
    {"value": 200, "clue": "Same words", "response": "a"}, {"value": 400, "clue": "Same words", "response": "b"},
    {"value": 600, "clue": "Other words", "response": "c"}]}],
    "final": {"category": "Oceans", "clue": "The largest ocean", "response": "d"}}      # 5 readings, 4 different
KEYS = {"game", "trigger", "outcome", "questions", "clips", "cached", "remote", "local", "remote_failures", "fallbacks",
        "wav_fallbacks", "elapsed_ms", "queue_ms", "paused_ms", "remote_ms", "local_ms", "encode_ms", "write_ms",
        "audio_ms", "rx_bytes", "stored_bytes", "vm_samples", "vm_wait_ms", "vm_synth_ms"}


class Bench:
    """A Maker with a clock that only moves when something takes time: 2 s for a reading on the hub, 1 s on the
    voice computer, 0.25 s for an MP3."""

    def __init__(self, monkeypatch):
        self.now, self.jobs, self.on, self.paused = 100.0, [], True, False
        self.hook = None                            # called before each reading on the hub
        self.computer = None                        # the voice computer's answer: a header, or an error
        self.mp3 = b"mp3"
        monkeypatch.setattr(audio_stats, "clock", lambda: self.now)
        monkeypatch.setattr(tts, "_encode_mp3", self.encode)
        monkeypatch.setattr(tts, "_ask", self.ask)
        monkeypatch.setattr(tailnet, "find", lambda status, name: ("100.64.0.1", "100.64.0.5", ""))
        for p in tts.cache_dir().iterdir():
            p.unlink()
        self.m = self.maker()
        assert run(self.m.connect())
        self.gid = storage.save(BOARD, "audio-stats", overwrite=True)

    def maker(self, **kw):
        return tts.Maker(self.synth, tts.beep_info, paused=lambda: self.paused,
                         measuring=lambda: self.on, **{"on_job": self.jobs.append, "install": tts.beep_install, **kw})

    async def encode(self, wav):
        self.now += 0.25
        return self.mp3

    async def synth(self, text, speed, voice=None):
        if self.hook:
            self.hook()
        self.now += 2
        return tts.beep_wav(text, speed)

    async def ask(self, req, timeout, tcp):
        self.now += 1
        if isinstance(self.computer, Exception):
            raise self.computer
        return {"ok": True, "id": "beep", "sha256": "0", **self.computer}, tts.beep_wav(req["text"])

    def work(self, m=None):
        """Empty the queue, as the app does in the background."""
        m = m or self.m

        async def go():
            m.start()
            for _ in range(500):
                await asyncio.sleep(0.005)
                if not m.order and not m.switching and m.current is None:
                    break
            await m.stop()
        run(go())
        assert not m.order and not m.work

    def only(self):
        assert len(self.jobs) == 1, self.jobs
        return check(self.jobs.pop())


def run(coro):
    return asyncio.run(coro)


def check(j):
    """What the dashboard counts on."""
    assert set(j) == KEYS
    assert all(type(v) is int and v >= 0 for k, v in j.items() if k not in ("game", "trigger", "outcome"))
    made = j["remote"] + j["local"]
    assert j["questions"] <= j["clips"] and j["fallbacks"] <= j["local"] and j["wav_fallbacks"] <= made
    assert j["vm_samples"] <= j["remote"]
    assert j["cached"] + made == j["clips"] > 0 if j["outcome"] == "ready" else j["cached"] + made <= j["clips"]
    return j


@pytest.fixture
def b(monkeypatch):
    before = set(tts.cache_dir().iterdir())
    bench = Bench(monkeypatch)
    yield bench
    storage.save_audio_cleared(set())
    storage.delete(bench.gid)
    for p in set(tts.cache_dir().iterdir()) - before:
        p.unlink()


def test_cold_then_warm(b):
    b.m.queue(b.gid)
    b.now += 5
    b.work()
    j = b.only()
    assert (j["game"], j["trigger"], j["outcome"]) == ("board", "request", "ready")
    assert (j["questions"], j["clips"], j["cached"], j["local"], j["remote"]) == (4, 5, 1, 4, 0)    # one is said twice
    assert (j["queue_ms"], j["local_ms"], j["encode_ms"], j["elapsed_ms"]) == (5000, 8000, 1000, 14000)
    assert j["audio_ms"] == sum(json.loads(p.read_text())["ms"] for p in tts.cache_dir().glob("?" * 40 + ".json"))
    assert j["stored_bytes"] == 4 * len(b"mp3")
    assert not any(j[k] for k in ("fallbacks", "remote_failures", "remote_ms", "rx_bytes", "vm_samples", "wav_fallbacks"))
    b.m.queue(b.gid)
    b.work()
    j = b.only()
    assert j["outcome"] == "ready" and j["cached"] == j["clips"] == 5
    assert not any(j[k] for k in ("local", "local_ms", "encode_ms", "audio_ms", "stored_bytes"))


def test_a_ladders_answers_are_clips_not_questions(b):
    LADDER = {"title": "Steps", "game_type": "ladder", "questions": [
        {"question": f"Question {i}", "correct": f"Right {i}", "wrong": [f"Wrong {i} {j}" for j in range(3)], "level": i + 1}
        for i in range(15)]}
    gid = storage.save(LADDER, "audio-stats-ladder", overwrite=True)
    try:
        b.m.queue(gid)
        b.work()
    finally:
        storage.delete(gid)
    j, n = b.only(), len(LADDER["questions"])
    assert (j["game"], j["questions"], j["clips"]) == ("ladder", n, 5 * n)


def test_the_voice_computer_and_its_own_times(b):
    b.m.computer, b.computer = tts.VoiceComputer(), {"wait_ms": 100.4, "synth_ms": 700.4}
    b.m.queue(b.gid)
    b.work()
    j = b.only()
    assert (j["remote"], j["local"], j["cached"], j["remote_ms"]) == (4, 0, 1, 4000)
    assert (j["vm_samples"], j["vm_wait_ms"], j["vm_synth_ms"]) == (4, 402, 2802)       # added up, then rounded
    assert j["rx_bytes"] > 10_000


@pytest.mark.parametrize("head", [{}, {"wait_ms": 5}, {"wait_ms": True, "synth_ms": 1}, {"wait_ms": -1, "synth_ms": 1},
                                  {"wait_ms": "5", "synth_ms": 1}, {"wait_ms": float("nan"), "synth_ms": 1}])
def test_an_older_voice_computer_sends_no_times(b, head):
    b.m.computer, b.computer = tts.VoiceComputer(), head
    b.m.queue(b.gid)
    b.work()
    j = b.only()
    assert j["remote"] == 4 and (j["vm_samples"], j["vm_wait_ms"], j["vm_synth_ms"]) == (0, 0, 0)


def test_the_hub_takes_over_from_the_voice_computer(b):
    b.m.computer, b.computer = tts.VoiceComputer(), tts.VoiceDown("gone")
    b.m.queue(b.gid)
    b.work()
    j = b.only()
    # Asked once, then left alone for a minute: skipping it is no failure, but the hub still filled in.
    assert (j["remote_failures"], j["fallbacks"], j["local"], j["remote_ms"]) == (1, 4, 4, 1000)


def test_no_voice_computer_is_not_a_failure(b, monkeypatch):
    monkeypatch.setattr(tailnet, "find", lambda status, name: ("", "", tailnet.NO_TAILSCALE))
    b.m.computer = tts.VoiceComputer()
    b.m.queue(b.gid)
    b.work()
    j = b.only()
    assert (j["local"], j["remote_failures"], j["fallbacks"], j["remote_ms"]) == (4, 0, 0, 0)
    monkeypatch.setattr(tailnet, "find", lambda status, name: ("", "", tailnet.off(name)))      # but this one is
    pc, job = tts.VoiceComputer(), audio_stats.Job()
    assert run(pc.synth("x", 1.0, {}, job)) is None and pc.exists and job.counts["remote_failures"] == 1


def test_no_mp3(b):
    b.mp3 = None
    b.m.queue(b.gid)
    b.work()
    j = b.only()
    assert j["wav_fallbacks"] == j["local"] == 4 and j["stored_bytes"] > 10_000


def test_pauses_and_a_more_urgent_game_are_one_job(b, monkeypatch):
    other = storage.save(dict(BOARD, title="Urgent", categories=[{"name": "X", "clues": [
        {"value": 200, "clue": "Urgent words", "response": "a"}]}], final=None), "audio-stats-2", overwrite=True)
    real = asyncio.sleep

    async def sleep(s):
        if s == 0.5:                                # the queue waiting for a buzz
            b.now += 0.5
            b.paused = False
        await real(0)
    monkeypatch.setattr(tts.asyncio, "sleep", sleep)
    n = []

    def hook():
        n.append(1)
        if len(n) == 1:
            b.paused = True
        if len(n) == 2:
            b.m.queue(other, front=True)
    b.hook = hook
    try:
        b.m.queue(b.gid)

        async def go():
            while b.m.order:
                g = b.m.order[0]
                if await b.m.make_game(g):
                    b.m.order.remove(g)
        run(go())
    finally:
        storage.delete(other)
    urgent, j = map(check, b.jobs)
    assert (urgent["clips"], urgent["outcome"]) == (1, "ready")
    assert (j["paused_ms"], j["queue_ms"], j["local_ms"]) == (500, 0, 8000)
    assert (j["cached"], j["local"]) == (1, 4)      # what it made before the break is still its own
    assert j["elapsed_ms"] == 4 * 2250 + 500 + 2250


def test_retry_when_the_voice_service_comes_back(b, monkeypatch):
    monkeypatch.setattr(tts, "RETRY_S", 0.01)
    n = []

    def hook():
        n.append(1)
        if len(n) == 3:
            b.now += 60
            raise tts.VoiceDown("restarting")
    b.hook = hook
    b.m.queue(b.gid)
    b.work()
    j = b.only()
    assert (j["outcome"], j["local"], j["cached"], j["local_ms"]) == ("ready", 4, 1, 68000)    # the failed try counts


def test_a_failure_is_not_success(b):
    def hook():
        raise RuntimeError("secret words")
    b.hook = hook
    b.m.queue(b.gid)
    b.work()
    j = b.only()
    assert (j["outcome"], j["clips"], j["local"]) == ("failed", 5, 0) and "secret" not in json.dumps(j)


def test_missing_and_cleared_games_are_cancelled(b, monkeypatch):
    b.m.queue(b.gid)
    b.m.clear({b.gid})
    assert b.only()["outcome"] == "cancelled" and not b.m.order
    b.m.restore(b.gid)
    b.m.queue(b.gid)
    with monkeypatch.context() as mp:
        def gone(game_id):
            raise FileNotFoundError(game_id)
        mp.setattr(storage, "load", gone)
        b.work()
        assert b.only()["outcome"] == "cancelled"
        b.m.queue("never-was-there")                # nothing to read: no record
        b.work()
    assert not b.jobs


def test_changing_the_game_or_speed_midway_starts_again(b):
    """The old version is cancelled, and nothing of the new one is left out."""
    n = []

    def hook():
        n.append(1)
        if len(n) == 2:
            storage.save(dict(BOARD, final=None), b.gid, overwrite=True)
            b.m.queue(b.gid)
        if len(n) == 4:
            b.m.set_speed("slower")
    b.hook = hook
    b.m.queue(b.gid)
    b.work()
    assert b.m.status(b.gid)["ready"] == b.m.status(b.gid)["total"] == 3
    mine = [check(j) for j in b.jobs if j["clips"] in (3, 5)]
    assert [(j["clips"], j["outcome"], j["trigger"]) for j in mine[:2]] == [(5, "cancelled", "request"), (3, "ready", "request")]


def test_a_new_voice_remakes_and_cancels(b):
    b.m.queue(b.gid)
    b.m.choose("en_GB-cori-high")
    old = b.only()
    assert (old["outcome"], old["trigger"]) == ("cancelled", "request")
    b.m.queue(b.gid, front=True, trigger="settings")
    b.work()
    assert all(j["outcome"] == "ready" and j["trigger"] == "settings" for j in map(check, b.jobs))
    assert len(b.jobs) == len(storage.list_all()) - sum(g["game_type"] == "match" for g in storage.list_all())


def test_startup_before_the_voice_is_known(b):
    """The first start: the library is queued before the voice service has answered."""
    (tts.cache_dir() / "voice.json").unlink()
    m = b.maker()
    m.queue_all("startup")
    m.queue(b.gid, front=True, trigger="startup")
    n = len(m.order)
    assert m.queued() == n
    b.now += 30
    b.work(m)
    jobs = [check(j) for j in b.jobs]
    assert {j["trigger"] for j in jobs} == {"startup"} and {j["outcome"] for j in jobs} == {"ready"}
    assert jobs[0]["queue_ms"] == 30000 and len(jobs) <= n


def test_a_voice_that_cant_be_fetched_doesnt_restart_the_count(b):
    async def install(voice, progress):
        raise RuntimeError("offline")
    m = b.maker(install=install)
    m.choose("en_GB-cori-high")
    m.queue(b.gid)
    b.work(m)
    assert b.only()["outcome"] == "ready"


def test_opting_out_forgets_the_work_in_hand(b):
    def hook():
        b.on = False
        b.m.forget_jobs()
    b.hook = hook
    b.m.queue(b.gid)
    b.work()
    assert not b.jobs and b.m.status(b.gid)["ready"] == 5       # the audio is made all the same
    b.hook = None
    storage.save(dict(BOARD, final=None), b.gid, overwrite=True)
    b.m.queue(b.gid)                                # begun while off ...
    b.on = True
    b.m.queue(b.gid, front=True)                    # ... so not measured, also when it's asked for again
    b.work()
    assert not b.jobs


# --- sending them (metrics.py) -----------------------------------------------------------------
@pytest.fixture
def stats():
    m = M.Metrics()
    m.on, m._boot_checked = True, True
    return m


JOB = audio_stats.Job("board", "request", 2, 3).record("cancelled")


def sender(answers):
    sent = []

    async def send(data):
        sent.append(json.loads(json.dumps(data)))
        a = answers.pop(0) if answers else True
        if isinstance(a, Exception):
            raise a
        return a
    return sent, send


def test_eight_at_a_time_in_order_and_kept_when_offline(stats):
    for _ in range(10):
        stats.audio_job(JOB)
    sent, send = sender([False, OSError("cut off"), True, True, True])
    assert run(stats.send_now(hub, send, "interval")) is False
    with pytest.raises(OSError):
        run(stats.send_now(hub, send, "interval"))
    stats.audio_job(JOB)
    for _ in range(3):
        assert run(stats.send_now(hub, send, "interval"))
    seqs = [[j["seq"] for j in d["audio_jobs"]] for d in sent]
    assert seqs == [list(range(1, 9))] * 3 + [[9, 10, 11], []]
    assert sent[0]["audio_jobs"] == sent[2]["audio_jobs"]                # sent again unchanged
    assert all(d["audio_dropped"] == 0 and type(d["audio_queue"]) is int for d in sent)
    assert set(sent[0]["audio_jobs"][0]) == KEYS | {"seq", "at"}
    assert stats.audio_view()["last"]["seq"] == 11 and stats.audio_view()["waiting"] == 0


def test_a_full_heartbeat_puts_audio_off(stats):
    for _ in range(8):
        stats.audio_job(JOB)
    for _ in range(20):
        stats.event("error", "€" * 120)             # 3 bytes each
    sent, send = sender([])
    stats_max = M.DATA_MAX_BYTES
    try:
        M.DATA_MAX_BYTES = 11_000
        run(stats.send_now(hub, send, "interval"))
        run(stats.send_now(hub, send, "interval"))
    finally:
        M.DATA_MAX_BYTES = stats_max
    first, second = ([j["seq"] for j in d["audio_jobs"]] for d in sent)
    assert len(sent[0]["events"]) == 20 and 0 < len(first) < 8 and first + second == list(range(1, 9))
    assert M._size(sent[0]) <= 11_000
    assert len(json.dumps(sent[0], ensure_ascii=False, separators=(",", ":")).encode()) == M._size(sent[0])


def test_too_many_records_drops_the_oldest(stats):
    for _ in range(M.AUDIO_WAITING_MAX + 3):
        stats.audio_job(JOB)
    assert len(stats.audio_jobs) == M.AUDIO_WAITING_MAX and stats.audio_dropped == 3 and stats.audio_jobs[0]["seq"] == 4


def test_opt_out_clears_records_but_not_their_numbering(stats):
    for _ in range(M.AUDIO_WAITING_MAX + 1):
        stats.audio_job(JOB)
    seq = stats.audio_seq["audio_jobs"]

    async def off_while_sending(data):
        stats.set_on(False)
        return False
    run(stats.send_now(hub, off_while_sending, "interval"))
    assert not stats.audio_jobs and not stats.events and stats.audio_dropped == 0 and stats.audio_view()["last"] is None
    stats.audio_job(JOB)
    assert not stats.audio_jobs
    sent, send = sender([])
    run(stats.send_now(hub, send, "stats_off"))
    assert set(sent[0]) == {"seq", "sent_at", "reason", "stats_gen"}
    stats.set_on(True)
    stats.audio_job(JOB)
    assert stats.audio_jobs[0]["seq"] == seq + 1
    M._put("stats_gen", metrics.gen)                # this Metrics shares the app's database


def test_the_hub_measures_and_forgets(b, monkeypatch):
    """Through Hub.do, as the settings page and MCP do it."""
    old = hub.tts
    hub.tts = b.maker(on_job=metrics.audio_job)
    hub.tts.measuring = lambda: metrics.on
    first = hub.game.game_id

    async def go():
        await hub.do("load", game_id=b.gid)
        assert hub.tts.work[b.gid].job.trigger == "request"
        await hub.do("settings", stats_on=False)
        assert hub.tts.work[b.gid].job is None and not metrics.audio_jobs
        await hub.do("settings", stats_on=True)
        await hub.do("settings", voice_speed="slower")
        assert hub.tts.work[b.gid].job.trigger == "settings"
        await hub.do("settings", voice_speed="normal")
        assert [j["outcome"] for j in metrics.audio_jobs if j["clips"] == 5][-1:] == ["cancelled"]
        text = json.dumps(list(metrics.audio_jobs))
        assert "Secret" not in text and b.gid not in text and "words" not in text
        await hub.do("load", game_id=first)
    try:
        run(go())
    finally:
        hub.tts = old
        metrics.audio_jobs.clear()


def test_deliveries_go_out_too(stats):
    d = {"client": "web", "outcome": "ready", "expected": 3, "fetched": 3, "elapsed_ms": 10}
    for _ in range(9):
        stats.audio_delivery(d)
        stats.audio_job(JOB)
    sent, send = sender([False])
    for _ in range(3):
        run(stats.send_now(hub, send, "interval"))
    assert [[x["seq"] for x in s["audio_deliveries"]] for s in sent] == [list(range(1, 9))] * 2 + [[9]]
    assert [[x["seq"] for x in s["audio_jobs"]] for s in sent] == [list(range(1, 9))] * 2 + [[9]]
    assert stats.audio_view()["last_delivery"]["seq"] == 9
