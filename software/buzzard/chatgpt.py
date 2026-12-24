"""The owner's ChatGPT plan, used by the hub to write games (maker.py, docs/make-a-game.md).

"Sign in with ChatGPT" for open-source, locally run apps: OAuth with PKCE, and the granted token calls
OpenAI's Responses API against the user's own plan (https://developers.openai.com/siwc).

OpenAI only sends the browser back to 127.0.0.1, i.e. the phone or computer holding the browser, never
to the hub. So nothing listens there: the browser ends on a page that can't load, and the user pastes
that page's address into the settings page. The code in it is useless without the verifier kept here.

Tokens live in $BUZZARD_DATA/chatgpt.json (mode 600, left out of the nightly backups). They are never
logged, sent to a screen or returned by the API; neither is the full email address.
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import time
import uuid
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx

from . import storage

log = logging.getLogger("buzzard.chatgpt")

ISSUER = "https://auth.openai.com"
AUTHORIZE = ISSUER + "/api/accounts/authorize"
TOKEN = ISSUER + "/api/accounts/oauth/token"
DISCOVERY = ISSUER + "/.well-known/openid-configuration"
API = "https://api.openai.com/v1"
REDIRECT = "http://127.0.0.1:1455/auth/callback"
PLAN_SCOPE = "chatgpt.tokens.use.direct"
SCOPES = f"openid profile email offline_access resource.invoke {PLAN_SCOPE}"
NEW_APP = "dynamic_agent_client"        # OpenAI's entry point for a first sign-in; it issues our own id
SIGN_IN_FOR = 15 * 60                   # seconds a started sign-in stays valid
USAGE_URL = "https://chatgpt.com/settings/usage"
# Small, cheap models: their questions aren't good enough, so they're never offered.
SMALL = re.compile(r"-(haiku|luna|terra|mini|nano|lite|cyber|codex|pro|audio|image|realtime|research)\b")
_transport = None                       # tests put an httpx.MockTransport here


class AccountError(ValueError):
    """Something the user should read, in plain words."""


# OpenAI's error codes, in words for the person holding the phone.
_WORDS = {
    "subscription_sharing_user_not_eligible": "This ChatGPT account or its plan can't be used by other apps. It needs a Plus or Pro plan.",
    "subscription_sharing_usage_limit_exceeded": "Usage limit reached. Review your plan or this app's limit in ChatGPT settings.",
    "subscription_sharing_usage_unavailable": "ChatGPT couldn't check your plan's usage just now. Try again in a few minutes.",
    "subscription_sharing_user_unavailable": "ChatGPT couldn't check your account just now. Try again in a few minutes.",
    "subscription_sharing_invalid_user": "ChatGPT didn't accept the sign-in. Sign in again on the settings page.",
}
# The refresh token is finished: only a new sign-in helps. Anything else is worth another try later.
_SIGNED_OUT = {"invalid_grant", "invalid_refresh_token", "token_expired", "refresh_token_expired",
               "refresh_token_invalidated", "refresh_token_reused"}


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _error_code(body: bytes) -> str:
    try:
        j = json.loads(body)
        e = j.get("error")
        return str((e.get("code") or e.get("type")) if isinstance(e, dict) else e or "")
    except (ValueError, AttributeError):
        return ""


def _mask(email: str) -> str:
    name, at, host = email.partition("@")
    return f"{name[:1]}•••@{host}" if at else ""


def _check_signature(id_token: str, keys: list[dict]) -> dict:
    """The claims of an ID token signed by one of OpenAI's published keys."""
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import padding, rsa
    try:
        head, claims, sig = id_token.split(".")
        h = json.loads(_unb64(head))
        key = next(k for k in keys if k.get("kid") == h.get("kid") and k.get("kty") == "RSA")
        if h.get("alg") != "RS256":
            raise ValueError(f"signed with {h.get('alg')}")
        num = lambda f: int.from_bytes(_unb64(key[f]), "big")
        rsa.RSAPublicNumbers(num("e"), num("n")).public_key().verify(
            _unb64(sig), f"{head}.{claims}".encode(), padding.PKCS1v15(), hashes.SHA256())
        return json.loads(_unb64(claims))
    except (ValueError, KeyError, StopIteration, InvalidSignature) as e:
        log.warning("ID token refused: %s", type(e).__name__ if not isinstance(e, ValueError) else e)
        raise AccountError("Couldn't confirm that the sign-in came from ChatGPT. Try again.") from e


