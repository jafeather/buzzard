"""Web server: TV page, host page, REST API, live WebSocket, and the MCP endpoint.

Run:  python -m buzzard        (simulator: on-screen + keyboard buttons)
"""
from __future__ import annotations

import contextlib
import json
import logging
import os
import logging.handlers
import time
from pathlib import Path

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import asyncio

from . import diag, storage
from .hub import PIN, SIM, hub
from .mcp_server import mcp, mcp_asgi

STATIC = Path(__file__).parent / "static"
log = logging.getLogger("buzzard")


def setup_file_log() -> None:
    """Also write logs to $BUZZARD_DATA/logs/buzzard.log (rotated) for troubleshooting."""
    d = storage.data_dir() / "logs"
    d.mkdir(exist_ok=True)
    fh = logging.handlers.RotatingFileHandler(d / "buzzard.log", maxBytes=1_000_000, backupCount=3)
    fh.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    for name in ("buzzard", "uvicorn.error", "uvicorn.access"):
        lg = logging.getLogger(name)
        lg.addHandler(fh)
        lg.setLevel(logging.INFO)


@contextlib.asynccontextmanager
async def lifespan(app):
    setup_file_log()
    log.info("Buzzard AI PIN: %s  (MCP endpoint: /mcp, log: %s)", PIN,
             storage.data_dir() / "logs" / "buzzard.log")
    await start_hardware()
    try:
        async with mcp.session_manager.run():
            yield
    finally:
        await stop_hardware()


async def start_hardware() -> None:
    """Buttons (GPIO) on the Pi; the ring runs everywhere (no LEDs in the simulator, but
    /diag still shows its frames). BUZZARD_RING=0 turns the ring off entirely."""
    from .ring import RingDriver, open_strip
    if os.environ.get("BUZZARD_RING", "1") != "0":
        strip, err = open_strip(want_hardware=not SIM)
        hub.ring = RingDriver(hub, strip)
        hub.ring.error = err
        hub.ring.start()
    if not SIM:
        from .gpio import ButtonReader
        hub.buttons = ButtonReader(hub, asyncio.get_running_loop())
        hub.buttons.start()


async def stop_hardware() -> None:
    if hub.buttons:
        hub.buttons.stop()
    if hub.ring:
        await hub.ring.stop()


app = FastAPI(title="Buzzard", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC), name="static")


# --- pages ----------------------------------------------------------------
@app.get("/")
def tv_page():
    return FileResponse(STATIC / "tv.html")


@app.get("/host")
def host_page():
    return FileResponse(STATIC / "host.html")


@app.get("/diag")
def diag_page():
    return FileResponse(STATIC / "diag.html")


# --- REST API (used by the web pages) -------------------------------------
@app.get("/api/state")
def get_state():
    return hub.state()


@app.get("/api/pin")
def get_pin():
    # Shown on the TV so family members can connect their AI assistant.
    return {"pin": PIN}


@app.post("/api/press/{button}")
async def press(button: str):
    if not SIM:
        raise HTTPException(403, "simulated buttons are off")
    await hub.handle_press(button, time.monotonic_ns())
    return {"ok": True}


@app.get("/api/diag")
def get_diag():
    return diag.report(hub, SIM)


class RingTest(BaseModel):
    pattern: str
    seconds: float = 5


@app.post("/api/diag/ring")
def ring_test(t: RingTest):
    if not hub.ring:
        raise HTTPException(409, "the ring driver is not running")
    try:
        hub.ring.test(t.pattern, t.seconds)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"ok": True}


# --- Wi-Fi (host page) --------------------------------------------------------
@app.get("/api/wifi")
async def wifi_overview(scan: bool = False):
    try:
        return await hub.wifi.overview(scan=scan)
    except RuntimeError as e:
        raise HTTPException(503, f"Wi-Fi control unavailable: {e}")


class WifiAdd(BaseModel):
    ssid: str
    password: str | None = None
    connect: bool = True


@app.post("/api/wifi")
async def wifi_add(w: WifiAdd):
    try:
        return await hub.wifi.add(w.ssid, w.password, w.connect)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except RuntimeError as e:
        raise HTTPException(503, f"couldn't save the network: {e}")


@app.delete("/api/wifi/{ssid}")
async def wifi_forget(ssid: str):
    try:
        return await hub.wifi.forget(ssid)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except RuntimeError as e:
        raise HTTPException(503, str(e))


class Action(BaseModel):
    action: str
    category: int | None = None
    clue: int | None = None
    player: str | None = None
    name: str | None = None
    delta: int | None = None
    amount: int | None = None
    correct: bool | None = None
    ms: int | None = None
    buzz_timeout_s: float | None = None
    game_id: str | None = None


@app.post("/api/action")
async def action(a: Action):
    try:
        await hub.do(**a.model_dump())
    except (IndexError, TypeError, ValueError, FileNotFoundError) as e:
        raise HTTPException(400, str(e))
    return {"ok": True}


@app.get("/api/games/{game_id}")
def get_game(game_id: str):
    try:
        return storage.load(game_id)
    except (ValueError, FileNotFoundError) as e:
        raise HTTPException(404, str(e))


class Import(BaseModel):
    game: dict
    load: bool = False


@app.post("/api/games")
async def import_game(body: Import):
    """The host page's import box (paste JSON written by any AI assistant)."""
    try:
        gid = storage.save(body.game)
        if body.load:
            await hub.do("load", game_id=gid)
        else:
            await hub.broadcast()
    except (TypeError, ValueError, AttributeError) as e:
        raise HTTPException(400, str(e))
    return {"game_id": gid}


@app.websocket("/ws")
async def ws_endpoint(ws: WebSocket):
    await ws.accept()
    hub.clients.add(ws)
    await ws.send_text(json.dumps(hub.state()))
    try:
        while True:
            msg = json.loads(await ws.receive_text())
            if SIM and "press" in msg:
                await hub.handle_press(str(msg["press"]), time.monotonic_ns())
    except WebSocketDisconnect:
        hub.clients.discard(ws)


# --- MCP (AI assistants), PIN-protected ------------------------------------
app.mount("/", mcp_asgi)  # serves /mcp; must be the last route
