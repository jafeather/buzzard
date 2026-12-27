"""Health stats end to end: simulator hub -> local relay (wrangler dev) -> a stand-in ingest.

Covers the contract in docs/fleet-metrics.md: boot, interval, game start/finish, simulator flag,
connect/disconnect ordering across restarts and a pulled plug, ingest outages and replays, a
batch the ingest rejects for good, bad credentials, and opting out (and back in).

Run from the repo root with the relay up (cd cloud/relay && npm run dev):

    python3 cloud/relay/test/e2e_stats.py                 # test
    WRITE_FIXTURES=1 python3 cloud/relay/test/e2e_stats.py  # also refresh test/fixtures/
"""
from __future__ import annotations

import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import time

import httpx

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from e2e import ROOT, Sink, ok, start_hub  # noqa: E402

PORT = 8768
HUB = f"http://127.0.0.1:{PORT}"
FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")
TINY = {"title": "Tiny", "daily_doubles": 0,
        "categories": [{"name": "Sky", "clues": [{"clue": "Blue thing above", "response": "What is the sky?", "value": 100}]}]}


class Ingest(Sink):
    """The stand-in ingest, with switchable answers: ok, down (503), auth (401), reject (422 for any
    batch holding a matching envelope), flaky (store, then answer 503 once: the relay resends)."""

    def __init__(self) -> None:
        super().__init__()
        self.mode = "ok"
        self.reject_if = None
        self.posts: list[tuple[int, int]] = []          # (status, batch size)
        sink = self
        handler = self.server.RequestHandlerClass

        def do_POST(h):
            body = json.loads(h.rfile.read(int(h.headers.get("content-length", 0))))
            items = body["items"]
            status = 200
            if sink.mode in ("down", "auth"):
                status = 503 if sink.mode == "down" else 401
            elif sink.mode == "reject" and any(sink.reject_if(i) for i in items):
                status = 422
            else:
                sink.items.extend(items)
                sink.headers.append({k.lower(): v for k, v in h.headers.items()})
                if sink.mode == "flaky":
                    sink.mode, status = "ok", 503
            sink.posts.append((status, len(items)))
            h.send_response(status)
            h.end_headers()
            h.wfile.write(json.dumps({"stored": len(items) if status == 200 else 0}).encode())

        handler.do_POST = do_POST

    def since(self, n: int) -> list[dict]:
        return self.items[n:]


def act(action: str, **kw) -> None:
    r = httpx.post(f"{HUB}/api/action", json={"action": action, **kw}, timeout=10)
    assert r.status_code == 200, r.text


def hub_id() -> str:
    return httpx.get(f"{HUB}/api/cloud?links=false").json()["status"]["hub_id"]


def play_tiny_game() -> None:
    act("load", game_id="tiny")
    act("start")
    act("select", category=0, clue=0)
    act("open")
    httpx.post(f"{HUB}/api/press/R")
    act("correct")
    act("board")


def stop(p: subprocess.Popen) -> None:
    p.send_signal(signal.SIGINT)
    p.wait(timeout=20)


