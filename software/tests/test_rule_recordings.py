"""The app's recordings of the rules (appletv/Recordings) must match the hub's rules today."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "tools"))


def test_recordings_are_current():
    import rule_recordings
    saved = open(os.path.join(HERE, "..", "..", "appletv", "Recordings", "ladder.json")).read()
    assert rule_recordings.text() == saved, (
        "the quiz ladder's rules changed: run software/tools/rule_recordings.py ../appletv/Recordings, then change "
        "appletv/BuzzardKit's LadderRules.swift until its tests pass")
    assert '"type":"top"' in saved and '"timeout"' in saved          # they still cover the rare endings
