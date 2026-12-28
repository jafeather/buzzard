# Buzzard MCP: connect an AI assistant

Buzzard exposes an [MCP](https://modelcontextprotocol.io) server so any assistant that speaks MCP
(Claude Desktop, Claude Code, VS Code Copilot, ChatGPT developer mode, other agents) can create
games, assign players and even host.

| | |
|---|---|
| Endpoint | `http://<hub>/mcp` (Streamable HTTP, stateless, JSON responses) |
| Hub address | `buzzard.local` on the home network, `buzzard` on the tailnet, `localhost:8000` in the simulator |
| Auth | Each assistant gets its **own key** (`bz_…`) by pairing once. Send it as `Authorization: Bearer <key>` (also accepted: `Authorization: <key>`, `X-Buzzard-Pin: <key>`). A key in the address (`?key=`) isn't accepted: addresses end up in logs |
| Pairing code | The TV's 6-digit code (its PIN), **new every time the hub starts**, used only to pair. Shown only on the TV (the hub won't give it to other devices). Simulator: set `BUZZARD_PIN` to fix it |

Keys keep working after restarts. The TV's code only pairs; it isn't a key. An assistant that used the code or a
`?key=` address needs pairing again.

**Cloud assistants** (claude.ai on the web and phone, ChatGPT…) can't reach the home network. They connect
through the Buzzard relay instead, with a one-time code from the hub's settings page: see [cloud.md](cloud.md). They
see a smaller set of tools (marked ☁ below); running a game from the cloud (☁·) needs the host's OK on the settings page.

## Connecting (pair once)

