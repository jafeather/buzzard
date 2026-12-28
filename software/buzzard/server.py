"""Web server: TV page, host and settings pages, REST API, live WebSocket, and the MCP endpoint.

Run:  python -m buzzard        (simulator: on-screen + keyboard buttons)
"""
from __future__ import annotations

import contextlib
import hmac
import json
import logging
import os
import re
import logging.handlers
import time
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import asyncio

from . import access, agents, cards, diag, history, os_update, player_stats, power, storage
from . import ai_accounts, chatgpt, guard, portal
from .audio_delivery import CLIENTS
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
        lg.addFilter(guard.HideKeys())
        lg.addHandler(fh)
        lg.setLevel(logging.INFO)


@contextlib.asynccontextmanager
async def lifespan(app):
    setup_file_log()
    log.info("Buzzard started (MCP endpoint: /mcp, log: %s)", storage.data_dir() / "logs" / "buzzard.log")
    await start_hardware()
    net_watch = asyncio.create_task(hub.watch_network())
    played_watch = asyncio.create_task(hub.watch_played())
    if hub.tts:                                # read clues aloud: make missing audio in the background
        hub.tts.on_progress = hub.broadcast
        hub.tts.queue_all("startup")
        hub.tts.queue(hub.game.game_id, front=True, trigger="startup")
        hub.tts.start()
    from . import cloud
    from .mcp_server import mcp_asgi
    from .metrics import ErrorCounter, metrics
    hub.cloud = cloud.CloudLink(mcp_asgi, on_change=hub.broadcast)
    errors = ErrorCounter(metrics)
    log.addHandler(errors)
    stats = asyncio.create_task(metrics.run(hub, hub.cloud.send_metrics))   # docs/fleet-metrics.md
    from . import feedback
    feedback_retry = asyncio.create_task(feedback.keep_trying())
    try:
        async with mcp.session_manager.run():
            hub.cloud.start()                  # only if a relay is set up (docs/cloud.md)
            yield
    finally:
        net_watch.cancel()
        played_watch.cancel()
        stats.cancel()
        feedback_retry.cancel()
        if hub.tts:
            await hub.tts.stop()
        if hub.cloud.connected:
            try:
                await asyncio.wait_for(metrics.send_now(hub, hub.cloud.send_metrics, "shutdown"), 3)
            except Exception:
                pass
        log.removeHandler(errors)
        await hub.cloud.stop()
        await stop_hardware()
        await asyncio.to_thread(hub.progress.flush)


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
    port = os.environ.get("BUZZARD_NFC", "").strip()     # optional card reader (docs/nfc.md)
    if port:
        from .nfc import CardReader
        hub.nfc = CardReader(hub, asyncio.get_running_loop(), port)
        hub.nfc.start()


async def stop_hardware() -> None:
    if hub.buttons:
        hub.buttons.stop()
    if hub.nfc:
        await asyncio.to_thread(hub.nfc.stop)
    if hub.ring:
        await hub.ring.stop()


app = FastAPI(title="Buzzard", lifespan=lifespan)
app.add_middleware(access.Access, settings=lambda: hub.settings)      # only paired phones, if the host wants that
app.add_middleware(guard.Guard)              # no other websites, nothing huge
app.add_middleware(portal.Portal)            # setup Wi-Fi: joining phones open the settings; before the guard
app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.middleware("http")
async def revalidate(request, call_next):
    """Pages and their scripts revalidate on every load (cheap on the LAN: a 304 when unchanged),
    so a screen that reloads after an update always gets the new code, never a cached copy."""
    p = request.url.path
    if p.startswith("/mcp"):
        return await call_next(request)
    resp = await call_next(request)
    if "cache-control" not in resp.headers and (p.startswith("/static/") or "." not in p.rsplit("/", 1)[-1]):
        resp.headers["Cache-Control"] = "no-cache"
    return resp


