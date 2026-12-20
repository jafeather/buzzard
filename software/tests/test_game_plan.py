"""plan_game: works out what to ask the user before an assistant writes a game."""
import asyncio

from buzzard import game_plan, mcp_server
from buzzard.game_plan import plan


def abouts(r):
    return [q["about"] for q in r.get("ask_user", [])]


def test_bare_request_asks_who_and_what_first():
    r = plan("make us a game for tonight")
    assert r["ready"] is False
    assert abouts(r)[:2] == ["audience", "categories"] and len(r["ask_user"]) <= 3
    cats = r["ask_user"][1]
    assert cats["offer_suggestions"] == 8                 # 6 needed + 2 extra to choose from
    assert "related" in r["next"] and "rounds_asked=1" in r["next"]


def test_partial_categories_get_suggestions_for_the_rest():
    r = plan("Harry Potter and space", audience="kids 8 and 11, plus parents",
             categories=["Harry Potter", "Space"], rounds_asked=1)
    assert r["ready"] is False
    q = next(q for q in r["ask_user"] if q["about"] == "categories")
    assert "2 of 6" in q["ask"] and q["offer_suggestions"] == 6
    assert any(q["about"] == "angle" and q["category"] == "Space" for q in r["ask_user"])


def test_enough_detail_is_ready_with_defaults_stated():
    six = ["Dinosaurs", "Disney Songs", "US Capitals", "Minecraft", "Ocean Animals", "Pizza"]
    r = plan("game night", audience="ages 7-40", categories=six)
    assert r["ready"] is True and "ask_user" not in r
    assert r["assumed"] == {"difficulty": "mixed"}
    assert r["brief"]["board"] == "6 categories x 5 clues" and r["brief"]["final"] is True
    assert "get_game_format" in r["next"] and "never the answers" in r["next"]


def test_quick_board_needs_three():
    r = plan("quick one", audience="adults", categories=["Wine", "Jazz", "Chess"], size="quick",
             difficulty="hard", notes="none")
    assert r["ready"] is True and r["brief"]["board"] == "3 categories x 5 clues"


def test_you_choose_and_round_limit_stop_the_questions():
    r = plan("surprise us", you_choose=True)
    assert r["ready"] is True
    assert "audience" in r["assumed"] and "you pick the other 6" in r["assumed"]["categories"]
    r = plan("hmm", rounds_asked=2)
    assert r["ready"] is True


def test_library_repeats_and_duplicates_are_flagged(monkeypatch):
    monkeypatch.setattr(game_plan.storage, "list_all",
                        lambda: [{"categories": ["Space", "Oceans"]}, {"categories": ["Pixar Movies"]}])
    r = plan("rematch", audience="family, kids 6 and 9", categories=["space", "Volcanoes", "Volcanoes"])
    assert r["avoid_categories"] == ["Space", "Oceans", "Pixar Movies"]
    assert r["duplicates_in_request"] == ["Volcanoes"]     # merged into one, and reported
    assert r["brief"]["categories"] == ["space", "Volcanoes"]
    q = next(q for q in r["ask_user"] if q["about"] == "repeats")
    assert q["categories"] == ["space"]


def test_audience_without_ages_asks_how_old():
    for who in ("family", "the kids", "my class", "kids and parents", "the Smiths"):
        r = plan("game", audience=who, categories=["A", "B", "C", "D", "E", "F"])
        assert r["ready"] is False and abouts(r)[0] == "ages", who
        assert "how old" in r["ask_user"][0]["ask"].lower()
        assert r["brief"]["ages_known"] is False
    for who in ("1st grade and kindergarten", "kids 5 and 7", "ages 8-12 plus parents", "adults",
                "teens", "middle school", "grandparents and two 6-year-olds", "preschoolers"):
        r = plan("game", audience=who, categories=["A", "B", "C", "D", "E", "F"])
        assert "ages" not in abouts(r) and r["brief"]["ages_known"] is True, who
    # after two rounds it stops asking and states the assumption
    r = plan("game", audience="family", categories=list("ABCDEF"), rounds_asked=2)
    assert r["ready"] is True and "ages" in r["assumed"]


def test_ages_are_asked_with_who_is_playing():
    assert "how old" in plan("make a game")["ask_user"][0]["ask"]
    assert "how old" in plan("game", seats=SEATS_NAMED)["ask_user"][0]["ask"]


SEATS_DEFAULT = [{"color": c, "name": c.title(), "named": False, "avatar": False}
                 for c in ("red", "green", "blue", "yellow")]
SEATS_NAMED = [{"color": "red", "name": "Dad", "named": True, "avatar": True},
               {"color": "green", "name": "Emma", "named": True, "avatar": False},
               {"color": "blue", "name": "Blue", "named": False, "avatar": False},
               {"color": "yellow", "name": "Yellow", "named": False, "avatar": False}]


def test_no_names_asks_who_has_which_color():
    r = plan("game", seats=SEATS_DEFAULT)
    q = r["ask_user"][0]
    assert q["about"] == "audience" and q["seats"] is True and "which color" in q["ask"]
    assert "set_players" in r["next"]
    # audience known, buzzers still unnamed: a separate, non-blocking question
    r = plan("game", audience="adults", seats=SEATS_DEFAULT)
    assert "seats" in abouts(r) and abouts(r).index("seats") < abouts(r).index("categories")
    six = ["A", "B", "C", "D", "E", "F"]
    assert plan("game", audience="adults", categories=six, seats=SEATS_DEFAULT)["ready"] is True


def test_named_seats_are_confirmed_and_pictures_offered():
    r = plan("game", seats=SEATS_NAMED)
    q = r["ask_user"][0]
    assert "Dad on red, Emma on green" in q["ask"] and q["seats"] is False
    assert r["offer_avatars"]["without_picture"] == ["Emma"]
    assert "no picture yet for Emma" in r["next"] and "set_player_avatar" in r["next"]
    assert "optional" in r["next"]
    # only offered on the first round, and again when it's time to write
    assert "set_player_avatar" not in plan("game", seats=SEATS_NAMED, rounds_asked=1)["next"]
    assert "set_player_avatar" in plan("game", seats=SEATS_NAMED, you_choose=True)["next"]


def test_cloud_without_hosting_points_to_the_host_page():
    r = plan("game", seats=SEATS_DEFAULT, can_set_players=False)
    assert "host page" in r["next"] and "set_players" not in r["next"]


def test_tool_is_available_and_allowed_from_the_cloud():
    assert "plan_game" in mcp_server.CLOUD_TOOLS and "set_players" in mcp_server.CLOUD_TOOLS

    async def run():
        tools = {t.name: t for t in await mcp_server.mcp.list_tools()}
        assert "plan_game" in tools
        res = await mcp_server.mcp.call_tool("plan_game", {"request": "a game about birds"})
        return res
    res = asyncio.run(run())
    text = str(res)
    assert "ready" in text and "audience" in text


def test_write_game_prompt_starts_with_planning():
    text = mcp_server.write_game_prompt()
    assert text.index("plan_game") < text.index("get_game_format")
    assert "suggest" in text
