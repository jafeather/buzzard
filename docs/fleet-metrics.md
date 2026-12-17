# Health stats (fleet metrics)

Each hub can send a small health "heartbeat" so its owner can see, on their own dashboard, that the
hub is up, current on software, its buttons and lights work, and how much it gets played. The relay
is only the transport: it checks each heartbeat, stamps the hub id, and forwards it to an ingest URL
the owner runs. Nothing is stored or shown in Cloudflare beyond a short retry buffer.

**Never sent:** clue text, answers, player names, pictures, scores, Wi-Fi network names, addresses.

Turn it off on the host page (Cloud AI → *Share health stats*) or with MCP `update_settings`
(`stats_on: false`). The hub then sends one last heartbeat with `reason: "stats_off"` and stops.

## Setup (owner)

1. Run an ingest endpoint that accepts the envelope below (for example behind a Cloudflare Tunnel,
   protected by a Cloudflare Access service token).
2. Add these GitHub repository secrets; the next relay deploy sets them on the Worker:

   | Secret | Value |
   | --- | --- |
   | `METRICS_URL` | `https://ingest.example.com/ingest` |
   | `METRICS_ACCESS_CLIENT_ID` | Access service token client ID (sent as `CF-Access-Client-Id`) |
   | `METRICS_ACCESS_CLIENT_SECRET` | Access service token secret (sent as `CF-Access-Client-Secret`) |

Without `METRICS_URL` the relay drops heartbeats, so forks work with no dashboard.

## Hub → relay

On the hub's existing signed WebSocket: `{"t": "metrics", "v": 1, "data": {…heartbeat…}}`.
Every 5 minutes, and right away on boot, game start, game finish and shutdown (at most one per
30 s). Code: `software/buzzard/metrics.py`, sent by `cloud.py`.

## Relay → ingest (contract v1)

`POST METRICS_URL` with `{"items": [envelope, …]}` (up to 50). Answer `2xx` once stored; anything
else (or no answer in 10 s) is retried from 1 minute, doubling to 30 minutes. The relay keeps at most
500 envelopes or 48 hours per hub. Ingest must be idempotent on `id` and ignore unknown fields.

```json
{
  "v": 1,
  "id": "6f1c2d1e-1a52-4c8e-9a0e-3d1b6c9a7f20",
  "kind": "metrics",
  "hub_id": "c93g5wqr",
  "received_at": "2026-12-17T15:05:02Z",
  "data": {}
}
```

- `kind`: `metrics` (a heartbeat in `data`), `hub_connected`, `hub_disconnected` (`data.code`).
- `hub_id` comes from the hub's verified connection, never from its payload.
- The relay keeps only these keys of a heartbeat and drops one over 16 KB: `seq`, `sent_at`,
  `reason`, `hub`, `system`, `app`, `counters`, `last_game`, `events`.

### Heartbeat (`data` of a `metrics` envelope)

```json
{
  "seq": 1842,
  "sent_at": "2026-12-17T15:05:00Z",
  "reason": "interval",
  "hub": {"name": "Living room", "version": "82bae31", "updated_at": "2026-12-17T14:40:11Z",
          "boot_id": "3f9c0a1b", "uptime_s": 1489, "theme": "christmas", "sim": false},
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

- `reason`: `interval`, `boot`, `game_started`, `game_finished`, `update`, `shutdown`, `stats_off`.
- `counters` are cumulative since install and survive reboots; work from differences. A counter
  that goes down means the hub's data was reset: start a new baseline.
- `buttons` / `ring`: `ok`, `missing` (not pressed since the app started; the ring: not running),
  `stuck` (held 60 s), `error` (driver error). `missing` is normal: not every remote is plugged in.
- `phase`: `title` before a game starts, otherwise the game's phase (`board`, `reading`, `open`,
  `answering`, `reveal`, `dd_wager`, `final_wager`, `final_clue`, `done`).
- `events` (at most 20 since the last heartbeat): `boot`, `shutdown`, `game_started`,
  `game_finished`, `game_ended_early`, `update_applied`, `update_failed`, `error`, `button_fault`,
  `ring_fault`. `detail` is a short code, never free text (`error` gives `module:ExceptionType`).
- Any value can be `null` when unknown (no Wi-Fi signal on Ethernet, no temperature in the simulator).
- `sim: true` is the desktop simulator; dashboards usually hide it.