# --- pages ----------------------------------------------------------------
def _host_page(request: Request, name: str) -> Response:
    """A page for hosting. Opening one renews a paired phone's cookie, so it never runs out in use."""
    resp = FileResponse(STATIC / name)
    if request.cookies.get(access.COOKIE) and access.phone(request):
        _remember(request, resp, request.cookies[access.COOKIE])
    return resp


def _remember(request: Request, resp: Response, key: str) -> None:
    https = "https" in (request.url.scheme, request.headers.get("x-forwarded-proto"))
    resp.set_cookie(access.COOKIE, key, max_age=access.COOKIE_S, httponly=True, samesite="strict", secure=https)


@app.get("/")
def tv_page():
    return FileResponse(STATIC / "tv.html")


@app.get("/host")
def host_page(request: Request):
    return _host_page(request, "host.html")


@app.get("/settings")
def settings_page(request: Request):
    """Setup for the host: game options, handicaps, sound, theme, AI assistants, Wi-Fi, feedback."""
    return _host_page(request, "settings.html")


@app.get("/make")
def make_page(request: Request):
    """Make a new game with the owner's AI account (docs/make-a-game.md)."""
    return _host_page(request, "make.html")


@app.get("/stats")
def stats_page(request: Request):
    """Everyone's all-time stats, and buttons to show them on the TV."""
    return _host_page(request, "stats.html")


@app.get("/diag")
def diag_page(request: Request):
    return _host_page(request, "diag.html")


# --- REST API (used by the web pages) -------------------------------------
@app.get("/api/state")
def get_state(request: Request):
    return hub.state(host=access.may_host(request, hub.settings))


@app.get("/api/pin")
def get_pin(request: Request):
    """The TV's code, for the TV itself and for a paired phone's "add another phone"."""
    if not access.is_local(request) and not (hub.settings.get(access.SETTING) and access.phone(request)):
        raise HTTPException(403, "the PIN is only shown on the TV")
    return {"pin": PIN}


_HOST_RE = re.compile(r"^[A-Za-z0-9.\-]{1,253}(:[0-9]{1,5})?$")


def page_url(page: str, host: str, https: bool, with_code: bool) -> str:
    """Address a QR code opens. The pairing code rides in the #fragment (never sent to a
    server) and only when the TV itself asks; other screens get the page without it."""
    url = f"{'https' if https else 'http'}://{host}/{page}"
    return f"{url}#code={PIN}" if with_code else url


@app.get("/api/connect-qr.svg")
def connect_qr(request: Request, host: str, https: bool = False):
    """QR for the title screen's Connect-an-AI card. On the TV it includes the pairing code;
    on any other screen (a laptop showing /tv) it only opens the Connect page."""
    if not _HOST_RE.match(host):
        raise HTTPException(400, "bad host")
    return Response(_qr_svg(page_url("connect", host, https, access.is_local(request))),
                    media_type="image/svg+xml", headers={"Cache-Control": "no-store"})


def _qr_svg(text: str) -> bytes:
    import io
    import segno
    buf = io.BytesIO()
    segno.make(text, error="m").save(buf, kind="svg", scale=8, border=2, dark="#1a0b2e",
                                     light="#fff7e6", xmldecl=False)
    return buf.getvalue()


@app.get("/api/host-qr.svg")
def host_qr(request: Request, host: str, https: bool = False):
    """QR for the title screen's Host card: opens the host page on a phone. On the TV it also pairs
    the phone, when only paired phones can host."""
    if not _HOST_RE.match(host):
        raise HTTPException(400, "bad host")
    with_code = bool(hub.settings.get(access.SETTING)) and access.is_local(request)
    return Response(_qr_svg(page_url("host", host, https, with_code)),
                    media_type="image/svg+xml", headers={"Cache-Control": "no-store"})


class ExtensionReq(BaseModel):
    key: str
    url: str | None = None


