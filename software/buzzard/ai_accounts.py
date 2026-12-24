"""Which AI writes the games (maker.py, docs/make-a-game.md): the owner's ChatGPT plan (chatgpt.py), or
an API key for Claude or OpenAI, billed to its owner. One is connected at a time.

A key is pasted on the settings page, checked by listing its models (free) and kept in
$BUZZARD_DATA/ai_key.json (mode 600, left out of the nightly backups). Like the ChatGPT sign-in, it is
never logged, sent to a screen or returned by the API: only its last four characters are.
"""
from __future__ import annotations

import json
import logging
import re

import httpx

from . import chatgpt, storage
from .chatgpt import AccountError

log = logging.getLogger("buzzard.ai")

_claude_transport = None                # tests put an httpx2.MockTransport here


def newest(ids: list[str], pattern: str) -> list[str]:
    """The newest of each kind of model that writes good questions: the small, cheap ones are left out,
    and so are kinds the provider has stopped renewing. pattern: named groups major, minor and kind."""
    best: dict[str, tuple[tuple[int, int], str]] = {}
    for i in ids:
        m = re.fullmatch(pattern, i)
        if m and not chatgpt.SMALL.search(i):
            v = (int(m["major"]), int(m["minor"] or 0))
            best[m["kind"]] = max(best.get(m["kind"], (v, i)), (v, i))
    top = max((v[0] for v, _ in best.values()), default=0)
    return [i for v, i in sorted(best.values(), reverse=True) if v[0] == top]


class _Key:
    """What both kinds of key share. The file holds one key, so one of them at most is connected."""
    provider = name = usage_url = ""

    @staticmethod
    def _file():
        return storage.data_dir() / "ai_key.json"

    def _key(self) -> str:
        try:
            rec = json.loads(self._file().read_text())
        except (OSError, ValueError):
            return ""
        return rec.get("key", "") if rec.get("provider") == self.provider else ""

    @property
    def connected(self) -> bool:
        return bool(self._key())

    def view(self) -> dict:
        key = self._key()
        return {"connected": bool(key), "provider": self.provider, "name": self.name,
                "account": f"key ending in {key[-4:]}" if key else "", "usage_url": self.usage_url}

    async def disconnect(self) -> dict:
        self._file().unlink(missing_ok=True)
        log.info("%s key removed", self.name)
        return {**self.view(), "confirmed": True}


class OpenAIKey(_Key, chatgpt.Account):
    """The same API the ChatGPT plan uses, with a key in place of the sign-in."""
    provider, name = "openai", "OpenAI"
    usage_url = "https://platform.openai.com/usage"

    async def _token(self, stale: str | None = None) -> str:
        key = self._key()
        if not key or stale:
            raise AccountError("OpenAI didn't accept the key. Add a working one on the settings page.")
        return key

    def _refused(self, status: int, body: bytes) -> AccountError:
        code = chatgpt._error_code(body)
        log.warning("OpenAI refused a request: %s %s", status, code)
        if code == "credit_balance_exhausted" or "spend_limit" in code or "usage_limit" in code \
                or code == "insufficient_quota":
            return AccountError("Your OpenAI account is out of credit or at its limit. Check it under Manage usage.")
        if status == 401:
            return AccountError("OpenAI didn't accept the key. Check that you copied all of it.")
        if status == 403:
            return AccountError("OpenAI says this key isn't allowed to do that. It needs permission to list models "
                                "and to use the Responses API.")
        if status == 429:
            return AccountError("OpenAI is getting too many requests from your account. Try again in a minute.")
        if status >= 500:
            return AccountError("OpenAI isn't answering properly right now. Try again in a few minutes.")
        return AccountError(f"OpenAI refused the request ({code or status}).")

    def _list(self, answer: dict) -> list[dict]:
        ids = [m["id"] for m in answer.get("data", [])]
        return [{"id": i, "name": i} for i in newest(ids, r"gpt-(?P<major>\d+)(\.(?P<minor>\d+))?(?P<kind>-[a-z]+)?")]


