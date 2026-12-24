"""plan_game: works out what to ask the user before an assistant writes a game."""
import asyncio
import datetime as dt
import json
import re

from buzzard import game_plan, history, mcp_server
from buzzard.game_plan import plan


SIX = ["Dinosaurs", "Disney Songs", "US Capitals", "Minecraft", "Ocean Animals", "Pizza"]
SEATS_DEFAULT = [{"color": c, "name": c.title(), "named": False, "avatar": False}
                 for c in ("red", "green", "blue", "yellow")]
SEATS_NAMED = [{"color": "red", "name": "Dad", "named": True, "avatar": True},
               {"color": "green", "name": "Emma", "named": True, "avatar": False},
               {"color": "blue", "name": "Blue", "named": False, "avatar": False},
               {"color": "yellow", "name": "Yellow", "named": False, "avatar": False}]


def step(r):
    """The one question asked now (never more than one), or None when ready."""
    if r["ready"]:
        assert "ask_user" not in r
        return None
    assert len(r["ask_user"]) == 1
    return r["ask_user"][0]


def asked_from(r):
    """The asked list the assistant is told to send back."""
    return json.loads(re.search(r"asked=(\[.*?\])", r["next"]).group(1))


def test_guided_conversation_from_a_bare_request():
    known, seen = {"asked": [], "seats": SEATS_DEFAULT}, []
    answers = {
        "game": {"game_type": "jeopardy", "size": "standard"},
        "players": {"audience": "Dad and Emma, who is 9", "seats": SEATS_NAMED},
        "pictures": {},
        "topics": {"categories": ["Space", "Harry Potter"]},
        "angle": {"categories": ["Moon Landings", "Harry Potter"]},
        "lineup": {"categories": ["Moon Landings", "Harry Potter", *SIX[:4]]},
        "finish": {"difficulty": "mixed"},
    }
    r = plan("I want to play a new Buzzard game", **known)
    assert r["still_to_come"][:2] == ["players", "ages"]
    while q := step(r):
        seen.append(q["about"])
        known |= answers[q["about"]] | {"asked": asked_from(r)}
        r = plan("I want to play a new Buzzard game", **known)
    assert seen == list(answers)
    assert r["assumed"] == {} and "get_game_format" in r["next"] and "never the answers" in r["next"]
    assert "set_player_avatar" not in r["next"]            # pictures were already offered


def test_skipping_every_question_still_ends():
    for game_type in (None, "ladder"):
        asked, r = [], plan("new game", seats=SEATS_NAMED, game_type=game_type)
        while step(r):
            assert set(asked) < set(asked_from(r))          # always moves on
            asked = asked_from(r)
            r = plan("new game", seats=SEATS_NAMED, game_type=game_type, asked=asked)
        assert {"audience", "categories", "difficulty"} <= set(r["assumed"])


def test_what_the_user_already_said_is_not_asked():
    assert step(plan("a quick game", size="quick"))["about"] == "players"
    assert step(plan("a ladder", game_type="ladder"))["about"] == "players"
    r = plan("game for the kids", audience="kids 7 and 9", difficulty="easy", notes="no spiders")
    assert step(r)["about"] == "topics" and r["still_to_come"] == ["lineup"]


def test_a_ladder_is_recognized_from_the_users_words():
    for said in ("Make a new ladder game", "create a quiz ladder about Christmas", "a multiple-choice game",
                 "make us a ladder for the kids", "Who Wants to Be a Millionaire night", "I want a new ladder"):
        r = plan(said)
        assert r["brief"]["game_type"] == "ladder" and r["brief"]["levels"] == 15, said
        assert step(r)["about"] == "players" and 'game_type="ladder"' in r["next"]
    r = plan("a new ladder game", audience="ages 5 to 7", categories=["Christmas"])
    assert r["ready"] and 'get_game_format with game_type="ladder"' in r["next"]


def test_unclear_kinds_are_asked_and_an_explicit_kind_wins():
    for said in ("new game", "a ladder or a board?", "not a ladder this time", "a game about a ladder truck"):
        r = plan(said)
        assert step(r)["about"] == "game", said
        assert r["brief"]["game_type"] is None and "board" not in r["brief"]
    assert step(plan("the board or a quiz ladder", audience="ages 8 and 9"))["about"] == "game"
    assert plan("a ladder game", game_type="jeopardy")["brief"]["game_type"] == "jeopardy"
    r = plan("a game about fire trucks", audience="ages 5 to 7")       # not asked: a board, as before
    assert r["brief"]["game_type"] == "jeopardy"
    assert plan("surprise us", you_choose=True)["brief"]["game_type"] == "jeopardy"


