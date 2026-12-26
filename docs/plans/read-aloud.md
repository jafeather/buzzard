# Read clues aloud: Piper build plan

Written 2026-12-18. Status: **built 2026-12-19** (phases 2–7; see [../read-aloud.md](../read-aloud.md) for
how it works as built). Still to do by hand on the Pi: phase 1 (time it with `worker.py --bench`,
listen on the TV, pick the voice). Changes from this plan: the worker answers with the WAV bytes
over the socket (not a file path), so the two services share no writable folder; the default
voice is `en_US-ljspeech-medium` (public-domain recordings), with `lessac` one setting away.
A copy of this plan also lives as a Claude doc; this file is the one the build works from.

## Summary

The TV reads each clue aloud in a natural voice, from audio the Pi makes ahead of time with Piper, so playback starts the moment a clue opens. A switch on the host page turns reading on or off before or during a game; off means the game plays exactly as it does today.

- **Made ahead:** audio is rendered when a game is saved (and for older games in the background), never while a clue waits.
- **Played on the TV:** the TV page already plays the game’s sounds; clue audio goes through the same speakers.
- **Kept apart:** Piper runs as its own low-priority process, so rendering never slows the game and its GPL license stays separate from Buzzard’s MIT code.
- **Hosted games first:** the host still opens buzzing. Opening it automatically when the reading ends is a setting added at the end, the first step toward playing without a host.

The Pi’s hub id and the game format stay the same; one optional field (`say`) is added for pronunciation fixes.

## How it works

Audio is made when a game is saved, so the TV only plays it:

```
Ahead of time:   game saved (save_game, import, edit)
                   -> render queue (loaded game first, then newest saves)
                   -> voice service (Piper, own process, low priority)
                   -> audio cache (one MP3 per clue, named by content)
During the game: clue opens (host picks it, Daily Double, Final)
                   -> hub adds the clue's audio key (if read_aloud is on and the audio is ready)
                   -> TV page fetches the MP3 by key and plays it; stops on the next phase
                 read-aloud switch (host page, any time) -> hub
```

Nothing is rendered while a clue waits: by game time every clue is already an MP3 on the Pi, and the hub only tells the TV which one to play. In phase 7 the hub also knows each file’s length, so it can open buzzing when the reading ends without hearing back from the TV.

## Decisions

| Choice | Decision | Why |
| --- | --- | --- |
| Engine | Piper, PyPI package `piper-tts` 1.9.x (Open Home Foundation, `OHF-Voice/piper1-gpl`) | Local, offline, made for the Pi 4; aarch64 wheels on PyPI. Import works as `from piper import PiperVoice` (checked on 1.9.2) |
| Where it runs | A separate process, `buzzard-tts.service`, in its own virtualenv; the app talks to it over a local pipe or socket | Piper is GPL-3.0; the app is MIT. A separate program keeps the licenses apart, keeps onnxruntime out of the app’s lock file, and lets systemd run it at low priority |
| Worker | Our own \~100-line worker (loads one voice once, answers JSON requests, writes WAV), not Piper’s Flask web server | No Flask, and no voice-download endpoint on the Pi. The model loads once instead of per clue |
| Voice | One US English medium voice to start (candidates: `en_US-lessac-medium`, `en_US-ryan-medium`, `en_US-amy-medium`), picked by ear on the TV. Downloaded once at provisioning, pinned by SHA-256 | Medium is the usual quality and speed balance on a Pi 4. Each voice’s MODEL\_CARD license must allow this use |
| When audio is made | Ahead of time: on `save_game`, on import, and in the background for older games. The game you load goes first | No waiting while a clue is on screen |
| Audio format | MP3, mono, 48 kbps (ffmpeg); WAV if ffmpeg is missing | Plays in every TV browser, Safari included. About 25 KB a clue, about 1 MB a game |
| Cache | Content-addressed: file name = SHA-256 of voice id, voice file hash, speed and the prepared text | Unchanged clues are never re-rendered; edits re-render only what changed; switching voice re-renders in the background |
| Playback | The TV page, through Web Audio (the same path as today’s sounds) | Exact start, an ended event for auto-open later, and the volume setting already applies |
| If audio isn’t ready | Show the clue silently; the host page says “audio not ready (28 of 31)” | Never block or delay the game |

## Host experience