def write_private(file, rec: dict) -> None:
    """Save something secret so that only the hub's own user can read it."""
    tmp = file.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
        json.dump(rec, f, indent=2)
    tmp.replace(file)


class Account:
    provider, name = "chatgpt", "ChatGPT"

    def __init__(self) -> None:
        self._pending: dict | None = None       # the sign-in in progress (memory only)
        self._refreshing = asyncio.Lock()       # refresh tokens work once: never two at a time

    # --- storage -------------------------------------------------------------------------------
    @staticmethod
    def _file():
        return storage.data_dir() / "chatgpt.json"

    def _load(self) -> dict:
        try:
            return json.loads(self._file().read_text())
        except (OSError, ValueError):
            return {}

    def _save(self, rec: dict) -> None:
        write_private(self._file(), rec)

    def _http(self, **kw) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=_transport, timeout=kw.pop("timeout", 30),
                                 headers={"User-Agent": "buzzard-hub/1"}, **kw)

    @property
    def connected(self) -> bool:
        return bool(self._load().get("access_token"))

    def view(self) -> dict:
        rec = self._load()
        on = bool(rec.get("access_token"))
        return {"connected": on, "provider": self.provider, "name": self.name, "account": _mask(rec.get("email", "")) if on else "", "usage_url": USAGE_URL}

    # --- signing in ----------------------------------------------------------------------------
    def start(self) -> str:
        """Begin a sign-in: the link to open in the browser."""
        rec = self._load()
        if not rec.get("host_id"):              # which hub this is, to OpenAI; stays the same
            rec["host_id"] = f"urn:uuid:{uuid.uuid4()}"
            self._save(rec)
        known = rec.get("client_id")
        p = self._pending = {"state": secrets.token_urlsafe(32), "nonce": secrets.token_urlsafe(32),
                             "verifier": secrets.token_urlsafe(48), "client_id": known, "at": time.monotonic()}
        q = {"client_id": known or NEW_APP, "ext_agent_host_id": rec["host_id"], "response_type": "code",
             "redirect_uri": REDIRECT, "scope": SCOPES, "resource": API, "state": p["state"], "nonce": p["nonce"],
             "code_challenge_method": "S256",
             "code_challenge": _b64(hashlib.sha256(p["verifier"].encode()).digest())}
        if known:
            if rec.get("id_token"):
                q["id_token_hint"] = rec["id_token"]
        else:
            q["agent_name_hint"] = "Buzzard"
        return f"{AUTHORIZE}?{urlencode(q)}"

    async def finish(self, address: str) -> dict:
        """Complete it with the address of the page the browser ended on."""
        p = self._pending
        if not p or time.monotonic() - p["at"] > SIGN_IN_FOR:
            raise AccountError("That sign-in took too long or was replaced. Tap Continue with ChatGPT again.")
        try:
            q = {k: v[0] for k, v in parse_qs(urlsplit(address.strip()).query).items()}
        except ValueError:
            q = {}
        if not q.get("state"):
            raise AccountError("That isn't the whole address. Copy all of it from the page that couldn't load; "
                               "it starts with 127.0.0.1.")
        if not hmac.compare_digest(q["state"].encode(), p["state"].encode()):
            raise AccountError("That address is from an earlier sign-in. Tap Continue with ChatGPT again.")
        if q.get("error"):
            self._pending = None
            raise AccountError("The sign-in was declined." if q["error"] == "access_denied"
                               else "ChatGPT stopped the sign-in. Try again.")
        client_id = q.get("client_id") or p["client_id"]
        if not q.get("code") or not client_id or (p["client_id"] and client_id != p["client_id"]):
            raise AccountError("That address is missing part of the sign-in. Copy all of it, or start again.")
        self._pending = None                    # the code works once
        async with self._http() as c:
            try:
                r = await c.post(TOKEN, data={"grant_type": "authorization_code", "client_id": client_id,
                                              "code": q["code"], "code_verifier": p["verifier"],
                                              "redirect_uri": REDIRECT, "resource": API})
                if r.status_code != 200:
                    log.warning("sign-in refused: %s %s", r.status_code, _error_code(r.content))
                    raise AccountError("ChatGPT didn't accept that sign-in. Start again.")
                tok = r.json()
                conf = (await c.get(DISCOVERY)).raise_for_status().json()
                keys = (await c.get(conf["jwks_uri"])).raise_for_status().json()["keys"]
            except (httpx.HTTPError, KeyError, ValueError) as e:
                if isinstance(e, AccountError):
                    raise
                raise AccountError("Couldn't reach ChatGPT. Check the hub's internet and start again.") from e
        claims = _check_signature(str(tok.get("id_token", "")), keys)
        aud = claims.get("aud")
        if (claims.get("iss") != ISSUER or client_id not in (aud if isinstance(aud, list) else [aud])
                or claims.get("nonce") != p["nonce"] or claims.get("exp", 0) < time.time()):
            raise AccountError("Couldn't confirm that the sign-in came from ChatGPT. Try again.")
        if PLAN_SCOPE not in str(tok.get("scope", "")).split():
            raise AccountError("You're signed in, but Buzzard wasn't allowed to use your ChatGPT plan. "
                               "Start again and allow it.")
        rec = self._load()
        self._save({"host_id": rec.get("host_id"), "client_id": client_id, "sub": claims.get("sub"),
                    "email": claims.get("email", ""), **self._tokens(tok), "id_token": tok["id_token"]})
        log.info("ChatGPT account connected")
        return self.view()

    @staticmethod
    def _tokens(tok: dict) -> dict:
        return {"access_token": tok["access_token"], "refresh_token": tok.get("refresh_token"),
                "scope": tok.get("scope", ""), "expires": time.time() + float(tok.get("expires_in") or 3600)}

    async def disconnect(self) -> dict:
        """Sign out here and, if OpenAI can be reached, there. confirmed: OpenAI said so."""
        async with self._refreshing:
            rec, confirmed = self._load(), False
            self._pending = None
            if rec.get("refresh_token"):
                try:
                    async with self._http(timeout=10) as c:
                        conf = (await c.get(DISCOVERY)).raise_for_status().json()
                        r = await c.post(conf["revocation_endpoint"], data={
                            "token": rec["refresh_token"], "token_type_hint": "refresh_token",
                            "client_id": rec["client_id"]})
                        confirmed = r.status_code == 200
                except (httpx.HTTPError, KeyError, ValueError):
                    pass
            self._save({k: rec[k] for k in ("host_id", "client_id") if rec.get(k)})
        log.info("ChatGPT account disconnected (confirmed by OpenAI: %s)", confirmed)
        return {**self.view(), "confirmed": confirmed}

    async def _token(self, stale: str | None = None) -> str:
        """A working access token, refreshed when it's about to run out (or when `stale` was refused)."""
        async with self._refreshing:
            rec = self._load()
            if not rec.get("access_token"):
                raise AccountError("Connect a ChatGPT account on the settings page first.")
            if rec["access_token"] != stale and rec.get("expires", 0) > time.time() + 120:
                return rec["access_token"]
            if not rec.get("refresh_token"):
                raise AccountError("The ChatGPT sign-in has ended. Sign in again on the settings page.")
            try:
                async with self._http() as c:
                    r = await c.post(TOKEN, data={"grant_type": "refresh_token", "client_id": rec["client_id"],
                                                  "refresh_token": rec["refresh_token"], "resource": API})
            except httpx.HTTPError as e:
                raise AccountError("Couldn't reach ChatGPT. Check the hub's internet.") from e
            if r.status_code != 200:
                code = _error_code(r.content)
                log.warning("refresh refused: %s %s", r.status_code, code)
                if code in _SIGNED_OUT:
                    self._save({k: rec[k] for k in ("host_id", "client_id") if rec.get(k)})
                    raise AccountError("The ChatGPT sign-in has ended. Sign in again on the settings page.")
                raise AccountError("ChatGPT isn't answering properly right now. Try again in a few minutes.")
            tok = r.json()
            new = self._tokens(tok)
            new["refresh_token"] = new["refresh_token"] or rec["refresh_token"]
            new["scope"] = new["scope"] or rec.get("scope", "")
            self._save({**rec, **new})
            return new["access_token"]

    # --- using it ------------------------------------------------------------------------------
    def _refused(self, status: int, body: bytes) -> AccountError:
        code = _error_code(body)
        log.warning("OpenAI refused a request: %s %s", status, code)
        return AccountError(_WORDS.get(code) or f"ChatGPT refused the request ({code or status}).")

    async def models(self) -> list[dict]:
        token = await self._token()
        try:
            async with self._http() as c:
                r = await c.get(API + "/models", headers={"Authorization": f"Bearer {token}"})
                if r.status_code == 401:
                    token = await self._token(stale=token)
                    r = await c.get(API + "/models", headers={"Authorization": f"Bearer {token}"})
        except httpx.HTTPError as e:
            raise AccountError(f"Couldn't reach {self.name}. Check the hub's internet.") from e
        if r.status_code != 200:
            raise self._refused(r.status_code, r.content)
        return self._list(r.json())

    def _list(self, answer: dict) -> list[dict]:
        return [{"id": m["slug"], "name": m.get("display_name") or m["slug"]} for m in answer.get("models", [])
                if m.get("visibility") == "list" and not SMALL.search(m["slug"])]

    async def pick_model(self, wanted: str = "") -> str:
        """The chosen model while the plan still has it, else the newest mid-size one."""
        ids = [m["id"] for m in await self.models()]
        if not ids:
            raise AccountError(f"This {self.name} account doesn't offer a model that writes good games.")
        return wanted if wanted in ids else next((m for m in ids if m.endswith("-sol")), ids[0])

    async def ask(self, model: str, instructions: str, prompt: str, schema: dict) -> dict:
        """One question, answered as JSON that fits the schema."""
        body = {"model": model, "instructions": instructions, "store": False, "stream": True,
                "input": [{"role": "user", "content": prompt}],
                "text": {"format": {"type": "json_schema", "name": "answer", "strict": True, "schema": schema}}}
        token = await self._token()
        for attempt in (1, 2):
            text, done = "", False
            try:
                # The model can think for minutes before its first word.
                async with self._http(timeout=httpx.Timeout(30, read=600)) as c, c.stream(
                        "POST", API + "/responses", json=body, headers={"Authorization": f"Bearer {token}"}) as r:
                    if r.status_code != 200:
                        raw = await r.aread()
                        if r.status_code == 401 and attempt == 1:
                            token = await self._token(stale=token)
                            continue
                        raise self._refused(r.status_code, raw)
                    async for line in r.aiter_lines():
                        if not line.startswith("data:") or line[5:].strip() == "[DONE]":
                            continue
                        e = json.loads(line[5:])
                        kind = e.get("type")
                        if kind == "response.output_text.delta":
                            text += e["delta"]
                        elif kind == "response.completed":
                            done = True
                        elif kind in ("response.failed", "response.incomplete", "error"):
                            err = (e.get("response") or {}).get("error") or e.get("error") or e
                            raise self._refused(200, json.dumps({"error": err}).encode())
                if not done:
                    raise AccountError(f"{self.name}'s answer was cut off. Try again.")
                return json.loads(text)
            except httpx.HTTPError as e:
                raise AccountError(f"Lost the connection to {self.name}. Try again.") from e
            except json.JSONDecodeError as e:       # a refusal arrives as an answer with no JSON in it
                raise AccountError(f"{self.name} didn't return a game. Try other topics.") from e
        raise AccountError("ChatGPT didn't accept the sign-in. Sign in again on the settings page.")


account = Account()
