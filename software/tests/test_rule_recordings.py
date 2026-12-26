"""The app's recordings of the rules (appletv/Recordings) must match the hub's rules today."""
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "tools"))
import rule_recordings  # noqa: E402

RARE = {"ladder.json": ['"type":"top"', '"timeout"'],
        "board.json": ['"type":"early"', '"type":"timeout"', "Nobody got it", '"type":"daily_double"', '"phase":"final_clue"', '"timer":"running"', '"timer":"up"', '"timer":"off"', " win!"]}


@pytest.mark.parametrize("name", rule_recordings.FILES)
def test_recordings_are_current(name):
    saved = open(os.path.join(HERE, "..", "..", "appletv", "Recordings", name)).read()
    assert rule_recordings.text(rule_recordings.FILES[name]) == saved, (
        "the rules changed: run software/tools/rule_recordings.py ../appletv/Recordings, then change "
        "appletv/BuzzardKit's LadderRules.swift or BoardRules.swift until its tests pass")
    for ending in RARE[name]:                       # they still cover the rare things
        assert ending in saved
