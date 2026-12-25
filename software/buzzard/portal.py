"""On the hub's own setup Wi-Fi (BuzzardSetup), a phone that joins opens the Wi-Fi settings by itself.

Phones check for internet as they join a network, by fetching a page they know. On this Wi-Fi every name
leads to the hub (provision/files/dnsmasq-setup.conf), and the hub answers with a redirect to its settings
page, so the phone takes it for a hotel-style sign-in and opens that page.

An iPhone drops a network whose sign-in window is closed before the check succeeds. So once it has the
hub's pages open, its check gets the answer it wants. Android closes the window itself when the check
succeeds, so there it always gets the redirect.
"""
from __future__ import annotations

import time

from .guard import own_address

HUB = "10.42.0.1"                       # the hub on its own Wi-Fi (NetworkManager's shared mode)
PAGE = f"http://{HUB}/settings#wifi"
APPLE_CHECKS = ("/hotspot-detect.html", "/library/test/success.html")
APPLE_OK = b"<HTML><HEAD><TITLE>Success</TITLE></HEAD><BODY>Success</BODY></HTML>"
REMEMBER_S = 600                        # joining again after this long opens the page again

_seen: dict[str, float] = {}            # phone's address -> when it last used one of the hub's own pages


def forget_phones() -> None:
    """The hub changed networks: whoever joins BuzzardSetup next sees the page (and what went wrong)."""
    _seen.clear()


class Portal:
    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send):
        # The address the phone reached, so nothing here happens on any other network.
        if scope["type"] != "http" or (scope.get("server") or ("",))[0] != HUB:
            return await self.app(scope, receive, send)
        host = next((v.decode("latin-1") for k, v in scope["headers"] if k.lower() == b"host"), "")
        phone = (scope.get("client") or ("",))[0]
        if not host or own_address(host):
            _seen[phone] = time.monotonic()
            return await self.app(scope, receive, send)
        if scope["method"] not in ("GET", "HEAD"):
            return await self.app(scope, receive, send)             # refused by the guard
        status, body, extra = 302, b"", [(b"location", PAGE.encode())]
        if scope["path"] in APPLE_CHECKS and time.monotonic() - _seen.get(phone, -REMEMBER_S) < REMEMBER_S:
            status, body, extra = 200, APPLE_OK, [(b"content-type", b"text/html")]
        await send({"type": "http.response.start", "status": status, "headers": [
            *extra, (b"content-length", str(len(body)).encode()), (b"cache-control", b"no-store")]})
        await send({"type": "http.response.body", "body": b"" if scope["method"] == "HEAD" else body})
