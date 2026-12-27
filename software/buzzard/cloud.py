"""Cloud AI assistants (claude.ai, ChatGPT, phone apps) through the Buzzard relay.

The hub keeps ONE outbound WebSocket to the relay (cloud/relay, a Cloudflare Worker); nothing on
the home network is opened. The relay forwards MCP requests from linked assistants; this module
passes each one to the hub's own MCP server, marked as a cloud call, and sends the answer back.
mcp_server.py decides which tools a cloud assistant may use (see CLOUD_TOOLS there).

Setup (docs/cloud.md): /etc/buzzard/cloud.json  {"relay_url": "https://relay.…", "enroll_token": "…"}
written by provision/site.yml from secrets.json. For development: BUZZARD_RELAY_URL and
BUZZARD_RELAY_ENROLL. The hub's identity is an Ed25519 key made here on first use (cloud_key.pem
in the data folder, readable only by the app); the private key never leaves the hub.

Protocol (proto 1): see cloud/relay/src/hubauth.ts (signed requests) and hub.ts (messages).
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import logging
import os
import secrets
import threading
import time
from pathlib import Path

import httpx

from . import diag, storage

log = logging.getLogger("buzzard.cloud")

PROTO = 1
CONFIG_FILE = Path(os.environ.get("BUZZARD_CLOUD_CONFIG", "/etc/buzzard/cloud.json"))
PING_EVERY = 30
DEAD_AFTER = 95                      # no pong for this long: reconnect

# Shared with mcp_server.py: requests that carry this (random per start) came through the relay.
INTERNAL_SECRET = secrets.token_urlsafe(32)


def b64url(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def config() -> dict:
    """Relay URL and enrollment token, or {} when cloud isn't set up."""
    url = os.environ.get("BUZZARD_RELAY_URL", "")
    token = os.environ.get("BUZZARD_RELAY_ENROLL", "")
    if not url:
        try:
            c = json.loads(CONFIG_FILE.read_text())
            url, token = c.get("relay_url", ""), c.get("enroll_token", "")
        except (OSError, ValueError):
            return {}
    return {"relay_url": url.rstrip("/"), "enroll_token": token} if url else {}


def _enrolled_file() -> Path:
    return storage.data_dir() / "cloud_enrolled"


def enrolled(pub: str) -> bool:
    """Has this relay accepted this key already? Then the enrollment token isn't needed any more:
    it's no longer sent, and the next setup run leaves it out of cloud.json (provision/site.yml)."""
    try:
        return json.loads(_enrolled_file().read_text()) == {"relay": config().get("relay_url"), "key": pub}
    except (OSError, ValueError):
        return False


def _set_enrolled(pub: str | None) -> None:
    if pub is None:
        _enrolled_file().unlink(missing_ok=True)
    elif not enrolled(pub):
        _enrolled_file().write_text(json.dumps({"relay": config().get("relay_url"), "key": pub}))


def hub_id() -> str:
    """The hub's public id: the HTTPS name's id when HTTPS is set up, else one made here."""
    try:
        i = json.loads(diag.DEVICE_INFO.read_text()).get("id")
        if i:
            return str(i)
    except (OSError, ValueError):
        pass
    p = storage.data_dir() / "cloud_id"
    if not p.exists():
        p.write_text("".join(secrets.choice("abcdefghijkmnpqrstuvwxyz23456789") for _ in range(10)))
    return p.read_text().strip()


def _key():
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    p = storage.data_dir() / "cloud_key.pem"
    if not p.exists():
        k = Ed25519PrivateKey.generate()
        fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                    serialization.NoEncryption()))
    return serialization.load_pem_private_key(p.read_bytes(), password=None)


def _public_key() -> str:
    from cryptography.hazmat.primitives import serialization
    return b64url(_key().public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw))


