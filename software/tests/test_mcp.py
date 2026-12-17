import asyncio
import json

import pytest
from fastapi.testclient import TestClient

from buzzard import storage
from buzzard.hub import ACTIONS, hub
from buzzard.mcp_server import ACTION_COVERAGE, mcp
from buzzard.server import app

HEADERS = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}


def tool_names():
    return {t.name for t in asyncio.run(mcp.list_tools())}


def call(name, **args):
    return asyncio.run(mcp.call_tool(name, args))


def test_every_hub_action_is_exposed_over_mcp():
    # RULE: new features must be reachable by AI assistants. Add a tool + ACTION_COVERAGE entry.
    missing = set(ACTIONS) - set(ACTION_COVERAGE)
    assert not missing, f"hub actions with no MCP tool: {missing}"
    assert set(ACTION_COVERAGE.values()) <= tool_names()


def test_expected_tools_exist():
    assert {"get_status", "get_game_format", "list_games", "get_game", "save_game", "star_game",
            "delete_game", "load_game", "set_players", "adjust_score", "host_action",
            "press_button", "list_actions"} <= tool_names()


def test_create_load_and_play_through_mcp():
    game = {"title": "MCP Test", "categories": [{"name": "Colors", "clues": [
        {"value": 200, "clue": "Color of the sky", "response": "What is blue?"}]}]}
    call("save_game", game=game, load=True)
    assert hub.game.data["title"] == "MCP Test"
    call("set_players", names={"red": "Dad", "Y": "Emma"})
    assert hub.game.names["R"] == "Dad" and hub.game.names["Y"] == "Emma"
    call("host_action", action="select", category=0, clue=0)
    call("press_button", button="host")
    call("press_button", button="yellow")
    assert hub.game.phase == "answering" and hub.game.buzzer.winner == "Y"
    call("host_action", action="correct")
    assert hub.game.scores["Y"] == 200
    call("star_game", game_id="mcp-test")
    assert storage.list_all()[0]["id"] == "mcp-test"


def test_bad_game_is_rejected_with_reason():
    with pytest.raises(Exception, match="needs 'clue' and 'response'"):
        call("save_game", game={"title": "Bad", "categories": [{"name": "X", "clues": [{"value": 100}]}]})


def test_http_requires_pin(client):
    init = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
        "protocolVersion": "2025-06-18", "capabilities": {},
        "clientInfo": {"name": "test", "version": "1"}}}
    c = client
    if True:
        assert c.post("/mcp", json=init, headers=HEADERS).status_code == 401
        r = c.post("/mcp", json=init, headers={**HEADERS, "Authorization": "Bearer 123456"})
        assert r.status_code == 200, r.text
        assert "Buzzard" in json.dumps(r.json())


def test_pin_formats_and_no_oauth_challenge(client):
    init = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
        "protocolVersion": "2025-06-18", "capabilities": {},
        "clientInfo": {"name": "test", "version": "1"}}}
    c = client
    if True:
        for extra, url in [({"Authorization": "bearer 123456"}, "/mcp"),
                           ({"Authorization": "123456"}, "/mcp"),
                           ({"X-Buzzard-Pin": "123456"}, "/mcp"),
                           ({}, "/mcp?pin=123456"),
                           ({"Authorization": "Bearer 123456"}, "/mcp/")]:
            assert c.post(url, json=init, headers={**HEADERS, **extra}).status_code == 200, (extra, url)
        r = c.post("/mcp", json=init, headers={**HEADERS, "Authorization": "Bearer 000000"})
        assert r.status_code == 401 and "www-authenticate" not in r.headers
        # OAuth discovery probes must not look like an auth challenge
        assert c.get("/.well-known/oauth-protected-resource").status_code == 404
        assert c.get("/.well-known/oauth-authorization-server").status_code == 404


def test_pair_an_assistant_and_use_its_key(client):
    from buzzard import agents
    from buzzard.hub import PIN
    agents.limiter.reset()
    assert client.post("/api/agents/pair", json={"code": "000000" if PIN != "000000" else "111111",
                                                  "name": "x"}).status_code == 403
    r = client.post("/api/agents/pair", json={"code": PIN, "name": "Dad's laptop – Claude"})
    assert r.status_code == 200
    key, aid = r.json()["key"], r.json()["agent"]["id"]
    assert key.startswith("bz_") and key not in (client.get("/api/agents").text)
    init = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
            "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}}
    hdr = {"Accept": "application/json, text/event-stream"}
    assert client.post("/mcp", json=init, headers={**hdr, "Authorization": f"Bearer {key}"}).status_code == 200
    assert client.post(f"/mcp?key={key}", json=init, headers=hdr).status_code == 200
    assert client.post("/mcp", json=init, headers={**hdr, "Authorization": "Bearer bz_nope"}).status_code == 401
    call("list_ai_connections")
    listed = {a["id"]: a for a in client.get("/api/agents").json()}
    assert listed[aid]["name"] == "Dad's laptop – Claude" and listed[aid]["last_used"]
    assert client.delete(f"/api/agents/{aid}").status_code == 200
    assert client.post("/mcp", json=init, headers={**hdr, "Authorization": f"Bearer {key}"}).status_code == 401


def test_pairing_is_rate_limited(client):
    from buzzard import agents
    agents.limiter.reset()
    for _ in range(5):
        client.post("/api/agents/pair", json={"code": "x", "name": "x"})
    assert client.post("/api/agents/pair", json={"code": "x", "name": "x"}).status_code == 429
    agents.limiter.reset()


def test_pin_and_qr_only_for_the_tv(client):
    from fastapi.testclient import TestClient
    from buzzard.server import app
    assert client.get("/api/pin").status_code == 200           # the TV (local)
    svg = client.get("/api/connect-qr.svg?host=buzzard.local")
    assert svg.status_code == 200 and svg.text.lstrip().startswith("<svg")
    assert client.get("/api/connect-qr.svg?host=evil.com/x").status_code == 400
    other = TestClient(app, client=("192.168.1.50", 50000))    # a phone on the network (no lifespan)
    assert other.get("/api/pin").status_code == 403
    qr = other.get("/api/connect-qr.svg?host=buzzard.local")     # other screens: QR, no code
    assert qr.status_code == 200 and qr.text != svg.text
    from buzzard import server
    assert server.connect_url("h.example.com", True, False) == "https://h.example.com/connect"
    assert server.connect_url("buzzard.local", False, True).endswith(f"/connect#code={server.PIN}")
    assert other.get("/connect").status_code == 200


def test_host_qr_on_any_screen(client):
    from fastapi.testclient import TestClient
    from buzzard.server import app
    other = TestClient(app, client=("192.168.1.50", 50000))
    r = other.get("/api/host-qr.svg?host=buzzard.local")
    assert r.status_code == 200 and r.text.lstrip().startswith("<svg")
    assert other.get("/api/host-qr.svg?host=evil.com/x").status_code == 400
