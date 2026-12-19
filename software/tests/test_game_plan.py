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
    r = plan("rematch", audience="family", categories=["space", "Volcanoes", "Volcanoes"])
    assert r["avoid_categories"] == ["Space", "Oceans", "Pixar Movies"]
    assert r["duplicates_in_request"] == ["Volcanoes"]     # merged into one, and reported
    assert r["brief"]["categories"] == ["space", "Volcanoes"]
    q = next(q for q in r["ask_user"] if q["about"] == "repeats")
    assert q["categories"] == ["space"]


def test_player_names_help_the_audience_question():
    r = plan("game", players=["Dad", "Emma"])
    assert "Dad, Emma" in r["ask_user"][0]["ask"]


def test_tool_is_available_and_allowed_from_the_cloud():
    assert "plan_game" in mcp_server.CLOUD_TOOLS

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
