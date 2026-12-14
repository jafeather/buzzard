# Buzzard MCP: connect an AI assistant

Buzzard exposes an [MCP](https://modelcontextprotocol.io) server so any assistant that speaks MCP
(Claude Desktop, Claude Code, VS Code Copilot, ChatGPT developer mode, other agents) can create
games, assign players and even host.

| | |
|---|---|
| Endpoint | `http://<hub>/mcp` (Streamable HTTP, stateless, JSON responses) |
| Hub address | `buzzard.local` on the home network, `buzzard` on the tailnet, `localhost:8000` in the simulator |
| Auth | Header `Authorization: Bearer <PIN>` on every request |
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
| `host_action` | `select` (category, clue: 0-based), `open`, `correct`, `wrong`, `reveal`, `board` |
| `press_button` | Simulator only: press host/red/green/blue/yellow, for testing without hardware |

Phases reported by `get_status`: `board` → `reading` (buzzing closed) → `open` → `answering` → `reveal` → `board` … `done`.

## Game format

```json
{
  "title": "Middle School Challenge",
  "audience": "middle school (ages 11-14)",
  "categories": [
    { "name": "Geography",
      "clues": [
        { "value": 200, "clue": "The largest ocean on Earth", "response": "What is the Pacific Ocean?" }
      ] }
  ]
}
```

1–6 categories, 1–10 clues each (standard: 6 × 5 with values 200–1000). `get_game_format` returns the
full schema and tips.

## Keeping the MCP complete (for contributors and agents)

**Rule: every feature a person can use must also be reachable over MCP.**

- All actions go through `Hub.do()` / `Hub.handle_press()` in `software/buzzard/hub.py`. Add new actions to
  `ACTIONS` there.
- Expose each one in `software/buzzard/mcp_server.py` and map it in `ACTION_COVERAGE`.
  `tests/test_mcp.py` fails if any hub action has no MCP tool.
- New game types: add tools (or extend `save_game` / `get_game_format`) so an assistant can create and
  run them, and document them in this file.
- Update the Tools table above in the same change.