@app.post("/api/connect/buzzard.mcpb")
def desktop_extension(request: Request, body: ExtensionReq):
    """Claude Desktop extension with this hub's address and the paired key filled in. Only for a
    valid AI key (the Connect page posts the one it just got; POST keeps it out of access logs)."""
    from . import extension_pack
    if not agents.check(body.key):
        raise HTTPException(401, "pair on the Connect page first")
    if body.url and not re.fullmatch(r"https?://[A-Za-z0-9.\-]+(:\d+)?", body.url):
        raise HTTPException(400, "bad hub address")
    base = body.url or f"{request.url.scheme}://{request.url.netloc}"
    key = body.key
    return Response(extension_pack.build(base, key), media_type="application/zip",
                    headers={"Content-Disposition": 'attachment; filename="buzzard.mcpb"', "Cache-Control": "no-store"})


@app.get("/connect")
def connect_page():
    return FileResponse(STATIC / "connect.html")


# --- cloud AI assistants (through the relay; docs/cloud.md) -----------------------------
def _cloud():
    if not hub.cloud or not hub.cloud.status()["configured"]:
        raise HTTPException(409, "cloud assistants aren't set up on this hub (see docs/cloud.md)")
    return hub.cloud


@app.get("/api/cloud")
async def cloud_overview(links: bool = True):
    st = hub.cloud.status() if hub.cloud else {"configured": False}
    if not st.get("configured") or not links:
        return {"status": st}
    try:
        return {"status": st, **(await hub.cloud.list_links())}
    except RuntimeError as e:
        return {"status": st, "links": None, "error": str(e)}


@app.get("/api/cloud/stats")
async def cloud_stats():
    """Health stats: the hub's switch and last send, and the relay's forwarding status."""
    return await _cloud().stats_status()


@app.post("/api/cloud/link-code")
async def cloud_link_code():
    try:
        return await _cloud().link_code(hub.settings.get("hub_name", ""))
    except RuntimeError as e:
        raise HTTPException(502, str(e))


@app.delete("/api/cloud/links/{link_id}")
async def cloud_remove(link_id: str):
    out = await _cloud().remove(link_id)
    await hub.broadcast()
    return out


# --- paired AI assistants ------------------------------------------------------
class Pair(BaseModel):
    code: str
    name: str = ""


def _check_code(code: str) -> None:
    if agents.limiter.blocked():
        raise HTTPException(429, "too many wrong codes; wait 10 minutes")
    if not hmac.compare_digest(code.strip().encode(), PIN.encode()):
        agents.limiter.fail()
        raise HTTPException(403, "wrong code: use the 6-digit code shown on the TV")
    agents.limiter.reset()


@app.post("/api/agents/pair")
def pair_agent(p: Pair):
    _check_code(p.code)
    rec, key = agents.pair(p.name)
    log.info("AI assistant paired: %s (%s)", rec["name"], rec["id"])
    return {"agent": rec, "key": key}


@app.get("/api/agents")
def list_agents():
    return agents.list_all()


@app.delete("/api/agents/{agent_id}")
def remove_agent(agent_id: str):
    try:
        res = agents.remove(agent_id)
    except ValueError as e:
        raise HTTPException(404, str(e))
    log.info("AI assistant removed: %s", agent_id)
    return res


# --- paired phones (access.py) ---------------------------------------------------
class PairPhone(BaseModel):
    code: str
    name: str = ""
    app: bool = False           # the app keeps its own key; a browser gets a cookie its pages can't read


class PairToHost(BaseModel):
    on: bool
    name: str = ""
    app: bool = False


def _pair_phone(request: Request, response: Response, name: str, app: bool) -> dict:
    rec, key = access.phones.pair(name or access.device_name(request.headers.get("user-agent", "")))
    log.info("phone paired: %s (%s)", rec["name"], rec["id"])
    if app:
        return {"phone": rec, "key": key}
    _remember(request, response, key)
    return {"phone": rec}


@app.post("/api/phones/pair")
def pair_phone(p: PairPhone, request: Request, response: Response):
    _check_code(p.code)
    return _pair_phone(request, response, p.name, p.app)