One switch, **Read clues aloud: On / Off**, lives in the host page’s game controls. It’s visible on the title screen and throughout a game, and takes effect at once.

- **Before a game:** the game library and preview show each game’s audio state: “Audio ready”, “Making audio… 12 of 31”, or “No audio yet”. Loading a game moves its audio to the front of the queue.
- **During a game:**
  - Turning it **off** stops any clue being read and keeps the rest silent.
  - Turning it **on** reads from the next clue (not the one on screen, so nothing starts talking over the host).
- **Two small buttons** appear while a clue is up and reading is on: **Replay** (read it again) and **Stop**.
- **What’s read:** the clue only. Category and value are already on screen and the picking player says them. In the Final round the category is read when it’s revealed, and the clue when it’s shown.
- **Daily Double:** the clue is read after the wager, as it’s revealed.
- **Default:** off for existing hubs (nothing changes until the host turns it on); on for new hubs once a voice is installed.
- **TV:** a small speaker icon in the clue’s corner while it’s reading, so the room knows to wait.

The switch is saved as a setting (`read_aloud`), so it survives restarts, and it’s also in MCP `update_settings`.

## Build steps

Each phase ends working and tested, so the build can stop after any of them. Phases 1–5 are the feature; 6 is docs and MCP; 7 is the first step toward playing without a host.

1. **Measure on the Pi first** (about an hour, by hand, before writing code).
   - Install `piper-tts` in a scratch venv on the Pi and download the three candidate voices.
   - Time a 31-clue game for each, with one thread and with two. Note CPU temperature, and whether a game in progress on the TV feels any different.
   - Listen on the TV and pick the voice. Check its MODEL\_CARD license.
   - The numbers set the worker’s thread count and CPU limit (see Performance).
2. **Provisioning: the voice service.**
   - `software/tts/worker.py`: GPL-3.0 header, its own small program. It loads the voice once and listens on a Unix socket at `/run/buzzard/tts.sock`. Each request is a JSON line `{text, length_scale}` and the answer is a WAV file path; nothing else is accepted.
   - `software/tts/requirements.lock`: a uv lock for `piper-tts` and onnxruntime, separate from the app’s. CI checks it’s current and that aarch64 wheels exist, the same as the app lock.
   - `provision/files/buzzard-tts.service`: its own venv under `/opt/buzzard/tts`, `Nice=15`, `CPUQuota` from the measurements, `MemoryMax`, `ProtectSystem=strict`, no network after start.
   - `provision/site.yml`: install `ffmpeg`, build the venv from the lock, download the chosen voice from Hugging Face (`rhasspy/piper-voices`) pinned by SHA-256 into `/opt/buzzard/voices`, enable the service. All of it is skipped cleanly if a step fails, so the game still installs.
   - `/diag` gains a “Voice” line (service up, voice name, queue length).
3. **App: making the audio** (`software/buzzard/tts.py`).
   - `prepare(text)` turns clue text into speakable text (see Text preparation).
   - `key(voice, speed, text)` gives the cache file name.
   - One asyncio worker task works through a queue in priority order: the loaded game, then just saved, then the rest by most recently played. For each clue it asks the voice service for WAV, encodes MP3 with ffmpeg, and writes `<data>/tts/<key>.mp3` plus its length in ms in `<key>.json`.
   - `status(game_id)` returns `{ready, total, missing}`.
   - Garbage collection: weekly, delete files no saved game refers to.
   - Hooks: `storage.save()` (covers MCP `save_game`, imports and edits) queues that game; `hub.load()` bumps the game to the front; at startup, every game is checked and anything missing is queued.
   - If the service is down, the queue waits and retries every minute. The game is never affected.
4. **Serving and state.**
   - `GET /tts/{key}.mp3`: immutable, cache headers for a year, 404 if missing.
   - The game snapshot gains `read: {key, ms, seq}` for the clue on screen. It’s present only when `read_aloud` is on and that clue’s audio is ready; `seq` changes on Replay.
   - The hub sets it when a clue enters `reading`, a Daily Double clue is revealed, or the Final category or clue is shown. It clears it on Stop or when the setting goes off.
