"""Feedback: kept on the hub, and sent to the owner's inbox on Tailscale, nowhere else."""
import http.server
import json
import threading

import pytest

from buzzard import feedback, mcp_server, tailnet


def tail(**inbox) -> dict:
    """`tailscale status --json`, as far as we read it."""
    return {"BackendState": "Running", "MagicDNSSuffix": "tail1234.ts.net",
            "Self": {"TailscaleIPs": ["100.64.0.1", "fd7a::1"], "DNSName": "buzzard.tail1234.ts.net."},
            "Peer": {"k1": {"DNSName": "laptop.tail1234.ts.net.", "TailscaleIPs": ["100.64.0.2"], "Online": True},
                     "k2": {"DNSName": "buzzard-inbox.tail1234.ts.net.", "TailscaleIPs": ["fd7a::3", "100.64.0.3"],
                            "Online": True, **inbox}}}


def test_finds_the_inbox():
    assert tailnet.find(tail()) == ("100.64.0.1", "100.64.0.3", "")


def test_finds_another_machine_by_name():
    assert "called buzzard-voice" in tailnet.find(tail(), tailnet.VOICE)[2]
    assert tailnet.find(tail(DNSName="buzzard-voice.tail1234.ts.net."), tailnet.VOICE)[1] == "100.64.0.3"


@pytest.mark.parametrize("status,why", [
    ({}, tailnet.NO_TAILSCALE),
    ({**tail(), "BackendState": "Stopped"}, tailnet.NO_TAILSCALE),
    ({**tail(), "Self": {"TailscaleIPs": ["192.168.1.5"]}}, tailnet.NO_TAILSCALE),
    ({**tail(), "Peer": None}, tailnet.NO_INBOX),
    ({**tail(), "MagicDNSSuffix": ""}, tailnet.NO_INBOX),
    (tail(DNSName="buzzard-inbox.someone-else.ts.net."), tailnet.NO_INBOX),         # shared from another network
    (tail(DNSName="laptop2.tail1234.ts.net.", HostName="buzzard-inbox"), tailnet.NO_INBOX),    # only says so itself
    (tail(TailscaleIPs=["93.184.216.34"]), tailnet.NO_INBOX),                       # not a Tailscale address
    (tail(Online=False), tailnet.OFF),
])
def test_sends_nowhere_else(status, why):
    assert tailnet.find(status) == ("", "", why)


@pytest.fixture
def inbox(monkeypatch):
    """A stand-in for the inbox. inbox.on = False: switched off."""
    class H(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            body = self.rfile.read(int(self.headers["content-length"])).decode()
            if self.server.redirect:
                self.send_response(302); self.send_header("Location", self.server.redirect); self.end_headers()
                return
            self.server.got.append({"path": self.path, "title": self.headers["Title"], "tags": self.headers["Tags"],
                                    "from": self.client_address[0], "body": body})
            self.send_response(200); self.end_headers()

        def log_message(self, *a):
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    srv.got, srv.on, srv.redirect = [], True, ""
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setattr(tailnet, "PORT", srv.server_port)
    monkeypatch.setattr(tailnet, "find", lambda: ("127.0.0.2", "127.0.0.1", "") if srv.on else ("", "", tailnet.OFF))
    feedback._file().unlink(missing_ok=True)
    yield srv
    srv.shutdown()


def test_feedback_arrives_with_context(inbox, monkeypatch):
    monkeypatch.setenv("http_proxy", "http://127.0.0.1:1")          # a proxy would take it off Tailscale
    out = feedback.submit("bug", "The TV showed the pointer again", "host page", game="christmas", hub_name="Living room")
    assert out == {"saved": True, "delivered": True}
    m = inbox.got[-1]
    assert m["path"] == "/buzzard" and m["title"] == "Buzzard: Bug report" and m["tags"] == "bug"
    assert m["from"] == "127.0.0.2"                                 # left from the hub's Tailscale address
    assert "pointer again" in m["body"] and "game: christmas" in m["body"] and "Living room" in m["body"]
    assert feedback.recent(1)[0]["sent"] is True


def test_waits_while_the_inbox_is_off(inbox):
    inbox.on = False
    out = feedback.submit("idea", "Let the TV read the clues", "test")
    assert out["saved"] and not out["delivered"] and "tries again" in out["note"]
    inbox.on = True
    assert feedback.flush() == "" and len(inbox.got) == 1
    assert feedback.flush() == "" and len(inbox.got) == 1           # once


def test_a_redirect_is_not_followed(inbox):
    inbox.redirect = "http://example.com/"
    assert tailnet.send("t", "x", "bug") == tailnet.NO_ANSWER


def test_a_waiting_update_alert_is_sent_once(inbox, tmp_path, monkeypatch):
    monkeypatch.setattr(feedback, "ALERT", tmp_path / "alert.json")
    feedback.ALERT.write_text(json.dumps({"at": 5.0, "title": "Buzzard: system updated", "text": "ok", "tag": "bug"}))
    feedback.flush()
    feedback.flush()
    assert [m["title"] for m in inbox.got] == ["Buzzard: system updated"]


def test_without_tailscale_it_is_kept_and_says_so(client):
    out = feedback.submit("idea", "Let the TV read the clues", "test")
    assert out["saved"] and not out["delivered"] and "Tailscale" in out["note"] and "issues" in out["note"]
    assert client.get("/api/feedback").json()["inbox"] == tailnet.NO_TAILSCALE


def test_bad_input_and_daily_limit(monkeypatch):
    with pytest.raises(ValueError):
        feedback.submit("rant", "x", "t")
    with pytest.raises(ValueError):
        feedback.submit("bug", "   ", "t")
    with pytest.raises(ValueError):
        feedback.submit("bug", "x" * 2001, "t")
    monkeypatch.setattr(feedback, "PER_DAY", len([i for i in feedback._all()]) + 1)
    feedback.submit("praise", "great game", "t")
    with pytest.raises(ValueError, match="today"):
        feedback.submit("praise", "again", "t")


def test_mcp_tool_and_host_endpoint(client, monkeypatch):
    assert "send_feedback" in mcp_server.CLOUD_TOOLS
    out = mcp_server.send_feedback("question", "How do I add a player?")
    assert out["saved"] and feedback.recent(1)[0]["from"].endswith("(local)")
    r = client.post("/api/feedback", json={"kind": "idea", "message": "Single-player mode"})
    assert r.status_code == 200 and r.json()["saved"]
    assert client.post("/api/feedback", json={"kind": "nope", "message": "x"}).status_code == 400
    assert client.get("/api/feedback").json()["recent"][0]["message"] == "Single-player mode"


def test_pages_revalidate(client):
    for path in ("/", "/host", "/settings", "/static/shared.js", "/static/host.css"):
        assert client.get(path).headers["cache-control"] == "no-cache", path
