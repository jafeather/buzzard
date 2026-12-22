# Health stats (fleet metrics)

Each hub can send a small health "heartbeat" so its owner can see, on their own dashboard, that the
hub is up, current on software, its buttons and lights work, and how much it gets played. The relay
is only the transport: it checks each heartbeat against this contract, stamps it, and forwards it to
an ingest URL the owner runs. Nothing is stored or shown in Cloudflare beyond a short retry buffer.

**Never sent:** clue text, answers, player or hub names, pictures, scores, Wi-Fi network names, addresses.

## Setup (owner)

1. Run an ingest endpoint that accepts the envelopes below (for example behind a Cloudflare Tunnel,
   protected by a Cloudflare Access service token).
2. Add GitHub repository secrets; the next relay deploy sets them on the Worker (values go in over
   stdin and are never printed):

   | Secret | Value |
   | --- | --- |
   | `METRICS_URL` | `https://ingest.example.com/ingest` |
   | `METRICS_ACCESS_CLIENT_ID` | Access service token client ID (sent as `CF-Access-Client-Id`) |
   | `METRICS_ACCESS_CLIENT_SECRET` | Access service token secret (sent as `CF-Access-Client-Secret`) |
   | `METRICS_HUBS` | Hub ids allowed to send stats, comma separated, or `*` for all |

   Set the secrets with `gh secret set NAME` (it prompts; nothing lands in shell history), then
   run the CI workflow by hand (`gh workflow run CI --ref main`): a push that doesn't touch the
   relay skips its deploy.

Without `METRICS_URL`, or for a hub not in `METRICS_HUBS`, the relay forwards nothing, so forks
work with no dashboard. To stop all forwarding, set `METRICS_HUBS` to `none` and redeploy.

A hub's id is on its diagnostics page (`/diag`, Cloud line: "connected to … as <id>") and in `/api/cloud` (`status.hub_id`).

## The owner's switch

*Share health stats* on the settings page (Cloud AI section), or MCP `update_settings` with
`stats_on`. On by default.

Turning it off is a real cutoff:

- The hub drops anything it had waiting and stops collecting events.
- It sends one final `stats_off` marker that holds only `seq`, `sent_at`, `reason` and `stats_gen`.
  It resends the marker on every connection until the relay acknowledges it.
- The relay empties that hub's outbox and stops forwarding its heartbeats and connect/disconnect
  notices. This holds across restarts and reconnects.
- Every on/off change raises `stats_gen` by one. The relay applies only a strictly newer generation,
  so a late, queued or replayed message can never switch collection back on. Turning stats on
  again (a newer generation) resumes with a `hub_connected` and fresh heartbeats.

## Hub → relay

These go over the hub's existing signed WebSocket.

- `{"t":"hello", …, "stats":{"on":true,"gen":3}}` is the switch's current state. Hubs older than
  this contract send no `stats`, which counts as on, generation 0.
- `{"t":"metrics","v":1,"data":{…heartbeat or marker…}}`. The relay answers a marker with
  `{"t":"stats_ack","gen":n}`.
- `{"t":"ping"}` every 30 s, as a keepalive.

Heartbeats go out every 5 minutes, and right away on boot, game start, game finish and shutdown. At
most one is sent per 3 s, and events in between are combined into one heartbeat. The relay passes
on about one per 30 s per hub, in bursts of up to 5. The stats_off marker and connect/disconnect
notices are not limited.

Code: `software/buzzard/metrics.py` (hub), `cloud/relay/src/stats.ts` (contract, checks) and
`cloud/relay/src/hub.ts` (forwarding).

## Relay → ingest (contract v1)

`POST METRICS_URL` with `{"items": [envelope, …]}`: 1 to 50 items, at most 1 MiB of JSON. Ingest
must be idempotent on `id` and ignore unknown fields.

```json
{
  "v": 1,
  "id": "6f1c2d1e-1a52-4c8e-9a0e-3d1b6c9a7f20",
  "kind": "metrics",
  "hub_id": "hubsim01",
  "session": 3,
  "order": 57,
  "received_at": "2026-12-17T15:05:02.481Z",
  "data": {}
}
```

| Field | Meaning |
| --- | --- |
| `id` | Lowercase UUID v4. A retried envelope is resent byte for byte (same `id`, `order`, `received_at`). |
| `kind` | `metrics` (a heartbeat or marker in `data`), `hub_connected` (`data` = `{}`), `hub_disconnected` (`data` = `{"code", "reason": "closed" or "timeout", "silent_ms"?}`) |
| `hub_id` | From the hub's verified connection, never from its payload |
| `session` | The hub's connection number at the relay: +1 for each new connection |
| `order` | Strictly increasing per hub across every envelope the relay makes. **This is the ordering key.** |
| `received_at` | When the relay received it (UTC, milliseconds). For display, not for ordering. |

**Presence rule:** a hub's state is that of its envelope with the highest `order`. A
`hub_disconnected` always carries the session it closes. When a connection is replaced, the relay
sends no disconnect for the old one. So a close can only be newer than a connect from the same or
an earlier session, and sorting by `order` settles every case: reconnects, restarts and delayed
retries.