5. **TV and host page.**
   - `tv.html` and `sounds.js`: when `read` appears or its `seq` changes, fetch and decode the MP3 with Web Audio and play it. Stop it the moment the phase changes or `read` disappears. Respect the volume and the sound on/off setting.
   - The TV prefetches and decodes the current board’s clues in the background (an LRU of about 10), so playback starts within 100 ms.
   - Speaker icon on the clue while it plays.
   - `host.html`: the switch, the Replay and Stop buttons, and the audio status in the library list and the game preview.
   - Hub actions: `read_replay`, `read_stop`, and the `settings` key `read_aloud`.
6. **MCP, game format and docs.**
   - `update_settings(read_aloud=…)`.
   - A new tool, `game_audio(game_id, action="status"|"make")`. Local only.
   - An optional `say` field on clues and the Final, so an AI can spell out tricky pronunciations. It goes in `GAME_FORMAT`, storage validation, `docs/game-writing.md` and the skill.
   - A new `docs/read-aloud.md`, plus updates to `docs/mcp.md` and the open items.
7. **Open buzzing when reading ends** (setting `open_after_reading`, off by default).
   - The hub knows each clue’s audio length, so it opens buzzing itself at start + length + 0.3 s. The TV never has to report back.
   - The host’s Open button still works early. Stop cancels the timer.
   - This is the base for the host-free mode in the open items.
    - (The countdown was removed 2026-12-26; see [read-aloud.md](../read-aloud.md).) With it on, the TV shows the reading countdown from the open items: a bar that empties over
      the audio's length, then "BUZZ NOW!". Without audio, the length is estimated from the clue's
      word count. The hub sends `opens_at` in the snapshot, so the TV draws the countdown without
      asking anything back.

## Text preparation

Piper reads plain text through espeak-ng, which handles most English but stumbles on trivia’s usual suspects. `prepare()` fixes the common cases, and the game itself can override any clue.

- **Clue override:** if a clue (or the Final) has `say`, that’s read instead of `clue`. Example: clue “This Greek letter, π, starts 3.14…”, say “This Greek letter, pi, starts three point one four”.
- **Blanks:** `____` and `___` become “blank”.
- **Symbols:**
  - `&` becomes “and”.
  - `%` becomes “percent”.
  - `$` with a number becomes “dollars” (“$5” is “five dollars”).
  - `#1` becomes “number one”.
  - `°F` and `°C` become degrees.
- **Years and centuries:** four-digit years from 1100 to 2099 are read as years (“1969” is “nineteen sixty-nine”). “1800s” becomes “eighteen hundreds”. Ordinal centuries (“19th”) are left to espeak.
- **Quotes and emphasis:** quotation marks, asterisks and underscores used for emphasis are dropped; text in parentheses gets a short pause.
- **Abbreviations:** a small table (“U.S.”, “Dr.”, “St.”, “Mt.”, “vs.”, “etc.”), plus a pause at the clue’s end so it doesn’t sound clipped.
- **Responses are never read** in this build. The host-free mode may read them at the reveal later.

`tests/test_tts_text.py` covers each rule with real clues from the starter games. The guide for AI-written games says: add `say` only when a name, symbol or number would be misread.

## Settings, API and MCP

| Name | Kind | What it does |
| --- | --- | --- |
| `read_aloud` | setting (bool) | Read clues on the TV. Host page switch; MCP `update_settings` |
| `voice_speed` | setting (`normal`, `slower`) | `length_scale` 1.0 or 1.15. A change re-renders in the background; until then the old speed plays |
| `open_after_reading` | setting (bool, phase 7) | Open buzzing when the reading ends |
| `read_replay`, `read_stop` | host actions | Replay or stop the clue being read (host page, MCP `host_action`) |
| `GET /api/games/{id}/audio` | API | `{ready, total, missing}` for the host page |
| `GET /tts/{key}.mp3` | API | The audio (immutable) |
| `game_audio` | MCP tool (local only) | `status` or `make` for a game |
| `say` | game format, optional | What to read instead of the clue’s text |

Cloud assistants get nothing new: writing `say` comes with `save_game`, which they already have. Making audio happens on the hub by itself.

## Performance on the Pi

Rendering happens in the background at low priority, so the only real risks are a slow first render of the whole library and a hot Pi. Phase 1 measures these before any code is written:

