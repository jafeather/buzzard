"""MCP interface so AI assistants (Claude, Copilot, ChatGPT...) can run Buzzard.

Endpoint: http://<hub>/mcp  (Streamable HTTP)
Auth:     header  Authorization: Bearer <PIN>   (PIN shown on the TV, new every start)

RULE: every feature a person can use must also be reachable here. When you add
an action, a game type or a setting, add/extend a tool and update docs/mcp.md.
tests/test_mcp.py checks that every hub action is exposed.
"""
from __future__ import annotations

import functools
import hmac
import inspect
import time
from typing import Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings

from . import storage
from .engine import COLOR_NAMES, PLAYERS
from .hub import ACTIONS, PIN, SIM, hub, player_id

INSTRUCTIONS = """\
Buzzard is a family game-show buzzer system (Jeopardy-style) running on a box connected to the TV.
Four players have colored buttons: red, green, blue, yellow. A host button opens buzzing.

Typical requests and how to handle them:
- "Make a game about X, Y, Z": call get_game_format first, write the game, then save_game
  (set load=true to put it on the TV). Pitch clue difficulty to the audience the user describes.
- "Dad is red, Emma is green...": call set_players.
- "What's the score?": call get_status.
- Running the game yourself: host_action select -> (players buzz) -> correct/wrong -> board.
Never reveal a clue's response to players unless the user asks; the host sees it on their phone.
"""

mcp = MCPServer(name="Buzzard", instructions=INSTRUCTIONS)
_EXPECTED = (ValueError, FileNotFoundError, IndexError, KeyError, TypeError)


def tool(fn):
    """Register an MCP tool whose expected errors reach the AI as readable messages."""
    if inspect.iscoroutinefunction(fn):
        @functools.wraps(fn)
        async def wrapper(*a, **kw):
            try:
                return await fn(*a, **kw)
            except _EXPECTED as e:
                raise ToolError(str(e)) from e
    else:
        @functools.wraps(fn)
        def wrapper(*a, **kw):
            try:
                return fn(*a, **kw)
            except _EXPECTED as e:
                raise ToolError(str(e)) from e
    return mcp.tool()(wrapper)

GAME_FORMAT = {
    "schema": {
        "title": "string, shown on the TV",
        "audience": "optional string, e.g. 'ages 8-12' or 'middle school'",
        "categories": [{
            "name": "string, short (it's shown in caps on a small tile)",
            "clues": [{
                "value": "positive integer; standard rows are 200, 400, 600, 800, 1000",
                "clue": "the prompt shown on the TV (Jeopardy style: a statement)",
                "response": "the answer, ideally phrased as a question ('What is Mars?')",
            }],
        }],
    },
    "limits": "1-6 categories, 1-10 clues each. A standard board is 6 categories x 5 clues.",
    "tips": [
        "Clues get harder as value goes up within a category.",
        "Keep clue text under ~120 characters so it is readable from the couch.",
        "Each clue must have one clear, checkable answer.",
        "Avoid clues whose answer appears in the category name.",
    ],
    "example": {
        "title": "Family Starter",
        "audience": "ages 6 and up",
        "categories": [{"name": "Space", "clues": [
            {"value": 200, "clue": "The planet we live on", "response": "What is Earth?"},
            {"value": 400, "clue": "The closest star to Earth", "response": "What is the Sun?"},
        ]}],
    },
}


# --- read ------------------------------------------------------------------
@tool
def get_status() -> dict:
    """Current game on the TV: phase, clue in play (with response), players, names and scores.

    Phases: board (pick a clue), reading (clue shown, buzzing closed), open (players may buzz),
    answering (a player buzzed in), reveal (answer shown), done (all clues used).
    """
    return hub.game.snapshot()


@tool
def get_game_format() -> dict:
    """The JSON format for games, limits, writing tips and an example. Read before save_game."""
    return GAME_FORMAT


@tool
def list_games() -> list[dict]:
    """All saved games: id, title, categories, audience, starred, builtin. Starred games come first."""
    return storage.list_all()


@tool
def get_game(game_id: str) -> dict:
    """Full content of a saved game (all clues and responses)."""
    return storage.load(game_id)


@tool
def list_actions() -> dict[str, str]:
    """Host actions available through host_action, with what each one does."""
    return ACTIONS