def main() -> None:
    sink = Ingest()
    data = tempfile.mkdtemp(prefix="bz-stats-")
    env = {"BUZZARD_DATA": data, "BUZZARD_SIM": "1"}
    subprocess.run([sys.executable, "-c", f"from buzzard import storage; storage.save({TINY!r}, 'tiny')"],
                   cwd=os.path.join(ROOT, "software"), env={**os.environ, **env}, check=True)
    os.environ["BUZZARD_STATS_INTERVAL"] = "30"
    os.environ["BUZZARD_STATS_MIN_GAP"] = "3"           # with the relay's METRICS_REFILL_MS=2000
    os.environ["BUZZARD_TTS"] = "beep"                  # makes audio, with a test tone for a voice
    hub = start_hub(data, PORT)
    hid = hub_id()
    mine = lambda: [i for i in sink.items if i["hub_id"] == hid]

    # --- boot ------------------------------------------------------------------------------------------
    con = sink.wait(lambda i: i["hub_id"] == hid and i["kind"] == "hub_connected", "hub_connected")
    boot = sink.wait(lambda i: i["hub_id"] == hid and i["kind"] == "metrics" and i["data"]["reason"] == "boot", "boot")
    assert con["order"] < boot["order"] and con["session"] == boot["session"] == 1
    assert boot["data"]["hub"]["sim"] is True and "name" not in boot["data"]["hub"]
    assert boot["data"]["stats_gen"] == 0 and any(e["kind"] == "boot" for e in boot["data"]["events"])
    ok("boot: hub_connected (session 1) then a boot heartbeat; simulator flagged; no hub name")

    # --- a game ------------------------------------------------------------------------------------------
    act("load", game_id="tiny")
    act("start")
    start = sink.wait(lambda i: i["hub_id"] == hid and i["kind"] == "metrics" and i["data"]["reason"] == "game_started", "game_started")
    time.sleep(4)
    act("select", category=0, clue=0)
    act("open")
    httpx.post(f"{HUB}/api/press/R")
    act("correct")
    act("board")
    fin = sink.wait(lambda i: i["hub_id"] == hid and i["kind"] == "metrics" and i["data"]["reason"] == "game_finished", "game_finished", 60)
    assert fin["data"]["counters"]["games_finished"] == 1 and fin["data"]["last_game"]["clues"] == 1
    assert start["order"] < fin["order"]
    ok("game: game_started and game_finished heartbeats, counters and last_game filled")
    beat = sink.wait(lambda i: i["hub_id"] == hid and i["kind"] == "metrics" and i["data"]["reason"] == "interval", "interval", 45)
    ok("interval heartbeat on schedule")
    jobs = {j["seq"]: j for i in mine() if i["kind"] == "metrics" for j in i["data"]["audio_jobs"]}
    assert jobs and sorted(jobs) == list(range(1, len(jobs) + 1)), jobs
    assert all(j["outcome"] == "ready" and j["cached"] + j["local"] == j["clips"] > 0 for j in jobs.values()), jobs
    assert jobs[1]["trigger"] == "startup"              # the library check
    assert beat["data"]["audio_dropped"] == 0 and beat["data"]["audio_queue"] >= 0
    assert "Blue thing" not in json.dumps(mine()) and "tiny" not in json.dumps(mine())
    audio = next(i for i in mine() if i["kind"] == "metrics" and i["data"]["audio_jobs"])
    ok(f"audio: {len(jobs)} records of games' audio, numbered without gaps, nothing of the games in them")

    # --- ingest down, then back: late but in order, same ids ----------------------------------------------
    sink.mode = "down"
    n = len(sink.items)
    act("load", game_id="tiny")
    act("start")                                       # game_started heartbeat, held by the relay
    time.sleep(4)
    assert not sink.since(n)
    sink.mode = "ok"
    late = sink.wait(lambda i: i["hub_id"] == hid and i["kind"] == "metrics" and i["data"]["reason"] == "game_started"
                     and i["order"] > fin["order"], "the held heartbeat", 30)
    ok("ingest down: the relay holds envelopes and delivers them late, in order")

    # --- replay: the ingest stores, then answers 503; the relay resends the same ids ----------------------------
    sink.mode = "flaky"
    n = len(sink.items)
    act("end")
    act("load", game_id="tiny")
    act("start")
    dup = sink.wait(lambda i: sum(1 for x in sink.items if x["id"] == i["id"]) > 1, "a resent envelope", 30)
    replayed = [i for i in sink.since(n) if i["id"] == dup["id"]]
    assert len(replayed) == 2 and replayed[0] == replayed[1]
    ok("replay: a resent envelope is byte-identical (same id, order, received_at)")

    # --- a batch the ingest rejects for good: only the bad envelope is dropped -------------------------------
    sink.mode = "down"
    n = len(sink.items)
    act("end")                                         # game_ended_early event
    act("load", game_id="tiny")
    act("start")                                       # game_started: the one the ingest will refuse
    time.sleep(32)                                     # an interval heartbeat queues behind it
    sink.reject_if = lambda i: i["kind"] == "metrics" and i["data"]["reason"] == "game_started"
    sink.mode = "reject"
    after = sink.wait(lambda i: i["hub_id"] == hid and i["kind"] == "metrics" and i["data"]["reason"] == "interval"
                      and i["order"] > late["order"], "the good envelopes after the bad one", 40)
    got = sink.since(n)
    assert not any(i["data"].get("reason") == "game_started" for i in got if i["kind"] == "metrics")
    assert any(s == 422 and size > 1 for s, size in sink.posts) and any(s == 422 and size == 1 for s, size in sink.posts)
    sink.mode = "ok"
    ok("permanent 422: the batch is split, the bad envelope dropped, later ones delivered")
    bad_batch = {"bad": True, "items": [i for i in got[:1]] + [dict(after, data={**after["data"], "reason": "nope"})]}

    # --- bad credentials: held, retried slowly, nothing lost ---------------------------------------------------
    sink.mode = "auth"
    n = len(sink.items)
    act("end")
    time.sleep(3)
    sink.mode = "ok"
    sink.wait(lambda i: i["hub_id"] == hid and i["order"] > after["order"], "held envelopes after the credentials are fixed", 60)
    ok("401: queue kept and retried; delivered once the ingest accepts")

    # --- restart: shutdown heartbeat, closed, then session 2 -----------------------------------------------------
    n = len(sink.items)
    stop(hub)
    sink.wait(lambda i: i["hub_id"] == hid and i["kind"] == "hub_disconnected", "hub_disconnected (restart)")
    hub = start_hub(data, PORT)
    con2 = sink.wait(lambda i: i["hub_id"] == hid and i["kind"] == "hub_connected" and i["session"] == 2, "session 2")
    kinds = [i["kind"] if i["kind"] != "metrics" else i["data"]["reason"] for i in sink.since(n)]
    assert kinds.index("shutdown") < kinds.index("hub_disconnected") < kinds.index("hub_connected"), kinds
    assert next(i for i in sink.since(n) if i["kind"] == "hub_disconnected")["data"]["reason"] == "closed"
    ok("restart: shutdown heartbeat, hub_disconnected, then hub_connected with session 2")

    # --- pulled plug: no close ever arrives; the relay notices the silence -----------------------------------------
    n = len(sink.items)
    hub.send_signal(signal.SIGSTOP)
    t0 = time.time()
    gone = sink.wait(lambda i: i["hub_id"] == hid and i["kind"] == "hub_disconnected" and i["session"] == 2, "timeout disconnect", 150)
    took = time.time() - t0
    assert gone["data"]["reason"] == "timeout", gone
    hub.send_signal(signal.SIGCONT)
    con3 = sink.wait(lambda i: i["hub_id"] == hid and i["kind"] == "hub_connected" and i["session"] == 3, "session 3", 60)
    time.sleep(3)
    stale = [i for i in sink.since(n) if i["kind"] == "hub_disconnected" and i["order"] > con3["order"]]
    assert not stale, stale
    ok(f"pulled plug: hub_disconnected (timeout) after {took:.0f} s; back as session 3; no stale close after it")
    unplug_s = round(took)

    # --- opt out: one marker, then nothing, even across a restart ------------------------------------------------
    n = len(sink.items)
    act("settings", stats_on=False)
    marker = sink.wait(lambda i: i["hub_id"] == hid and i["kind"] == "metrics" and i["data"]["reason"] == "stats_off", "stats_off marker")
    assert set(marker["data"]) == {"seq", "sent_at", "reason", "stats_gen"} and marker["data"]["stats_gen"] == 1
    play_tiny_game()
    stop(hub)
    hub = start_hub(data, PORT)
    time.sleep(40)                                      # longer than a heartbeat interval
    quiet = [i for i in sink.since(n) if i["hub_id"] == hid and i is not marker and i["order"] > marker["order"]]
    assert not quiet, [(i["kind"], i["data"].get("reason")) for i in quiet]
    assert sum(1 for i in sink.since(n) if i["data"].get("reason") == "stats_off") == 1
    ok("opt-out: one stats_off marker (no measurements), then nothing: no games, closes, restarts, intervals")

    # --- opt back in: a newer generation -------------------------------------------------------------------------------
    n = len(sink.items)
    act("settings", stats_on=True)
    back = sink.wait(lambda i: i["hub_id"] == hid and i["kind"] == "metrics" and i["data"]["stats_gen"] == 2, "heartbeat gen 2")
    assert any(i["kind"] == "hub_connected" and i["order"] < back["order"] for i in sink.since(n))
    ok("opt back in: hub_connected, then heartbeats with stats_gen 2")
    stop(hub)
    sink.wait(lambda i: i["hub_id"] == hid and i["kind"] == "hub_disconnected" and i["order"] > back["order"], "final close")

    # --- transcript checks -------------------------------------------------------------------------------------------------
    seen: dict = {}
    for i in mine():
        seen.setdefault(i["id"], i)
    tx = sorted(seen.values(), key=lambda i: i["order"])
    orders = [i["order"] for i in tx]
    assert orders == sorted(set(orders)), "order must be unique and increasing"
    print(f"ALL GOOD ({len(tx)} envelopes; pulled-plug detection {unplug_s} s)")

    if os.environ.get("WRITE_FIXTURES"):
        write_fixtures(hid, tx, {"boot": [con, boot], "heartbeat-interval": beat, "audio": audio, "game-started": start,
                                 "game-finished": fin, "late-delivery": late, "replayed": replayed,
                                 "bad-batch": bad_batch, "disconnect-timeout": gone, "opt-out-marker": marker,
                                 "opt-in": back})


def write_fixtures(hid: str, tx: list[dict], named: dict) -> None:
    """Sanitized copies: a fixed hub id; nothing else in them is personal."""
    os.makedirs(FIXTURES, exist_ok=True)
    clean = lambda o: json.loads(re.sub(re.escape(hid), "hubsim01", json.dumps(o)))
    for name, v in named.items():
        if isinstance(v, list):
            v = {"items": v}
        with open(os.path.join(FIXTURES, f"{name}.json"), "w") as f:
            json.dump(clean(v), f, indent=2)
            f.write("\n")
    for k in range(0, len(tx), 50):
        with open(os.path.join(FIXTURES, f"transcript-{k // 50 + 1}.json"), "w") as f:
            json.dump(clean({"items": tx[k:k + 50]}), f, indent=2)
            f.write("\n")
    print("fixtures written to", FIXTURES)


if __name__ == "__main__":
    main()
