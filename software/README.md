# Buzzard software

## Run the simulator (any computer, no Pi needed)

```bash
cd software
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
python -m buzzard
```

- **TV view:** http://localhost:8000. Press **H R G B Y** on the keyboard (or click the on-screen buttons) to act as the host button and the red, green, blue and yellow remotes. The circle at top right is the simulated lid ring.
- **AI assistants:** MCP endpoint at http://localhost:8000/mcp, pairing code shown on the TV page (set `BUZZARD_PIN=123456` to fix it while developing). See [../docs/mcp.md](../docs/mcp.md).
- **Host view:** http://localhost:8000/host (open on a phone on the same network with your computer's IP). Pick clues, mark answers right or wrong, rename players, adjust scores, switch games.
- **Settings:** http://localhost:8000/settings (the **Settings** button on the host view). Buzz-in time, handicaps, sound, theme, AI assistants, Wi-Fi, feedback, and a link to diagnostics.

Read clues aloud without a voice installed: `BUZZARD_TTS=beep python -m buzzard` plays a test tone
instead of Piper (see [../docs/read-aloud.md](../docs/read-aloud.md)).

Logs: `$BUZZARD_DATA/logs/buzzard.log` (default `~/.buzzard/logs/buzzard.log`). Saved games, players, results and
settings live in the same `~/.buzzard` folder.

### How a clue plays

1. Host taps a value: the clue shows on the TV, the ring is dark. Buzzing now is **early** and locks that player out for 0.25 s.
2. Host presses **H** (or "Open buzzing"): the ring turns all white.
3. First press wins (by timestamp): the ring and the TV show that player's color.
4. Host marks **Correct** (+value) or **Wrong** (−value, that player is out for this clue, buzzing reopens for the rest).
5. **Reveal answer** / **Back to board**. The player who answered right last picks next (shown on the TV).

If nobody buzzes before the timer (settings page, default 5 s), time runs out. Each game hides one Daily Double
(wager entered on the host phone), and games with a `final` end with Final Jeopardy: after the wagers and
the clue, **H** (or "Start the timer") gives everyone 30 seconds to write their answer down (host page or settings page). Finished games with named players
go into the all-time leaderboard. Sound: click the TV page once to enable it (browsers block audio until you do).

## Tests

```bash
pytest
```

## Layout

| Path | What |
|---|---|
| `buzzard/engine.py` | Buzzer arbitration: first press by timestamp, early-buzz penalty, wrong-answer lockout, handicaps (manual and automatic catch-up) |
| `buzzard/base.py` | What every kind of game shares: players joining, settings, events, timers |
| `buzzard/match.py` | Multi-round games: a board per round, a host for each, scores that carry on |
| `buzzard/ladder.py` | Quiz Ladder rules (multiple choice, one player; [plan](../docs/plans/quiz-ladder.md)) |
| `buzzard/jeopardy.py` | Jeopardy rules, scores, game loading/validation, ring state |
| `buzzard/hub.py` | Running hub: current game, `ACTIONS`, `do()` and `handle_press()`, the single path for web, MCP and (later) GPIO |
| `buzzard/server.py` | FastAPI app: pages, REST API, WebSocket live state, mounts `/mcp` |
| `buzzard/guard.py` | Checked before every request: refuses other websites and huge requests, keeps keys out of the logs |
| `buzzard/mcp_server.py` | MCP tools for AI assistants (need a paired key) |
| `buzzard/chatgpt.py`, `buzzard/ai_accounts.py`, `buzzard/maker.py` | Making a game with the owner's ChatGPT plan or Claude/OpenAI key: the accounts, and the job that writes and checks the game. See [../docs/make-a-game.md](../docs/make-a-game.md) |
| `buzzard/voices.py`, `voices.json` | The voices the host can pick, and downloading them |
| `buzzard/tts.py` | Read clues aloud: text preparation, audio cache, the queue that asks the voice service (`tts/`, GPL-3.0, its own program) for audio |
| `buzzard/audio_stats.py` | How long each game's audio took to make and where the time went, for the health stats ([docs/fleet-metrics.md](../docs/fleet-metrics.md#read-aloud-audio)) |
| `buzzard/audio_delivery.py` | How long until a TV has all of a game's audio, for the same stats |
| `buzzard/nfc.py`, `buzzard/cards.py` | Optional NFC card reader (PN532 on a serial port, `BUZZARD_NFC`) and the saved cards. See [../docs/nfc.md](../docs/nfc.md) |
| `buzzard/storage.py` | Game library: built-in games + saved games in `$BUZZARD_DATA` (default `~/.buzzard`), stars, validation |
| `buzzard/static/` | `tv.html`, `host.html` (running the game), `settings.html` (setup), `host.css` (both), `shared.js`, `sounds.js`, `theme.css` (palette), `img/` (mascot, logo, stage, icons), `fonts/` (Lilita One + Nunito, bundled for offline use, SIL Open Font License) |
| `buzzard/games/*.json` | Built-in games (Family Starter, Middle School Challenge). Games made via MCP are saved to `$BUZZARD_DATA/games` |
| `tests/` | pytest suite |

## Game file format

```json
{
  "title": "Family Starter",
  "categories": [
    { "name": "Animals",
      "clues": [ { "value": 200, "clue": "This animal says moo", "response": "What is a cow?" } ] }
  ]
}
```

Up to 6 categories; any number of clues each.

## Not yet (see ../docs/open-items.md)

Real GPIO and ring drivers, Daily Doubles / Final Jeopardy, the game editor, saved player history, Pi provisioning and CI.
