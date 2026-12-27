"""End-to-end test: local relay (wrangler dev) + simulator hub + a scripted OAuth/MCP client
doing what claude.ai does. Run from the repo root:

    (cd cloud/relay && npm run dev) &          # relay on :8787 (ENROLL_TOKEN from .dev.vars)
    python3 cloud/relay/test/e2e.py

It starts its own simulator hub on :8766 with a fresh data folder.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import secrets
import subprocess
import sys
import tempfile
import time
from html import unescape
from urllib.parse import parse_qs, urlencode, urlparse

import httpx

RELAY = os.environ.get("RELAY", "http://localhost:8787")
HUB = "http://127.0.0.1:8766"
ENROLL = os.environ.get("ENROLL", "dev-enroll-token-change-me")
REDIRECT = "http://localhost:9999/callback"
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
H = {"accept": "application/json, text/event-stream", "content-type": "application/json"}
ok = lambda msg: print("  ✓", msg)


def start_hub(data: str, port: int = 8766) -> subprocess.Popen:
    env = {**os.environ, "BUZZARD_SIM": "1", "BUZZARD_DATA": data, "BUZZARD_RELAY_URL": RELAY,
           "BUZZARD_RELAY_ENROLL": ENROLL, "BUZZARD_CLOUD_CONFIG": "/nonexistent", "BUZZARD_RING": "0"}
    p = subprocess.Popen([sys.executable, "-m", "uvicorn", "buzzard.server:app", "--port", str(port)],
                         cwd=os.path.join(ROOT, "software"), env=env,
                         stdout=open(os.path.join(data, "hub.log"), "a"), stderr=subprocess.STDOUT)
    for _ in range(60):
        try:
            if httpx.get(f"http://127.0.0.1:{port}/api/cloud?links=false").json()["status"].get("connected"):
                return p
        except (httpx.HTTPError, KeyError, ValueError):
            pass
        time.sleep(0.5)
    print(open(os.path.join(data, "hub.log")).read()[-3000:])
    raise SystemExit("hub never connected to the relay")


def oauth_token(code, name: str) -> str:
    """Register like an MCP client, sign in with the link code, swap the code for tokens."""
    # Each run looks like a new visitor, so earlier runs' wrong tries don't lock it out (locally
    # wrangler passes this header through; in production Cloudflare sets it).
    c = httpx.Client(follow_redirects=False, headers={"cf-connecting-ip": f"198.51.100.{secrets.randbelow(250) + 1}"})
    meta = c.get(f"{RELAY}/.well-known/oauth-authorization-server").json()
    reg = c.post(meta["registration_endpoint"], json={
        "client_name": "E2E Test Assistant", "redirect_uris": [REDIRECT],
        "token_endpoint_auth_method": "none", "grant_types": ["authorization_code", "refresh_token"]}).json()
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    q = {"response_type": "code", "client_id": reg["client_id"], "redirect_uri": REDIRECT, "state": "s1",
         "code_challenge": challenge, "code_challenge_method": "S256", "scope": "buzzard",
         "resource": f"{RELAY}/mcp"}
    auth_url = f"{meta['authorization_endpoint']}?{urlencode(q)}"
    page = c.get(auth_url)
    assert page.status_code == 200, page.text[:300]
    assert "E2E Test Assistant" in page.text and "frame-ancestors 'none'" in page.headers["content-security-policy"]
    handle = unescape(re.search(r'name="handle" value="([^"]+)"', page.text).group(1))
    # The consent cookie is __Host- (Secure): browsers send it to localhost, httpx doesn't. Do it by hand.
    cookie = "; ".join(v.split(";", 1)[0] for k, v in page.headers.multi_items() if k == "set-cookie")
    c.headers["cookie"] = cookie

    bad = c.post(auth_url, data={"handle": handle, "code": "WRONG-CODE", "name": name, "decision": "approve"})
    text = unescape(bad.text)
    assert bad.status_code == 400 and ("isn't valid" in text or "Too many tries" in text), text[-600:]
    ok("wrong code refused on the sign-in page")

    codes = code if isinstance(code, list) else [code.lower().replace("-", " ")]
    done = c.post(auth_url, data={"handle": handle, "code": codes, "name": name, "decision": "approve"})
    assert done.status_code == 302, (done.status_code, done.text[:400])
    back = parse_qs(urlparse(done.headers["location"]).query)
    assert back["state"] == ["s1"] and "code" in back, back
    ok("link code accepted (any case/spacing), redirected back with an auth code")
    tok = c.post(meta["token_endpoint"], data={
        "grant_type": "authorization_code", "code": back["code"][0], "redirect_uri": REDIRECT,
        "client_id": reg["client_id"], "code_verifier": verifier, "resource": f"{RELAY}/mcp"}).json()
    assert "access_token" in tok and "refresh_token" in tok, tok
    ok("tokens issued (access + refresh)")

    again = c.post(auth_url, data={"handle": handle, "code": codes, "name": name, "decision": "approve"})
    assert again.status_code == 400
    ok("the same sign-in page / code can't be used twice")
    return tok["access_token"]


def mcp(token: str, method: str, params: dict | None = None, rid: int = 1) -> dict:
    r = httpx.post(f"{RELAY}/mcp", headers={**H, "authorization": f"Bearer {token}"}, timeout=40,
                   json={"jsonrpc": "2.0", "id": rid, "method": method, "params": params or {}})
    assert r.status_code == 200, (r.status_code, r.text[:300])
    return r.json()


def call(token: str, name: str, args: dict | None = None) -> dict:
    return mcp(token, "tools/call", {"name": name, "arguments": args or {}})


def _noisy_png() -> bytes:
    """A photo-sized PNG that doesn't compress (random noise), ~1.5 MB."""
    import io
    from PIL import Image
    img = Image.frombytes("RGB", (720, 720), os.urandom(720 * 720 * 3))
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


