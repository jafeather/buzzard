# TV protocol (for TV apps)

How a TV client gets the game from a hub. The web TV page (`static/tv.html`) and the Apple TV
app (`appletv/`) both use it. A TV client only **shows** things: it never sends answers or judges
anything. The hub timestamps buzzes from the physical buttons, so a slow screen can't change who
buzzed first.

`appletv/Fixtures/` holds the real state at every screen, generated from the simulator by
`software/tools/tv_fixtures.py`: title, players joining, board, clue reading, buzzing open, a
player answering, a wrong answer, the reveal, a Daily Double (wager, clue, correct), the Final
(wager, clue) and the end of the game, then a quiz ladder from its title screen to the end. The Apple TV app's tests decode every one.

## Finding a hub

- **Bonjour:** `_buzzard._tcp` on port 80. TXT records: `id=<hub id>`, and `https=https://<name>`
  when the hub has a certificate. Prefer the `https` address when there is one and it
  answers; else use the announced address (some home routers won't look up the name).
- **By hand:** `buzzard.local`, the hub's IP, or its HTTPS name (`/diag` shows all three).

## Host apps

The iPhone and iPad host app (`appletv/BuzzardHost`) connects the same way with `?page=host`, reads the
other top-level fields too, and acts through the REST API the web pages use (`POST /api/action`, and
the rest in `software/buzzard/server.py`). The hub checks every action.
It can also show the game itself instead of a TV, and then does what a TV client does as well.

The hub can be set to let only paired phones host ([hosting.md](hosting.md)). A client without a key then
still gets the state, but only what a TV shows: `"host": false`, no birthdays or game list, and an answer
only once it's on the screen. A TV client needs nothing else.

## Connection

`ws(s)://<hub>/ws?page=tv` is a WebSocket. Each message the hub sends is the **whole state** as JSON
(no diffs): on connect, and after every change. A client can redraw from each message and keep
nothing else. TV clients send nothing but the audio confirmation below (the simulator's `{"press": …}` is for testing only).

- Reconnect after a drop: wait 1–2 s, then back off to about 10 s.
- `boot` changes every time the hub app restarts, for example after an update. A web page
  reloads itself; an app may refetch theme assets.
- `birthdays` (top level) is for the settings page only.
- `theme.id` changing (for example on Dec 1) means: reload theme assets.

### Saying that the audio is here

Optional, for the hub's [health stats](fleet-metrics.md#read-aloud-audio) only. A client that does this connects with
`&audio=web` or `&audio=apple` (also `?page=host`, for an app that can show the game). Once every reading of the game is made,
the state has `audio.confirm`, a random token. The client then fetches all of `audio.urls` that it doesn't have yet, and sends

```json
{"audio": {"token": "<audio.confirm>", "fetched": 32}}
```

with how many different files it now has. Send it once per token, and again after a reconnect if the token is still there. The hub
ignores a token that's out of date, and takes `confirm` away when it has heard enough. Nothing waits for this.

## The state (fields a TV uses)

Top level: `game`, `theme`, `network`, `leaderboard`, `boot`, `sim`, `audio`. Other fields (`games`,
`unfinished`, `cloud`, `wifi_job`, `idle_s`, `maker`) are for the host page; ignore them. `audio.urls` (when reading
aloud is on) lists the game's readings, for fetching them ahead of time. Unknown fields may appear at
any time, so decoders must ignore them.

`game`:

| Field | Meaning |
| --- | --- |
| `game_type` | `jeopardy` or `ladder` (the quiz ladder, below). Check it before `phase` |
| `title` | Game title |
| `started` | `false` on the title screen (players joining), `true` once the host starts |
| `phase` | `board`, `reading`, `open`, `answering`, `reveal`, `dd_wager`, `final_wager`, `final_clue`, `done` |
| `categories[]` | `{name, clues: [{value, used}]}`. Clue text is never in here |
| `current` | `[category, clue]` of the clue on screen, or `null` |
| `clue` | The clue on screen: `{clue, response, value, daily_double, sources?, note?, image?}` |
| `answer_shown` | Show `clue.response` only when `phase == "reveal"` and this is `true` |
| `players[]` | `{id: "R"\|"G"\|"B"\|"Y", name, color (hex), score, joined, playing, excluded, avatar (URL or null), max_wager, handicap_ms, catch_up_ms}`. `catch_up_ms` is the automatic catch-up delay in force (0 = none); show it by the score when it isn't 0. `buzz`: who buzzed when on this clue, `null` or `{first, behind_ms, early, locked_out}`; `behind_ms` is behind the winning press, handicaps included (`null` = no counted press). `early`: pressed before buzzing opened; `locked_out`: pressed again before the penalty for that was over. The numbers start over when a wrong answer reopens buzzing. It hangs on the player's box |
| `picker` | Player id who picks next |
| `winner` | Player id who buzzed in (during `answering`) |
| `wager` | Daily Double wager |
| `deadline` | Unix time when the buzz window closes (`open`) or the final's timer ends (`final_clue`), for a countdown; else `null` |
| `read` | Read aloud ([read-aloud.md](read-aloud.md)): `{key, url, ms, seq, started}` while the TV should be reading the clue (or final category / clue) aloud, else `null`. Fetch `url` from the hub and play it once per `seq` (Replay bumps it); stop when it goes `null` or changes. Don't start one already in progress when you connect |
| `opens_at` | Unix time when buzzing opens by itself (`reading`: when the clue is read aloud, or with `settings.open_after_reading`); else `null`. Don't show it to players: a countdown would let them time their press |
| `final` | `{category, clue, response, finalists[], wagers{}, results{}, timer, timer_s}`; show the category in `final_wager`, the clue in `final_clue`. `timer`: `off`, `ready` (the clue is being read out), `running` (until `deadline`) or `up`; `timer_s`: how long it is in all |
| `leaders[]` | Player ids in the lead (`done`) |
| `event` | `{type, player?, seq}`: what just happened, for sounds and animations. `seq` increases, so play each once |
| `message` | A short line for the host; TVs may show it small or not at all |
| `ring` | The LED ring's current colors (TVs can ignore it) |

### Multi-round game (`game.match`)

Only there while a round of a multi-round game is on the TV. The round itself is a normal board.
`match`: `{id, title, round, rounds, last, finals, host, next_host, plan[]}`; `round` counts from 1, `host` and `next_host`
are `{player, name}` (`player` is `null` for somebody without a buzzer), `plan[]` has `{round, game_id, host}` for every round.
`players[]` also have `hosting` (hosts this round: not `playing`, but show the score) and `standing` (has a score in this game:
show them on the final screen). `done` with `last: false` means the round is over, not the game. `leaderboard` is the one for multi-round games.

### Quiz ladder (`game_type: "ladder"`)

`phase` is `question` (the answers appear one by one), `choosing`, `locked`, `result` or `done`. There are no
`categories`, `clue`, `picker` or `final`. `players[]` is the same; only the one in the hot seat is `playing`.
On the title screen only one player at a time is `joined`. `deadline` is the end of the countdown on screen (the
question timer, or the family talking). `game.ladder`:

| Field | Meaning |
| --- | --- |
| `level`, `levels`, `won` | The question being played for (from 1), how many there are, how many are right so far |
| `prizes[]`, `safe[]` | The amount for each level, and which levels are safe |
| `prize`, `banked`, `safe_amount`, `take_home` | This question's amount; what walking away takes home; what a wrong answer takes home; the winnings, once there's a `result` |
| `seat` | Player id in the hot seat, or `null` |
| `asked` | Counts questions shown. A new number is a new screen |
| `question`, `choices[]` | `choices`: four of `{id: "A".."D", button: player id, color (hex), text, gone}`. `gone`: taken away by 50:50 |
| `shown` | How many of the choices to show, from the first (0–4) |
| `selected` | The chosen letter, or `null` |
| `correct` | The right letter. **Never show it before `phase` is `result`** |
| `outcome` | `right`, `wrong`, `timeout` or `walked`, once there's a result |
| `note`, `sources`, `image` | Optional. Show the `note` with the result |
| `lifelines` | `{fifty_fifty, ask_family, swap}`: `true` while unused. `can_swap`: there's also a question to swap to |
| `menu`, `walk_armed` | The lifeline menu is up; yellow was pressed once for "walk away" |
| `family`, `deadline_s` | The countdown is the family's talking time; how long the countdown is in all |

**Never show** `clue.response` before the reveal, or `final.response` before `done`. The hub
sends them to every screen, and the host page needs them. TVs keep them hidden.

`event.type` values: `joined`, `left`, `start`, `daily_double`, `open`, `buzz`, `early`,
`correct`, `wrong`, `timeout`, `final`, `done`, `fixed` (the host corrected a result). Quiz ladder: `question`,
`select` and `lock` (with the color of the answer as `player`), `safe` and `top` (instead of `correct` on a safe
level and at the top), `lifeline`, `family_over`, `walked`, `over` (the end with nothing won). Treat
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

`buzz_test` (only there while the buzzer test is on the TV; show it over the game): `{phase, round, count_s, go_at, now,
winner, players[], rounds, verdict}`. `phase` is `ready`, `countdown`, `open` (after GO) or `result`. No message comes at GO
itself: count down to `go_at` on your own, using `go_at - now` as the time left when the round's first message arrives, so clocks needn't agree.
`players[]`: `{id, name, color, avatar, place, behind_ms, after_go_ms, early_ms, handicap_ms, total}`. The web TV page
(`static/buzz-test.js`) and the apps (`BuzzTestView.swift`) draw it.

`player_stats` (only there while the host has the player stats on the TV; show it over the game): `{player, games, by_type, answers, answers_since,
players[], more}`. `player` is `null` for everyone side by side (at most 6 `players[]`, best first; `more` didn't fit), or the name whose own page
it is, and then `players[]` has only them: `{name, color (hex), avatar, games, wins, best {game type: score}, right, wrong, percent (null = no answers yet),
streak, best_streak, daily_doubles {right, wrong}, finals {right, wrong}, best_at[]}`, with `{name, right, wrong}` for each category.
The web TV page (`static/player-stats.js`) draws it; the Apple TV app doesn't yet.

`leaderboard[]`: all-time `{name, avatar, games, wins, best, catch_up_games}`, best first, for the game-over
screen. It is for the type of game on the TV; for a quiz ladder `games` are climbs and it goes by `best`.

`game.ring`: `{mode, color}`, the LED ring (`off`, `dim`, `solid`, `pulse`, …). `off` while a clue is read, `solid` white while buzzing is open.

The AI pairing code (`/api/pin`) is only served to the hub's own browser, so other TV clients
leave it out of the Connect card (the Connect page gets cloud assistants a code of its own).

## Sounds

The web TV page makes its sounds itself (`static/sounds.js`: tones and bells, nothing to download)
from `event.type`. An app plays its own equivalents, at `game.settings.volume` (0–100) unless
`game.settings.sound_on` is false. `game.settings.buzz_timeout_s` is the buzz window length.
Clue readings (`game.read`) are MP3 (or WAV) files from the hub, played at the same volume.
