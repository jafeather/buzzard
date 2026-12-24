"""The good and bad examples assistants learn from must pass (and fail) the hub's own checks."""
from buzzard import mcp_server, storage


def _check(q, kind):
    if kind == "ladder":
        data = {"game_type": "ladder", "questions": [{**q, "level": 1}]}
    else:
        data = {"categories": [{"name": "Examples", "clues": [{**q, "value": 200}]}]}
    errors, warnings = storage.giveaways(data)
    return errors + warnings


def test_recommended_examples_raise_no_warnings():
    for kind in ("jeopardy", "ladder"):
        f = mcp_server.get_game_format(kind)
        for q in f["good_examples"] + [b["better"] for b in f["bad_examples"]]:
            assert _check(q, kind) == [], q


def test_a_year_as_the_answer_is_warned_about():
    assert "just a year" in _check({"clue": "The Berlin Wall fell in this year", "response": "What is 1989?"}, "")[0]
    q = {"question": "When did the Berlin Wall fall?", "correct": "1989", "wrong": ["1985", "1987", "1991"]}
    assert "just a year" in _check(q, "ladder")[0]
    for ok in ("What is 88?", "What is 1984 by George Orwell?", "What is 26.2?"):
        assert _check({"clue": "Name it", "response": ok}, "") == []


def test_a_clue_too_long_to_hear_is_warned_about():
    long = next(b for b in mcp_server.GAME_FORMAT["bad_examples"] if "too long" in b["why_bad"])
    assert "by ear" in _check(long, "")[0]


def test_built_in_games_follow_the_advice():
    for g in storage.list_all():
        if g.get("builtin"):
            for w in storage.problems(storage.load(g["id"]), g["id"]):
                assert "just a year" not in w and "by ear" not in w, w
