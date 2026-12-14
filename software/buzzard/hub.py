"""The running hub: current game, connected screens, and every action.

Both the web API (server.py) and the AI interface (mcp_server.py) go through
`do()` and `handle_press()`, so a feature added here is available to both.
When you add an action, add it to ACTIONS and expose it in mcp_server.py;
tests/test_mcp.py fails if the two drift apart.
"""
from __future__ import annotations

import asyncio
import json
import os
import secrets
import time

from . import storage
from .engine import COLOR_NAMES, HOST, PLAYERS
from .jeopardy import Game

SIM = os.environ.get("BUZZARD_SIM", "1") == "1"
# New 6-digit PIN every start (decided). BUZZARD_PIN pins it for development.
PIN = os.environ.get("BUZZARD_PIN") or f"{secrets.randbelow(1_000_000):06d}"

# Every action the host (web or AI) can take, with a one-line description.
ACTIONS = {
    "select": "Show a clue: needs category (0-based column) and clue (0-based row). Only from the board.",
    "open": "Open buzzing after reading the clue (same as the physical host button).",
    "correct": "Mark the buzzed-in player right: adds the clue value.",
    "wrong": "Mark the buzzed-in player wrong: subtracts the value, reopens buzzing for the others.",
    "reveal": "Stop buzzing and show the correct response.",
    "board": "Return to the board after a clue (marks it used).",
    "adjust": "Change a player's score: needs player and delta (e.g. -200).",
    "name": "Set a player's display name: needs player and name.",
    "load": "Load a saved game by game_id (scores reset, names kept).",
}

PLAYER_ALIASES = {**{p: p for p in PLAYERS},
                  **{COLOR_NAMES[p].lower(): p for p in PLAYERS}}


def player_id(value: str) -> str:
    try:
        return PLAYER_ALIASES[str(value).strip().lower() if len(str(value)) > 1 else str(value).upper()]
    except KeyError:
        raise ValueError(f"unknown player {value!r}: use red, green, blue, yellow (or R G B Y)")


class Hub:
    def __init__(self) -> None:
        first = storage.list_all()[0]["id"]
        self.game = Game(storage.load(first), first)
        self.clients: set = set()

    # --- views ---------------------------------------------------------------
    def state(self) -> dict:
        return {"game": self.game.snapshot(), "games": storage.list_all(), "sim": SIM}

    async def broadcast(self) -> None:
        msg = json.dumps(self.state())
        for ws in list(self.clients):
            try:
                await ws.send_text(msg)
            except Exception:
                self.clients.discard(ws)

    # --- buttons -------------------------------------------------------------
    async def handle_press(self, button: str, ts: int) -> None:
        """Single entry point for every button press (simulated or GPIO)."""
        button = button.upper()
        if button == HOST:
            self.game.host_button()
        elif self.game.press(button, ts) == "accepted":
            wait_ns = self.game.buzzer.arbitration_ns()
            if wait_ns:
                await asyncio.sleep(wait_ns / 1e9)
            self.game.resolve(time.monotonic_ns())
        await self.broadcast()

    # --- actions -------------------------------------------------------------
    async def do(self, action: str, category: int | None = None, clue: int | None = None,
                 player: str | None = None, name: str | None = None,
                 delta: int | None = None, game_id: str | None = None) -> None:
        g = self.game
        if action not in ACTIONS:
            raise ValueError(f"unknown action {action!r}; valid: {', '.join(ACTIONS)}")
        if action == "select":
            if category is None or clue is None:
                raise ValueError("select needs category and clue")
            g.select(int(category), int(clue))
        elif action == "open":
            g.open_buzzers()
        elif action in ("correct", "wrong"):
            g.judge(action == "correct")
        elif action == "reveal":
            g.reveal()
        elif action == "board":
            g.back_to_board()
        elif action == "adjust":
            g.adjust(player_id(player), int(delta or 0))
        elif action == "name":
            g.set_name(player_id(player), name or "")
        elif action == "load":
            names = g.names
            self.game = Game(storage.load(game_id), game_id)
            self.game.names = names
        await self.broadcast()


hub = Hub()
