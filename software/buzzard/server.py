"""Web server: TV page, host page, live state over a WebSocket.

Run:  python -m buzzard            (simulator: on-screen + keyboard buttons)
"""
from __future__ import annotations

import asyncio
import json
import os
import time
from pathlib import Path

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .engine import HOST
from .jeopardy import Game, list_games, load_game_data

STATIC = Path(__file__).parent / "static"
SIM = os.environ.get("BUZZARD_SIM", "1") == "1"

app = FastAPI(title="Buzzard")
app.mount("/static", StaticFiles(directory=STATIC), name="static")

_first = list_games()[0]["id"]
game = Game(load_game_data(_first), _first)
clients: set[WebSocket] = set()


def state() -> dict:
    return {"game": game.snapshot(), "games": list_games(), "sim": SIM}


async def broadcast() -> None:
    msg = json.dumps(state())
    for ws in list(clients):
        try:
            await ws.send_text(msg)
        except Exception:
            clients.discard(ws)


async def handle_press(button: str, ts: int) -> None:
    """Single entry point for every button press (simulated or GPIO)."""
    if button == HOST:
        game.host_button()
    elif game.press(button, ts) == "accepted":
        wait_ns = game.buzzer.arbitration_ns()
        if wait_ns:
            await asyncio.sleep(wait_ns / 1e9)
        game.resolve(time.monotonic_ns())
    await broadcast()


# --- pages ----------------------------------------------------------------
@app.get("/")
def tv_page():
    return FileResponse(STATIC / "tv.html")


@app.get("/host")
def host_page():
    return FileResponse(STATIC / "host.html")


# --- API ------------------------------------------------------------------
@app.get("/api/state")
def get_state():
    return state()


@app.post("/api/press/{button}")
async def press(button: str):
    if not SIM:
        raise HTTPException(403, "simulated buttons are off")
    await handle_press(button.upper(), time.monotonic_ns())
    return {"ok": True}


class Action(BaseModel):
    action: str
    cat: int | None = None
    clue: int | None = None
    player: str | None = None
    name: str | None = None
    delta: int | None = None
    game_id: str | None = None


@app.post("/api/action")
async def action(a: Action):
    global game
    try:
        match a.action:
            case "select":
                game.select(a.cat, a.clue)
            case "open":
                game.open_buzzers()
            case "correct":
                game.judge(True)
            case "wrong":
                game.judge(False)
            case "reveal":
                game.reveal()
            case "board":
                game.back_to_board()
            case "name":
                game.set_name(a.player, a.name)
            case "adjust":
                game.adjust(a.player, a.delta or 0)
            case "load":
                names = game.names
                game = Game(load_game_data(a.game_id), a.game_id)
                game.names = names
            case _:
                raise HTTPException(400, f"unknown action {a.action}")
    except (IndexError, TypeError, ValueError, FileNotFoundError) as e:
        raise HTTPException(400, str(e))
    await broadcast()
    return {"ok": True}


@app.websocket("/ws")
async def ws_endpoint(ws: WebSocket):
    await ws.accept()
    clients.add(ws)
    await ws.send_text(json.dumps(state()))
    try:
        while True:
            msg = json.loads(await ws.receive_text())
            if SIM and "press" in msg:
                await handle_press(str(msg["press"]).upper(), time.monotonic_ns())
    except WebSocketDisconnect:
        clients.discard(ws)
