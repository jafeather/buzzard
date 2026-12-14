import asyncio
import json

import pytest
from fastapi.testclient import TestClient

from buzzard import storage
from buzzard.hub import ACTIONS, hub
from buzzard.mcp_server import ACTION_COVERAGE, mcp
from buzzard.server import app

HEADERS = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}


@pytest.fixture(scope="module")
def client():
    # The MCP session manager can only start once per process, so share one client.
    with TestClient(app) as c:
        yield c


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
