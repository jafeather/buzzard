"""What every request passes first: it must come from the hub's own pages (or an app), not from another
website open on a device at home, and it can't be bigger than anything Buzzard needs.

Browsers send two headers a website can't fake. Origin: the page that makes the request. Host: the
address it was opened with. So changes and the live connection need an Origin that is the hub itself,
and the hub only answers to addresses that can't belong to someone else's website. Apps and scripts
send no Origin, and need none. /mcp is left alone: it has its own check, a paired key.
"""
from __future__ import annotations

import ipaddress
import json
import logging
import os
import re
from urllib.parse import urlsplit

from starlette.exceptions import HTTPException

from . import diag

log = logging.getLogger("buzzard")

MAX_BODY = 12 * 1024 * 1024              # the biggest real one is a 6 MB picture, base64-encoded over MCP
# Endings no public website can have, plus Tailscale's own names.
LOCAL_NAMES = (".local", ".lan", ".home", ".internal", ".localdomain", ".localhost", ".home.arpa", ".ts.net")
_CREDENTIAL = re.compile(r"([?&](?:key|pin)=)[^&\s\"]*", re.I)


def _name(address: str) -> str:
    """The host in "host", "host:port" or "[ipv6]:port", lower case; "" if it isn't one."""
    try:
        return (urlsplit(f"//{address}").hostname or "").rstrip(".")
    except ValueError:
        return ""


def _own_names() -> set[str]:
    """The hub's HTTPS name, and any in BUZZARD_HOSTS (comma-separated: a router's own names, a proxy)."""
    names = {h.strip().lower() for h in os.environ.get("BUZZARD_HOSTS", "").split(",")}
    try:
        names.add(str(json.loads(diag.DEVICE_INFO.read_text()).get("fqdn") or "").lower())
    except (OSError, ValueError):
        pass
    return names - {""}


def own_address(host: str) -> bool:
    """Can this Host header only mean the hub? A public name could be a website pointed at the hub."""
    name = _name(host)
    if not name:
        return False
    if "." not in name and ":" not in name or name.endswith(LOCAL_NAMES):      # buzzard, localhost
        return True
    try:
        ipaddress.ip_address(name.split("%")[0])
        return True
    except ValueError:
        return name in _own_names()


class Guard:
    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] not in ("http", "websocket"):
            return await self.app(scope, receive, send)
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers") or []}
        if scope["path"].rstrip("/") != "/mcp":
            why = self._refuse(scope, headers)
            if why:
                log.warning("refused %s: %s", scope["path"], why)
                if scope["type"] == "websocket":
                    return await send({"type": "websocket.close", "code": 1008})
                return await _answer(send, 403, why)
        if scope["type"] == "websocket":
            return await self.app(scope, receive, send)
        size = headers.get("content-length", "")
        if size.isdigit() and int(size) > MAX_BODY:
            return await _answer(send, 413, "that's too big")
        got = 0

        async def limited():                    # a request may not say its size, so count too
            nonlocal got
            msg = await receive()
            got += len(msg.get("body") or b"")
            if got > MAX_BODY:
                raise HTTPException(413, "that's too big")
            return msg

        await self.app(scope, limited, send)

    @staticmethod
    def _refuse(scope, headers: dict) -> str | None:
        host, origin = headers.get("host"), headers.get("origin")
        if host is not None and not own_address(host):
            return "open the hub by its own address (buzzard.local, or the one on the TV)"
        if origin is None or (scope["type"] == "http" and scope["method"] in ("GET", "HEAD", "OPTIONS")):
            return None
        page = _name(origin.split("://", 1)[1]) if "://" in origin else ""
        return None if page and page == _name(host or "") else "that came from another website"


async def _answer(send, status: int, detail: str) -> None:
    await send({"type": "http.response.start", "status": status, "headers": [(b"content-type", b"application/json")]})
    await send({"type": "http.response.body", "body": json.dumps({"detail": detail}).encode()})


class HideKeys(logging.Filter):
    """Keeps keys and codes out of the logged addresses, for clients that still send ?key=."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple):
            record.args = tuple(_CREDENTIAL.sub(r"\1hidden", a) if isinstance(a, str) else a for a in record.args)
        return True