@app.get("/api/phones")
def list_phones(request: Request):
    """The paired phones; "you" is the one asking."""
    me = access.phone(request)
    return {"on": bool(hub.settings.get(access.SETTING)), "you": me and me["id"], "phones": access.phones.list_all()}


@app.post("/api/phones/only")
async def only_paired_phones(p: PairToHost, request: Request, response: Response):
    """Let only paired phones host, or everyone again. Turning it on pairs the phone that does it, so
    nobody locks themselves out; that is why this isn't just a setting for POST /api/action."""
    out = _pair_phone(request, response, p.name, p.app) if p.on and not access.phone(request) else {}
    await hub.do("settings", pair_to_host=p.on)
    return {"on": p.on, **out}


@app.delete("/api/phones/{phone_id}")
async def remove_phone(phone_id: str):
    try:
        out = access.phones.remove(phone_id)
    except ValueError as e:
        raise HTTPException(404, str(e))
    log.info("phone removed: %s", phone_id)
    await hub.broadcast()                       # its page goes back to the pairing screen at once
    return out


@app.post("/api/press/{button}")
async def press(button: str):
    if not SIM:
        raise HTTPException(403, "simulated buttons are off")
    await hub.handle_press(button, time.monotonic_ns())
    return {"ok": True}


@app.get("/api/diag")
def get_diag():
    return diag.report(hub, SIM)


@app.get("/api/diag/storage")
def get_storage():
    """What fills the microSD card: game, voice and system data, and each game's audio."""
    return diag.storage_use(hub)


class RingTest(BaseModel):
    pattern: str
    seconds: float = 5


class RingCalibration(BaseModel):
    colors: dict[str, str] | None = None    # {"red": "#ff0000", ...} (or R G B Y)
    gamma: float | None = None
    balance: list[float] | None = None
    reset: bool = False


@app.get("/api/diag/ring/calibration")
def ring_calibration():
    from . import ringcal
    return ringcal.current(hub.settings)


@app.post("/api/diag/ring/calibration")
def ring_calibrate(c: RingCalibration):
    try:
        return hub.calibrate_ring(c.colors, c.gamma, c.balance, c.reset)
    except ValueError as e:
        raise HTTPException(400, str(e))


class RingShow(BaseModel):
    color: str
    seconds: float = 20


@app.post("/api/diag/ring/show")
def ring_show(s: RingShow):
    """Hold one colour on the ring while tuning it (goes through gamma and balance)."""
    if not hub.ring:
        raise HTTPException(409, "the ring driver is not running")
    try:
        hub.ring.show_color(s.color, s.seconds)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"ok": True}


@app.post("/api/diag/ring")
def ring_test(t: RingTest):
    if not hub.ring:
        raise HTTPException(409, "the ring driver is not running")
    try:
        hub.ring.test(t.pattern, t.seconds)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"ok": True}


# --- NFC cards (docs/nfc.md) --------------------------------------------------
@app.get("/api/cards")
def cards_overview():
    """The card reader, the last taps and the saved cards."""
    return hub.cards_status()


class CardName(BaseModel):
    name: str


@app.put("/api/cards/{card}")
def name_card(card: str, body: CardName):
    try:
        return cards.set_name(card, body.name)
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.delete("/api/cards/{card}")
def forget_card(card: str):
    try:
        cards.forget(card)
    except ValueError as e:
        raise HTTPException(404, str(e))
    return {"ok": True}


@app.post("/api/cards/{card}/tap")
async def tap_card(card: str):
    if not SIM:
        raise HTTPException(403, "simulated cards are off")
    try:
        return await hub.handle_card(card, time.monotonic_ns())
    except ValueError as e:
        raise HTTPException(400, str(e))


# --- system updates (docs/deploy.md) -------------------------------------------
@app.get("/api/health")
async def get_health(voice: bool = False):
    """Does everything work? For the updaters; voice=true also makes a test sentence."""
    return await os_update.health(hub, SIM, voice)


@app.get("/api/os-update")
def os_update_status():
    return os_update.status()


