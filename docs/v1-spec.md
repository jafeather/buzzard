# v1 spec

## Goals

Boot the hub, plug in the HDMI and buttons, and the family can play Jeopardy on the TV.
Games are either typed into a web editor or created by anyone's AI assistant
(Claude, Copilot, ChatGPT) talking to the hub. Everything plays offline once a game is saved.

## Features

| # | Feature | v1 | Notes |
|---|---|---|---|
| 1 | Tailscale remote management | ✅ | Tailscale SSH + admin pages over the tailnet |
| 2 | Wi-Fi: first network from Raspberry Pi Imager, more added from the settings page; own hotspot as fallback | ✅ | NetworkManager profiles with priorities, plus Ethernet |
| 3 | AI agent interface, protected | ✅ | MCP server + REST/OpenAPI, new PIN shown on the TV every boot |
| 4 | Web editor for categories and clues | ✅ | Create, edit, import/export JSON |
| 5 | Local library, starred sets, offline play | ✅ | SQLite on the Pi |
| 6 | 10-foot (TV) interface for on-screen setup | ✅ | See below |
| 7 | Scoreboard over time | ✅ (basic) | Players, game results, all-time standings |
| 7b | Player setup at game start (names + colors) | ✅ | Phone web app (installable to home screen), QR code on the TV |
| 8 | Host lockout: no buzzing until the host presses their button | ✅ | Plus the early-buzz penalty |
| 9 | Handicap offset per player | Data model now, UI later | Adds a delay to that player's timestamp |
| 10 | Other buzzer games | Later | Game engine kept pluggable |

## 1. Tailscale

- Installed during setup; logs in by QR code / link shown by the bootstrap (no key to type), hostname `buzzard`.
- `tailscale up --ssh` gives SSH from anywhere on the tailnet with no open ports.
- The admin pages (editor, settings, logs, update button) are reachable at `http://buzzard` over the tailnet.
- **Tailscale Funnel: off** (decided 2026-12-13). Can be turned on later to publish only the AI endpoint over public HTTPS for claude.ai / phone apps.

## 2. Wi-Fi

- NetworkManager profiles: the one Raspberry Pi Imager creates, plus any added on the settings page (decided: no network names in this public repo). Ethernet always preferred when plugged in.
- House Wi-Fi passwords live only in NetworkManager on the Pi, never in the repo. The setup hotspot's password is fixed and public.
- Last resort: if no known network is found for 2 minutes, the Pi starts its own hotspot `BuzzardSetup` (ad hoc setup mode, password `buzzard1` on every hub, so no TV is needed; the settings page opens by itself on a phone that joins) so you can still play and add a Wi-Fi network from a phone.

## 3. AI agent interface

How the family uses it: the TV's home screen shows

```
Connect your AI:  http://buzzard.local/mcp    PIN 4821
```

Then they tell their assistant: "Connect to the game server at buzzard.local with PIN 4821. Make a Jeopardy game with categories X, Y, Z. Dad is red, Mom is blue, Emma is green, Jack is yellow."

- **MCP server** (Streamable HTTP at `/mcp`): works with Claude Desktop, Claude Code, VS Code Copilot and ChatGPT (developer mode).
- **REST API with an OpenAPI spec** at `/api`: for anything that doesn't speak MCP (custom GPT actions, scripts).
- **Auth**: a 6-digit PIN shown on the TV, **new every boot** (decided). Since 2026-12-24 it only pairs an assistant, which then sends its own key. Setup and tool reference: `docs/mcp.md`.
- **Tools**: `list_games`, `get_game`, `create_game` (categories, clues, Daily Doubles, Final Jeopardy), `update_game`, `star_game`, `load_game`, `set_players` (socket → name and color), `start_game`, `get_scores`, `get_history`.
- v1 supports assistants running on a computer on the home network or tailnet (Claude Desktop, Claude Code, VS Code Copilot, ChatGPT desktop). claude.ai in a browser and the phone apps connect from the cloud and would need Funnel, which is off for now. Fallback for them: the assistant writes the game JSON and you paste it into the editor's import box.
- Validation: the server checks a game is complete (6 × 5 board, values, no blanks) and returns friendly errors the AI can fix.

## 4. Web editor

- Board grid editor: category names across, 5 clues down, each with clue / correct response / value / Daily Double flag.
- Final Jeopardy and an optional Double Jeopardy round.
- Import/export JSON (same format the AI tools use), duplicate a game, star it.
- Reachable from any phone or laptop on the LAN or tailnet.

