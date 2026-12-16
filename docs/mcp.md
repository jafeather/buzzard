# Buzzard MCP: connect an AI assistant

Buzzard exposes an [MCP](https://modelcontextprotocol.io) server so any assistant that speaks MCP
(Claude Desktop, Claude Code, VS Code Copilot, ChatGPT developer mode, other agents) can create
games, assign players and even host.

| | |
|---|---|
| Endpoint | `http://<hub>/mcp` (Streamable HTTP, stateless, JSON responses) |
| Hub address | `buzzard.local` on the home network, `buzzard` on the tailnet, `localhost:8000` in the simulator |
| Auth | PIN on every request: `Authorization: Bearer <PIN>` (preferred), or `Authorization: <PIN>`, `X-Buzzard-Pin: <PIN>`, or `?pin=<PIN>` on the URL |
| PIN | 6 digits, **new every time the hub starts**. Shown at the bottom of the TV and in the server log. Simulator: set `BUZZARD_PIN` to fix it |

Anyone on the home network can see the TV, so treat the PIN as "you're in the room", not as a password.

## Connecting

Replace `buzzard.local` with `localhost:8000` when running the simulator, and `PIN` with the number on the TV.

**Claude Code**

```bash
claude mcp add --transport http buzzard http://buzzard.local/mcp --header "Authorization: Bearer PIN"
```

**VS Code (Copilot agent mode)**: `.vscode/mcp.json`

```json
{
  "inputs": [{ "id": "pin", "type": "promptString", "description": "Buzzard PIN (on the TV)", "password": true }],
  "servers": {
    "buzzard": {
      "type": "http",
      "url": "http://buzzard.local/mcp",
      "headers": { "Authorization": "Bearer ${input:pin}" }
    }
  }
}
```

**Claude Desktop**: its config file runs local (stdio) servers, so bridge with `mcp-remote` (needs Node.js):

```json
{
  "mcpServers": {
    "buzzard": {
      "command": "npx",
      "args": ["-y", "mcp-remote", "http://buzzard.local/mcp", "--allow-http",
               "--header", "Authorization: Bearer PIN"]
    }
  }
}
```

**claude.ai in a browser and the phone apps** connect from the cloud and can't reach the hub while
Tailscale Funnel is off. Instead: ask the assistant for the game JSON (point it at the format below)
and import it on the hub.

**ChatGPT (desktop app, web, phone)**: not supported directly. ChatGPT runs its code and its MCP connectors on
OpenAI's servers, not on your computer, so it can't reach `localhost` or `buzzard.local` (its code sandbox fails with
"Operation not permitted"). Its connectors also require a public HTTPS address. Use the **import box**: ask ChatGPT for
the game JSON in the format below, then paste it on the host page (`/host` → Game → Save & play). A future option is
Tailscale Funnel (currently off) to give the hub a public HTTPS address.

**Anything else**: any MCP client that supports Streamable HTTP plus a custom header works.

## Example prompts

- "Connect to the Buzzard game server. Make a middle-school game with categories U.S. history, geography, sports, science, space and music, and put it on the TV."
- "Dad is red, Mom is blue, Emma is green, Jack is yellow."
- "Star the game we just played." / "What's the score?" / "Give Emma 400 points."
- "Host the game: pick the $400 Space clue and open buzzing when I say go."

## Tools

| Tool | What it does |
|---|---|
| `get_status` | Current game: phase, clue in play (with response), players, names, scores |
| `get_game_format` | Game JSON schema, limits, writing tips, example. Call before `save_game` |
| `list_games` | Saved games (id, title, categories, audience, starred, builtin); starred first |
| `get_game` | Full content of one game |
| `list_actions` | Host actions and what each does |
| `save_game` | Validate and save a game (`overwrite`, `load` to put it on the TV). Errors say what to fix |
| `star_game` | Favorite / unfavorite a game |
| `delete_game` | Delete a user game (not built-ins). Ask the user first |
| `load_game` | Put a saved game on the TV (scores reset, names kept) |
| `set_players` | Names per color: `{"red": "Dad", "green": "Emma"}` (also accepts R G B Y) |
| `adjust_score` | Add or subtract points for a player |
| `host_action` | `start` (leave the title screen), `select` (category, clue: 0-based), `open`, `correct`, `wrong`, `reveal` (show the answer on the TV; after a timeout it stays hidden until this), `board` |
| `daily_double_wager` | Daily Double (phase `dd_wager`): player + amount, then `host_action` correct/wrong |
| `final_jeopardy` | `wager` (player, amount) per finalist → `show_clue` → `judge` (player, correct) per finalist |
| `set_handicap` | Slow one player's buzzer by 0–500 ms; saved with their name |
| `update_settings` | `buzz_timeout_s`: seconds to buzz in after opening (0 = no limit) |
| `get_history` | All-time leaderboard (games, wins, best score), saved players, recent results |
| `press_button` | Simulator only: press host/red/green/blue/yellow, for testing without hardware |
| `get_diagnostics` | Hardware health: buttons held down right now, recent presses (accepted/won/lost/early/ignored, lag), the ring's 16 live colors, CPU temperature, under-voltage/throttling, addresses, version. Same data as the `/diag` page |
| `wifi_status` | The hub's network: current Wi-Fi and signal, Ethernet, hotspot on/off, saved networks, last join attempt; `scan=true` adds networks in range |
| `add_wifi` | Save a network (`ssid`, `password`, `connect_now`). Joining runs in the background; on failure the hub returns to its previous network or hotspot. Only when the user asks |
| `forget_wifi` | Delete a saved network (not the one in use). Ask the user first |
| `test_ring` | Show `red`/`green`/`blue`/`yellow`/`white`/`rainbow`/`chase`/`off` on the lid ring for 0.5–60 s; `auto` returns it to the game |

A newly loaded game opens on the TV's title screen (`started: false` in `get_status`); `start`, the host button or
selecting a clue leaves it. Phases reported by `get_status`: `board` → `reading` (buzzing closed) → `open` → `answering` → `reveal` → `board`.
Daily Double: `board` → `dd_wager` → `answering` → `reveal`. After the last clue: `final_wager` → `final_clue` → `done`
(or straight to `done` if the game has no final). `picker` is who chooses the next clue (last correct answer).

## Game format

```json
{
  "title": "Middle School Challenge",
  "audience": "middle school (ages 11-14)",
  "categories": [
    { "name": "Geography",
      "clues": [
        { "value": 200, "clue": "The largest ocean on Earth", "response": "What is the Pacific Ocean?" },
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

1–6 categories, 1–10 clues each (standard: 6 × 5 with values 200–1000). `get_game_format` returns the
full schema and tips.

## Troubleshooting

- **401 / "permission denied"**: the PIN changes every time the hub starts. Check the number on the TV, and that your
  client sends it (any of the forms in the table at the top). The hub logs every refusal with the reason
  (`no PIN sent` or `wrong PIN via authorization`) in `$BUZZARD_DATA/logs/buzzard.log` (default `~/.buzzard/logs/buzzard.log`).
- Clients that try an OAuth sign-in: the hub answers discovery probes (`/.well-known/...`) with a plain 404 so clients
  fall back to the header. If a client insists on OAuth, use `mcp-remote` with `--header` as shown above.
- Can't connect at all: the assistant must run on a computer on the same network (or tailnet) as the hub.

## Keeping the MCP complete (for contributors and agents)

**Rule: every feature a person can use must also be reachable over MCP.**

- All actions go through `Hub.do()` / `Hub.handle_press()` in `software/buzzard/hub.py`. Add new actions to
  `ACTIONS` there.
- Expose each one in `software/buzzard/mcp_server.py` and map it in `ACTION_COVERAGE`.
  `tests/test_mcp.py` fails if any hub action has no MCP tool.
- New game types: add tools (or extend `save_game` / `get_game_format`) so an assistant can create and
  run them, and document them in this file.
- Update the Tools table above in the same change.