class Sink:
    """Stands in for the homelab ingest service (docs/fleet-metrics.md): records what the relay sends."""

    def __init__(self, port: int = 8799) -> None:
        import http.server
        import threading
        self.items: list[dict] = []
        self.headers: list[dict] = []
        self.fail = False
        sink = self

        class H(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers.get("content-length", 0)))
                if sink.fail:
                    self.send_response(503); self.end_headers(); return
                sink.headers.append({k.lower(): v for k, v in self.headers.items()})
                sink.items.extend(json.loads(body)["items"])
                self.send_response(200); self.end_headers(); self.wfile.write(b'{"stored":1}')

            def log_message(self, *a):
                pass

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", port), H)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def wait(self, pred, what: str, timeout: float = 20) -> dict:
        end = time.time() + timeout
        while time.time() < end:
            for it in list(self.items):
                if pred(it):
                    return it
            time.sleep(0.3)
        raise AssertionError(f"ingest never got {what}; got {[(i['kind'], i['data'].get('reason')) for i in self.items]}")


def check_stats(sink: Sink) -> None:
    """The hub's health heartbeat reaches the ingest, stamped by the relay, with no game content."""
    hub_id = httpx.get(f"{HUB}/api/cloud?links=false").json()["status"]["hub_id"]
    sink.wait(lambda i: i["kind"] == "hub_connected" and i["hub_id"] == hub_id, "hub_connected")
    hb = sink.wait(lambda i: i["kind"] == "metrics" and i["hub_id"] == hub_id, "a heartbeat")
    d = hb["data"]
    assert hb["v"] == 1 and len(hb["id"]) >= 32 and hb["received_at"].endswith("Z"), hb
    assert set(d) <= {"seq", "sent_at", "reason", "stats_gen", "hub", "system", "app", "counters", "last_game", "events",
                      "audio_jobs", "audio_deliveries", "audio_queue", "audio_dropped"}, d
    assert d["reason"] == "boot" and d["hub"]["sim"] is True and "games_started" in d["counters"], d
    assert {e["kind"] for e in d["events"]} >= {"boot"}, d["events"]
    h = sink.headers[-1]
    assert h["cf-access-client-id"] == "dev-client-id" and h["cf-access-client-secret"] == "dev-client-secret", h
    text = json.dumps(sink.items)
    assert "sunny day" not in text and "Jason" not in text and "127.0.0.1" not in text
    ok("health heartbeat forwarded to the ingest: stamped hub id, service token, no game content")


