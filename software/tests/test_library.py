"""Game archive, fact-check references, player pictures."""
import asyncio
import base64
import io

import pytest

from buzzard import avatars, history, storage
from buzzard.hub import hub

GAME = {"title": "Refs", "categories": [{"name": "Sky", "clues": [
    {"value": 200, "clue": "Blue on a sunny day", "response": "What is the sky?",
     "sources": [{"url": "https://en.wikipedia.org/wiki/Sky", "title": "Sky"}, "https://example.org/sky"],
     "image": "https://upload.example.org/sky.jpg", "note": "Rayleigh scattering."}]}],
    "final": {"category": "F", "clue": "fc", "response": "fr", "sources": ["https://example.org/f"]}}


def png(color=(200, 30, 30), size=(400, 300)) -> bytes:
    from PIL import Image
    b = io.BytesIO()
    Image.new("RGB", size, color).save(b, "PNG")
    return b.getvalue()


def test_references_validate_and_reach_the_host():
    gid = storage.save(dict(GAME), "refs-game", overwrite=True)
    for bad in ({"sources": "https://x.org"}, {"sources": ["javascript:alert(1)"]},
                {"image": "file:///etc/passwd"}, {"note": "x" * 700}, {"sources": ["https://a.org"] * 7}):
        g = {"title": "Bad", "categories": [{"name": "A", "clues": [{"value": 1, "clue": "c", "response": "r", **bad}]}]}
        with pytest.raises(ValueError):
            storage.validate(g)

    async def run():
        await hub.do("load", game_id=gid)
        await hub.do("select", category=0, clue=0)
        c = hub.snapshot()["clue"]
        assert c["sources"][1] == {"url": "https://example.org/sky"} and c["note"].startswith("Rayleigh")
        assert hub.snapshot()["final"]["sources"] == [{"url": "https://example.org/f"}]
    asyncio.run(run())
    assert next(g for g in storage.list_all() if g["id"] == gid)["has_sources"]


def test_archive_hides_and_restores(client):
    gid = storage.save(dict(GAME, title="Old One"), "old-one", overwrite=True)
    assert client.post(f"/api/games/{gid}/archive", json={"archived": True}).status_code == 200
    assert gid not in {g["id"] for g in client.get("/api/state").json()["games"]}
    arch = {g["id"]: g for g in client.get("/api/games?archived=true").json()}
    assert arch[gid]["archived"] is True
    assert client.get(f"/api/games/{gid}").status_code == 200          # still loadable / previewable
    client.post(f"/api/games/{gid}/archive", json={"archived": False})
    assert gid in {g["id"] for g in client.get("/api/state").json()["games"]}
    assert client.post("/api/games/nope/archive", json={"archived": True}).status_code == 404
    assert client.post(f"/api/games/{gid}/star", json={"starred": True}).json()["starred"]


def test_avatar_processing():
    from PIL import Image
    out = avatars.process_image(png(size=(1200, 800)))
    im = Image.open(io.BytesIO(out))
    assert im.format == "WEBP" and im.size == (256, 256)
    with pytest.raises(ValueError):
        avatars.process_image(b"not a picture")
    svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><circle cx="5" cy="5" r="4" fill="gold"/></svg>'
    assert Image.open(io.BytesIO(avatars.render_svg(svg))).size == (256, 256)
    # External files in an SVG are not read.
    evil = ('<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" viewBox="0 0 10 10">'
            '<image xlink:href="file:///etc/passwd" width="10" height="10"/></svg>')
    try:
        avatars.render_svg(evil)
    except ValueError:
        pass


def test_avatar_links_must_be_public():
    for url in ("http://example.org/a.png", "https://127.0.0.1/a.png", "https://192.168.1.10/a.png",
                "https://localhost/a.png", "file:///etc/passwd"):
        with pytest.raises(ValueError):
            asyncio.run(avatars.fetch(url))


def test_avatars_follow_the_player(client):
    async def setup():
        await hub.do("name", player="red", name="Avi")
        await hub.do("name", player="green", name="Green")      # default name: no picture allowed
    asyncio.run(setup())
    r = client.post("/api/players/avatar", data={"player": "R"}, files={"file": ("a.png", png(), "image/png")})
    assert r.status_code == 200, r.text
    url = r.json()["avatar"]
    assert url.startswith("/avatars/") and client.get(url).headers["content-type"] == "image/webp"
    me = next(p for p in client.get("/api/state").json()["game"]["players"] if p["id"] == "R")
    assert me["avatar"] == url
    bad = client.post("/api/players/avatar", data={"player": "G"}, files={"file": ("a.png", png(), "image/png")})
    assert bad.status_code == 400 and "name first" in bad.json()["detail"]
    assert client.get("/avatars/../../etc/passwd").status_code == 404
    assert client.delete("/api/players/avatar?player=red").json()["avatar"] is None
    assert history.get_player("Avi")["avatar"] is None


