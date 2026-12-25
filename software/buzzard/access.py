"""Who may host: everyone on the home network, or (setting pair_to_host) only paired phones.

A phone pairs once, with the code on the TV, and gets a long-lived key: a cookie in a browser, an
`Authorization: Bearer` header from the app. There is one level: a paired phone can do everything.
With the setting on, everything under /api/ needs a paired phone except what OPEN lists, and other
screens get only what a TV shows (hub.state(host=False)). AI assistants have their own keys
(agents.py) and /mcp checks them; the pages and pictures themselves hold nothing private.
"""
from __future__ import annotations

import json
import re

from starlette.requests import HTTPConnection

from . import diag
from .keys import KeyStore

SETTING = "pair_to_host"
COOKIE = "buzzard_host"
COOKIE_S = 400 * 86400                  # the longest a browser keeps one; renewed when a page is opened
phones = KeyStore("phones.json", "bh_", "phone")

OPEN = {("GET", "/api/state"),          # what a TV shows
        ("GET", "/api/pin"),            # only the TV itself and paired phones
        ("GET", "/api/host-qr.svg"), ("GET", "/api/connect-qr.svg"), ("GET", "/api/themes"),
        ("POST", "/api/phones/pair"), ("POST", "/api/agents/pair"),     # need the TV's code
        ("POST", "/api/connect/buzzard.mcpb")}                          # needs an AI key
# A new hub has no Wi-Fi yet, and may have no TV: these work on its own setup Wi-Fi.
SETUP = {("GET", "/api/wifi"), ("POST", "/api/wifi")}
REFUSED = "pair this phone first: open the host page (buzzard.local/host) and enter the code from the TV"


def is_local(conn: HTTPConnection) -> bool:
    """The TV runs on the hub itself, and so do the updaters."""
    if conn.headers.get("x-forwarded-for"):          # came in through nginx (HTTPS): not the TV
        return False
    host = (conn.client.host if conn.client else "") or ""
    return host in ("127.0.0.1", "::1", "localhost", "testclient")


def key_of(conn: HTTPConnection) -> str:
    auth = conn.headers.get("authorization", "").split(None, 1)
    if len(auth) == 2 and auth[0].lower() == "bearer":
        return auth[1].strip()
    return conn.cookies.get(COOKIE, "")


def phone(conn: HTTPConnection) -> dict | None:
    """The paired phone this comes from, or None."""
    return phones.check(key_of(conn))


def may_host(conn: HTTPConnection, settings: dict) -> bool:
    return not settings.get(SETTING) or is_local(conn) or phone(conn) is not None


def device_name(user_agent: str) -> str:
    """What to call a browser in the list of paired phones."""
    for pattern, name in (("iPhone", "iPhone"), ("iPad", "iPad"), ("Android.*Mobile", "Android phone"),
                          ("Android", "Android tablet"), ("CrOS", "Chromebook"), ("Macintosh", "Mac"),
                          ("Windows", "Windows computer"), ("Linux", "Linux computer")):
        if re.search(pattern, user_agent):
            return name
    return "Phone"


class Access:
    """Refuses what only a host may ask for. `settings` gives the hub's current settings."""

    def __init__(self, app, settings) -> None:
        self.app, self.settings = app, settings

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["path"].startswith("/api/"):
            what = (scope["method"], scope["path"])
            if not (what in OPEN or may_host(HTTPConnection(scope), self.settings())
                    or what in SETUP and diag.network()["hotspot"]):
                await send({"type": "http.response.start", "status": 401,
                            "headers": [(b"content-type", b"application/json")]})
                return await send({"type": "http.response.body", "body": json.dumps({"detail": REFUSED}).encode()})
        await self.app(scope, receive, send)
