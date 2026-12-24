"""Topic size: spot topics too broad for good clues, and say what to ask."""
import pytest

from buzzard import mcp_server, topics


@pytest.mark.parametrize("topic", [
    "Fifth grade", "all of fifth grade", "5th grade", "5th-grade science", "Grade 5 math", "Year 6",
    "kindergarten", "Middle School", "fourth graders", "Science", "general science facts", "Sports",
    "US History", "World History", "Maths", "general knowledge", "Everything", "a bit of everything"])
def test_whole_subjects_and_grades_are_too_broad(topic):
    assert topics.too_broad(topic)
    n = topics.narrowing(topic)
    assert n["topic"] == topic and "?" in n["ask"] and n["why"]
    assert len(n["examples"]) >= 3


@pytest.mark.parametrize("topic", [
    "Fractions", "5th grade fractions", "The American Revolution", "Harry Potter", "Ocean Animals",
    "Minecraft", "US Capitals", "Weather and the water cycle", "Food Science", "High School Musical",
    "A", "日本"])
def test_specific_topics_are_left_alone(topic):
    assert not topics.too_broad(topic)
    assert topics.narrowing(topic) is None


def test_a_grade_asks_what_they_are_learning():
    assert "learning right now" in topics.narrowing("fifth grade")["ask"]
    n = topics.narrowing("fifth grade science")
    assert "learning in science right now" in n["ask"]
    assert "the human body" in n["examples"]


def test_every_suggested_topic_is_itself_narrow_enough():
    for subject, examples in topics.SUBJECTS.items():
        for e in examples:
            assert not topics.too_broad(e), (subject, e)


def test_both_game_formats_carry_the_topic_guide():
    for kind in ("jeopardy", "ladder"):
        guide = mcp_server.get_game_format(kind)["topics"]
        assert "fifth grade" in guide["too_broad"] and guide["right_size"] and guide["too_narrow"]