def test_avatar_through_mcp(client):
    """An AI draws a picture (SVG) or sends a file; cloud assistants may too."""
    from tests.test_mcp import _cloud_post
    asyncio.run(hub.do("name", player="blue", name="Bea"))
    svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><rect width="10" height="10" fill="teal"/></svg>'
    r = _cloud_post(client, {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                             "params": {"name": "set_player_avatar", "arguments": {"player": "blue", "svg": svg}}})
    assert not r.json()["result"].get("isError"), r.text
    assert avatars.url_for("Bea")
    b64 = base64.b64encode(png((10, 200, 10))).decode()
    r = _cloud_post(client, {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                             "params": {"name": "set_player_avatar", "arguments": {"player": "Bea", "image_base64": b64}}})
    assert not r.json()["result"].get("isError"), r.text
    r = _cloud_post(client, {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                             "params": {"name": "set_player_avatar", "arguments": {"player": "Bea", "svg": svg, "image_base64": b64}}})
    assert r.json()["result"]["isError"]                                 # exactly one source


def test_leaderboard_shows_pictures():
    history.save_player("Lea")
    history.record("jeopardy", "g", "T", [("Lea", "Red", 500, True)])
    avatars.save("Lea", avatars.process_image(png()))
    row = next(r for r in history.leaderboard() if r["name"] == "Lea")
    assert row["avatar"].startswith("/avatars/")


def test_repeated_clues_are_flagged(client):
    first = {"title": "Dup A", "categories": [{"name": "Sky", "clues": [
        {"value": 200, "clue": "The red planet", "response": "What is Mars?"}]}]}
    storage.save(first, "dup-a", overwrite=True)
    second = {"title": "Dup B", "difficulty": "easy", "categories": [{"name": "Space", "clues": [
        {"value": 200, "clue": "the RED planet!", "response": "What is Mars?"},
        {"value": 400, "clue": "Fourth planet from the Sun", "response": "Mars"}]}]}
    r = client.post("/api/games", json={"game": second})
    w = r.json()["warnings"]
    assert any("Dup A" in x for x in w) and any("same answer" in x for x in w), w
    assert next(g for g in storage.list_all() if g["id"] == r.json()["game_id"])["difficulty"] == "easy"
    with pytest.raises(ValueError):
        storage.validate({**second, "difficulty": "brutal"})


def test_near_duplicates_in_one_game_are_flagged():
    from buzzard.storage import duplicates
    q = lambda v, c, r: {"value": v, "clue": c, "response": r}
    game = {"title": "90s", "categories": [
        {"name": "Retro Tech", "clues": [q(200, "This 3.5-inch square disk held 1.44 megabytes", "What is a floppy disk?"),
                                         q(400, "Dial-up made this screeching sound to get online", "What is a modem?")]},
        {"name": "School Days", "clues": [q(200, "Kids saved homework on these bendy squares", "What are floppy disks?"),
                                          q(400, "Before USB sticks, this 1.44 MB floppy disk format was everywhere", "What is the 3.5-inch floppy?")]},
        {"name": "Space", "clues": [q(200, "The planet we live on", "What is Earth?"),
                                    q(400, "The closest star to Earth", "What is the Sun?")]}]}
    w = [x for x in duplicates(game, "none") if "in this game" in x]
    assert any("School Days 200 and Retro Tech 200" in x and "nearly the same answer" in x for x in w), w
    assert any("School Days 400" in x and 'both about "floppy' in x for x in w), w
    assert not any("Space" in x for x in w), w           # mentioning Earth isn't asking about it
    assert not any("modem" in x.lower() for x in w), w


def test_preview_and_get_game_show_repeats(client):
    from buzzard import mcp_server, storage
    q = lambda v, c, r: {"value": v, "clue": c, "response": r}
    gid = storage.save({"title": "Floppy twice", "categories": [{"name": "Tech", "clues": [
        q(200, "This 3.5-inch square disk held 1.44 megabytes", "What is a floppy disk?"),
        q(400, "Kids saved homework on these bendy squares", "What are floppy disks?")]}]}, "floppy-twice", overwrite=True)
    w = client.get(f"/api/games/{gid}/check").json()["warnings"]
    assert len(w) == 1 and "nearly the same answer" in w[0]
    assert mcp_server.get_game(gid)["warnings"] == w


BAD_90S = [
    ("These baggy jeans worn low on the hips were a major fashion statement of the decade", "What are baggy jeans (or JNCO jeans)?"),
    ("This temporary tattoo-like body art used sticky designs popular at malls and fairs", "What are stick-on tattoos (or temporary tattoos)?"),
    ("This 1993 Jurassic Park sequel's actual first film introduced audiences to living dinosaurs", "What is Jurassic Park?"),
]


def _game(pairs, cat="90s"):
    return {"title": "Giveaway test", "categories": [{"name": cat, "clues": [
        {"value": 200 * (i + 1), "clue": c, "response": r} for i, (c, r) in enumerate(pairs)]}]}