class OsUpdate(BaseModel):
    confirm: bool
    action: Literal["update", "back"] = "update"


@app.post("/api/os-update")
def os_update_start(body: OsUpdate):
    if not body.confirm:
        raise HTTPException(400, "confirm must be true")
    try:
        return os_update.start(hub, back=body.action == "back")
    except ValueError as e:
        raise HTTPException(409, str(e))


# --- restart and shut down (settings page) ------------------------------------
class Power(BaseModel):
    action: Literal["restart", "shutdown"]
    during_game: bool = False


@app.post("/api/power")
def power_run(body: Power):
    try:
        return power.run(hub, body.action, body.during_game)
    except ValueError as e:
        raise HTTPException(409, str(e))


# --- Wi-Fi (settings page) ----------------------------------------------------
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
    play_id: str | None = None
    results: dict[str, bool] | None = None
    sound_on: bool | None = None
    volume: int | None = None
    cloud_on: bool | None = None
    cloud_can_host: bool | None = None
    hub_name: str | None = None
    theme: str | None = None
    stats_on: bool | None = None
    read_aloud: bool | None = None
    voice: str | None = None
    voice_speed: str | None = None
    open_after_reading: bool | None = None
    on: bool | None = None
    threshold: int | None = None
    step_ms: int | None = None
    cap_ms: int | None = None
    date: str | None = None
    age: int | str | None = None
    choice: str | None = None
    step: str | None = None
    lifeline: str | None = None
    question_timer_s: int | None = None
    final_timer_s: int | None = None
    game_model: str | None = None
    games_per_day: int | None = None


@app.get("/api/player-stats")
def get_player_stats():
    """All-time stats for every saved player (player_stats.py)."""
    return player_stats.everyone()


@app.get("/api/ages")
def get_ages():
    """Players' saved ages, for the settings page. Not part of the state every screen gets."""
    return {"ages": history.ages()}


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


class Feedback(BaseModel):
    kind: str
    message: str
    game_id: str | None = None


@app.post("/api/feedback")
async def send_feedback(body: Feedback):
    """The settings page's feedback box (also MCP send_feedback)."""
    from . import feedback
    try:
        return await asyncio.to_thread(feedback.submit, body.kind, body.message, "host page",
                                       body.game_id, hub.settings.get("hub_name", ""))
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get("/api/feedback")
def list_feedback():
    from . import feedback
    from . import tailnet
    why = tailnet.find()[2]
    return {"configured": not why, "inbox": why or "ready", "recent": feedback.recent(10)}


@app.get("/api/games/{game_id}/check")
def check_game(game_id: str):
    """Problems in this game for the host page preview: clues that give their answer away, hint at
    it, or repeat another clue."""
    try:
        return {"warnings": storage.problems(storage.load(game_id), game_id)}
    except (ValueError, FileNotFoundError) as e:
        raise HTTPException(404, str(e))


@app.get("/api/games")
def games(archived: bool = False):
    """The game list; archived=true includes archived games (marked archived: true)."""
    return storage.list_all(include_archived=archived)


class Archive(BaseModel):
    archived: bool = True


@app.post("/api/games/{game_id}/archive")
async def archive_game(game_id: str, body: Archive):
    try:
        storage.set_archived(game_id, body.archived)
    except (ValueError, FileNotFoundError) as e:
        raise HTTPException(404, str(e))
    await hub.broadcast()
    return {"game_id": game_id, "archived": body.archived}


# --- player pictures -----------------------------------------------------------------
@app.post("/api/players/avatar")
async def upload_avatar(player: str = Form(...), file: UploadFile = File(...)):
    """Host page: a picture for the player on this color (or a saved player's name)."""
    from . import avatars
    data = await file.read(avatars.MAX_BYTES + 1)
    try:
        return await hub.set_avatar(player, image=data)
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.delete("/api/players/avatar")
async def delete_avatar(player: str):
    try:
        return await hub.set_avatar(player, remove=True)
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get("/avatars/{fname}")
def avatar_file(fname: str):
    from . import avatars
    if not re.fullmatch(r"[0-9a-f]{16}\.webp", fname) or not (avatars.folder() / fname).exists():
        raise HTTPException(404, "no such picture")
    # URLs carry ?v=<version>, so the picture can be cached for good.
    return FileResponse(avatars.folder() / fname, media_type="image/webp",
                        headers={"Cache-Control": "public, max-age=31536000, immutable"})


