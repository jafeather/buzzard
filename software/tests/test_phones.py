"""access.py: with pair_to_host on, only paired phones host; other screens see what a TV shows."""
import json

import pytest
from fastapi.testclient import TestClient

from buzzard import access, agents, cloud, diag, storage
from buzzard.hub import PIN, hub
from buzzard.server import app
from test_mcp import call as call_tool

AWAY = {"x-forwarded-for": "10.0.0.5"}          # any other device: not the hub's own TV
SETTINGS = {"action": "settings", "volume": 40}


def call(name, **args):
    return json.loads(call_tool(name, **args).content[0].text)


def phone(**headers) -> TestClient:
    """A browser on another device, with its own cookies."""
    return TestClient(app, headers={**AWAY, **headers})


@pytest.fixture
def paired_only(client):
    agents.limiter.reset()
    hub.settings[access.SETTING] = True
    yield
    hub.settings[access.SETTING] = False
    for p in access.phones.list_all():
        access.phones.remove(p["id"])
    agents.limiter.reset()


def ws_state(c, **headers):
    with c.websocket_connect("/ws?page=host", headers={**AWAY, **headers}) as ws:
        return ws.receive_json()


def test_off_by_default(client):
    assert not hub.settings.get(access.SETTING)
    c = phone()
    assert c.post("/api/action", json=SETTINGS).status_code == 200
    assert c.get("/api/state").json().get("host", True) and "code=" not in c.get("/api/state").text
    assert c.get("/api/pin").status_code == 403


def test_every_address_needs_a_paired_phone(client, paired_only):
    """Also ones added later: whatever isn't listed in access.OPEN is refused."""
    c, tried = phone(), 0
    for r in app.routes:
        for method in getattr(r, "methods", None) or ():
            if r.path.startswith("/api/") and (method, r.path) not in access.OPEN:
                res = c.request(method, r.path.replace("{", "").replace("}", ""))
                assert res.status_code == 401 and "pair this phone" in res.json()["detail"], (method, r.path)
                tried += 1
    assert tried > 50
    for page in ("/", "/host", "/settings", "/connect", "/static/shared.js"):
        assert c.get(page).status_code == 200
    assert c.get("/.well-known/oauth-protected-resource").status_code == 404


def test_pair_a_browser_with_the_tvs_code(client, paired_only):
    c = phone(**{"user-agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 26_0 like Mac OS X)"})
    assert c.post("/api/phones/pair", json={"code": "nope"}).status_code == 403
    assert c.post("/api/phones/pair", json={"code": "ñ"}).status_code == 403
    r = c.post("/api/phones/pair", json={"code": PIN})
    assert r.status_code == 200 and "key" not in r.json() and r.json()["phone"]["name"] == "iPhone"
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie and "secure" not in cookie
    assert c.post("/api/action", json=SETTINGS).status_code == 200
    assert c.get("/api/pin").json() == {"pin": PIN}                 # to add another phone
    assert access.COOKIE in c.get("/host").headers["set-cookie"]    # renewed
    listed = c.get("/api/phones").json()
    assert listed["on"] and [p["id"] for p in listed["phones"]] == [listed["you"]]
    key = c.cookies[access.COOKIE]
    assert key not in (storage.data_dir() / "phones.json").read_text() and key not in c.get("/api/phones").text
    assert ws_state(phone(), cookie=f"{access.COOKIE}={key}").get("host", True)
    assert c.delete(f"/api/phones/{listed['you']}").status_code == 200
    assert c.post("/api/action", json=SETTINGS).status_code == 401
    assert ws_state(phone(), cookie=f"{access.COOKIE}={key}")["host"] is False


def test_https_cookies_stay_on_https(client, paired_only):
    r = phone(**{"x-forwarded-proto": "https"}).post("/api/phones/pair", json={"code": PIN})
    assert "secure" in r.headers["set-cookie"].lower()


def test_the_app_keeps_its_own_key(client, paired_only):
    r = phone().post("/api/phones/pair", json={"code": PIN, "name": "Dad's iPad", "app": True})
    auth = {"authorization": f"Bearer {r.json()['key']}"}
    assert "set-cookie" not in r.headers
    assert phone(**auth).post("/api/action", json=SETTINGS).status_code == 200
    assert ws_state(phone(), **auth).get("host", True)
    assert phone(authorization="Bearer bh_nope").post("/api/action", json=SETTINGS).status_code == 401


def test_the_two_kinds_of_key_dont_mix(client, paired_only, ai_key):
    assert phone(authorization=f"Bearer {ai_key}").post("/api/action", json=SETTINGS).status_code == 401
    _, key = access.phones.pair("x")
    assert client.post("/mcp", json={}, headers={"authorization": f"Bearer {key}"}).status_code == 401


def test_guesses_are_limited(client, paired_only):
    c = phone()
    for _ in range(5):
        c.post("/api/phones/pair", json={"code": "x"})
    assert c.post("/api/phones/pair", json={"code": PIN}).status_code == 429
    assert c.post("/api/agents/pair", json={"code": PIN}).status_code == 429        # the same tries