def test_answers_in_the_clue_are_caught():
    from buzzard import storage
    bad, hints = storage.giveaways(_game(BAD_90S))
    assert len(bad) == 3, bad
    assert any('"baggy jeans" is in the clue' in b for b in bad)
    assert any('"temporary tattoos" is in the clue' in b for b in bad)   # "tattoo-like" counts
    assert any('"Jurassic Park" is in the clue' in b for b in bad)
    # category name counts too
    assert storage.giveaways(_game([("They flew Apollo 11", "Who are the astronauts?")], cat="Astronauts"))[0]


def test_good_rewrites_pass_and_hints_and_alternatives_warn():
    from buzzard import mcp_server, storage
    good = [(b["better"]["clue"], b["better"]["response"]) for b in mcp_server.GAME_FORMAT["bad_examples"]]
    bad, hints = storage.giveaways(_game(good))
    assert bad == [] and hints == [], (bad, hints)
    _, hints = storage.giveaways(_game([("This Jurassic sequel came out in 1997", "What is Jurassic Park III?"),
                                        ("These pants were huge", "What are baggy jeans (or JNCOs)?")]))
    assert any('uses "jurassic"' in h for h in hints) and any("lists alternatives" in h for h in hints), hints
    # passing mentions aren't hints: "Earth" in a clue about the Sun
    assert storage.giveaways(_game([("The closest star to Earth", "What is the Sun?")])) == ([], [])


def test_clues_that_say_the_answer_out_loud_are_caught():
    """Clues are read aloud: a sound-alike of the answer says it (docs/game-writing.md)."""
    from buzzard import storage
    bad, _ = storage.giveaways(_game([('A word that sounds like "knight" but means after dark', "What is night?"),
                                      ("It sounds just like 'write' but means correct", "What is right?")]))
    assert len(bad) == 2 and all("read aloud, the clue says the answer" in b for b in bad), bad
    assert '"knight" sounds just like "night"' in bad[0]
    # a sound-alike without "sounds like" only warns; spelling games warn too
    bad, hints = storage.giveaways(_game([("A knight rides out after this falls", "What is night?"),
                                          ("This word is spelled the same backwards", "What is a palindrome?")]))
    assert bad == [] and len(hints) == 2, (bad, hints)
    assert any('"knight" in the clue sounds like' in h for h in hints)
    assert any("depends on spelling" in h for h in hints)
    # words that only share consonants aren't sound-alikes; a plain "backwards" isn't spelling
    assert storage.giveaways(_game([('The plural of "mouse"', "What is mice?"),
                                    ("This bird can fly backwards", "What is the hummingbird?")])) == ([], [])


def test_builtin_games_have_no_giveaways():
    from buzzard import storage
    for item in [g for g in storage.list_all(include_archived=True) if g.get("builtin")]:
        bad, _ = storage.giveaways(storage.load(item["id"]))
        assert bad == [], (item["id"], bad)


def test_save_game_refuses_giveaways_and_import_asks_first(client):
    import asyncio
    import pytest
    from buzzard import mcp_server, storage
    from mcp.server.mcpserver.exceptions import ToolError
    with pytest.raises(ToolError, match="give their answer away"):
        asyncio.run(mcp_server.save_game(_game(BAD_90S), game_id="giveaway-test", overwrite=True))
    assert "giveaway-test" not in [g["id"] for g in storage.list_all(include_archived=True)]
    r = client.post("/api/games", json={"game": _game(BAD_90S)})
    assert r.status_code == 422 and len(r.json()["detail"]["giveaways"]) == 3
    r = client.post("/api/games", json={"game": _game(BAD_90S), "allow_giveaways": True})
    assert r.status_code == 200
    gid = r.json()["game_id"]
    assert any("is in the clue" in w for w in client.get(f"/api/games/{gid}/check").json()["warnings"])
    assert any("is in the clue" in w for w in mcp_server.get_game(gid)["warnings"])


def test_theme_words_dont_make_repeats():
    """In a Christmas game "Christmas" is everywhere; it alone doesn't make two clues the same subject."""
    from buzzard.storage import duplicates
    q = lambda v, c, r: {"value": v, "clue": c, "response": r}
    clues = [q(200, "Mariah Carey's 1994 holiday hit", "What is 'All I Want for Christmas Is You'?"),
             q(400, "Ralphie wants a Red Ryder BB gun in this 1983 film", "What is A Christmas Story?"),
             q(600, "Bing Crosby's Irving Berlin classic", "What is 'White Christmas'?"),
             q(800, "British dessert set alight with brandy", "What is Christmas pudding?"),
             q(1000, "Prince Albert made this German custom popular", "What is the Christmas tree?")]
    game = {"title": "Xmas", "categories": [{"name": "Holiday", "clues": clues}]}
    assert [w for w in duplicates(game, "none", library=False)] == []