class _Links:
    """What the hub remembers about linked assistants: last use, and links it removed (refused
    at once, even before the relay's revocation reaches every edge)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()

    @property
    def _path(self) -> Path:
        return storage.data_dir() / "cloud_links.json"

    def _load(self) -> dict:
        try:
            return json.loads(self._path.read_text())
        except (OSError, ValueError):
            return {"last_used": {}, "removed": []}

    def touch(self, link_id: str) -> None:
        with self._lock:
            d = self._load()
            now = int(time.time())
            if now - d["last_used"].get(link_id, 0) > 300:
                d["last_used"][link_id] = now
                self._path.write_text(json.dumps(d))

    def removed(self, link_id: str) -> bool:
        return link_id in self._load()["removed"]

    def remove(self, link_id: str) -> None:
        with self._lock:
            d = self._load()
            if link_id not in d["removed"]:
                d["removed"] = (d["removed"] + [link_id])[-500:]
            d["last_used"].pop(link_id, None)
            self._path.write_text(json.dumps(d))

    def last_used(self) -> dict:
        return self._load()["last_used"]


links = _Links()


class CloudLink:
    """The hub's connection to the relay (one per app)."""

    def __init__(self, mcp_app, on_change=None) -> None:
        self.mcp_app = mcp_app                 # the ASGI app serving /mcp (mcp_server.mcp_asgi)
        self.on_change = on_change             # coroutine: tell the screens something changed
        self.connected = False
        self.since: float | None = None
        self.error: str | None = None
        self.calls = 0
        self._task: asyncio.Task | None = None
        self._ws = None
        self._local = httpx.AsyncClient(transport=httpx.ASGITransport(app=mcp_app),
                                        base_url="http://buzzard-hub", timeout=30)

    # --- signing -------------------------------------------------------------------------------
    def _headers(self, method: str, path: str, body: bytes = b"") -> dict:
        k, pub = _key(), _public_key()
        t = str(int(time.time()))
        text = f"buzzard-relay-v1\n{method}\n{path}\n{t}\n{hashlib.sha256(body).hexdigest()}".encode()
        h = {"X-Buzzard-Hub": hub_id(), "X-Buzzard-Key": pub, "X-Buzzard-Time": t,
             "X-Buzzard-Sig": b64url(k.sign(text))}
        tok = config().get("enroll_token")
        if tok and not enrolled(pub):
            h["X-Buzzard-Enroll"] = tok
        return h

    async def _api(self, method: str, path: str, payload: dict | None = None) -> dict:
        cfg = config()
        if not cfg:
            raise RuntimeError("cloud isn't set up on this hub (no relay address)")
        body = json.dumps(payload).encode() if payload is not None else b""
        headers = self._headers(method, path, body)
        if payload is not None:
            headers["Content-Type"] = "application/json"
        try:
            async with httpx.AsyncClient(timeout=15) as c:
                r = await c.request(method, cfg["relay_url"] + path, content=body or None, headers=headers)
        except httpx.HTTPError as e:            # offline / relay unreachable: a message, not a 500
            raise RuntimeError(f"relay unreachable: {type(e).__name__}") from e
        try:
            j = r.json()
        except ValueError:
            j = {"error": r.text[:200]}
        if r.status_code >= 400:
            raise RuntimeError(f"relay: {j.get('error', r.status_code)}")
        return j

    # --- what the settings page uses ------------------------------------------------------------------
    async def link_code(self, label: str = "") -> dict:
        """A one-time code for the relay's sign-in page. label: this hub's name, shown to an
        assistant linked to several hubs (choose_hub)."""
        return await self._api("POST", "/hub/api/link-code", {"label": label})

    async def list_links(self) -> dict:
        j = await self._api("GET", "/hub/api/links")
        used = links.last_used()
        j["links"] = [{**l, "last_used": used.get(l.get("id"))} for l in j.get("links", [])
                      if not links.removed(l.get("id", ""))]
        return j

    async def remove(self, link_id: str) -> dict:
        links.remove(link_id)                   # refused here at once
        try:
            return await self._api("POST", "/hub/api/revoke", {"link_id": link_id})
        except RuntimeError as e:               # offline: still refused by the hub
            return {"revoked": 0, "note": str(e)}

    async def stats_status(self) -> dict:
        """Health stats, both ends: this hub's switch and last send, and what the relay is doing
        with them (forwarding? waiting, dropped, ingest problems). docs/fleet-metrics.md"""
        from .metrics import metrics
        out: dict = {"hub": {"on": metrics.on, "gen": metrics.gen, "seq": metrics.seq,
                             "last_sent_s_ago": round(time.monotonic() - metrics._last_sent) if metrics._last_sent else None,
                             "audio": metrics.audio_view()}}
        try:
            out["relay"] = (await self._api("GET", "/hub/api/status")).get("stats")
        except RuntimeError as e:
            out["relay_error"] = str(e)
        return out

    def status(self) -> dict:
        cfg = config()
        return {"configured": bool(cfg), "relay": cfg.get("relay_url"), "hub_id": hub_id() if cfg else None,
                "connected": self.connected, "since": self.since, "error": self.error, "calls": self.calls,
                "mcp_url": f"{cfg['relay_url']}/mcp" if cfg else None}

    async def send_metrics(self, data: dict) -> bool:
        """Send one health heartbeat (metrics.py) over the relay connection. False if offline."""
        ws = self._ws
        if not (ws and self.connected):
            return False
        try:
            await ws.send(json.dumps({"t": "metrics", "v": 1, "data": data}))
            return True
        except Exception:
            return False

    # --- the connection -----------------------------------------------------------------------------
    def start(self) -> None:
        if config() and not self._task:
            self._task = asyncio.get_running_loop().create_task(self.run())

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            self._task = None
        await self._local.aclose()

    async def _changed(self) -> None:
        if self.on_change:
            try:
                await self.on_change()
            except Exception:
                log.exception("cloud: screen update failed")

    async def run(self) -> None:
        import websockets
        delay = 2.0
        while True:
            cfg = config()
            url = cfg["relay_url"].replace("https://", "wss://", 1).replace("http://", "ws://", 1) + "/hub/connect"
            try:
                async with websockets.connect(url, additional_headers=self._headers("GET", "/hub/connect"),
                                              open_timeout=20, ping_interval=None, max_size=12 * 2**20) as ws:
                    self._ws, self.connected, self.since, self.error = ws, True, time.time(), None
                    delay = 2.0
                    _set_enrolled(_public_key())
                    log.info("cloud: connected to %s as %s", cfg["relay_url"], hub_id())
                    await self._changed()
                    from .metrics import metrics
                    await ws.send(json.dumps({"t": "hello", "proto": PROTO, "app": diag._version()["commit"],
                                              "stats": metrics.state()}))
                    metrics.on_connect()
                    await self._serve(ws)
            except asyncio.CancelledError:
                raise
            except Exception as e:  # network down, relay refused, DNS…
                msg = getattr(getattr(e, "response", None), "body", b"") or b""
                detail = msg.decode(errors="replace")[:160] if msg else ""
                if "enrollment token needed" in detail:     # the relay forgot this hub: send the token again
                    _set_enrolled(None)
                self.error = f"{type(e).__name__}: {e}" + (f" ({detail})" if detail else "")
                log.warning("cloud: %s; retrying in %.0f s", self.error, delay)
            if self.connected:
                self.connected = False
                await self._changed()
            self._ws = None
            await asyncio.sleep(delay)
            delay = min(delay * 2, 300)

    async def _serve(self, ws) -> None:
        last_pong = time.monotonic()

        async def pinger():
            while True:
                await asyncio.sleep(PING_EVERY)
                if time.monotonic() - last_pong > DEAD_AFTER:
                    log.warning("cloud: relay stopped answering; reconnecting")
                    await ws.close()
                    return
                await ws.send('{"t":"ping"}')

        ping_task = asyncio.create_task(pinger())
        try:
            async for raw in ws:
                last_pong = time.monotonic()
                try:
                    msg = json.loads(raw)
                except ValueError:
                    continue
                if msg.get("t") == "rpc":
                    asyncio.create_task(self._rpc(ws, msg))
                elif msg.get("t") == "stats_ack":           # the relay has the stats_off marker
                    from .metrics import metrics
                    metrics.acked(msg.get("gen", -1))
                elif msg.get("t") == "linked":
                    log.info("cloud: linked %s", (msg.get("link") or {}).get("name"))
                    await self._changed()
        finally:
            ping_task.cancel()

    async def _rpc(self, ws, msg: dict) -> None:
        link = msg.get("link") or {}
        link_id, name = str(link.get("id", "")), str(link.get("name", "") or "Cloud assistant")[:40]
        result = {"t": "rpc_result", "id": msg.get("id")}
        if not link_id or links.removed(link_id):
            body = _rpc_error(msg.get("body", ""), "This assistant was removed on the Buzzard settings page. "
                                                   "Link it again with a new code from the settings page.")
            result.update(status=200, headers={"content-type": "application/json"}, body=body)
        else:
            links.touch(link_id)
            self.calls += 1
            headers = {k: v for k, v in (msg.get("headers") or {}).items() if _forwarded(k)}
            headers.setdefault("accept", "application/json, text/event-stream")
            headers.setdefault("content-type", "application/json")
            headers.update({"x-buzzard-cloud": INTERNAL_SECRET, "x-buzzard-link": link_id,
                            "x-buzzard-link-name": base64.urlsafe_b64encode(name.encode()).decode()})
            try:
                r = await self._local.post("/mcp", content=str(msg.get("body", "")).encode(), headers=headers)
                result.update(status=r.status_code, headers={"content-type": r.headers.get("content-type", "")},
                              body=r.text)
            except Exception as e:
                log.exception("cloud: local MCP call failed")
                result.update(status=200, headers={"content-type": "application/json"},
                              body=_rpc_error(msg.get("body", ""), f"The hub couldn't run that: {e}"))
        try:
            await ws.send(json.dumps(result))
        except Exception:
            log.warning("cloud: couldn't send a reply (connection dropped)")


# MCP headers passed to the local server. Clients on MCP 2026-07-28 (ChatGPT) send Mcp-Method,
# Mcp-Name and Mcp-Param-*, and the server rejects their requests (400) without them.
_FORWARD = ("content-type", "accept", "mcp-protocol-version", "mcp-method", "mcp-name")


def _forwarded(header: str) -> bool:
    h = header.lower()
    return h in _FORWARD or h.startswith("mcp-param-")


def _rpc_error(body: str, message: str) -> str:
    try:
        rid = json.loads(body).get("id")
    except (ValueError, AttributeError):
        rid = None
    return json.dumps({"jsonrpc": "2.0", "id": rid, "error": {"code": -32001, "message": message}})