def main() -> None:
    print("relay:", httpx.get(f"{RELAY}/health").json())
    sink = Sink()
    r = httpx.post(f"{RELAY}/mcp", headers=H, json={})
    assert r.status_code == 401 and "resource_metadata" in r.headers["www-authenticate"]
    ok("no token: 401 with the OAuth discovery pointer")

    data = tempfile.mkdtemp(prefix="bz-e2e-")
    hub = start_hub(data)
    try:
        ok("simulator hub connected to the relay (enrolled with its own key)")
        check_stats(sink)
        code = httpx.post(f"{HUB}/api/cloud/link-code").json()["code"]
        assert re.fullmatch(r"[A-Z2-9]{4}-[A-Z2-9]{4}", code), code
        ok(f"host page got link code {code}")
        token = oauth_token(code, "Jason's Claude")

        init = mcp(token, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                         "clientInfo": {"name": "e2e", "version": "1"}})
        assert init["result"]["serverInfo"]["name"] == "Buzzard"
        ok("MCP initialize answered by the hub through the relay")
        names = {t["name"] for t in mcp(token, "tools/list")["result"]["tools"]}
        assert "save_game" in names and "get_status" in names
        assert not names & {"add_wifi", "host_action", "delete_game", "cloud_assistants", "test_ring"}, names
        ok(f"cloud sees {len(names)} tools; Wi-Fi, hosting, admin hidden")

        game = {"title": "Cloud Test", "categories": [{"name": "Look Up", "clues": [
            {"value": 200, "clue": "It's blue on a sunny day", "response": "What is the sky?"}]}],
            "made_by": "someone else"}
        res = call(token, "save_game", {"game": game})
        assert not res["result"].get("isError"), res
        games = {g["id"]: g for g in httpx.get(f"{HUB}/api/state").json()["games"]}
        assert games["cloud-test"]["made_by"] == "Jason's Claude (cloud)", games["cloud-test"]
        ok("save_game works; game marked made by \"Jason's Claude (cloud)\"")

        # A big picture through the relay (base64 ~2 MB): the size limits on both ends allow it.
        httpx.post(f"{HUB}/api/action", json={"action": "name", "player": "red", "name": "Dad"})
        noise = base64.b64encode(_noisy_png()).decode()
        assert len(noise) > 1_500_000
        res = call(token, "set_player_avatar", {"player": "red", "image_base64": noise})
        assert not res["result"].get("isError"), json.dumps(res)[:300]
        red = next(p for p in httpx.get(f"{HUB}/api/state").json()["game"]["players"] if p["id"] == "R")
        assert red["avatar"] and httpx.get(HUB + red["avatar"]).headers["content-type"] == "image/webp"
        ok(f"set_player_avatar with a {len(noise) // 1024} KB picture through the relay")

        blocked = call(token, "host_action", {"action": "start"})
        assert blocked["result"]["isError"] and "isn't available to cloud" in json.dumps(blocked)
        ok("host_action refused for cloud (hosting off by default)")
        httpx.post(f"{HUB}/api/action", json={"action": "settings", "cloud_can_host": True})
        assert not call(token, "host_action", {"action": "start"})["result"].get("isError")
        ok("…and allowed once the host turns on 'cloud can run games'")
        httpx.post(f"{HUB}/api/action", json={"action": "settings", "cloud_can_host": False})

        links = httpx.get(f"{HUB}/api/cloud").json()["links"]
        assert len(links) == 1 and links[0]["name"] == "Jason's Claude" and links[0]["last_used"]
        ok("host page lists the linked assistant with last use")

        # Someone without the enrollment token can't register a hub.
        from buzzard import cloud as hubcloud
        os.environ["BUZZARD_DATA"] = tempfile.mkdtemp()
        os.environ["BUZZARD_RELAY_URL"], os.environ["BUZZARD_RELAY_ENROLL"] = RELAY, ""
        hdr = hubcloud.CloudLink.__new__(hubcloud.CloudLink)._headers("GET", "/hub/api/status")
        r = httpx.get(f"{RELAY}/hub/api/status", headers=hdr)
        assert r.status_code == 403, r.text
        ok("a stranger's hub without the enrollment token is refused")

        out = httpx.delete(f"{HUB}/api/cloud/links/{links[0]['id']}").json()
        assert out["revoked"] == 1, out
        res = httpx.post(f"{RELAY}/mcp", headers={**H, "authorization": f"Bearer {token}"},
                         json={"jsonrpc": "2.0", "id": 9, "method": "tools/list", "params": {}})
        assert res.status_code == 401 or "removed" in res.text, res.text[:300]
        ok(f"removed on the host page: the token stops working ({res.status_code})")

        # One assistant, two hubs (home + grandma's): one sign-in with both codes.
        data2 = tempfile.mkdtemp(prefix="bz-e2e-2-")
        hub2 = start_hub(data2, 8767)
        H2 = "http://127.0.0.1:8767"
        httpx.post(f"{HUB}/api/action", json={"action": "settings", "hub_name": "Home"})
        httpx.post(f"{H2}/api/action", json={"action": "settings", "hub_name": "Grandma's"})
        c1 = httpx.post(f"{HUB}/api/cloud/link-code").json()["code"]
        c2 = httpx.post(f"{H2}/api/cloud/link-code").json()["code"]
        token2 = oauth_token([c1, c2], "Family Claude")
        tools = {t["name"] for t in mcp(token2, "tools/list")["result"]["tools"]}
        assert "choose_hub" in tools
        lst = call(token2, "choose_hub")["result"]["structuredContent"]
        assert [h["label"] for h in lst["hubs"]] == ["Home", "Grandma's"] and lst["current"]["label"] == "Home"
        call(token2, "choose_hub", {"hub": "grandma"})
        res = call(token2, "save_game", {"game": dict(game, title="For Grandma")})
        assert not res["result"].get("isError"), res
        assert "for-grandma" in {g["id"] for g in httpx.get(f"{H2}/api/state").json()["games"]}
        assert "for-grandma" not in {g["id"] for g in httpx.get(f"{HUB}/api/state").json()["games"]}
        l2 = httpx.get(f"{H2}/api/cloud").json()["links"]
        assert l2[0]["other_hubs"] == ["Home"], l2
        ok("one sign-in with two hubs' codes; choose_hub switches; games land on the chosen hub")

        # Grandma's hub goes off: a game is queued on the relay and saved when it's back.
        hub2.terminate(); hub2.wait(10)
        q = call(token2, "save_game", {"game": dict(game, title="While You Were Out")})
        assert q["result"]["structuredContent"]["queued"] is True, q
        assert "offline" in json.dumps(call(token2, "get_status"))
        ok("hub off: save_game is queued, other tools say the hub is offline")
        hub2 = start_hub(data2, 8767)
        for _ in range(30):
            if "while-you-were-out" in {g["id"] for g in httpx.get(f"{H2}/api/state").json()["games"]}:
                break
            time.sleep(0.5)
        else:
            raise AssertionError("queued game never arrived")
        ok("hub back: the queued game was saved, marked by \"Family Claude (cloud)\"")

        # Removing the link on Grandma's hub leaves it working at home.
        out = httpx.delete(f"{H2}/api/cloud/links/{l2[0]['id']}").json()
        assert out["still_linked_to_other_hubs"] == 1, out
        call(token2, "choose_hub", {"hub": "home"})
        assert not call(token2, "get_status")["result"].get("isError")
        names = {t["name"] for t in mcp(token2, "tools/list")["result"]["tools"]}
        assert "choose_hub" not in names                      # only one hub left
        ok("removed at grandma's: still works at home, choose_hub gone")
        hub2.terminate(); hub2.wait(10)

        hub.terminate(); hub.wait(10)
        off = call(token2, "get_status")
        assert "offline" in json.dumps(off), off
        ok("hub off: the assistant gets a clear 'hub is offline' message")
        first = next(i["hub_id"] for i in sink.items if i["kind"] == "hub_connected")
        sink.wait(lambda i: i["kind"] == "metrics" and i["hub_id"] == first and i["data"]["reason"] == "shutdown",
                  "the shutdown heartbeat")
        sink.wait(lambda i: i["kind"] == "hub_disconnected" and i["hub_id"] == first, "hub_disconnected")
        ok("hub off: shutdown heartbeat, then hub_disconnected")
    finally:
        if hub.poll() is None:
            hub.terminate()
    print("ALL GOOD")


if __name__ == "__main__":
    sys.path.insert(0, os.path.join(ROOT, "software"))
    main()