def test_enough_detail_is_ready_with_defaults_stated():
    r = plan("game night", audience="ages 7-40", categories=SIX, seats=SEATS_DEFAULT)
    assert r["ready"] is True and "ask_user" not in r
    assert r["assumed"] == {"difficulty": "mixed"}
    assert r["brief"]["board"] == "6 categories x 5 clues" and r["brief"]["final"] is True
    assert "optional" in r["next"] and "set_player_avatar" in r["next"]


def test_quick_board_needs_three():
    r = plan("quick one", audience="adults", categories=["Wine", "Jazz", "Chess"], size="quick")
    assert r["ready"] is True and r["brief"]["board"] == "3 categories x 5 clues"


def test_lineup_fills_up_the_categories():
    q = step(plan("game", audience="adults", categories=["Wine", "Jazz"], asked=["pictures"]))
    assert q["about"] == "lineup" and "4 of your own" in q["how"] and q["offer_suggestions"] == 6
    # "surprise us" to the topics question still gets a lineup to approve
    q = step(plan("game", audience="adults", asked=["players", "topics"]))
    assert q["about"] == "lineup" and "6 of your own" in q["how"]


def test_broad_topic_gets_narrowed_once():
    cats = ["Space", *SIX[:5]]
    q = step(plan("game", audience="kids 8 and 11", categories=cats))
    assert q["about"] == "angle" and q["category"] == "Space"
    assert plan("game", audience="kids 8 and 11", categories=cats, asked=["angle"])["ready"] is True


def test_a_whole_school_grade_asks_what_they_are_learning():
    for kind in ("jeopardy", "ladder"):
        q = step(plan("game", audience="ages 10 and 11", categories=["Fifth grade"], game_type=kind,
                      asked=["game", "players", "ages", "topics"]))
        assert q["about"] == "angle" and "learning right now" in q["ask"] and q["examples"]
    # a ladder may mix whole subjects
    r = plan("game", audience="ages 10 and 11", categories=["Science"], game_type="ladder")
    assert r["ready"] or step(r)["about"] != "angle"


def test_you_choose_stops_the_questions():
    r = plan("surprise us", you_choose=True)
    assert r["ready"] is True
    assert "audience" in r["assumed"] and "you pick the other 6" in r["assumed"]["categories"]


def test_library_repeats_and_duplicates_are_flagged(monkeypatch):
    monkeypatch.setattr(game_plan.storage, "list_all",
                        lambda include_archived=False: [{"categories": ["Space Food", "Oceans"]}, {"categories": ["Pixar Movies"]}])
    r = plan("rematch", audience="family, kids 6 and 9", categories=["space food", "Volcanoes", "Volcanoes"],
             asked=["topics"])
    assert r["avoid_categories"] == ["Space Food", "Oceans", "Pixar Movies"]
    assert r["duplicates_in_request"] == ["Volcanoes"]     # merged into one, and reported
    assert r["brief"]["categories"] == ["space food", "Volcanoes"]
    full = plan("rematch", audience="kids 6 and 9", categories=["Oceans", *SIX[:5]])
    assert full["ready"] is True and "already has Oceans: write new clues" in full["next"]
    q = step(r)
    assert q["about"] == "lineup" and q["repeats"] == ["space food"] and "already has space food" in q["how"]


def test_audience_without_ages_asks_how_old():
    for who in ("family", "the kids", "my class", "kids and parents", "the Smiths"):
        r = plan("game", audience=who, categories=SIX)
        assert step(r)["about"] == "ages" and "how old" in step(r)["ask"].lower(), who
        assert r["brief"]["ages_known"] is False
        r = plan("game", audience=who, categories=SIX, asked=["ages"])     # asked once, then assumed
        assert r["ready"] is True and "ages" in r["assumed"]
    for who in ("1st grade and kindergarten", "kids 5 and 7", "ages 8-12 plus parents", "adults",
                "teens", "middle school", "grandparents and two 6-year-olds", "preschoolers"):
        r = plan("game", audience=who, categories=SIX)
        assert r["ready"] is True and r["brief"]["ages_known"] is True, who


def test_players_question_uses_what_the_hub_knows():
    q = step(plan("game", seats=SEATS_DEFAULT, game_type="jeopardy", regulars=["Dad", "Emma"]))
    assert q["seats"] is True and "which color" in q["ask"] and "how old" in q["ask"]
    assert "I remember Dad, Emma" in q["ask"] and "set_players" in q["how"]
    q = step(plan("game", seats=SEATS_NAMED, game_type="jeopardy"))
    assert "Dad on red, Emma on green" in q["ask"] and q["seats"] is False and "how old" in q["ask"]
    # who's playing came with the request, but the buzzers have no names yet
    assert step(plan("game", audience="adults", seats=SEATS_DEFAULT))["about"] == "seats"