# --- library ---------------------------------------------------------------
@tool
async def save_game(game: dict[str, Any], game_id: str | None = None,
                    overwrite: bool = False, load: bool = False) -> dict:
    """Validate and save a game to the hub's library (works offline afterwards).

    game: see get_game_format. game_id: optional lowercase-dashed id (default: from title).
    overwrite: replace an existing user game with the same id. load: also put it on the TV now.
    Returns the saved id. Validation errors explain exactly what to fix.
    """
    gid = storage.save(game, game_id, overwrite)
    if load:
        await hub.do("load", game_id=gid)
    else:
        await hub.broadcast()
    return {"game_id": gid, "loaded": load}


@tool
async def star_game(game_id: str, starred: bool = True) -> dict:
    """Star (favorite) or unstar a game. Starred games are listed first on the TV and host page."""
    storage.set_star(game_id, starred)
    await hub.broadcast()
    return {"game_id": game_id, "starred": starred}


@tool
async def delete_game(game_id: str) -> dict:
    """Delete a saved user game (built-in games can't be deleted). Ask the user before calling."""
    storage.delete(game_id)
    await hub.broadcast()
    return {"deleted": game_id}


@tool
async def load_game(game_id: str) -> dict:
    """Put a saved game on the TV. Resets scores; keeps player names."""
    await hub.do("load", game_id=game_id)
    return hub.game.snapshot()


# --- players ----------------------------------------------------------------
@tool
async def set_players(names: dict[str, str]) -> list[dict]:
    """Set who has which colored button, e.g. {"red": "Dad", "green": "Emma"}.

    Keys: red, green, blue, yellow (or R, G, B, Y). Unlisted colors keep their current name.
    """
    for color, name in names.items():
        await hub.do("name", player=color, name=name)
    return hub.game.snapshot()["players"]


@tool
async def adjust_score(player: str, delta: int) -> list[dict]:
    """Add (or subtract, with a negative delta) points for a player: red, green, blue or yellow."""
    await hub.do("adjust", player=player, delta=delta)
    return hub.game.snapshot()["players"]


# --- hosting ----------------------------------------------------------------
@tool
async def host_action(action: Literal["select", "open", "correct", "wrong", "reveal", "board"],
                      category: int | None = None, clue: int | None = None) -> dict:
    """Run the game as the host. See list_actions for details.

    select needs category and clue (0-based column and row on the board).
    Typical loop: select -> open -> (a player buzzes) -> correct or wrong -> board.
    Returns the new status.
    """
    await hub.do(action, category=category, clue=clue)
    return hub.game.snapshot()


@tool
async def press_button(button: Literal["host", "red", "green", "blue", "yellow"]) -> dict:
    """Simulator only: press a button as if a player did. For testing without hardware."""
    if not SIM:
        raise ValueError("press_button only works in simulator mode")
    code = "H" if button == "host" else player_id(button)
    await hub.handle_press(code, time.monotonic_ns())
    return hub.game.snapshot()


# Tools that cover each hub action (checked by tests/test_mcp.py).
ACTION_COVERAGE = {
    "select": "host_action", "open": "host_action", "correct": "host_action",
    "wrong": "host_action", "reveal": "host_action", "board": "host_action",
    "adjust": "adjust_score", "name": "set_players", "load": "load_game",
}

# --- HTTP app with PIN check -------------------------------------------------
_inner = mcp.streamable_http_app(
    streamable_http_path="/mcp", stateless_http=True, json_response=True,
    # The PIN is the protection; the hub is reached as buzzard.local, an IP, or a tailnet name.
    transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
)


async def mcp_asgi(scope, receive, send):
    if scope["type"] == "http":
        auth = dict(scope.get("headers") or []).get(b"authorization", b"").decode()
        token = auth.removeprefix("Bearer ").strip()
        if not hmac.compare_digest(token, PIN):
            body = b'{"error":"PIN required: send header Authorization: Bearer <PIN shown on the TV>"}'
            await send({"type": "http.response.start", "status": 401,
                        "headers": [(b"content-type", b"application/json"),
                                    (b"www-authenticate", b"Bearer")]})
            await send({"type": "http.response.body", "body": body})
            return
    await _inner(scope, receive, send)


__all__ = ["mcp", "mcp_asgi", "ACTION_COVERAGE", "COLOR_NAMES", "PLAYERS"]
