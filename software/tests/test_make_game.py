"""Making a game with the owner's ChatGPT account (chatgpt.py, maker.py), against a stand-in OpenAI."""
import asyncio
import base64
import hashlib
import json
import time
from urllib.parse import parse_qs, parse_qsl, urlencode, urlsplit

import httpx
import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from buzzard import ai_accounts, chatgpt, maker, mcp_server, storage
from buzzard.chatgpt import account
from buzzard.hub import hub

KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
b64 = lambda raw: base64.urlsafe_b64encode(raw).rstrip(b"=").decode()
num = lambda n: b64(n.to_bytes((n.bit_length() + 7) // 8, "big"))


class OpenAI:
    """Just enough of OpenAI: sign-in, refresh, models and answers from a queue."""

    def __init__(self):
        self.answers, self.asked, self.refreshes, self.revoked = [], [], 0, None
        self.nonce = self.challenge = None
        self.scope, self.expires_in, self.signer = chatgpt.SCOPES, 3600, KEY
        self.refresh_error = None
        self.good_tokens = None

    def id_token(self):
        head = b64(json.dumps({"alg": "RS256", "kid": "k1"}).encode())
        body = b64(json.dumps({"iss": chatgpt.ISSUER, "aud": "oaiapp_1", "sub": "u1", "email": "sam@example.com",
                               "nonce": self.nonce, "exp": time.time() + 600}).encode())
        sig = self.signer.sign(f"{head}.{body}".encode(), padding.PKCS1v15(), hashes.SHA256())
        return f"{head}.{body}.{b64(sig)}"

    def __call__(self, req: httpx.Request) -> httpx.Response:
        url = str(req.url)
        if url == chatgpt.TOKEN:
            f = dict(parse_qsl(req.content.decode()))
            if f["grant_type"] == "refresh_token":
                self.refreshes += 1
                if self.refresh_error:
                    return httpx.Response(400, json={"error": self.refresh_error})
                return httpx.Response(200, json={"access_token": f"AT-new{self.refreshes}", "refresh_token": "RT2",
                                                 "expires_in": 3600})
            assert b64(hashlib.sha256(f["code_verifier"].encode()).digest()) == self.challenge
            assert f["client_id"] == "oaiapp_1" and f["resource"] == chatgpt.API
            return httpx.Response(200, json={"access_token": "AT-first", "refresh_token": "RT1", "scope": self.scope,
                                             "expires_in": self.expires_in, "id_token": self.id_token()})
        if url == chatgpt.DISCOVERY:
            return httpx.Response(200, json={"jwks_uri": chatgpt.ISSUER + "/jwks",
                                             "revocation_endpoint": chatgpt.ISSUER + "/revoke"})
        if url.endswith("/jwks"):
            n = KEY.public_key().public_numbers()
            return httpx.Response(200, json={"keys": [{"kty": "RSA", "kid": "k1", "n": num(n.n), "e": num(n.e)}]})
        if url.endswith("/revoke"):
            self.revoked = dict(parse_qsl(req.content.decode()))
            return httpx.Response(200)
        token = req.headers["authorization"].removeprefix("Bearer ")
        if self.good_tokens and token not in self.good_tokens:
            return httpx.Response(401, json={"detail": "no"})
        if url.endswith("/models"):
            return httpx.Response(200, json={"models": [
                {"slug": "gpt-9-astra", "visibility": "list", "display_name": "Astra"},
                {"slug": "gpt-9-sol", "visibility": "list"}, {"slug": "gpt-9-luna", "visibility": "list"}, {"slug": "secret", "visibility": "hide"}]})
        body = json.loads(req.content)
        assert body["store"] is False and body["stream"] is True and "max_output_tokens" not in body
        self.asked.append(body)
        a = self.answers.pop(0)
        if isinstance(a, httpx.Response):
            return a
        text = json.dumps(a)
        events = [{"type": "response.output_text.delta", "delta": text[:9]},
                  {"type": "response.output_text.delta", "delta": text[9:]}, {"type": "response.completed"}]
        return httpx.Response(200, content="".join(f"data: {json.dumps(e)}\n\n" for e in events))


@pytest.fixture
def ai(monkeypatch):
    o = OpenAI()
    monkeypatch.setattr(chatgpt, "_transport", httpx.MockTransport(o))
    # Links: pages at good.example exist, everything else doesn't.
    monkeypatch.setattr(maker, "_link_transport", httpx.MockTransport(
        lambda r: httpx.Response(200 if r.url.host == "good.example" else 404)))
    monkeypatch.setattr("buzzard.avatars._public_host", lambda host: None)
    account._file().unlink(missing_ok=True)
    ai_accounts.forget_key()
    maker.Maker._count_file().unlink(missing_ok=True)
    hub.settings.pop("games_per_day", None)
    yield o
    account._file().unlink(missing_ok=True)
    ai_accounts.forget_key()
    maker.Maker._count_file().unlink(missing_ok=True)
    hub.settings.pop("games_per_day", None)
    hub.maker._set("idle")


def came_back(o, url, **change):
    q = {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}
    o.nonce, o.challenge = q["nonce"], q["code_challenge"]
    back = {"code": "C1", "state": q["state"], "client_id": "oaiapp_1", **change}
    return q["redirect_uri"] + "?" + urlencode({k: v for k, v in back.items() if v})


def sign_in(o):
    return asyncio.run(account.finish(came_back(o, account.start())))


# --- the account ---------------------------------------------------------------------------------
def test_sign_in_by_pasted_address(ai, client):
    url = client.post("/api/chatgpt/start").json()["url"]
    assert url.startswith(chatgpt.AUTHORIZE) and "client_id=dynamic_agent_client" in url
    r = client.post("/api/chatgpt/finish", json={"address": "  " + came_back(ai, url) + "\n"})
    assert r.status_code == 200 and r.json()["connected"] and r.json()["account"] == "s•••@example.com"
    assert oct(account._file().stat().st_mode & 0o777) == "0o600"
    for path in ("/api/ai", "/api/state", "/api/make"):       # nothing secret on any screen
        text = client.get(path).text
        assert not any(s in text for s in ("AT-first", "RT1", "sam@", "oaiapp_1"))
    assert client.get("/api/state").json()["maker"]["connected"] is True
    # The second time, the hub is known to OpenAI: same app id and host id.
    host = parse_qs(urlsplit(url).query)["ext_agent_host_id"]
    q = parse_qs(urlsplit(account.start()).query)
    assert q["client_id"] == ["oaiapp_1"] and q["ext_agent_host_id"] == host and "agent_name_hint" not in q


@pytest.mark.parametrize("change, says", [
    ({"state": "other"}, "earlier sign-in"), ({"code": None}, "missing part"), ({"client_id": None}, "missing part"),
    ({"error": "access_denied"}, "declined"), ({"state": None}, "whole address")])
def test_wrong_addresses(ai, change, says):
    with pytest.raises(ValueError, match=says):
        asyncio.run(account.finish(came_back(ai, account.start(), **change)))
    assert not account.connected


def test_an_address_works_once_and_not_forever(ai, monkeypatch):
    address = came_back(ai, account.start())
    asyncio.run(account.finish(address))
    with pytest.raises(ValueError, match="too long or was replaced"):
        asyncio.run(account.finish(address))
    address = came_back(ai, account.start())
    monkeypatch.setattr(chatgpt, "SIGN_IN_FOR", -1)
    with pytest.raises(ValueError, match="too long"):
        asyncio.run(account.finish(address))


def test_forged_or_replayed_identity_is_refused(ai):
    ai.signer = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    with pytest.raises(ValueError, match="confirm"):
        sign_in(ai)
    ai.signer = KEY
    address = came_back(ai, account.start())
    ai.nonce = "from another sign-in"
    with pytest.raises(ValueError, match="confirm"):
        asyncio.run(account.finish(address))
    assert not account.connected


def test_plan_use_must_be_allowed(ai):
    ai.scope = "openid email"
    with pytest.raises(ValueError, match="wasn't allowed to use"):
        sign_in(ai)
    assert not account.connected


def test_refresh_once_for_everyone_and_sign_out(ai):
    ai.expires_in = 1
    sign_in(ai)

    async def many():
        return await asyncio.gather(*(account.models() for _ in range(4)))
    assert [m["id"] for m in asyncio.run(many())[0]] == ["gpt-9-astra", "gpt-9-sol"]
    assert ai.refreshes == 1 and account._load()["refresh_token"] == "RT2"
    ai.good_tokens = {"AT-new2"}                                  # refused early: one refresh, then it works
    asyncio.run(account.models())
    assert ai.refreshes == 2
    out = asyncio.run(account.disconnect())
    assert out["confirmed"] and not out["connected"] and ai.revoked["token"] == "RT2"
    assert set(account._load()) == {"host_id", "client_id"}


def test_ended_sign_in_says_so_but_a_hiccup_keeps_it(ai):
    ai.expires_in = 1
    sign_in(ai)
    ai.refresh_error = "server_error"
    with pytest.raises(ValueError, match="few minutes"):
        asyncio.run(account.models())
    assert account.connected
    ai.refresh_error = "refresh_token_expired"
    with pytest.raises(ValueError, match="Sign in again"):
        asyncio.run(account.models())
    assert not account.connected


def test_installed_ios_apps_still_find_the_account(ai, client):
    sign_in(ai)
    assert client.get("/api/chatgpt").json() == client.get("/api/ai").json()
    assert client.get("/api/chatgpt/models").json()["models"][0]["id"] == "gpt-9-astra"
    assert client.delete("/api/chatgpt").json()["confirmed"] and not account.connected


# --- writing a game ------------------------------------------------------------------------------
WORDS = ("anchor badger candle donkey engine falcon garlic hammer island jigsaw kettle ladder magnet needle orange "
         "pepper quartz rocket saddle tunnel umpire violin walnut yogurt zipper basket cactus dragon eraser feather "
         "guitar helmet").split()


def clue(i, **kw):
    w = WORDS[i % len(WORDS)]
    return {"clue": f"Number {i} on list {w[::-1]}{i} of things {w[::-1]}ish", "response": f"What is a {w}?",
            "note": "", "say": "", "sources": [], **kw}


def board(cats=3, final=True):
    g = {"title": "Test Night", "categories": [{"name": f"AI name {c}", "clues": [clue(c * 5 + i) for i in range(5)]}
                                               for c in range(cats)]}
    if final:
        g["final"] = {"category": "Finale", **clue(31)}
    return g


def lineup(n=3):
    return {"categories": [{"name": f"Topic {c}", "about": "things"} for c in "ABCDEF"[:n]],
            "spares": [{"name": "Spare", "about": "more"}]}


def run(*steps):
    async def go():
        for s in steps:
            await s()
            await asyncio.gather(hub.maker.task, return_exceptions=True)
        return hub.maker.view()
    return asyncio.run(go())


BRIEF = {"size": "quick", "ages": [9, "adult", 6, "adult"], "topics": ["Volcanoes"], "notes": "nothing scary"}


def no_problems(monkeypatch):
    monkeypatch.setattr(maker, "problems", lambda g, gid=None: [])


def test_lineup_then_game(ai, monkeypatch):
    no_problems(monkeypatch)
    sign_in(ai)
    game = board()
    game["categories"][0]["clues"][0]["sources"] = ["https://good.example/a", "https://gone.example/b", "http://good.example/c"]
    game["categories"][0]["clues"][1]["sources"] = ["https://gone.example/b"]
    ai.answers = [lineup(), game]
    v = run(lambda: hub.maker.lineup(BRIEF))
    assert v["phase"] == "choose" and [c["name"] for c in v["categories"]] == ["Topic A", "Topic B", "Topic C"]
    assert v["left_today"] == 10                                   # a lineup isn't a game
    v = run(lambda: hub.maker.write(categories=["Topic A", "My own", "Topic C"]))
    assert v["phase"] == "done" and v["left_today"] == 9 and v["problems"] == 0
    g = storage.load(v["game_id"])
    assert [c["name"] for c in g["categories"]] == ["Topic A", "My own", "Topic C"]
    assert [q["value"] for q in g["categories"][0]["clues"]] == [200, 400, 600, 800, 1000]
    assert g["categories"][0]["clues"][0]["sources"] == [{"url": "https://good.example/a"}]
    assert "sources" not in g["categories"][0]["clues"][1] and "say" not in g["final"]
    assert g["audience"] == "ages 6 and 9 plus 2 adults" and g["made_by"] == "Buzzard with ChatGPT"
    sent = ai.asked[1]
    assert sent["model"] == "gpt-9-sol" and "My own" in sent["input"][0]["content"]
    assert mcp_server.GAME_FORMAT["tips"][0] in sent["instructions"]
    assert "What is" not in json.dumps(hub.state()["maker"])        # the TV gets this: no answers
    storage.delete(v["game_id"])


def test_names_are_never_sent(ai, client):
    from buzzard import history
    history.set_age("Zebedee", 9)
    sign_in(ai)
    form = client.get("/api/make").json()
    assert form["ages"]["Zebedee"] == 9 and "Zebedee" in form["players"]
    ai.answers = [lineup()]
    run(lambda: hub.maker.lineup({**BRIEF, "ages": [form["ages"]["Zebedee"]]}))
    assert "Zebedee" not in json.dumps(ai.asked) and "age 9" in ai.asked[0]["input"][0]["content"]


def test_problems_go_back_to_be_fixed(ai):
    sign_in(ai)
    game = board()
    game["categories"][1]["clues"][2].update(clue="A rocket flies to space", response="What is a rocket?")
    fix = {"fixes": [{"id": "c2q3", "new": clue(30, clue="It climbs from a launch pad on a column of flame", response="What is a rocket?")},
                     {"id": "c9q9", "new": clue(29)}]}
    ai.answers = [game, fix, {"fixes": []}, {"fixes": []}]
    v = run(lambda: hub.maker.write(BRIEF, ["Alpha", "Beta", "Gamma"]))
    assert v["phase"] == "done", v
    g = storage.load(v["game_id"])
    q = g["categories"][1]["clues"][2]
    assert q["clue"].startswith("It climbs") and q["value"] == 600
    assert "Problems:" in ai.asked[1]["input"][0]["content"] and "c2q3" in ai.asked[1]["input"][0]["content"]
    assert not storage.giveaways(g)[0]
    storage.delete(v["game_id"])


def ladder(levels=10):
    qs = [{"level": n, "question": f"Which one is {WORDS[i][::-1]}{i}?", "correct": WORDS[i], "wrong": ["aaaaaaaa", "bbbbbbbb", "cccccccc"],
           "note": "", "say": "", "sources": []} for i, n in enumerate(n for n in range(1, levels + 1) for _ in range(2))]
    return {"title": "Climb", "questions": qs}


def test_ladder_is_written_at_once_and_misfits_dropped(ai):
    sign_in(ai)
    game = ladder()
    game["questions"][3]["correct"] = "x" * 60
    ai.answers = [game] + [{"fixes": []}] * 2
    v = run(lambda: hub.maker.lineup({**BRIEF, "game_type": "ladder"}))
    assert v["phase"] == "done", v
    g = storage.load(v["game_id"])
    assert g["levels"] == 10 and len(g["questions"]) == 19
    storage.delete(v["game_id"])


def test_replace_one_question(ai, monkeypatch):
    sign_in(ai)
    gid = storage.save({"title": "Swap me", "audience": "ages 6 and 9", **{k: v for k, v in board(1).items() if k != "title"}, "categories": [
        {"name": "Zoo", "clues": [{"value": 200, "clue": "It has a long trunk", "response": "What is an elephant?"},
                                  {"value": 400, "clue": "It hops with a pouch", "response": "What is a kangaroo?"}]}],
        "final": {"category": "Sky", "clue": "It rises in the east", "response": "What is the Sun?"}})
    bad = clue(1, clue="A giraffe is this animal", response="What is a giraffe?")
    ai.answers = [bad, clue(2, clue="The tallest animal on land", response="What is a giraffe?")]
    v = run(lambda: hub.maker.replace(gid, "c1q2"))
    assert v["phase"] == "done" and v["game_id"] == gid and v["left_today"] == 10
    assert "typical 9-year-old" in ai.asked[0]["input"][0]["content"]
    g = storage.load(gid)
    assert g["categories"][0]["clues"][1]["clue"] == "The tallest animal on land"
    assert g["categories"][0]["clues"][1]["value"] == 400
    ai.answers = [bad] * 3
    v = run(lambda: hub.maker.replace(gid, "c1q1"))
    assert v["phase"] == "error" and storage.load(gid) == g         # the old question stays
    with pytest.raises(ValueError, match="no such question"):
        asyncio.run(hub.maker.replace(gid, "c7q1"))
    with pytest.raises(ValueError, match="built-in"):
        asyncio.run(hub.maker.replace("family-starter", "c1q1"))
    storage.delete(gid)


def test_refusals_in_plain_words(ai, monkeypatch):
    sign_in(ai)
    err = lambda code, status: httpx.Response(status, json={"error": {"code": code}})
    for answer, says in [(err("subscription_sharing_usage_limit_exceeded", 429), "Usage limit reached"),
                         (err("subscription_sharing_user_not_eligible", 403), "Plus or Pro"),
                         (httpx.Response(200, content='data: {"type":"response.output_text.delta","delta":"{"}\n\n'), "cut off"),
                         (httpx.Response(200, content='data: {"type":"response.failed","response":{"error":{"code":"subscription_sharing_usage_unavailable"}}}\n\n'), "few minutes"),
                         ({"title": "x", "categories": [], "final": clue(1)}, "didn't fit")]:
        ai.answers = [answer]
        v = run(lambda: hub.maker.write(BRIEF))
        assert v["phase"] == "error" and says in v["error"], v


def test_daily_limit_and_one_at_a_time(ai, client):
    with pytest.raises(ValueError, match="Connect an AI account"):
        asyncio.run(hub.maker.write(BRIEF))
    sign_in(ai)
    asyncio.run(hub.do("settings", games_per_day=1))
    ai.answers = [{"title": "x", "categories": []}]

    async def twice():
        await hub.maker.write(BRIEF)
        with pytest.raises(ValueError, match="already working"):
            await hub.maker.write(BRIEF)
        await hub.maker.cancel()
        assert hub.maker.view()["phase"] == "idle"
        with pytest.raises(ValueError, match="today's limit"):
            await hub.maker.write(BRIEF)
    asyncio.run(twice())
    r = client.post("/api/make/lineup", json={**BRIEF, "ages": ["Bob"]})
    assert r.status_code == 400 and "age" in r.json()["detail"]


def test_links_into_the_home_network_are_not_opened(monkeypatch):
    seen = []
    monkeypatch.setattr(maker, "_link_transport", httpx.MockTransport(lambda r: seen.append(r.url.host) or httpx.Response(
        302, headers={"location": "https://192.168.1.1/admin"})))
    qs = [{"sources": [{"url": u}]} for u in ("https://127.0.0.1/", "https://10.0.0.5/x", "https://8.8.8.8:8443/", "https://8.8.8.8/")]
    assert asyncio.run(maker.drop_dead_links(qs)) == 4
    assert seen == ["8.8.8.8"] and all("sources" not in q for q in qs)


def test_over_mcp_only_on_the_home_network(ai):
    call = lambda name, **a: asyncio.run(mcp_server.mcp.call_tool(name, a))
    sign_in(ai)
    assert "s•••@example.com" in str(call("ai_account"))
    assert "gpt-9-astra" in str(call("ai_account", action="models"))
    assert "idle" in str(call("make_game"))
    assert not {"make_game", "ai_account"} & (mcp_server.CLOUD_TOOLS | mcp_server.CLOUD_HOST_TOOLS)
    call("update_settings", games_per_day=3)
    assert hub.maker.left() == 3


def test_say_must_be_the_whole_clue_and_notes_drop_the_value():
    q = clue(1, clue="This yellow Pokémon with red cheeks travels with Ash", say="Pokémon: POH-kay-mon.",
             note="$1,000 — Ash's partner.")
    assert maker._tidy(q)["note"] == "Ash's partner." and "say" not in maker._tidy(q)
    whole = "This yellow POH-kay-mon with red cheeks travels with Ash"
    assert maker._tidy({**q, "say": whole})["say"] == whole


def test_top_questions_stay_within_reach_of_the_oldest_child():
    about = lambda *ages: maker._about(maker.check_brief({"ages": list(ages)}))
    assert "typical 5-year-old" in about(3, 5)
    assert "year-old" not in about(3, 5, "adult") and "year-old" not in about()


@pytest.mark.parametrize("ages, says", [([], "family, mixed ages"), ([9], "age 9"), (["adult"], "an adult"),
                                        (["adult", "adult"], "adults"), ([10, 7, 8, "adult"], "ages 7, 8 and 10 plus an adult")])
def test_audience(ages, says):
    assert maker.audience(ages) == says
