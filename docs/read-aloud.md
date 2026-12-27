# Read clues aloud

The TV reads each clue aloud in a natural voice. The hub makes the audio ahead of time with
[Piper](https://github.com/OHF-Voice/piper1-gpl), so a reading starts the moment its clue opens,
and everything works offline. Built from [plans/read-aloud.md](plans/read-aloud.md) (2026-12-19).

## Using it

- **Host page → Read clues aloud: On / Off**, just under the game buttons. It works on the title
  screen and during a game. **On** starts from the next clue (never over a clue already on screen);
  **Off** stops at once. While a clue is up: **↻ Replay** and **■ Stop reading**.
- **What's read:** the clue only (the category and value are on screen). A Daily Double clue is read
  after the wager. In the final round the category is read when it's shown ("The final category
  is: …"), then the clue. The timer for writing the answer down starts when the clue has been read.
- **Quiz ladder:** the question is read, then each answer as it appears. **Replay** reads the question again.
- **Settings page → Voice:** who reads, US or British English; see [Voices](#voices).
- **Settings page → Voice speed:** Normal or Slower (for young kids). Changing it re-makes the audio in
  the background; until then clues play silently.
- **Buzzing opens by itself when the reading ends**, 0.3 s after, as if the host pressed the host
  button: the buzz-in timer starts and the TV shows "BUZZ NOW!". Nothing counts down to it, as on
  the real show, so players react instead of timing their press: the lid's LED ring stays dark while the
  clue is read, then turns all white the moment buzzing opens. The host can still open early; **Stop reading** leaves opening to the host.
- **Settings page → Open buzzing by itself when clues aren't read aloud:** the same for clues that
  aren't read (reading off, or that clue's audio not ready), timed from the clue's length (0.35 s a
  word + 1.5 s, 3 to 10 s). This is the first step toward playing without a host.
- **Audio state:** the host page shows "Audio ready", "Making audio… 12 of 31" or "No audio yet"
  for the game on the TV, in the game list and in each game's preview. A clue whose audio isn't
  ready plays silently; the game never waits.
- **AI assistants:** `update_settings(read_aloud, voice, voice_speed, open_after_reading)`,
  `host_action(read_replay | read_stop)`, and `game_audio` (local only) for status. Writing a game
  needs nothing new; see `say` below.

Reading and opening by itself are off by default (and with reading off, the host opens buzzing as before).

## Clearing audio

`/diag` → **Voice audio by game** shows how much space each game's audio takes (about 1 MB for a
full 31-clue game) and when the game was last played. **Clear** deletes one game's audio, **Clear all
voice audio** every game's. The game itself stays. Its audio is made again when the game is next put on
the TV or saved; that takes a few minutes, and clues play silently until theirs is ready. The hub
remembers what was cleared (`audio_cleared.json`), so a restart or a new voice speed doesn't make
it again. A reading that another game also uses is kept. The game being played can't be cleared, and
**Clear all** also skips a game that's waiting on the title screen.

Assistants: `get_diagnostics` (`storage`) and `game_audio` (`clear`, `clear_all`), local only.

## Pronunciation: `say`

The hub fixes the usual trivia trouble before reading: blanks (`____` → "blank"), `&`, `%`, `$5`,
`#1`, `°F`/`°C`, years ("1969" → "nineteen sixty-nine", "1800s" → "eighteen hundreds", "'80s"),
quotes and emphasis marks, parentheses (a short pause), and abbreviations (U.S., Dr., St., Mt.,
vs., etc.). For anything else, a clue (or the final) can carry its own `say`, read instead of the
clue:

```json
{ "value": 400, "clue": "This Greek letter, π, starts 3.14…", "response": "What is pi?",
  "say": "This Greek letter, pi, starts three point one four" }
```

Under 500 characters. Add it only where a name, symbol, formula or number would be misread.

## How it works

```
game saved (MCP save_game, import) / loaded / found at startup
  -> queue (the loaded game first, then games just saved, then the rest, newest first)
  -> buzzard-voice, if there is one (a faster computer, over Tailscale)  text in, WAV out
     else the voice service (buzzard-tts.service, Piper, low priority)
  -> <data>/tts/<key>.mp3 + <key>.json (length in ms)                  one file per reading
clue opens -> hub puts game.read {key, url, ms, seq} in the state -> TV plays it
```

- **Files are named by content**: SHA-256 of the voice id, the voice file's hash, the speed and the
  prepared text. Unchanged clues are never re-made, an edit re-makes only what changed, and the
  files never change, so the TV caches them for a year. Unused files are deleted when the queue is
  idle (at most once a day).