@app.get("/tts/{fname}")
def tts_file(fname: str):
    """A clue's reading (docs/read-aloud.md). Named by its content, so it never changes."""
    from . import tts
    p = tts.file_for(fname)
    if not p:
        raise HTTPException(404, "no such audio")
    return FileResponse(p, media_type="audio/mpeg" if p.suffix == ".mp3" else "audio/wav",
                        headers={"Cache-Control": "public, max-age=31536000, immutable"})


@app.get("/api/games/{game_id}/audio")
def game_audio(game_id: str):
    """How much of a game's read-aloud audio is ready: {ready, total, making, voice}."""
    if not hub.tts:
        return {"ready": 0, "total": 0, "making": False, "voice": None, "available": False}
    try:
        storage.find(game_id)
    except (ValueError, FileNotFoundError) as e:
        raise HTTPException(404, str(e))
    return {**hub.tts.status(game_id), "available": True}


@app.get("/api/games/{game_id}/readings")
def game_readings(game_id: str):
    """A game's finished read-aloud files, for the iPad app to keep with a copy of the game:
    {"readings": {"q0": {"url", "ms"}, …}}. The names are tts.game_texts()'s."""
    try:
        storage.find(game_id)
    except (ValueError, FileNotFoundError) as e:
        raise HTTPException(404, str(e))
    return {"readings": hub.tts.readings(game_id) if hub.tts else {}}


@app.get("/api/voices")
def list_voices():
    """The voices the host can pick: id, name, licence, size, already on the hub or not."""
    from . import voices
    return {"voices": voices.public_list()}


@app.get("/api/themes")
def list_themes():
    from . import themes
    return {"themes": themes.public_list(), "active": themes.active(hub.settings)}


class Star(BaseModel):
    starred: bool = True


@app.post("/api/games/{game_id}/star")
async def star_game(game_id: str, body: Star):
    try:
        storage.set_star(game_id, body.starred)
    except (ValueError, FileNotFoundError) as e:
        raise HTTPException(404, str(e))
    await hub.broadcast()
    return {"game_id": game_id, "starred": body.starred}


class Import(BaseModel):
    game: dict
    load: bool = False
    allow_giveaways: bool = False       # the host saw the "answer is in the clue" list and said save anyway


@app.post("/api/games")
async def import_game(body: Import):
    """The host page's import box (paste JSON written by any AI assistant)."""
    try:
        storage.validate(body.game)
        bad, hints = storage.giveaways(body.game)
        if bad and not body.allow_giveaways:
            raise HTTPException(422, {"giveaways": bad})
        gid = storage.save(body.game)
        if body.load:
            await hub.do("load", game_id=gid)
        else:
            await hub.broadcast()
    except (TypeError, ValueError, AttributeError) as e:
        raise HTTPException(400, str(e))
    return {"game_id": gid, "warnings": (hints + storage.duplicates(storage.load(gid), gid))[:20]}


# --- making a game with the owner's AI account (docs/make-a-game.md) ---------
class Address(BaseModel):
    address: str


class Key(BaseModel):
    key: str


@app.get("/api/ai")
@app.get("/api/chatgpt", include_in_schema=False)     # its first name: installed iOS apps use it
def ai_account():
    """The account that writes games: the ChatGPT plan, or a Claude or OpenAI key."""
    return ai_accounts.current().view()


@app.get("/api/ai/models")
@app.get("/api/chatgpt/models", include_in_schema=False)     # its first name: installed iOS apps use it
async def ai_models():
    try:
        return {"models": await ai_accounts.current().models(), "chosen": hub.settings.get("game_model") or ""}
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.post("/api/chatgpt/start")
def chatgpt_start():
    """The link that signs in with ChatGPT, for the host's own browser."""
    return {"url": chatgpt.account.start()}


