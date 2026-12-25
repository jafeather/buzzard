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


def test_http_requires_pin(client, ai_key):
    init = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
        "protocolVersion": "2025-06-18", "capabilities": {},
        "clientInfo": {"name": "test", "version": "1"}}}
    c = client
    if True:
        assert c.post("/mcp", json=init, headers=HEADERS).status_code == 401
        r = c.post("/mcp", json=init, headers={**HEADERS, "Authorization": f"Bearer {ai_key}"})
        assert r.status_code == 200, r.text
        assert "Buzzard" in json.dumps(r.json())


def test_key_formats_and_no_oauth_challenge(client, ai_key):
    init = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
        "protocolVersion": "2025-06-18", "capabilities": {},
        "clientInfo": {"name": "test", "version": "1"}}}
    c = client
    if True:
        for extra, url in [({"Authorization": f"bearer {ai_key}"}, "/mcp"),
                           ({"Authorization": ai_key}, "/mcp"),
                           ({"X-Buzzard-Pin": ai_key}, "/mcp"),
                           ({"Authorization": f"Bearer {ai_key}"}, "/mcp/")]:
            assert c.post(url, json=init, headers={**HEADERS, **extra}).status_code == 200, (extra, url)
        # The TV's code only pairs, and nothing in the address counts.
        for extra, url in [({"Authorization": "Bearer 123456"}, "/mcp"), ({"X-Buzzard-Pin": "123456"}, "/mcp"),
                           ({}, "/mcp?pin=123456"), ({}, f"/mcp?key={ai_key}")]:
            assert c.post(url, json=init, headers={**HEADERS, **extra}).status_code == 401, (extra, url)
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
    assert server.page_url("connect", "h.example.com", True, False) == "https://h.example.com/connect"
    assert server.page_url("connect", "buzzard.local", False, True).endswith(f"/connect#code={server.PIN}")
    assert other.get("/connect").status_code == 200


def test_host_qr_on_any_screen(client):
    from fastapi.testclient import TestClient
    from buzzard.server import app
    other = TestClient(app, client=("192.168.1.50", 50000))
    r = other.get("/api/host-qr.svg?host=buzzard.local")
    assert r.status_code == 200 and r.text.lstrip().startswith("<svg")
    assert other.get("/api/host-qr.svg?host=evil.com/x").status_code == 400


def _cloud_post(client, body, secret=None, name="Tester"):
    import base64
    from buzzard import cloud
    return client.post("/mcp", json=body, headers={
        "accept": "application/json, text/event-stream", "content-type": "application/json",
        "x-buzzard-cloud": secret or cloud.INTERNAL_SECRET, "x-buzzard-link": "link-1",
        "x-buzzard-link-name": base64.urlsafe_b64encode(name.encode()).decode()})


def test_cloud_callers_get_a_limited_tool_set(client):
    """Requests from the relay (cloud.py) only see and use the cloud tools."""
    from buzzard import mcp_server
    from buzzard.hub import hub
    r = _cloud_post(client, {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}})
    names = {t["name"] for t in r.json()["result"]["tools"]}
    assert names == mcp_server.CLOUD_TOOLS, names ^ mcp_server.CLOUD_TOOLS
    r = _cloud_post(client, {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                             "params": {"name": "add_wifi", "arguments": {"ssid": "x", "password": "y"}}})
    assert r.json()["result"]["isError"] and "isn't available to cloud" in r.text
    hub.settings["cloud_can_host"] = True
    try:
        r = _cloud_post(client, {"jsonrpc": "2.0", "id": 3, "method": "tools/list", "params": {}})
        assert "host_action" in {t["name"] for t in r.json()["result"]["tools"]}
    finally:
        hub.settings["cloud_can_host"] = False
    assert _cloud_post(client, {"jsonrpc": "2.0", "id": 4, "method": "tools/list"}, secret="guess").status_code == 401
    hub.settings["cloud_on"] = False
    try:
        assert _cloud_post(client, {"jsonrpc": "2.0", "id": 5, "method": "tools/list"}).status_code == 403
    finally:
        hub.settings.pop("cloud_on")


def test_cloud_save_only_loads_when_hosting_is_allowed(client):
    from buzzard import storage
    from buzzard.hub import hub
    game = {"title": "Cloud Load", "categories": [{"name": "A", "clues": [{"value": 100, "clue": "c", "response": "r"}]}]}

    def save():
        r = _cloud_post(client, {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {
            "name": "save_game", "arguments": {"game": game, "game_id": "cloud-load", "overwrite": True, "load": True}}})
        assert not r.json()["result"].get("isError"), r.text
        return json.loads(r.json()["result"]["content"][0]["text"])

    before, on_tv = hub.game, hub.game.game_id
    hub.settings["cloud_can_host"] = False
    out = save()
    assert out["loaded"] is False and "settings page" in out["not_loaded"]
    assert hub.game is before and storage.load("cloud-load")["title"] == "Cloud Load"      # saved all the same
    hub.settings["cloud_can_host"] = True
    try:
        assert save()["loaded"] is True and hub.game.game_id == "cloud-load"
    finally:
        hub.settings["cloud_can_host"] = False
        client.post("/api/action", json={"action": "load", "game_id": on_tv})


def test_cloud_saved_games_are_marked(client):
    from buzzard import storage
    game = {"title": "Cloud Marked", "made_by": "spoofed", "categories": [{"name": "A", "clues": [
        {"value": 100, "clue": "c", "response": "r"}]}]}
    r = _cloud_post(client, {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                             "params": {"name": "save_game", "arguments": {"game": game, "overwrite": True,
                                                                           "game_id": "cloud-marked"}}},
                    name="Mom's ChatGPT")
    assert not r.json()["result"].get("isError"), r.text
    g = next(x for x in storage.list_all() if x["id"] == "cloud-marked")
    assert g["made_by"] == "Mom's ChatGPT (cloud)"