def test_pictures_only_offered_to_those_without_one():
    q = step(plan("game", audience="adults", seats=SEATS_NAMED))
    assert q["about"] == "pictures" and "Emma" in q["ask"] and "Dad" not in q["ask"]
    assert "set_player_avatar" in q["how"]
    all_set = [{**s, "avatar": s["named"]} for s in SEATS_NAMED]
    assert step(plan("game", audience="adults", seats=all_set))["about"] == "topics"


def test_cloud_without_naming_points_to_the_host_page():
    q = step(plan("game", seats=SEATS_DEFAULT, can_set_players=False, game_type="jeopardy"))
    assert "host page" in q["how"] and "set_players" not in q["how"]


def test_tool_is_available_and_allowed_from_the_cloud():
    assert "plan_game" in mcp_server.CLOUD_TOOLS and "set_players" in mcp_server.CLOUD_TOOLS

    async def run():
        tools = {t.name: t for t in await mcp_server.mcp.list_tools()}
        assert "plan_game" in tools
        res = await mcp_server.mcp.call_tool("plan_game", {"request": "a game about birds"})
        return res
    res = asyncio.run(run())
    text = str(res)
    assert "ready" in text and "topics" in text


def test_write_game_prompt_starts_with_planning():
    text = mcp_server.write_game_prompt()
    assert text.index("plan_game") < text.index("get_game_format")
    assert "suggest" in text


def test_new_game_prompt_and_steps_match_the_tool():
    text = mcp_server.new_game_prompt()
    assert "plan_game" in text and "one question at a time" in text

    async def run():
        tool = {t.name: t for t in await mcp_server.mcp.list_tools()}["plan_game"]
        return json.dumps(tool.input_schema if hasattr(tool, "input_schema") else tool.inputSchema)
    schema = asyncio.run(run())
    assert all(f'"{s}"' in schema for s in game_plan.STEPS)


AGES = {"Dad": "adult", "Emma": 9}


def test_remembered_ages_are_not_asked_again():
    q = step(plan("game", seats=SEATS_NAMED, game_type="jeopardy", ages=AGES))
    assert "Dad (adult) on red, Emma (9) on green: same again?" in q["ask"] and "how old" not in q["ask"]
    q = step(plan("game", seats=SEATS_NAMED, game_type="jeopardy", ages={"dad": "adult"}))
    assert "how old is Emma?" in q["ask"] and "set_player_ages" in q["how"]
    # names alone are enough when the hub knows their ages
    r = plan("game", audience="Emma and Dad", categories=SIX, ages=AGES)
    assert r["ready"] is True and "Emma is 9" in r["brief"]["audience"] and r["brief"]["ages_known"] is True
    assert plan("game", audience="Emmanuel", categories=SIX, ages=AGES)["ready"] is False
    # what the user says now wins
    assert plan("game", audience="Emma, 10", categories=SIX, ages=AGES)["brief"]["audience"] == "Emma, 10"
    r = plan("surprise us", seats=SEATS_NAMED, ages=AGES, you_choose=True)
    assert "Emma (9)" in r["assumed"]["audience"]


def test_saving_ages(client):
    day = dt.date(2026, 12, 24)
    try:
        out = asyncio.run(mcp_server.set_player_ages({"Zoe": 9, "Gran": "Adult"}))
        assert out["ages"] == {"Gran": "adult", "Zoe": 9}
        assert client.get("/api/ages").json() == out
        assert "ages" not in client.get("/api/state").json()
        history.set_age("Zoe", 9, today=day)
        assert history.ages(dt.date(2027, 12, 23))["Zoe"] == 9 and history.ages(dt.date(2028, 12, 24))["Zoe"] == 11
        for name, age in (("Zoe", 0), ("Zoe", "nine"), ("Zoe", 121), ("Red", 9), (" ", 9)):
            assert client.post("/api/action", json={"action": "age", "name": name, "age": age}).status_code == 400
        assert "age" not in json.dumps(mcp_server.get_history()["players"])       # only plan_game shows them
        assert "Zoe" in str(mcp_server.plan_game("game", audience="Zoe", categories=SIX)["brief"]["audience"])
    finally:
        for n in ("zoe", "Gran"):                          # same person, any case
            assert client.post("/api/action", json={"action": "age", "name": n, "age": ""}).status_code == 200
    assert history.ages() == {}