def test_turning_it_on_pairs_the_phone_that_does(client, paired_only):
    hub.settings[access.SETTING] = False
    c, app_ = phone(), phone()
    assert c.post("/api/action", json={"action": "settings", "pair_to_host": True}).status_code == 400   # would lock it out
    assert c.post("/api/phones/only", json={"on": True}).status_code == 200
    assert hub.settings[access.SETTING] and storage.load_settings()[access.SETTING]
    assert c.post("/api/action", json=SETTINGS).status_code == 200
    assert phone().post("/api/phones/only", json={"on": False}).status_code == 401
    assert c.post("/api/phones/only", json={"on": True}).status_code == 200
    assert len(access.phones.list_all()) == 1                       # not paired twice
    assert c.post("/api/phones/only", json={"on": False}).json() == {"on": False}
    assert app_.post("/api/phones/only", json={"on": True, "app": True}).json()["key"].startswith("bh_")


def test_mcp(client, paired_only):
    phone().post("/api/phones/pair", json={"code": PIN, "name": "Old tablet"})
    out = call("paired_phones")
    assert out["pair_to_host"] and [p["name"] for p in out["phones"]] == ["Old tablet"]
    call("paired_phones", action="remove", phone_id=out["phones"][0]["id"])
    assert call("paired_phones")["phones"] == []
    assert call("update_settings", pair_to_host=False)["pair_to_host"] is False


def test_the_code_is_only_in_the_tvs_qr(client, paired_only, monkeypatch):
    from buzzard import server
    monkeypatch.setattr(server, "_qr_svg", lambda text: text.encode())
    url = "/api/host-qr.svg?host=buzzard.local"
    assert client.get(url).text == f"http://buzzard.local/host#code={PIN}"
    assert phone().get(url).text == "http://buzzard.local/host"
    hub.settings[access.SETTING] = False
    assert client.get(url).text == "http://buzzard.local/host"


def test_wifi_can_be_set_up_before_pairing(client, paired_only, monkeypatch):
    """A new hub has no Wi-Fi, and may have no TV to show a code."""
    c = phone()
    assert c.get("/api/wifi").status_code == 401
    monkeypatch.setattr(diag, "network", lambda: {"host": "buzzard.local", "ip": None, "hotspot": {"ssid": "BuzzardSetup"}, "https": None})
    assert c.get("/api/wifi").status_code == 200
    assert c.delete("/api/wifi/Home").status_code == 401
    assert c.post("/api/action", json=SETTINGS).status_code == 401


def test_other_screens_dont_see_answers_or_birthdays(client, paired_only):
    storage.save_birthday("Zebulon", "03-14")
    try:
        c = phone()
        def both():
            return client.get("/api/state").json(), c.get("/api/state").json()
        def do(action, **kw):
            assert client.post("/api/action", json={"action": action, **kw}).status_code == 200, action
        board = next(g["id"] for g in storage.list_all(include_archived=True) if g["game_type"] == "jeopardy")
        do("load", game_id=board)
        full, shown = both()
        assert full["birthdays"] and full["games"]
        assert not shown["birthdays"] and not shown["games"] and "Zebulon" not in json.dumps(shown)
        assert set(full) | {"host"} == set(shown)
        final = full["game"]["final"]
        if final:
            assert final["response"] not in json.dumps(shown) and final["clue"] not in json.dumps(shown)
        do("start")
        dds = hub.game.daily_doubles
        cat, row = next((c_, r_) for c_ in range(6) for r_ in range(5) if (c_, r_) not in dds)
        do("select", category=cat, clue=row)
        full, shown = both()
        assert full["game"]["clue"]["response"] and shown["game"]["clue"]["response"] == ""
        assert shown["game"]["clue"]["clue"] == full["game"]["clue"]["clue"] and "note" not in shown["game"]["clue"]
        do("reveal")
        full, shown = both()
        assert shown["game"]["clue"]["response"] == full["game"]["clue"]["response"]
        ladder = next(g["id"] for g in storage.list_all(include_archived=True) if g["game_type"] == "ladder")
        do("load", game_id=ladder); do("join", player="red"); do("start")
        full, shown = both()
        assert full["game"]["ladder"]["correct"] and shown["game"]["ladder"]["correct"] is None
        assert "note" not in shown["game"]["ladder"] and "sources" not in shown["game"]["ladder"]
        hub.game.phase, hub.game.outcome = "result", "right"
        full, shown = both()
        assert shown["game"]["ladder"]["correct"] == full["game"]["ladder"]["correct"]
        do("load", game_id=board)
    finally:
        storage.save_birthday("Zebulon", "")


def test_the_enrollment_token_is_sent_until_the_relay_knows_the_hub(monkeypatch):
    monkeypatch.setenv("BUZZARD_RELAY_URL", "https://relay.example")
    monkeypatch.setenv("BUZZARD_RELAY_ENROLL", "secret")
    link = cloud.CloudLink(None)
    sent = lambda: "X-Buzzard-Enroll" in link._headers("GET", "/hub/connect")
    cloud._set_enrolled(None)
    assert sent()
    cloud._set_enrolled(cloud._public_key())
    assert not sent()
    monkeypatch.setenv("BUZZARD_RELAY_URL", "https://other.example")        # another relay doesn't know it
    assert sent()
    cloud._set_enrolled(None)
