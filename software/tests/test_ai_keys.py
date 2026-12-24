"""Making games with a Claude or OpenAI API key (ai_accounts.py), against stand-in providers."""
import asyncio
import json

import httpx
import httpx2
import pytest
from test_make_game import BRIEF, ai, board, no_problems, run, sign_in  # noqa: F401  (ai is a fixture)

from buzzard import ai_accounts, chatgpt, mcp_server, storage
from buzzard.hub import hub

CLAUDE, OPENAI = "sk-ant-api03-" + "c" * 40 + "Wxyz", "sk-proj-" + "o" * 40 + "Qrst"
CLAUDE_MODELS = ["claude-opus-5-6", "claude-opus-5-5", "claude-sonnet-5-6", "claude-haiku-5-5", "claude-haiku-4-5-20251001"]
OPENAI_MODELS = ["gpt-6.3-astra", "gpt-6.2-astra", "gpt-6.2-sol", "gpt-6-luna", "gpt-6.1-terra", "gpt-5.5", "gpt-5.4-mini",
                 "gpt-4o", "gpt-6.2-sol-2026-11-01", "text-embedding-3-large", "gpt-realtime"]


class Claude:
    """Enough of the Claude API: models, and streamed answers from a queue."""

    def __init__(self):
        self.answers, self.asked, self.stop, self.error = [], [], "end_turn", None

    def __call__(self, req):
        assert req.url.host == "api.anthropic.com"
        if req.headers.get("authorization") != f"Bearer {CLAUDE}":
            return httpx2.Response(401, json={"type": "error", "error": {"type": "authentication_error", "message": "invalid x-api-key"}})
        if req.url.path == "/v1/models":
            return httpx2.Response(200, json={"has_more": False, "first_id": None, "last_id": None, "data": [
                {"type": "model", "id": i, "display_name": i.title(), "created_at": "2026-01-01T00:00:00Z"} for i in CLAUDE_MODELS]})
        if self.error:
            return httpx2.Response(self.error[0], json={"type": "error", "error": {"type": "x", "message": self.error[1]}},
                                   headers={"x-should-retry": "false"})
        body = json.loads(req.content)
        self.asked.append(body)
        text = json.dumps(self.answers.pop(0))
        events = [
            {"type": "message_start", "message": {"id": "m", "type": "message", "role": "assistant", "model": body["model"], "content": [],
                                                  "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1}}},
            {"type": "content_block_start", "index": 0, "content_block": {"type": "thinking", "thinking": "", "signature": ""}},
            {"type": "content_block_stop", "index": 0},
            {"type": "content_block_start", "index": 1, "content_block": {"type": "text", "text": ""}},
            {"type": "content_block_delta", "index": 1, "delta": {"type": "text_delta", "text": text[:7]}},
            {"type": "content_block_delta", "index": 1, "delta": {"type": "text_delta", "text": text[7:]}},
            {"type": "content_block_stop", "index": 1},
            {"type": "message_delta", "delta": {"stop_reason": self.stop, "stop_sequence": None}, "usage": {"output_tokens": 9}},
            {"type": "message_stop"}]
        return httpx2.Response(200, headers={"content-type": "text/event-stream"},
                               content="".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events))


@pytest.fixture
def claude(monkeypatch, ai):  # noqa: F811
    c = Claude()
    monkeypatch.setattr(ai_accounts, "_claude_transport", httpx2.MockTransport(c))
    return c


@pytest.fixture
def openai(monkeypatch, ai):  # noqa: F811
    """The stand-in from test_make_game, answering to a key instead of a sign-in."""
    def serve(req):
        if req.headers.get("authorization") != f"Bearer {OPENAI}":
            return httpx.Response(401, json={"error": {"code": "invalid_api_key"}})
        if req.url.path == "/v1/models":
            return httpx.Response(200, json={"object": "list", "data": [{"id": i} for i in OPENAI_MODELS]})
        return ai(req)
    monkeypatch.setattr(chatgpt, "_transport", httpx.MockTransport(serve))
    return ai


def test_claude_key_writes_a_game(claude, client, monkeypatch):
    no_problems(monkeypatch)
    r = client.post("/api/ai/key", json={"key": f" {CLAUDE}\n"})
    assert r.status_code == 200 and r.json()["name"] == "Claude" and r.json()["account"] == "key ending in Wxyz"
    assert oct(ai_accounts.claude._file().stat().st_mode & 0o777) == "0o600"
    for path in ("/api/ai", "/api/ai/models", "/api/state", "/api/make"):
        assert CLAUDE not in client.get(path).text
    assert client.get("/api/state").json()["maker"]["ai"] == "Claude"
    assert [m["id"] for m in client.get("/api/ai/models").json()["models"]] == ["claude-sonnet-5-6", "claude-opus-5-6"]
    claude.answers = [board()]
    v = run(lambda: hub.maker.write(BRIEF, ["A", "B", "C"]))
    assert v["phase"] == "done", v
    assert storage.load(v["game_id"])["made_by"] == "Buzzard with Claude"
    sent = claude.asked[0]
    assert sent["model"] == "claude-opus-5-6" and sent["stream"] is True
    assert sent["output_config"]["format"]["type"] == "json_schema" and "thinking" not in sent
    assert mcp_server.GAME_FORMAT["tips"][0] in sent["system"]
    storage.delete(v["game_id"])


def test_openai_key_writes_a_game(openai, monkeypatch):
    no_problems(monkeypatch)
    assert asyncio.run(ai_accounts.use_key(OPENAI))["name"] == "OpenAI"
    assert [m["id"] for m in asyncio.run(ai_accounts.current().models())] == ["gpt-6.3-astra", "gpt-6.2-sol"]
    openai.answers = [board()]
    v = run(lambda: hub.maker.write(BRIEF, ["A", "B", "C"]))
    assert v["phase"] == "done" and storage.load(v["game_id"])["made_by"] == "Buzzard with OpenAI"
    assert openai.asked[0]["model"] == "gpt-6.2-sol"
    openai.answers = [httpx.Response(429, json={"error": {"code": "credit_balance_exhausted"}})]
    v2 = run(lambda: hub.maker.write(BRIEF, ["A", "B", "C"]))
    assert "out of credit" in v2["error"]
    storage.delete(v["game_id"])


@pytest.mark.parametrize("key, says", [
    ("hello", "starts with sk-"), ("sk-ant-oat01-" + "x" * 40, "subscription"), ("sk-ant-admin01-" + "x" * 40, "admin"),
    (CLAUDE[:-1], "Claude didn't accept"), (OPENAI + " x", "starts with sk-")])
def test_wrong_keys_are_not_kept(claude, key, says):
    with pytest.raises(ValueError, match=says):
        asyncio.run(ai_accounts.use_key(key))
    assert not ai_accounts.current().connected


def test_wrong_openai_key(openai):
    with pytest.raises(ValueError, match="OpenAI didn't accept"):
        asyncio.run(ai_accounts.use_key(OPENAI[:-1]))


@pytest.mark.parametrize("error, stop, says", [
    ((400, "Your credit balance is too low"), "", "out of credit"), ((402, "billing"), "", "out of credit"),
    ((429, "slow down"), "", "too many"), ((529, "overloaded"), "", "few minutes"), ((400, "bad"), "", "refused the request"),
    (None, "refusal", "other topics"), (None, "max_tokens", "cut off"), (None, "schema_enforcement_failed", "cut off")])
def test_claude_failures_in_plain_words(claude, error, stop, says):
    asyncio.run(ai_accounts.use_key(CLAUDE))
    claude.error, claude.stop, claude.answers = error, stop, [board()]
    v = run(lambda: hub.maker.write(BRIEF))
    assert v["phase"] == "error" and says in v["error"], v


def test_one_account_at_a_time(claude, ai, client):  # noqa: F811
    sign_in(ai)
    asyncio.run(ai_accounts.use_key(CLAUDE))
    assert not chatgpt.account.connected and ai_accounts.current().name == "Claude"
    assert "Wxyz" in str(asyncio.run(mcp_server.mcp.call_tool("ai_account", {})))
    r = client.delete("/api/ai").json()
    assert r["confirmed"] and not r["connected"] and not ai_accounts.claude._file().exists()
    assert ai_accounts.current() is chatgpt.account