- **MP3**, mono, 48 kbps, about 25 KB a clue; WAV if ffmpeg is missing. A quarter second of silence
  is added at the end so the reading doesn't sound clipped.
- **The queue pauses** while buzzing is open or a player is answering, and waits (retrying every
  minute) if the voice service is down. Ready audio still plays.
- **The TV** fetches the game's audio in the background when reading is on, and plays `game.read`
  through Web Audio with the sound effects' volume and on/off. It stops when `read` goes away
  (phase change, Stop, Off) and never starts a reading mid-clue after a reload.
- **The Apple TV app** does the same (`ReadPlayer` in BuzzardKit decides, `ReadingAudio` plays
  the MP3 with AVAudioPlayer): the speaker icon and "BUZZ NOW!" match the
  web TV.
- **Keeping a game on an iPad** (`appletv/BuzzardHost`) copies its audio: `GET /api/games/<id>/readings` lists
  what's ready as `{"readings": {"q0": {"url", "ms"}, "q0-1": …}}` (a question, and its second answer).

### The voice service (`software/tts`, GPL-3.0)

Piper is GPL-3.0 and Buzzard is MIT, so the voice runs as its own program that the app only talks
to over a Unix socket (`/run/buzzard-tts/tts.sock`): a JSON line in (`{"op": "say", "text",
"length_scale", "voice"}` or `{"op": "info", "voice"}`), a JSON line plus WAV bytes out, with the id and SHA-256 of the voice that spoke. `software/tts/` has its own
`LICENSE` and its own lock file, installed into `/opt/buzzard/tts/venv`.

`buzzard-tts.service` runs it as its own user (`buzzard-tts`, in the app's group so only the app
can reach the socket) at `Nice=15`, idle I/O, one CPU core (`CPUQuota=100%`), `MemoryMax=700M`,
with no network at all (`PrivateNetwork=yes`). Buzz timing can't be affected: presses are
timestamped by the kernel.

### A faster computer for the audio (optional)

A Pi needs minutes for a game, more with a *high* voice. Any always-on computer with Docker, such as a virtual
machine in a homelab, can make the audio instead. It's the same voices and the same sound.

- **Hubs need no setup.** They look for a machine called `buzzard-voice` on their Tailscale network, ask it first,
  and check every 5 minutes whether it's there. The requests only travel over Tailscale.
- **The Pi is the backup, clue by clue.** If the computer is off, slow (30 s) or fails, the hub makes that reading itself and
  tries the computer again a minute later. A game can be made partly by each. Without Tailscale or the machine,
  everything works as before.
- **The finished audio is kept on the hub**, so games play offline as before. The hub also keeps its own copy of the voice, and
  only accepts audio made with exactly the same voice file.