def test_docs_mark_the_cloud_tools():
    """docs/mcp.md marks cloud tools (☁) and cloud-hosting tools (☁·) exactly as the hub allows them."""
    import pathlib
    import re
    from buzzard import mcp_server
    doc = (pathlib.Path(__file__).parents[2] / "docs" / "mcp.md").read_text()
    assert set(re.findall(r"^\| `(\w+)` ☁ \|", doc, re.M)) == mcp_server.CLOUD_TOOLS
    assert set(re.findall(r"^\| `(\w+)` ☁· \|", doc, re.M)) == mcp_server.CLOUD_HOST_TOOLS


def test_documented_tools_exist():
    """Every tool named in docs/mcp.md's tables is a real MCP tool (and vice versa)."""
    import asyncio
    import pathlib
    import re
    from buzzard.mcp_server import mcp
    doc = (pathlib.Path(__file__).parents[2] / "docs" / "mcp.md").read_text()
    documented = set(re.findall(r"^\| `(\w+)`[ ☁·]* \|", doc, re.M))
    real = {t.name for t in asyncio.run(mcp.list_tools())}
    assert documented == real, (documented - real, real - documented)


def test_desktop_extension_package(client):
    """The Connect page's one-click Claude Desktop extension: only for a paired key, prefilled."""
    import io
    import json as _json
    import zipfile
    from buzzard import agents
    assert client.post("/api/connect/buzzard.mcpb", json={"key": "bz_nope"}).status_code == 401
    _, key = agents.pair("Desk test")
    r = client.post("/api/connect/buzzard.mcpb", json={"key": key, "url": "http://192.168.1.20"})
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    z = zipfile.ZipFile(io.BytesIO(r.content))
    assert {"manifest.json", "server/index.js", "icon.png"} <= set(z.namelist())
    m = _json.loads(z.read("manifest.json"))
    assert m["user_config"]["hub_url"]["default"] == "http://192.168.1.20"
    assert m["user_config"]["key"]["default"] == key and m["user_config"]["key"]["sensitive"]
    assert client.post("/api/connect/buzzard.mcpb", json={"key": key, "url": "javascript:x"}).status_code == 400


def test_desktop_extension_bridge_speaks_mcp():
    """The extension's Node bridge turns stdio MCP into requests to the hub (here: a closed port)."""
    import json as _json
    import pathlib
    import shutil
    import subprocess
    if not shutil.which("node"):
        pytest.skip("node not installed")
    script = pathlib.Path(__file__).parents[1] / "buzzard" / "extension" / "server.js"
    out = subprocess.run(["node", str(script)], input='{"jsonrpc":"2.0","id":7,"method":"tools/list"}\n',
                         capture_output=True, text=True, timeout=30,
                         env={"BUZZARD_URL": "http://127.0.0.1:9", "BUZZARD_KEY": "x", "PATH": "/usr/bin:/bin:/usr/local/bin"})
    msg = _json.loads(out.stdout.strip().splitlines()[0])
    assert msg["id"] == 7 and "Can't reach the Buzzard hub" in msg["error"]["message"]


def test_read_only_tools_are_marked():
    """ChatGPT asks to approve every tool without readOnlyHint, so reading tools carry it."""
    import asyncio
    from buzzard import mcp_server
    tools = {t.name: t for t in asyncio.run(mcp_server.mcp.list_tools())}
    ro = {n for n, t in tools.items() if t.annotations and t.annotations.read_only_hint}
    assert ro == mcp_server.READ_ONLY
    assert not ro & {"save_game", "set_players", "host_action", "add_wifi", "delete_game", "update_settings"}


def test_cloud_relay_passes_modern_mcp_headers(client):
    """ChatGPT speaks MCP 2026-07-28: its requests carry Mcp-Method/Mcp-Name headers, and the
    server refuses them (400) if the hub's relay link drops those headers."""
    import json
    from buzzard import cloud
    from buzzard.mcp_server import mcp_asgi

    class WS:
        sent: list = []

        async def send(self, text):
            self.sent.append(json.loads(text))

    meta = {"io.modelcontextprotocol/protocolVersion": "2026-07-28",
            "io.modelcontextprotocol/clientInfo": {"name": "test", "version": "1"},
            "io.modelcontextprotocol/clientCapabilities": {}}
    link, ws = cloud.CloudLink(mcp_asgi), WS()
    for i, (method, params, name) in enumerate([
            ("server/discover", {}, None), ("tools/list", {}, None),
            ("tools/call", {"name": "list_games", "arguments": {}}, "list_games")]):
        headers = {"content-type": "application/json", "accept": "application/json, text/event-stream",
                   "mcp-protocol-version": "2026-07-28", "mcp-method": method}
        if name:
            headers["mcp-name"] = name
        body = json.dumps({"jsonrpc": "2.0", "id": i, "method": method, "params": {**params, "_meta": meta}})
        client.portal.call(link._rpc, ws, {"t": "rpc", "id": i, "link": {"id": "link-1", "name": "T"},
                                           "headers": headers, "body": body})
        r = ws.sent[-1]
        assert r["status"] == 200, r
        assert "result" in json.loads(r["body"]), r["body"]
    assert not cloud._forwarded("authorization") and cloud._forwarded("Mcp-Param-Region")
