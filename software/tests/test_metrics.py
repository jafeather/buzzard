"""Health stats (metrics.py): counted from real hub actions, content-free, switchable off."""
import asyncio
import json
import logging

from buzzard import metrics as M
from buzzard.hub import hub
from buzzard.metrics import metrics


def test_counts_follow_the_game(monkeypatch):
    # Record events as they happen: the app's own heartbeat loop may take them off metrics.events.
    seen = []
    real = metrics.event
    monkeypatch.setattr(metrics, "event", lambda kind, *a, **kw: (seen.append(kind), real(kind, *a, **kw)))

    async def run():
        first = hub.game.game_id
        await hub.do("load", game_id=first)
        before = metrics.counters()
        await hub.do("start")
        await hub.do("select", category=0, clue=0)
        if hub.game.phase == "reading":
            await hub.do("open")
            await hub.handle_press("R", 1)
        await hub.do("end")
        after = metrics.counters()
        assert after["games_started"] == before["games_started"] + 1
        assert after["clues_played"] == before["clues_played"] + 1
        assert "game_started" in seen and "game_ended_early" in seen
        assert "R" in metrics.pressed
    asyncio.run(run())


def test_finished_game_and_counters_survive():
    metrics.game_finished(players=3, clues=30)
    assert M._get("last_game")["players"] == 3
    fresh = M.Metrics()                      # as after a reboot: counters come from the database
    assert fresh.counters()["games_finished"] >= 1


def test_heartbeat_has_no_game_content():
    async def run():
        await hub.do("name", player="red", name="Zelda Quizmaster")
    asyncio.run(run())
    hb = metrics.heartbeat(hub, "interval")
    text = json.dumps(hb)
    assert "Zelda" not in text and "clue" not in text.lower().replace("clues", "")
    assert set(hb) == {"seq", "sent_at", "reason", "stats_gen", "hub", "system", "app", "counters", "last_game", "events"}
    assert "name" not in hb["hub"]
    assert hb["app"]["buttons"]["red"] in ("ok", "missing", "stuck", "error")
    assert hb["hub"]["sim"] is True and hb["app"]["phase"] in ("title", "board", "reading", "open")
    assert metrics.heartbeat(hub)["seq"] > hb["seq"]       # the app may send one meanwhile


def test_opt_out_is_a_real_cutoff():
    sent = []

    async def send(data):
        sent.append(data)
        return True

    async def run():
        gen = metrics.gen
        metrics.event("boot")
        await hub.do("settings", stats_on=False)
        assert metrics.gen == gen + 1 and not metrics.events          # waiting events dropped
        metrics.event("game_started")                                 # not collected while off
        assert not metrics.events
        assert await metrics.send_now(hub, send, "interval") is True  # sends the marker, not a heartbeat
        assert sent[-1] == {"seq": sent[-1]["seq"], "sent_at": sent[-1]["sent_at"], "reason": "stats_off",
                            "stats_gen": gen + 1}
        assert await metrics.send_now(hub, send, "stats_off") is True  # resent until acknowledged
        metrics.acked(gen + 1)
        assert await metrics.send_now(hub, send, "stats_off") is False
        assert await metrics.send_now(hub, send, "shutdown") is False
        assert metrics.state() == {"on": False, "gen": gen + 1}
        n = len(sent)
        await hub.do("settings", stats_on=True)
        assert metrics.gen == gen + 2
        assert await metrics.send_now(hub, send, "interval") is True
        assert len(sent) == n + 1 and sent[-1]["stats_gen"] == gen + 2 and sent[-1]["reason"] == "interval"
    asyncio.run(run())


def test_generation_survives_a_restart():
    assert M.Metrics().gen == metrics.gen


def test_offline_keeps_events_for_next_time():
    async def offline(data):
        return False

    metrics.event("boot")
    asyncio.run(metrics.send_now(hub, offline, "interval"))
    assert any(e["kind"] == "boot" for e in metrics.events)


def test_errors_counted_without_message_text():
    h = M.ErrorCounter(metrics)
    log = logging.getLogger("buzzard.test")
    log.propagate = False                    # the app's own counter (server lifespan) may be on "buzzard"
    log.addHandler(h)
    try:
        before = metrics.counters()["errors"]
        try:
            raise KeyError("secret-player-name")
        except KeyError:
            log.exception("boom with secret-player-name")
        assert metrics.counters()["errors"] == before + 1
        ev = metrics.events[-1]
        assert ev["kind"] == "error" and "KeyError" in ev["detail"] and "secret" not in ev["detail"]
    finally:
        log.removeHandler(h)


def test_update_events_at_boot(tmp_path, monkeypatch):
    monkeypatch.setattr(M, "UPDATE_DIR", tmp_path)
    (tmp_path / "failed").write_text("abcdef1234567890\n")
    M._put("last_version", "0000000")
    m = M.Metrics()
    m.check_boot()
    kinds = {e["kind"]: e["detail"] for e in m.events}
    assert kinds["update_failed"] == "abcdef1"
    assert kinds["update_applied"].startswith("0000000->")
    m2 = M.Metrics()
    m2.check_boot()                          # the same failure isn't reported twice
    assert "update_failed" not in {e["kind"] for e in m2.events}