- **See which one is used:** `/diag` → **Voice computer**, or `game_audio` over MCP (`service.computer`).
- **It says how long it took:** each answer carries `wait_ms` (waiting for other hubs' readings) and `synth_ms`, for the hub's
  health stats. It keeps and sends nothing else. Hubs also work with a voice computer that's older or newer than they are.

**Set it up once** (4 CPU cores, 2 GB of memory and 10 GB of disk are plenty):

```bash
git clone https://github.com/jafeather/buzzard && cd buzzard/provision/voice
docker compose up -d --build
docker compose logs tailscale        # open the login link it shows
```

In the [Tailscale admin console](https://login.tailscale.com/admin/machines) the machine must be called exactly
`buzzard-voice`; choose **Disable key expiry** for it. If access rules limit your network, hubs need TCP port 5170 on it. There's no
password: any machine that can reach it on Tailscale can have text read. To update it: `git pull`, then
`docker compose up -d --build`.

It runs `software/tts/server.py`: the protocol above over TCP, and the voices of the list below, each downloaded the first
time a hub asks for it (the hub makes the audio itself meanwhile).

Measured on 4 cloud CPU cores (2026-12-26), the 32 readings of a full game: 2.5 s with Norman (medium), 13 s with Cori
(high). Turning each reading into an MP3 still happens on the hub and comes on top.

### How long it takes

With health stats on, the hub measures each game's audio: how many readings were made and where, and the time spent in the
queue, on the voice computer, with its own voice, making MP3s and saving. It goes to the owner's dashboard, without anything
that says which game it was ([fleet-metrics.md](fleet-metrics.md#read-aloud-audio)). It also measures how long it
takes from choosing a game until a TV has all of its audio. The newest of both are in `cloud_assistants(action="stats")` over
MCP (`hub.audio.last` and `last_delivery`).

### Voices

Pick one on the settings page: **Sound and voice → Voice** ("Hear samples" opens Piper's samples page). A
voice that isn't on the hub yet is downloaded first, which needs internet once; the page shows the
progress. Then all audio is re-made in the new voice in the background, the loaded game first. Until
the switch the old voice keeps reading; after it, a clue whose audio isn't made yet plays silently,
so switch well before game night. If the download fails, the old voice stays and the page says why,
with **Try again**.

| Voice | Who | Size | Recordings | Notes |
| --- | --- | --- | --- | --- |
| `en_US-norman-medium` | Norman (US English, male) | 63 MB | Public domain (LibriVox recordings) | The default: a steady narrator that suits a game-show host |
| `en_US-john-medium` | John (US English, male) | 64 MB | Public domain (LibriVox recordings) |  |
| `en_US-joe-medium` | Joe (US English, male) | 63 MB | CC0 (OHF-Voice voice-datasets) |  |
| `en_US-ryan-high` | Ryan, high quality (US English, male) | 121 MB | RyanSpeech dataset, CC BY-NC-SA 4.0 (non-commercial use) | Crisp. About 3× slower to make than a medium voice |
| `en_US-kristin-medium` | Kristin (US English, female) | 64 MB | Public domain (LibriVox recordings) |  |
| `en_US-ljspeech-medium` | LJ Speech (US English, female) | 63 MB | Public domain (LJ Speech dataset) | The default until 2026-12-19 |
| `en_US-lessac-medium` | Lessac (US English, female) | 63 MB | Blizzard 2013 Lessac dataset licence (non-commercial use) | Piper's usual default |
| `en_GB-cori-high` | Cori, high quality (British English, female) | 114 MB | Public domain (LibriVox recordings) | Clearest British voice. Like every *high* voice, slower to make and needs more memory |
| `en_GB-cori-medium` | Cori (British English, female) | 63 MB | Public domain (LibriVox recordings) | The same reader, quicker to make |
| `en_GB-alba-medium` | Alba (British English, female, Scottish) | 63 MB | CC BY 4.0 (University of Edinburgh, datashare.ed.ac.uk/handle/10283/3270) |  |
| `en_GB-northern_english_male-medium` | Northern English (British English, male) | 63 MB | CC BY-SA 4.0 (openslr.org/83) |  |

The list is `software/buzzard/voices.json`: each voice's folder in
[rhasspy/piper-voices](https://huggingface.co/rhasspy/piper-voices), size, licence and the SHA-256
of its model, which every download must match. Downloads come from one fixed
revision (`REVISION` in `voices.py`, `tts_revision` in `site.yml`), because voices are sometimes
replaced upstream. To add a voice, add it there with its SHA-256 at that revision, and check its `MODEL_CARD` licence.

- **Provisioning** installs one voice into `/opt/buzzard/voices`: `en_US-norman-medium`, or
  `"tts_voice"` in `/etc/buzzard/secrets.json`. It's used until the host picks one, and it's what
  the voice service starts with. If that download fails, read-aloud is skipped, the rest installs
  normally, `/diag` says the voice service isn't running, and the next update tries again.
- **The app** downloads picked voices into `/var/lib/buzzard-voices` (`BUZZARD_VOICES`; not in the
  nightly backup) and keeps them, so going back to one needs no download. The voice service has no
  network and only reads that folder.
- The app names the voice in every request, and the voice service holds one voice in memory at a
  time, so a restarted service can't answer in the wrong voice.

### Measuring on the Pi

```bash
sudo -u buzzard-tts /opt/buzzard/tts/venv/bin/python /opt/buzzard/app/software/tts/worker.py \
  --voice /opt/buzzard/voices/en_US-norman-medium.onnx --bench               # built-in games
# add --threads 2 to compare; prints seconds per clue, real-time factor and CPU temperature
```

Targets (plan): a 31-clue game in under 3 minutes, under 75 °C in the case. If it's too slow or hot,
raise or lower `BUZZARD_TTS_THREADS` in `/etc/buzzard/tts.env` (written by site.yml) or
`CPUQuota` in the unit.

### Developing without a voice

`BUZZARD_TTS=beep python -m buzzard` uses a test tone instead of Piper (everything else is real:
queue, files, TV playback, host controls). `BUZZARD_TTS=off` turns read-aloud off entirely. Tests
use the beep voice (`tests/test_read_aloud.py`, `tests/test_tts_text.py`); `software/tts/test_worker.py`
checks the socket protocol against the app's client with a stand-in voice.

## Not yet

- Responses are never read (the host-free mode may read them at the reveal).
