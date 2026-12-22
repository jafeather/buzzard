"""Feedback: kept on the hub, pushed to the owner's ntfy topic when one is set up."""
import http.server
import json
import threading

import pytest

from buzzard import feedback, mcp_server


@pytest.fixture
def ntfy(monkeypatch):
    got = []

    class H(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            body = self.rfile.read(int(self.headers["content-length"])).decode()
            got.append({"path": self.path, "title": self.headers["Title"], "tags": self.headers["Tags"],
                        "auth": self.headers.get("Authorization"), "body": body})
            self.send_response(200); self.end_headers()

        def log_message(self, *a):
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    # feedback only allows https URLs: point config() at the local server directly
    monkeypatch.setattr(feedback, "config", lambda: {"ntfy_url": f"http://127.0.0.1:{srv.server_port}/buzz", "ntfy_token": "t0k"})
    yield got
    srv.shutdown()


def test_feedback_is_pushed_with_context(ntfy):
    out = feedback.submit("bug", "The TV showed the pointer again", "host page", game="christmas", hub_name="Living room")
    assert out == {"saved": True, "delivered": True}
    m = ntfy[-1]
    assert m["path"] == "/buzz" and m["title"] == "Buzzard: Bug report" and m["tags"] == "bug"
    assert m["auth"] == "Bearer t0k"
    assert "pointer again" in m["body"] and "game: christmas" in m["body"] and "Living room" in m["body"]
    assert feedback.recent(1)[0]["sent"] is True


def test_not_configured_is_kept_and_says_so(monkeypatch):
    monkeypatch.setattr(feedback, "config", lambda: {})
    out = feedback.submit("idea", "Let the TV read the clues", "test")
    assert out["saved"] and not out["delivered"] and "issues" in out["note"]


def test_bad_input_and_daily_limit(monkeypatch):
    monkeypatch.setattr(feedback, "config", lambda: {})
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
    monkeypatch.setattr(feedback, "config", lambda: {})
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
