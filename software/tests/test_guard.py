"""guard.py: other websites, addresses that aren't the hub's, huge requests, and keys in the logs."""
import io
import logging

import pytest
from starlette.websockets import WebSocketDisconnect

from buzzard import diag, guard

SETTINGS = {"action": "settings", "volume": 40}


def post(client, **headers):
    return client.post("/api/action", json=SETTINGS, headers=headers).status_code


def test_changes_from_other_websites_are_refused(client):
    assert post(client) == 200                                                  # the apps: no Origin
    assert post(client, host="buzzard.local", origin="http://buzzard.local") == 200
    assert post(client, host="192.168.1.20:8000", origin="http://192.168.1.20:8000") == 200
    assert post(client, host="[fd00::5]:8000", origin="http://[fd00::5]:8000") == 200
    for origin in ("https://evil.example", "null", "", "http://buzzard.local.evil.example"):
        assert post(client, host="buzzard.local", origin=origin) == 403, origin
    # Nothing in the request at all, so a browser doesn't ask the hub first.
    assert client.post("/api/make/cancel", headers={"origin": "https://evil.example"}).status_code == 403
    assert client.get("/host", headers={"origin": "https://evil.example"}).status_code == 200


def test_live_state_is_only_for_the_hubs_own_pages(client):
    with client.websocket_connect("/ws?page=host") as ws:                       # the apps
        assert "game" in ws.receive_json()
    with client.websocket_connect("/ws", headers={"host": "buzzard.local", "origin": "http://buzzard.local"}) as ws:
        assert "game" in ws.receive_json()
    for h in ({"origin": "https://evil.example"}, {"host": "evil.example", "origin": "http://evil.example"}):
        with pytest.raises(WebSocketDisconnect), client.websocket_connect("/ws", headers=h) as ws:
            ws.receive_json()


def test_only_the_hubs_own_addresses(client, tmp_path, monkeypatch):
    """A website can point its own name at the hub's address; then its Origin and Host agree."""
    assert client.get("/api/state", headers={"host": "evil.example"}).status_code == 403
    for ok in ("buzzard", "localhost:8000", "BUZZARD.local.", "buzzard.lan", "10.42.0.1", "[::1]:8000",
               "buzzard.tail1234.ts.net"):
        assert guard.own_address(ok), ok
    for bad in ("", "evil.example", "buzzard.local.evil.example", "192.168.1.20.evil.example", "s1.hubs.example.com"):
        assert not guard.own_address(bad), bad
    info = tmp_path / "device.json"
    info.write_text('{"id": "abc", "fqdn": "s1.hubs.example.com"}')
    monkeypatch.setattr(diag, "DEVICE_INFO", info)
    monkeypatch.setenv("BUZZARD_HOSTS", "buzzard.fritz.box, ")
    assert guard.own_address("s1.hubs.example.com:443") and guard.own_address("buzzard.fritz.box")


def test_mcp_needs_a_key_not_an_origin(client, ai_key):
    """Desktop AI apps may send an Origin of their own; the key is what protects /mcp."""
    r = client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, headers={
        "accept": "application/json, text/event-stream", "origin": "vscode-file://vscode-app",
        "authorization": f"Bearer {ai_key}"})
    assert r.status_code == 200


def test_huge_requests_are_refused(client):
    big = b"x" * (guard.MAX_BODY + 1)
    assert client.post("/api/action", content=big).status_code == 413
    chunks = (big[i:i + 1_000_000] for i in range(0, len(big), 1_000_000))      # doesn't say its size
    assert client.post("/api/action", content=chunks).status_code == 413


def test_huge_pictures_are_refused():
    from PIL import Image
    from buzzard import avatars
    b = io.BytesIO()
    Image.new("1", (10_000, 5_001)).save(b, "PNG")
    with pytest.raises(ValueError, match="megapixels"):
        avatars.process_image(b.getvalue())


def test_keys_stay_out_of_the_access_log():
    r = logging.LogRecord("uvicorn.access", logging.INFO, "", 0, '%s - "%s %s HTTP/%s" %d',
                          ("10.0.0.9:5", "POST", "/mcp?a=1&key=bz_secret&pin=123456", "1.1", 401), None)
    assert guard.HideKeys().filter(r)
    line = r.getMessage()
    assert "secret" not in line and "123456" not in line and "a=1" in line and line.endswith("401")
