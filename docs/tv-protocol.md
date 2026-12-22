# TV protocol (for TV apps)

How a TV client gets the game from a hub. The web TV page (`static/tv.html`) and the Apple TV
app (`appletv/`) both use it. A TV client only **shows** things: it never sends answers or judges
anything. The hub timestamps buzzes from the physical buttons, so a slow screen can't change who
buzzed first.

`appletv/Fixtures/` holds the real state at every screen, generated from the simulator by
`software/tools/tv_fixtures.py`: title, players joining, board, clue reading, buzzing open, a
player answering, a wrong answer, the reveal, a Daily Double (wager, clue, correct), the Final
(wager, clue) and the end of the game. The Apple TV app's tests decode every one.

## Finding a hub

- **Bonjour:** `_buzzard._tcp` on port 80. TXT records: `id=<hub id>`, and `https=https://<name>`
  when the hub has a certificate. Prefer the `https` address when there is one.
- **By hand:** `buzzard.local`, the hub's IP, or its HTTPS name (`/diag` shows all three).

## Connection

`ws(s)://<hub>/ws?page=tv` is a WebSocket. Each message the hub sends is the **whole state** as JSON
(no diffs): on connect, and after every change. A client can redraw from each message and keep
nothing else. TV clients send nothing (the simulator's `{"press": …}` is for testing only).

- Reconnect after a drop: wait 1–2 s, then back off to about 10 s.
- `boot` changes every time the hub app restarts, for example after an update. A web page
  reloads itself; an app may refetch theme assets.
- `birthdays` (top level) is for the settings page only.
- `theme.id` changing (for example on Dec 1) means: reload theme assets.

## The state (fields a TV uses)

Top level: `game`, `theme`, `network`, `leaderboard`, `boot`, `sim`, `audio`. Other fields (`games`,
`cloud`, `wifi_job`, `idle_s`) are for the host page; ignore them. `audio.urls` (when reading
aloud is on) lists the game's readings, for fetching them ahead of time. Unknown fields may appear at
any time, so decoders must ignore them.

`game`:

| Field | Meaning |
| --- | --- |
| `title` | Game title |
| `started` | `false` on the title screen (players joining), `true` once the host starts |
| `phase` | `board`, `reading`, `open`, `answering`, `reveal`, `dd_wager`, `final_wager`, `final_clue`, `done` |
| `categories[]` | `{name, clues: [{value, used}]}`. Clue text is never in here |
| `current` | `[category, clue]` of the clue on screen, or `null` |
| `clue` | The clue on screen: `{clue, response, value, daily_double, sources?, note?, image?}` |
| `answer_shown` | Show `clue.response` only when `phase == "reveal"` and this is `true` |
| `players[]` | `{id: "R"\|"G"\|"B"\|"Y", name, color (hex), score, joined, playing, excluded, avatar (URL or null), max_wager, handicap_ms, catch_up_ms}`. `catch_up_ms` is the automatic catch-up delay in force (0 = none); show it by the score when it isn't 0 |
| `picker` | Player id who picks next |
| `winner` | Player id who buzzed in (during `answering`) |
| `wager` | Daily Double wager |
| `deadline` | Unix time when the buzz window closes (`open`), for a countdown bar |
| `read` | Read aloud ([read-aloud.md](read-aloud.md)): `{key, url, ms, seq, started}` while the TV should be reading the clue (or final category / clue) aloud, else `null`. Fetch `url` from the hub and play it once per `seq` (Replay bumps it); stop when it goes `null` or changes. Don't start one already in progress when you connect |
| `opens_at` | Unix time when buzzing opens by itself (`reading`: when the clue is read aloud, or with `settings.open_after_reading`), for a countdown; else `null` |
| `final` | `{category, clue, response, finalists[], wagers{}, results{}}`; show the category in `final_wager`, the clue in `final_clue` |
| `leaders[]` | Player ids in the lead (`done`) |
| `event` | `{type, player?, seq}`: what just happened, for sounds and animations. `seq` increases, so play each once |
| `message` | A short line for the host; TVs may show it small or not at all |
| `ring` | The LED ring's current colors (TVs can ignore it) |

**Never show** `clue.response` before the reveal, or `final.response` before `done`. The hub
sends them to every screen, and the host page needs them. TVs keep them hidden.

`event.type` values: `joined`, `left`, `start`, `daily_double`, `open`, `buzz`, `early`,
`correct`, `wrong`, `timeout`, `final`, `done`, `fixed` (the host corrected a result). Treat
unknown types as no sound.

`theme`: `{id, label, banner, css, assets: {logo, mascot, stage}, bits, ring}`. `banner` is the line under
the title screen's logo, or null (on a birthday it has the names, so it can change while `id` doesn't);
`bits` lists little pictures that drift over the screen (may be empty). Asset paths are relative to the
hub (`/static/themes/christmas/logo.webp`). `css` is for the web page; apps use the assets and
their own colors per theme id.

`network`: `{host, ip, hotspot, https}`: how phones reach the hub, for the addresses and QR codes
on the title screen. `host` is the mDNS name (`buzzard.local`), `https` the hub's HTTPS address or
`null`, and `hotspot` is `{ssid, password, url}` while the hub runs its own setup hotspot (else
`null`). Show `https://<https host>/host` and `/connect` when there's an HTTPS address and no
hotspot; on the hotspot, `10.42.0.1`; otherwise `host` or `ip`.

`leaderboard[]`: all-time `{name, avatar, games, wins, best, catch_up_games}`, best first, for the game-over
screen.

`game.ring`: `{mode, color}`, the LED ring (`off`, `dim`, `solid`, `pulse`, …).

The AI pairing code (`/api/pin`) is only served to the hub's own browser, so other TV clients
leave it out of the Connect card (the Connect page gets cloud assistants a code of its own).

## Sounds

The web TV page makes its sounds itself (`static/sounds.js`: tones and bells, nothing to download)
from `event.type`. An app plays its own equivalents, at `game.settings.volume` (0–100) unless
`game.settings.sound_on` is false. `game.settings.buzz_timeout_s` is the buzz window length.
Clue readings (`game.read`) are MP3 (or WAV) files from the hub, played at the same volume.