class ClaudeKey(_Key):
    provider, name = "claude", "Claude"
    usage_url = "https://platform.claude.com/usage"

    def _client(self):
        import anthropic                        # slow to load on the Pi: only when it's used
        extra = {"http_client": anthropic.DefaultAsyncHttpxClient(transport=_claude_transport)} if _claude_transport else {}
        # The model can think for minutes before its first word.
        return anthropic.AsyncAnthropic(api_key=self._key(), base_url="https://api.anthropic.com",
                                        timeout=anthropic.Timeout(600, connect=30), **extra)

    @staticmethod
    def _refused(e: Exception) -> AccountError:
        status, text = getattr(e, "status_code", 0), str(e).lower()
        log.warning("Claude refused a request: %s %s", status, type(e).__name__)
        if status == 402 or "credit balance" in text or "spend limit" in text or "usage limits" in text:
            return AccountError("Your Claude account is out of credit or at its limit. Check it under Manage usage.")
        if status == 401:
            return AccountError("Claude didn't accept the key. Check that you copied all of it.")
        if status == 403:
            return AccountError("Claude says this key isn't allowed to do that.")
        if status == 429:
            return AccountError("Claude is getting too many requests from your account. Try again in a minute.")
        if status >= 500:
            return AccountError("Claude isn't answering properly right now. Try again in a few minutes.")
        if status:
            return AccountError(f"Claude refused the request ({status}). Another model may work.")
        return AccountError("Couldn't reach Claude. Check the hub's internet.")

    async def models(self) -> list[dict]:
        import anthropic
        try:
            async with self._client() as c:
                names = {m.id: m.display_name async for m in c.models.list(limit=100)}
        except anthropic.APIError as e:
            raise self._refused(e) from e
        return [{"id": i, "name": names[i]} for i in
                newest(list(names), r"claude-(?P<kind>[a-z]+)-(?P<major>\d+)(-(?P<minor>\d{1,2}))?")]

    async def pick_model(self, wanted: str = "") -> str:
        ids = [m["id"] for m in await self.models()]
        if not ids:
            raise AccountError("This Claude key doesn't offer a model that writes good games.")
        return wanted if wanted in ids else next((i for i in ids if "-opus-" in i), ids[0])

    async def ask(self, model: str, instructions: str, prompt: str, schema: dict) -> dict:
        """One question, answered as JSON that fits the schema."""
        import anthropic
        try:
            async with self._client() as c, c.messages.stream(
                    model=model, max_tokens=64000, system=instructions,
                    messages=[{"role": "user", "content": prompt}],
                    output_config={"effort": "medium", "format": {"type": "json_schema", "schema": schema}}) as s:
                msg = await s.get_final_message()
        except anthropic.APIError as e:
            raise self._refused(e) from e
        except httpx_errors() as e:             # the line dropped while the answer was coming in
            raise AccountError("Lost the connection to Claude. Try again.") from e
        if msg.stop_reason == "refusal":
            raise AccountError("Claude didn't want to write this one. Try other topics.")
        text = next((b.text for b in reversed(msg.content) if b.type == "text"), "")
        try:
            if msg.stop_reason != "end_turn":
                raise ValueError(msg.stop_reason)
            return json.loads(text)
        except ValueError as e:
            log.warning("no usable answer from Claude: %s", msg.stop_reason)
            raise AccountError("Claude's answer was cut off or didn't fit. Try again.") from e


def httpx_errors() -> tuple:
    import httpx2                               # the Anthropic SDK's own copy of httpx
    return (httpx2.HTTPError, httpx.HTTPError)


claude, openai = ClaudeKey(), OpenAIKey()


def current():
    """The connected account; the ChatGPT one (not connected) when there's none."""
    return next((a for a in (claude, openai) if a.connected), chatgpt.account)


async def use_key(key: str) -> dict:
    """Check a pasted key and connect it in place of whatever was connected."""
    key = key.strip()
    if not re.fullmatch(r"sk-[\x21-\x7e]{16,300}", key):
        raise AccountError("That isn't a Claude or OpenAI API key. Copy the whole key; it starts with sk-.")
    if key.startswith("sk-ant-oat"):
        raise AccountError("That's a sign-in for a Claude subscription, which Anthropic doesn't let other apps use. "
                           "Create an API key instead.")
    if key.startswith(("sk-ant-admin", "sk-admin")):
        raise AccountError("That's an admin key, which can't write games. Create a normal API key.")
    kind = claude if key.startswith("sk-ant-") else openai
    trial = type(kind)()
    trial._key = lambda: key
    if not await trial.models():
        raise AccountError(f"This {kind.name} key doesn't offer a model that writes good games.")
    if chatgpt.account.connected:
        await chatgpt.account.disconnect()
    chatgpt.write_private(kind._file(), {"provider": kind.provider, "key": key})
    log.info("%s key connected", kind.name)
    return kind.view()


def forget_key() -> None:
    _Key._file().unlink(missing_ok=True)