**Pulled plug:** a hub that loses power or network never closes its connection. The relay checks
every 20 s and reports `hub_disconnected` with `reason: "timeout"` once nothing has arrived for
75 s. Measured end to end: **about 90 s** from a frozen hub to the ingest. A clean shutdown or
reboot is reported within a second or two, after the hub's `shutdown` heartbeat.

**Ingest answers:**

| Answer | Relay does |
| --- | --- |
| `2xx` | Done: removes the batch |
| No answer in 10 s, network error, `408`, `425`, `429`, `5xx` | Retries the same batch: `Retry-After` if given, else backs off from 1 min, doubling to 30 min |
| `401`, `403`, or a redirect (an Access login page) | Credentials or policy problem: keeps the queue, retries every 30 min (or as soon as the hub reconnects, e.g. after a restart), reports it in the hub status (`/diag`, Health stats) |
| Any other `4xx` (`400`, `409`, `413`, `415`, `422`…) | The batch is refused for good: halves it until the bad envelope is alone, drops that one (counted by status and kind, no contents kept), and sends the rest |

The relay keeps at most 500 envelopes or 48 hours per hub, dropping the oldest first. Counts of
anything dropped (`rate`, `size`, `invalid`, `stale_gen`, `outbox_full`, rejected by status) and the
current problem show in the hub's relay status (`GET /hub/api/status`, signed by the hub).

### Heartbeat (`data` of a `metrics` envelope)

The relay keeps exactly these fields. Unknown fields at any depth are dropped, a value of the
wrong type becomes `null`, strings are cut to 120 characters, and malformed events are dropped
whole. A heartbeat over 16 KiB of UTF-8, or missing `seq`, `sent_at`, `reason` or `stats_gen`, is
dropped.

```json
{
  "seq": 1842,
  "sent_at": "2026-12-17T15:05:00Z",
  "reason": "interval",
  "stats_gen": 0,
  "hub": {"version": "82bae31", "updated_at": "2026-12-17T14:40:11Z", "boot_id": "3f9c0a1b",
          "uptime_s": 1489, "theme": "christmas", "sim": false},
  "system": {"cpu_temp_c": 51.2, "load1": 0.31, "mem_used_pct": 34, "disk_used_pct": 41,
             "net": "wifi", "wifi_rssi_dbm": -58, "throttled": "0x0"},
  "app": {"tv_screens": 1, "host_pages": 1, "phase": "board",
          "buttons": {"host": "ok", "red": "ok", "green": "ok", "blue": "ok", "yellow": "missing"},
          "ring": "ok", "cloud_calls_since_boot": 4},
  "counters": {"games_started": 37, "games_finished": 31, "clues_played": 912, "buzzes": 2650,
               "ai_games_saved": 12, "errors": 3},
  "last_game": {"started_at": "2026-12-16T00:12:40Z", "finished_at": "2026-12-16T00:58:03Z",
                "players": 4, "clues": 30},
  "events": [{"at": "2026-12-17T14:40:11Z", "kind": "update_applied", "detail": "9f56fa4->82bae31"}]
}
```

- `reason`: `interval`, `boot`, `game_started`, `game_finished`, `shutdown`, `stats_off` (the
  marker), and `update` (reserved). When several things happen within a few seconds, they share one
  heartbeat: its `reason` is the latest, and `events` lists them all.
- `seq` increases per hub and survives restarts. `boot_id` changes on every app start.
- `counters` are cumulative since install and survive reboots, so work from differences. A counter
  that goes down means the hub's data was reset: start a new baseline.
- `buttons` and `ring`: `ok`, `missing` (not pressed since the app started; for the ring, not
  running), `stuck` (held for 60 s) or `error` (driver error). `missing` is normal, because not
  every remote is plugged in.
- `phase`: `title` before a game starts, otherwise the game's phase (`board`, `reading`, `open`,
  `answering`, `reveal`, `dd_wager`, `final_wager`, `final_clue`, `done`; in a quiz ladder `question`,
  `choosing`, `locked`, `result`, `done`). `clues_played` counts its questions too.
- `events`: at most 20 since the last heartbeat. Kinds: `boot`, `shutdown`, `game_started`,
  `game_finished`, `game_ended_early`, `update_applied`, `update_failed`, `error`, `button_fault`,
  `ring_fault`. `detail` is a short code, never free text (an `error` gives `module:ExceptionType`).
- Any value can be `null` when unknown, such as no Wi-Fi signal on Ethernet or no temperature in
  the simulator.
- `sim: true` marks the desktop simulator.

## Fixtures and tests

`cloud/relay/test/fixtures/` holds real envelopes captured from the end-to-end run, with the hub id
replaced by `hubsim01`:

- `boot`, `heartbeat-interval`, `game-started` and `game-finished`.
- `late-delivery`: held during an ingest outage.
- `replayed`: the same envelope sent twice.
- `bad-batch`: one envelope the ingest refuses.
- `disconnect-timeout`: a pulled plug.
- `opt-out-marker` and `opt-in`.
- `transcript-1`: everything from one run, in `order`.

- `npm test` (in `cloud/relay`) checks the contract code, and checks every fixture against it.
- `test/e2e_stats.py` runs a simulator hub through a local relay into a stand-in ingest. It covers
  every case above: boot, a game, interval, outage, replay, a permanent 422, a 401, restart, pulled
  plug, opt-out across a restart, and opt back in. Run it with `WRITE_FIXTURES=1` to refresh the
  fixtures.