| Measure | Target | If it misses |
| --- | --- | --- |
| One 31-clue game, start to finish | Under 3 min | Use a low-quality voice, or render only the loaded game and starred games |
| Whole starter library on first boot | Under 20 min, in the background | Fine: it’s a one-time job, loaded game first |
| Worker memory with one medium voice | Under 300 MB | `MemoryMax` stops it before it can hurt the app |
| CPU temperature while rendering, in the case | Under 75 °C | Lower `CPUQuota` to half a core |
| Clue on screen to first sound on the TV | Under 150 ms (prefetched), under 400 ms (not) | Prefetch more of the board |
| Effect on a game in progress | None you can see or hear | Pause the queue during `open` and `answering` |
| Disk per game | About 1 MB | Lower the bitrate |

Buzz timing can’t be affected: presses are timestamped by the kernel (libgpiod), not by the busy app.

## Tests and acceptance checks

**Automated (CI, no voice needed):** a fake worker answers with a short sine-wave WAV.

- [ ] Text preparation rules (`test_tts_text.py`).
- [ ] Cache keys: same text, same file; a changed clue, voice or speed gives a new file; unchanged clues are not re-rendered after an edit.
- [ ] Queue order: the loaded game first; a save during a render doesn’t duplicate work.
- [ ] `read` appears in the snapshot only with `read_aloud` on and audio ready; it’s cleared on Stop, on a phase change and when switched off mid-clue.
- [ ] Replay changes `seq`; Daily Double and Final read at the right moments.
- [ ] Worker down: games play normally and the queue resumes when it’s back.
- [ ] `say` validated (string, under 500 characters) and used instead of `clue`.
- [ ] `docs/mcp.md` lists `game_audio` and the new settings (the existing docs-vs-tools test).
- [ ] Phase 7: buzzing opens at length + 0.3 s; the host’s Open, Stop and turning it off all cancel the timer.

**Browser (Playwright, like the copy test):**

- [ ] The TV plays when a clue opens, stops on the next phase, and doesn’t play when off.
- [ ] The switch works on the title screen and mid-game.

**On the Pi (by hand):**

- [ ] Play a full game with reading on. Every clue reads, and nothing lags or overlaps the host.
- [ ] Turn it off and on mid-game. Save a game from claude.ai and check the host page shows “Making audio” and then “Audio ready”.
- [ ] Unplug the network: audio still plays (it’s all local).

## Risks and open questions

- **Voice licenses.** Some Piper voices come from datasets with non-commercial terms. A family game at home is fine either way, but the repo is public: the provisioning step should download only a voice whose MODEL\_CARD allows redistribution-free use, and the docs should name it.
- **GPL boundary.** The worker imports Piper, so `software/tts/` is GPL-3.0 with its own LICENSE file; the app only talks to it over a socket. Confirm you’re happy with a GPL folder in the MIT repo, or keep the worker in a separate repo.
- **onnxruntime on the Pi’s Python.** The lock-file check in CI proves aarch64 wheels exist for the Pi’s Python version before anything ships, the same as the app’s lock.
- **TV autoplay.** The kiosk browser already plays game sounds, so Web Audio is unlocked. A TV opened in another browser may need one tap before sound plays; the existing “enable sound” prompt covers it.
- **Hugging Face at setup.** The voice download needs internet once. If it fails, provisioning carries on without reading aloud and `/diag` says so; the next update retries.
- **First boot after the update.** The whole library renders in the background. The loaded game goes first, so the first game night isn’t affected.
- **Open:** which voice; whether `slower` should be the default for young kids; whether to read the category name as well (it’s easy to add later as a setting).

## Sources

- [piper-tts on PyPI](https://pypi.org/project/piper-tts/): version 1.9.2, Linux ARM64 wheels, GPL-3.0-or-later.
- [OHF-Voice/piper1-gpl README](https://raw.githubusercontent.com/OHF-Voice/piper1-gpl/main/README.md): install and voices.
- [Piper Python API](https://raw.githubusercontent.com/OHF-Voice/piper1-gpl/main/docs/API_PYTHON.md): `PiperVoice.load`, `synthesize_wav`, `SynthesisConfig` (`length_scale`, `volume`, `sentence_silence`).
- [Piper command-line guide](https://raw.githubusercontent.com/OHF-Voice/piper1-gpl/main/docs/CLI.md): voice downloads.
- Checked here: `pip install piper-tts` (1.9.2) imports as `piper` and `piper_tts`; its web server needs Flask and has a voice-download endpoint, so this plan uses its own worker.
