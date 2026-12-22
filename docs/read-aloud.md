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
  is: …"), then the clue.
- **Settings page → Voice speed:** Normal or Slower (for young kids). Changing it re-makes the audio in
  the background; until then clues play silently.
- **Buzzing opens by itself when the reading ends**, 0.3 s after, as if the host pressed the host
  button: the buzz-in timer starts and the TV shows "BUZZ NOW!". A countdown bar shows while the
  clue is read, and the lid's LED ring mirrors it: violet lights go out one by one, clockwise from
  the top, then the ring turns white when buzzing opens. The host can still open early; **Stop reading** leaves opening to the host.
- **Settings page → Open buzzing by itself when clues aren't read aloud:** the same for clues that
  aren't read (reading off, or that clue's audio not ready), timed from the clue's length (0.35 s a
  word + 1.5 s, 3 to 10 s). This is the first step toward playing without a host.
- **Audio state:** the host page shows "Audio ready", "Making audio… 12 of 31" or "No audio yet"
  for the game on the TV, in the game list and in each game's preview. A clue whose audio isn't
  ready plays silently; the game never waits.
- **AI assistants:** `update_settings(read_aloud, voice_speed, open_after_reading)`,
  `host_action(read_replay | read_stop)`, and `game_audio` (local only) for status. Writing a game
  needs nothing new; see `say` below.

All three settings are off by default (and with reading off, the host opens buzzing as before).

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
  -> voice service (buzzard-tts.service, Piper, low priority)          text in, WAV out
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
  the MP3 with AVAudioPlayer): the speaker icon, the reading countdown and "BUZZ NOW!" match the
  web TV.

### The voice service (`software/tts`, GPL-3.0)

Piper is GPL-3.0 and Buzzard is MIT, so the voice runs as its own program that the app only talks
to over a Unix socket (`/run/buzzard-tts/tts.sock`): a JSON line in (`{"op": "say", "text",
"length_scale"}` or `{"op": "info"}`), a JSON line plus WAV bytes out. `software/tts/` has its own
`LICENSE` and its own lock file, installed into `/opt/buzzard/tts/venv`.

`buzzard-tts.service` runs it as its own user (`buzzard-tts`, in the app's group so only the app
can reach the socket) at `Nice=15`, idle I/O, one CPU core (`CPUQuota=100%`), `MemoryMax=400M`,
with no network at all (`PrivateNetwork=yes`). Buzz timing can't be affected: presses are
timestamped by the kernel.

### Voices

Provisioning downloads one voice from Hugging Face
([rhasspy/piper-voices](https://huggingface.co/rhasspy/piper-voices)) into `/opt/buzzard/voices`,
checked against the SHA-256 pinned in `provision/site.yml` (`tts_voices`):

| Voice | Recordings | Notes |
| --- | --- | --- |
| `en_US-norman-medium` (default) | LibriVox, public domain | US English, male; a steady narrator's voice that suits a game-show host |
| `en_US-ryan-high` | RyanSpeech, CC BY-NC-SA 4.0 (non-commercial) | US English, male; crisper, high quality. About 3× slower to make (made ahead, so games don't wait) and needs more memory. Fine for a family game |
| `en_US-ljspeech-medium` | LJ Speech, public domain | US English, female; the default until 2026-12-19 |
| `en_US-lessac-medium` | Blizzard 2013 Lessac licence (non-commercial) | US English, female; Piper's usual default. Fine for a family game |

To try another, set `"tts_voice": "en_US-ryan-high"` in `/etc/buzzard/secrets.json` and run
`sudo buzzard-update`; all audio is re-made in the background. To add a voice, add it to
`tts_voices` with its path and the SHA-256 from Hugging Face's file page, and check its
`MODEL_CARD` licence. If the download fails (no internet, a changed file), read-aloud is skipped,
the rest installs normally, `/diag` says the voice service isn't running, and the next update
tries again.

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