@app.post("/api/chatgpt/finish")
async def chatgpt_finish(a: Address):
    try:
        out = await chatgpt.account.finish(a.address)
        ai_accounts.forget_key()               # one account at a time
    except ValueError as e:
        raise HTTPException(400, str(e))
    await hub.broadcast()
    return out


@app.post("/api/ai/key")
async def ai_key(k: Key):
    try:
        out = await ai_accounts.use_key(k.key)
    except ValueError as e:
        raise HTTPException(400, str(e))
    await hub.broadcast()
    return out


@app.delete("/api/ai")
@app.delete("/api/chatgpt", include_in_schema=False)     # its first name: installed iOS apps use it
async def ai_disconnect():
    out = await ai_accounts.current().disconnect()
    await hub.broadcast()
    return out


class Brief(BaseModel):
    game_type: str = "jeopardy"
    size: str = "standard"
    ages: list[int | str] = []
    topics: list[str] = []
    difficulty: str = "mixed"
    final: bool = True
    notes: str = ""


class Approved(BaseModel):
    categories: list[str]


class Replace(BaseModel):
    game_id: str
    question: str


async def _making(work):
    try:
        return await work
    except (FileNotFoundError, ValueError) as e:
        raise HTTPException(400, str(e))


@app.get("/api/make")
def make_form():
    """What the form starts with: who's on the buzzers and everyone's saved ages."""
    from .engine import COLOR_NAMES
    ages = history.ages()
    seats = [n for p, n in hub.game.names.items() if n != COLOR_NAMES[p]]
    return {"seats": seats, "ages": ages,
            "players": list(dict.fromkeys(seats + [p["name"] for p in history.list_players()] + list(ages)))[:20]}


@app.get("/api/make/topic")
def make_topic(topic: str):
    """A nudge when a topic is too broad for good questions."""
    from . import topics
    return {"narrow": topics.narrowing(topic[:80])}


@app.post("/api/make/lineup")
async def make_lineup(b: Brief):
    return await _making(hub.maker.lineup(b.model_dump()))


@app.post("/api/make/write")
async def make_write(a: Approved):
    return await _making(hub.maker.write(categories=a.categories))


@app.post("/api/make/replace")
async def make_replace(r: Replace):
    return await _making(hub.maker.replace(r.game_id, r.question))


@app.post("/api/make/cancel")
async def make_cancel():
    return await hub.maker.cancel()


@app.websocket("/ws")
async def ws_endpoint(ws: WebSocket):
    await ws.accept()
    hub.clients.add(ws)
    hub.client_pages[ws] = (ws.query_params.get("page") or "other")[:12]
    if hub.client_pages[ws] == "tv" and access.is_local(ws):
        hub.local_tvs[ws] = time.monotonic()
    client = ws.query_params.get("audio")
    if client and hub.client_pages[ws] in ("tv", "host"):       # can say when it has the audio (audio_delivery.py)
        hub.deliveries.clients[ws] = client if client in CLIENTS else "unknown"
    await ws.send_text(json.dumps(hub.state(host=access.may_host(ws, hub.settings))))
    try:
        while True:
            msg = json.loads(await ws.receive_text())
            if SIM and "press" in msg and access.may_host(ws, hub.settings):
                await hub.handle_press(str(msg["press"]), time.monotonic_ns())
            elif "audio" in msg:
                hub.deliveries.confirm(ws, msg["audio"])
    except WebSocketDisconnect:
        hub.clients.discard(ws)
    finally:
        hub.client_pages.pop(ws, None)
        hub.local_tvs.pop(ws, None)
        hub.deliveries.clients.pop(ws, None)


# --- MCP (AI assistants), needs a paired key ------------------------------------
app.mount("/", mcp_asgi)  # serves /mcp; must be the last route