1. On the computer your AI runs on, open **`http://buzzard.local/connect`** (or scan the QR code in the
   corner of the TV's title screen, which fills in the code for you). Another screen showing `/tv`
   (a laptop, say) shows the same card and QR, but without the code: the code only appears on the TV.
2. Enter the **code from the TV** and a name for this connection (e.g. "Dad's laptop – Claude"), then
   **Connect**.
3. Pick your app and copy the ready-made setup. It already contains the address and this assistant's key:

   | App | What the Connect page gives you |
   |---|---|
   | Claude Code | a `claude mcp add-json buzzard '…' --scope user` command |
   | Claude Desktop | **Download the Buzzard extension** (`buzzard.mcpb`, the hub's address and this computer's key filled in): open it, click Install. Nothing else to install. Manual fallback: the `claude_desktop_config.json` block with `mcp-remote` (needs Node.js). For claude.ai on the web or phone, use [cloud.md](cloud.md) |
   | VS Code (Copilot) | a `code --add-mcp '…'` command, or the `mcp.json` block (use Agent mode) |
   | Cursor | an **Add to Cursor** button, or the `~/.cursor/mcp.json` block |
   | Other agents | URL + header, and a paragraph to paste to an agent |

4. **Test the connection** on the same page, then ask the assistant for a game.

The settings page's **AI assistants** section lists every paired assistant with when it was last used,
and **Remove** disconnects one at once. Assistants can do the same with `list_ai_connections` and
`remove_ai_connection`.

**claude.ai in a browser, ChatGPT and the phone apps** connect from the cloud and can't reach the hub
on your home network. Ask them for a game in Buzzard's format (see *Game format* below) and paste the
JSON into the host page's import box.

**Manual setup (any client)**: URL `http://buzzard.local/mcp`, Streamable HTTP, header
`Authorization: Bearer <key>`. Pair on the Connect page to get a key; there's no API to pair without
the code from the TV.

## Example prompts

- "I want to play a new Buzzard game." (The assistant asks the rest, one question at a time.)
- "Connect to the Buzzard game server. Make a middle-school game with categories U.S. history, geography, sports, science, space and music, and put it on the TV."
- "Dad is red, Mom is blue, Emma is green, Jack is yellow."
- "Make a quiz ladder about animals and space for the kids (8 and 10), and put it on the TV."
- "Make a multi-round game for the four of us: a quick board each, and everybody hosts one round."
- "Star the game we just played." / "What's the score?" / "Give Emma 400 points."
- "Host the game: pick the $400 Space clue and open buzzing when I say go."

## Tools

| Tool | What it does |
|---|---|
| `get_status` ☁ | Current game: phase, clue in play (with response), players, names, scores, and during a clue each player's `buzz`: first, how many ms behind, too early, locked out |
| `send_feedback` ☁ | Send a bug report, idea, question or praise to whoever runs the hub (`kind`, `message`, optional `game_id`). Kept on the hub and sent to the owner's inbox over Tailscale only ([deploy.md](deploy.md#6c-feedback-and-alerts-your-inbox-on-tailscale-optional)); `delivered` and `note` say whether it arrived. Show the user the wording first. At most 20 a day |
| `plan_game` ☁ | Start here for a new game: guides the user through it, one question at a time ([Guided setup](#guided-setup)). Give it what you know (request, audience with ages, categories, difficulty, size, notes; `game_type`: `jeopardy` or `ladder`, the Quiz Ladder; `rounds` for a multi-round game: 2, 3 or 4, or 0 to have it ask) and `asked`, the steps already asked; it returns the next question and how to ask it, or `ready` with the brief. Also returns the categories the library already has. Nothing is saved |
| `get_game_format` ☁ | Game JSON schema, limits, writing tips, good and bad examples, how narrow a topic should be (`topics`), example, for `game_type` `jeopardy` (default) or `ladder`. Each kind has its own; `format_for` says which one this is and `other_format` how to get the other. Call before `save_game` |
| `list_games` ☁ | Saved games (id, title, `game_type` (`match` = a multi-round game, with its `rounds` and, if it was left half-way, `next_round`), categories, audience, starred, builtin, made_by, clue count, has sources); starred first. `played_at`: when it was last played to the end; `archives_at`: when it goes to the archive by itself (unix times or null; see [Played games](#played-games)). Archived games only with `include_archived` |
| `get_game` ☁ | Full content of one game, plus `warnings` for clues in it that repeat or ask about the same thing (same or nearly the same answer, same subject, very similar wording) |
| `list_actions` ☁ | Host actions and what each does |
| `save_game` ☁ | Validate and save a game (`overwrite`, `load` to put it on the TV; from the cloud, `load` needs the host's OK like `load_game`, and without it the game is only saved). Errors say what to fix. Refuses clues that give their answer away: the answer's words in the clue, or, since clues are read aloud, a word that sounds like the answer (“sounds like knight” → night). Warns about clues that only work on screen (spelling, anagrams, letters) |
| `save_multi_round` ☁ | Make a [multi-round game](#multi-round-games) from boards already saved with `save_game`: `title`, `game_ids` (2–4 boards, in order), optional `hosts` (per round: a player's name, a button color, or the name of someone without a buzzer; left out: the players take turns), `finals` (`each` round plays its final (default), only the `last`, or `none`), `game_id`, `overwrite`, `load`. Returns who hosts which round with the names on the buzzers now |
| `star_game` ☁ | Favorite / unfavorite a game |
| `archive_game` ☁ | Archive a game (hidden from the lists, not deleted) or restore it (`archived: false`); built-ins too. Played games are archived by themselves ([Played games](#played-games)) |
| `delete_game` | Delete a user game (not built-ins). Ask the user first |
| `load_game` ☁· | Put a saved game on the TV (scores reset, names kept). Works on archived games too. A multi-round game left between two rounds goes on with the next one |
| `end_game` ☁· | End the game in progress early: back to the title screen with the same game, fresh. Scores and progress are lost, nothing goes on the leaderboard. In a multi-round game only this round starts again. Ask the user first |
| `resume_game` ☁· | Go on with a game that was cut off by a crash, a restart, a power cut or another game: `list` the unfinished ones, `resume` one (the latest without `play_id`) or `forget` one (ask first). See [Unfinished games](#unfinished-games) |
| `set_player_avatar` ☁ | A player's picture (TV score row, buzz-in, leaderboard), saved with their name: `svg` (a drawing the AI writes; best for "a cartoon dog with sunglasses"), `image_base64` (PNG/JPEG/WebP/GIF) or `image_url` (public https); `remove: true`. Player = color or saved name; needs a real name |
| `set_players` ☁ | Names per color: `{"red": "Dad", "green": "Emma"}` (also accepts R G B Y) |
| `set_player_ages` ☁ | Remember roughly how old players are, by name: `{"Emma": 9, "Dad": "adult"}`; an empty value forgets one. `plan_game` then pitches the game without asking again. The hub adds a year each year. Also on the settings page |
| `adjust_score` ☁· | Add or subtract points for a player |
| `host_action` ☁· | `start` (leave the title screen), `select` (category, clue: 0-based), `open`, `correct`, `wrong`, `reveal` (show the answer on the TV; after a timeout it stays hidden until this), `board`, `read_replay` / `read_stop` (read the clue aloud again, or stop; see [read-aloud.md](read-aloud.md)). Quiz ladder: `join` (player; the hot seat), `answer` (`choice` A–D, changeable), `lock` (final), `next` (after a result), `walk_away` (keep the last amount won), `skip` (replace a bad question, no lifeline used). Multi-round game: `next_round` (once a round is over), `round_host` (`player` or `none`; on the round's title screen), `start_over` (round 1, scores at 0; ask first) |
| `use_lifeline` ☁· | Quiz ladder: one of the player's three lifelines, each once per game: `fifty_fifty`, `ask_family` (45 seconds to talk), `swap` (another question at the same level) |
| `daily_double_wager` ☁· | Daily Double (phase `dd_wager`): player + amount, then `host_action` correct/wrong |
| `fix_result` ☁· | Fix a judgement after the fact (host tapped the wrong button): `category` + `clue` + `results` (`{"red": false, "blue": true}`; `{}` = nobody), optional `wager` for a Daily Double; or `final_player` + `final_correct` after the game. Scores move by the difference; a finished game's leaderboard entry is re-saved. Quiz ladder: no arguments; counts the last answer as right after a wrong or a time-out, and the climb goes on |
| `final_jeopardy` ☁· | `wager` (player, amount) per finalist → `show_clue` → `start_timer` (once the clue has been read out; again starts it over; by itself when the TV reads the clue aloud) → `judge` (player, correct) per finalist. The status has `final.timer` (`off`, `ready`, `running`, `up`) and the `deadline`. The length is `final_timer_s` in `update_settings` |
| `set_handicap` ☁· | Slow one player's buzzer by 0–500 ms; saved with their name |
| `set_catch_up` ☁· | Automatic catch-up handicap for the game on the TV, saved with that game (off by default): a player far ahead of second place gets a short buzzer delay on top of any manual handicap. Any of `on`, `threshold` (points of lead where it starts, default 2500), `step_ms` (delay per 1,000 points of lead over that, default 100), `cap_ms` (most it can reach, default 400). Worked out between clues, never during one; not used for the Daily Double or the final. Returns the settings and each player's current `handicap_ms` and `catch_up_ms` |
| `update_settings` | Any of: `pair_to_host` (only phones paired with the TV's code can host and change settings, see [hosting.md](hosting.md); default off. Turning it on over MCP pairs no phone), `game_model` and `games_per_day` (0–50) for `make_game`, `buzz_timeout_s` (seconds to buzz in after opening, 0 = no limit), `sound_on` (TV sound effects), `volume` (TV volume 0–100; the TV plays a chime at the new level), `theme` (`auto` = by date, or `classic`, `christmas`, `halloween`…; see [themes.md](themes.md)), `stats_on` (send health stats, never game content, to the owner's dashboard through the relay; see [fleet-metrics.md](fleet-metrics.md)), `read_aloud` (read each clue aloud on the TV; buzzing opens by itself when the reading ends), `voice` (which voice reads, e.g. `en_GB-cori-high`; the result's `voices` lists them all, and one that isn't on the hub yet is downloaded first), `voice_speed` (`normal` or `slower`), `open_after_reading` (also open buzzing by itself for clues that aren't read aloud, after a time worked out from the clue's length); nothing counts down to it, the LED ring is dark and then turns all white when buzzing opens; see [read-aloud.md](read-aloud.md), `question_timer_s` (quiz ladder: seconds to answer each question, 0–120, 0 = no limit), `final_timer_s` (Final Jeopardy: seconds to write the answer down, 0–300, default 30, 0 = no timer) |
| `make_game` | The hub writes a game itself with the owner's ChatGPT plan, Claude key or OpenAI key ([make-a-game.md](make-a-game.md)); only when the user asks for that. `lineup` (ages, topics, difficulty, size, final, notes) proposes categories, `write` makes the game with the agreed `categories`, `replace` swaps one `question` (`c1q3`, `final`, `q12`) of `game_id`, `cancel` stops, `status` follows it |
| `ai_account` | The AI account `make_game` uses (ChatGPT plan, Claude key or OpenAI key): `status`, `models` it offers that write good games, `disconnect` (ask first). Connecting is only on the settings page, so nothing secret passes through a chat |
| `game_audio` | Read-aloud audio for a game (default: the one on the TV): `status` (readings ready out of total, voice service up, queue, the voices to pick from, a voice switch's download progress or error, and in `service.computer` whether the owner's faster computer `buzzard-voice` makes the audio, see [read-aloud.md](read-aloud.md#a-faster-computer-for-the-audio-optional)), `make` (move it to the front of the queue), `clear` (delete a game's audio to free space: needs `game_id`, refused while it's being played; made again when the game is next put on the TV) or `clear_all` (every game's, except the one on the TV unless it's over). Ask the user before clearing. The hub makes audio by itself when a game is saved, so `make` is rarely needed. Local only |
| `set_birthday` | Save a family member's birthday (`name`, `date` as month-day `MM-DD`; an empty date forgets it). On that day the birthday theme shows, with "Happy Birthday, <name>!" on the title screen; see [themes.md](themes.md) |
| `get_history` ☁ | All-time leaderboard (games, wins, best score), saved players, recent results. `game_type`: `jeopardy` (default) or `ladder` (ordered by best climb; a win is reaching the top) or `match` (multi-round games, counted once each). `catch_up_games` / `catch_up` mark games played with the catch-up handicap on |
| `get_player_stats` ☁ | All-time [player stats](hosting.md#player-stats) over every kind of game: `games` played in all, `by_type`, and for each player (or one: `player`) games, wins, best scores, right / wrong / `percent`, `streak` and `best_streak` (right answers in a row), Daily Doubles, finals, and `best_at` (the categories they get mostly right). Answers count from `answers_since`, when the hub began saving them |
| `show_player_stats` ☁· | Put the player stats on the TV: everyone, or one `player`'s own page; `on: false` goes back to the game. Between clues only; the game waits |
| `press_button` | Simulator only: press host/red/green/blue/yellow, for testing without hardware |
| `list_ai_connections` | Paired AI assistants: id, name, when paired, when last used |
| `remove_ai_connection` | Disconnect a paired assistant by id; its key stops working at once. Ask the user first |
| `paired_phones` | Phones, tablets and browsers paired to host ([hosting.md](hosting.md)): `list` (default; also says whether only they can host) or `remove` (`phone_id`; ask the user first). A phone pairs itself with the code on the TV. Local only |
| `calibrate_ring` | Tune the LED ring's colours: per-player LED colour (`colors`), `gamma`, white `balance`, `reset`; `show` holds a player's colour (or a hex) on the ring for 20 s to judge it. Saved; the TV palette is unchanged |
| `nfc_cards` | The optional NFC card reader ([nfc.md](nfc.md)): `status` (reader, last taps, saved cards), `name` (save or rename a card: `card`, `name`), `forget` (`card`; ask first), `tap` (simulator only). Cards are recognised but don't do anything in the game yet. Local only |
| `get_diagnostics` | Hardware health: buttons held down right now, recent presses (accepted/won/lost/early/ignored, lag), the ring's 16 live colors, CPU temperature, under-voltage/throttling, addresses, version, the card reader, and `storage`: what fills the microSD card in bytes (total, used, free; game, voice and system data; each game's audio and when it was last played). Same data as the `/diag` page |
| `buzz_test` | The buzzer test on the TV ([hosting.md](hosting.md#are-the-buzzers-fair)): `open`, `go` (start a 3, 2, 1, GO countdown; the physical host button does too once it's open), `clear` (forget the rounds, e.g. after swapping buttons), `close`, or `results` (default, changes nothing): this round's order and how many ms behind first each button was, totals over the rounds, handicaps (left out of the test) and a `verdict` (`more` rounds needed, `even`, or `slow` with the buttons). Between clues only; the game waits. Local only |
| `os_update` | Raspberry Pi OS and package updates ([deploy.md](deploy.md#5b-system-updates)): `status` (last result, each check, last success, `monthly`, `overdue`, `can_undo`, `can_go_back`), `start` (update now) or `back` (return to the system from before the last update). Ask the user before `start` or `back`. With two copies of the system (`can_undo`) the hub keeps working meanwhile, restarts once and undoes a bad update; with one it's busy for up to an hour and a bad update stays, so it's refused there unless the owner turned it on. Refused during a game. Local only |
| `hub_power` | `restart` the hub (back in about a minute) or `shutdown` (someone must press its power button or replug it to turn it on again). Only when the user asks; refused while an update is being installed, and during a game unless `during_game=true` (that game stops; `resume_game` goes on with it). Local only |
| `wifi_status` | The hub's network: current Wi-Fi and signal, Ethernet, hotspot on/off, saved networks, last join attempt, and the setup hotspot's name, password and address (`setup_wifi`; the page opens by itself on a phone that joins); `scan=true` adds networks in range |
| `add_wifi` | Save a network (`ssid`, `password`, `connect_now`). Joining runs in the background; on failure the hub returns to its previous network or hotspot. Only when the user asks |
| `forget_wifi` | Delete a saved network (not the one in use). Ask the user first |
| `cloud_assistants` | Cloud AI through the relay: `status` (connection, connector address), `list` linked assistants, `link_code` (one-time code to type on the relay's sign-in page), `remove` (by `link_id`; ask first), `stats` (health stats: sent by this hub? forwarded by the relay? waiting, dropped, ingest problems; `hub.audio.last` is how long the newest game's read-aloud audio took and where the time went, and `hub.audio.last_delivery` how long until a screen had all of it; see [fleet-metrics.md](fleet-metrics.md#read-aloud-audio)). Local only |
| `test_ring` | Show `red`/`green`/`blue`/`yellow`/`white`/`rainbow`/`chase`/`off` on the lid ring for 0.5–60 s; `auto` returns it to the game |

A newly loaded game opens on the TV's title screen (`started: false` in `get_status`); `start`, the host button or
selecting a clue leaves it. Phases reported by `get_status`: `board` → `reading` (buzzing closed) → `open` → `answering` → `reveal` → `board`.
Daily Double: `board` → `dd_wager` → `answering` → `reveal`. After the last clue: `final_wager` → `final_clue` → `done`
(or straight to `done` if the game has no final). `picker` is who chooses the next clue (last correct answer).

Quiz ladder (`game_type: "ladder"` in `get_status`): `question` (the answers appear one by one) → `choosing` →
`locked` → `result` → `question`, and `done` at the end. The hub moves on by itself except in `choosing` (`answer`,
then `lock`) and `result` (`next`). `ladder` in the status has the question, the four `choices`, `selected`,
`correct` (don't tell the player), `banked` and `safe_amount`, `lifelines`, `can_swap` and `outcome`. Actions of
the other game type are refused with the list of those that work. Rules: [plans/quiz-ladder.md](plans/quiz-ladder.md).

Read-only tools (`READ_ONLY` in `mcp_server.py`: status, games, planning, history, diagnostics)
carry the MCP `readOnlyHint` annotation. Apps like ChatGPT then run them without asking the user to
approve each call, and still ask before anything that changes the hub.

## Multi-round games

Several boards in a row, with the scores carried from round to round and another player hosting each one.
Save each round's board with `save_game`, then join them with `save_multi_round`. With `plan_game`, pass `rounds`:
2, 3 or 4, as the user says, or 0 to have it ask them. Four is the most for now (`MAX_ROUNDS` in `match.py` and
`match-host.js`; a longer game saved earlier still plays). Each round is then a quick board unless they ask for full ones.

- **The host of a round doesn't play in it**, because they see the answers: their button does nothing and they keep the
  score they had. With as many rounds as players, everyone hosts once and misses one round.
- **Playing:** `load_game`, then `start` and play the board as usual. When it's over (`done`), `next_round` (or the physical
  host button) puts the next board on the title screen, with the same players checked in. From round 2, last place picks first.
- `get_status` has `match`: `round`, `rounds`, `host`, `next_host`, `last` and the `plan` for all rounds. In `players`,
  `hosting` marks this round's host.
- **The result counts once**, after the last round, on a leaderboard of its own (`get_history` with `game_type: "match"`).
- **Between rounds the scores are saved**, so a restart, or another game in between, loses nothing. A round cut off half-way is
  an [unfinished game](#unfinished-games): `resume_game` goes on inside it, `start` plays that round again from its beginning.
- A board that is part of a multi-round game can't be deleted before that game is.

## Played games

A game that is played to the end is marked as played (`played_at`) and goes to the archive by itself 48 hours
later (`archives_at`), so the host page's list stays short. Playing it again restarts the 48 hours. Nothing is
deleted: archived games are in `list_games` with `include_archived`, and `load_game` plays them as they are.

- **Starred games** stay in the list. Taking the star off starts 48 hours from then.
- **Restored games** (`archive_game` with `archived: false`) stay until they are played again.
- **The game on the TV** isn't archived while it's on the title screen or being played.
- **Games ended early** (`end_game`) don't count as played.

## Unfinished games

The hub saves the game being played after every change, so a crash, a restart, a pulled plug or another game put on
the TV halfway doesn't lose it. `resume_game` (or **Resume game** on the host page) puts it back: scores, names,
handicaps, used clues, Daily Doubles, and the clue it was at. The board comes from the save, so it works even if the
game was edited or deleted since.

- **If buzzing was open**, the clue is back in the reading phase and the host opens it again. Players who already
  answered wrong stay out. The final's timer starts over, and a quiz ladder's question timer goes on with the time left at the last change.
- **Nothing resumes by itself.** After a restart the TV shows the title screen until the host chooses.
- **`end_game`** throws the progress away. The last 3 unfinished games are kept, for 7 days.

How it works: `software/buzzard/progress.py`; the host's state (`/api/state`, `/ws`) lists them in `unfinished`.

## Writing games

The MCP prompt **`write_game`** (topics, players, difficulty, and `kind`: "ladder" for a quiz ladder) walks an assistant through writing a good
board and saving it; clients that support prompts show it as a ready-made command. The guide behind it, and
a prompt to paste into any assistant without the connection: [game-writing.md](game-writing.md).
The prompt **`new_game`** ("Start a new Buzzard game") has nothing to fill in: it starts the guided setup below.

### Guided setup

"I want to play a new Buzzard game" is all a user has to say. The assistant calls **`plan_game`** right
away, and the tool leads the conversation **one question per message**. Each call returns the next
question (`ask_user`), how to ask it, and the `asked` list to send back, so nothing is asked twice:

| Step | Question | Skipped when |
|---|---|---|
| **game** | Full board, quick board, multi-round or Quiz Ladder? | the user gave any of it, or players or topics. A request that clearly asks for a ladder ("a new ladder game", "multiple choice") counts, even when the assistant leaves `game_type` out; if it names both kinds, this is asked |
| **rounds** | How many rounds: 2, 3 or 4? | it isn't a multi-round game, or the user said how many |
| **players** | Who's playing, how old, which color? Starts from the names on the buzzers, or lists the saved players, with the ages it remembers; asks only for the missing ones | the audience is known |
| **ages** | How old, roughly? | ages are known |
| **seats** | Who's on which color? | names are set, or `players` was asked |
| **pictures** | A picture for anyone without one? The assistant draws it (`set_player_avatar`) | everyone has one |
| **topics** | What are you all into? With four ideas from the assistant | topics are known |
| **angle** | Which part of a broad topic ("Science")? What are they learning now, for a school grade ("fifth grade")? With narrower ideas to pick from | no topic is too broad (a quiz ladder can mix whole subjects, so there only a grade is narrowed) |
| **lineup** | The assistant's proposed set of categories: happy, or swap any? Mentions repeats from the library | the user named them all (or a quiz ladder) |
| **finish** | How hard, and anything personal to work in? Or just "go" | both are known |

Until the kind of game is known, the brief's `game_type` is null. After that every reply tells the assistant
which `game_type` to keep passing, and to use it in `get_game_format`.

Every question can be skipped, and "just make it" (`you_choose`) stops them all; the tool then states
the defaults it assumed. A request that already has the players' ages and enough categories goes
straight to writing. Names go on the buzzers with `set_players` (allowed from the cloud too: names are
part of setting up a game, like pictures). Ages the
user tells are remembered by name with `set_player_ages`, so next time "same again" is enough; they are
kept on the hub, and connected assistants, cloud ones included, see them through `plan_game`. The
conversation itself stays in the assistant.
A Claude skill with the same guidance: [`skills/buzzard-game-writer`](../skills/buzzard-game-writer/SKILL.md).
`save_game` returns `warnings` when clues repeat (in the game or in other saved games), when an answer is
just a year, or when a clue is too long to take in by ear (over 30 words); it still saves.

## Game format

```json
{
  "title": "Middle School Challenge",
  "audience": "middle school (ages 11-14)",
  "categories": [
    { "name": "Geography",
      "clues": [
        { "value": 200, "clue": "The largest ocean on Earth", "response": "What is the Pacific Ocean?",
          "sources": [{ "url": "https://en.wikipedia.org/wiki/Pacific_Ocean", "title": "Pacific Ocean (Wikipedia)" }],
          "note": "About a third of Earth's surface. Accept 'the Pacific'." },
        { "value": 400, "clue": "The only continent with no permanent residents", "response": "What is Antarctica?",
          "daily_double": true }
      ] }
  ],
  "final": { "category": "U.S. Presidents", "clue": "The only president elected to more than two terms",
             "response": "Who is Franklin D. Roosevelt?" }
}
```

- `daily_double` (optional) marks a clue. If none are marked, the hub hides `daily_doubles` (default 1, max 3) at random, never in the top row.
- `final` (optional) adds Final Jeopardy after the board is cleared.
- `sources`, `image`, `note` (optional, on any clue or the final) are for the **host only**: the host page's
  *Check answer* button shows them during the clue, and the game preview lists them. `sources`: up to 6
  links (`{url, title}` or just a URL); `image`: a picture URL; `note`: a short explainer (under 600 characters).
  AIs should add 1–3 real sources per clue and never invent links.
- `say` (optional, on any clue or the final): what the TV's voice reads instead of the clue, for names,
  symbols or numbers it would misread (clue "π starts 3.14…", say "Pi starts three point one four").
  Under 500 characters. Plain clues need nothing ([read-aloud.md](read-aloud.md)).

1–6 categories, 1–10 clues each (standard: 6 × 5 with values 200–1000). `get_game_format` returns the
full schema and tips.

### Quiz ladder format

```json
{
  "game_type": "ladder",
  "title": "Family Quiz Ladder",
  "audience": "ages 8 and up",
  "levels": 15,
  "questions": [
    { "level": 1, "question": "What do bees make?", "correct": "Honey", "wrong": ["Milk", "Butter", "Jam"],
      "note": "A hive stores honey for the winter.",
      "sources": [{ "url": "https://en.wikipedia.org/wiki/Honey", "title": "Honey (Wikipedia)" }] }
  ]
}
```

- `levels`: 15 (default) or 10. Every level needs at least one question; two each is a good size (the second is
  for "New question" and the next player).
- `question` at most 140 characters, answers at most 40. Exactly three `wrong` answers.
- The hub shuffles the answers, so "all of the above" or "both A and B" are refused.
- `note`, `sources`, `image` and `say` work as above, but the TV shows the `note` after the answer.
- `save_game` refuses a missing level, repeated questions and questions that contain their answer. It warns
  when the right answer is the longest one in more than half of the questions.

## Troubleshooting

- **401 / "not connected"**: the key was removed (settings page → AI assistants) or mistyped, or the client
  isn't sending the header. Pair again at `/connect`. The hub logs every refusal with the reason
  (`nothing sent`, `unknown key via authorization`, `not a paired key`, `a key in the address isn't accepted`) in `$BUZZARD_DATA/logs/buzzard.log`
  (default `~/.buzzard/logs/buzzard.log`).
- **"wrong code" when pairing**: use the code currently on the TV (it changes at every restart). After 5 wrong
  codes pairing pauses for 10 minutes.
- **"that came from another website" / "open the hub by its own address"** (403, web pages only, not `/mcp`): the hub
  answers its own pages and apps, at `buzzard.local`, an IP address, its HTTPS name or its tailnet name. For another
  name of your own, set `BUZZARD_HOSTS` (comma-separated).
- Clients that try an OAuth sign-in: the hub answers discovery probes (`/.well-known/...`) with a plain 404 so clients
  fall back to the header. If a client insists on OAuth, use `mcp-remote` with `--header` (the Connect page's Claude Desktop setup).
- Can't connect at all: the assistant must run on a computer on the same network (or tailnet) as the hub.

## What assistants can't reach

Playing on an iPad or iPhone without a hub (`appletv/BuzzardHost/README.md`) has no MCP: the server is part of
the hub, which isn't there. Games and results kept on a device are only in the app. A game an assistant
saves on the hub gets there with **Keep on this iPad** in the app.

## Keeping the MCP complete (for contributors and agents)

**Rule: every feature a person can use must also be reachable over MCP.**

- All actions go through `Hub.do()` / `Hub.handle_press()` in `software/buzzard/hub.py`. Add new actions to
  `ACTIONS` there.
- Expose each one in `software/buzzard/mcp_server.py` and map it in `ACTION_COVERAGE`.
  `tests/test_mcp.py` fails if any hub action has no MCP tool.
- New game types: add tools (or extend `save_game` / `get_game_format`) so an assistant can create and
  run them, and document them in this file.
- Update the Tools table above in the same change.