## 5. Local library and offline play

- SQLite database on the Pi: games, clues, players, results.
- Starred games are pinned to the top of the TV picker.
- No internet is needed to play; only the AI authoring needs the family member's own assistant to be online.
- Nightly copy of the database to a backup file you can grab over Tailscale.

## 6. The 10-foot interface

"10-foot interface" means UI designed for a TV seen from the couch: big text, a few items per screen, and navigation with a limited remote instead of a mouse. It covers the screens before and around a game: choose a game, assign names to colors, start, view scores, settings like Wi-Fi and the PIN.

Input options, in order of recommendation:

1. **The TV's own remote via HDMI-CEC.** The Pi 4 supports CEC, so arrow keys / OK / Back on the TV remote can drive the menus. No extra hardware.
2. **The host's phone**: the host page mirrors the menus with tap targets, and is also where the host marks answers right or wrong during the game.
3. **The buttons themselves** as a fallback: the host button moves to the next item and a long-press selects; each player can press their own button to "check in" and claim a color.

## 7b. Player setup at game start

Each remote has a fixed color (red, green, blue, yellow), matching its socket label on the hub (H R G B Y). What's chosen each game is **who has which color**.

- The TV shows a QR code that opens the **phone web app** (`http://buzzard.local/play`). It can be added to the home screen so it feels like an app; no app store needed.
- Setup flow: pick or add each player's name (saved players remembered), then **"press your button"**. Whoever presses gets linked to that remote's color, and the ring flashes that color to confirm.
- The same assignment can come from an AI assistant (`set_players`) or the TV remote.
- Handicap per player lives on this screen later.

## 7. Scoreboard over time

- Players are saved by name (with their usual color as a default).
- Each finished game stores final scores, so the TV can show all-time wins, total earnings and the best single game.
- History is viewable in the web UI and returned by the `get_history` tool.

## 8. Buzzing rules

- **Lockout until the host opens buzzing**: the host reads the clue and presses the host button. The ring is dark until then, and turns all white the moment buzzing opens.
- **Early-buzz penalty**: pressing before it opens locks that player out for 0.25 s (adjustable, like the real show).
- **First press wins**, using kernel timestamps. The ring turns that player's color with a sound.
- **Wrong answer**: the host marks it wrong, that player is locked out of that clue, and buzzing reopens for the rest.
- **Timeouts**: 5 s to buzz after opening and 5 s to answer, both adjustable or off.

## 9. Handicap (later, but designed in)

Each player gets a `handicap_ms` value (default 0). The winner is the lowest `press_timestamp + handicap_ms`, so a 150 ms handicap on the strongest player gives the younger kids a real chance. Stored per player and set on the settings page (linked from the host page).

**Catch-up (automatic, off by default).** A player more than `threshold` points (default 2,500) ahead of second place gets a delay on top of their manual one: `step_ms` (100) per 1,000 points of lead over the threshold, up to `cap_ms` (400). It is worked out from the scores between clues and stays fixed during a clue, and is zero for the Daily Double and the final. The settings are saved per game. The TV shows the delay by the leader's score (🐢 +200 ms), and results are saved with a mark that catch-up was on.

A delay only holds back the player who has it: a press can win once its own delay has passed, so an undelayed player still wins at once.

## 10. Other games (later)

The buzzer service only reports "player N pressed at time T" and lets you set ring colors. Game rules live in a separate module, so Family Feud-style or simple "first to buzz" quiz modes can be added without touching the hardware code.

## Software stack

| Piece | Choice |
|---|---|
| OS | Raspberry Pi OS Lite 64-bit (Trixie) + `cage` kiosk + Chromium |
| Backend | Python, FastAPI, SQLite, WebSockets |
| GPIO | `python3-libgpiod` edge events with kernel timestamps |
| Ring | SPI on GPIO10 (`rpi_ws281x` / `adafruit-circuitpython-neopixel-spi`) |
| CEC | `cec-utils` / `libcec` → keyboard events |
| AI interface | Python MCP SDK (Streamable HTTP) mounted in the same FastAPI app |
| Frontend | One small single-page app with three views: TV board, host phone page, editor |
| Setup | Raspberry Pi Imager + one bootstrap command, then an Ansible playbook (see `deploy.md`) |
| Sound | HDMI audio through the TV (decided); no speaker in the hub |
| Updates | Pull-based: the Pi fetches the CI-approved `deploy` branch every 5 min when no game is running, health-checks, rolls back on failure (see `deploy.md`) |
