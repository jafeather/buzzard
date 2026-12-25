"""portal.py: phones that join the hub's setup Wi-Fi are sent to the Wi-Fi settings."""
import asyncio

import pytest

from buzzard import portal
from buzzard.server import app

PHONE, OTHER = "10.42.0.50", "10.42.0.51"


def get(path, host, phone=PHONE, server=portal.HUB, method="GET"):
    """One request as uvicorn hands it over, with the address it arrived at."""
    out, sent = [], []

    async def receive():
        if sent:
            await asyncio.Event().wait()                 # the phone stays connected
        sent.append(True)
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(msg):
        out.append(msg)
    asyncio.run(app({"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method,
                     "scheme": "http", "path": path, "raw_path": path.encode(), "query_string": b"",
                     "root_path": "", "headers": [(b"host", host.encode())],
                     "client": (phone, 5000), "server": (server, 80)}, receive, send))
    headers = {k.decode(): v.decode() for k, v in out[0]["headers"]}
    return out[0]["status"], headers.get("location"), b"".join(m.get("body", b"") for m in out[1:])


@pytest.fixture(autouse=True)
def nobody_yet():
    portal.forget_phones()
    yield
    portal.forget_phones()


CHECKS = [("/hotspot-detect.html", "captive.apple.com"), ("/generate_204", "connectivitycheck.gstatic.com"),
          ("/connecttest.txt", "www.msftconnecttest.com")]


@pytest.mark.parametrize("path,host", CHECKS)
def test_a_phone_that_joins_is_sent_to_the_wifi_settings(path, host):
    assert get(path, host)[:2] == (302, "http://10.42.0.1/settings#wifi")


def test_iphone_may_stay_once_it_has_the_page(monkeypatch):
    apple, android = CHECKS[0], CHECKS[1]
    assert get("/settings", "10.42.0.1")[0] == 200
    status, _, body = get(*apple)
    assert status == 200 and b"<TITLE>Success</TITLE>" in body
    assert get(*apple, method="HEAD")[2] == b""
    assert get(*android)[0] == 302                       # Android would close the page
    assert get(*apple, phone=OTHER)[0] == 302            # someone else who just joined
    later = portal.time.monotonic() + portal.REMEMBER_S + 1
    monkeypatch.setattr(portal.time, "monotonic", lambda: later)
    assert get(*apple)[0] == 302


def test_a_failed_join_opens_the_page_again(client):
    from buzzard.server import hub
    get("/settings", "10.42.0.1")
    client.portal.call(hub._wifi_changed)
    assert get(*CHECKS[0])[0] == 302


def test_only_on_the_setup_wifi():
    for path, host in CHECKS:
        assert get(path, host, server="192.168.1.20")[0] == 403
    assert get("/api/action", "evil.example", method="POST")[0] == 403
