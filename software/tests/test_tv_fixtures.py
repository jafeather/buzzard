"""The Apple TV app's fixtures (appletv/Fixtures) must match what the hub sends today."""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
FIXTURES = os.path.join(HERE, "..", "..", "appletv", "Fixtures")


def test_fixtures_are_current():
    out = tempfile.mkdtemp()
    env = {**os.environ, "BUZZARD_DATA": tempfile.mkdtemp(), "BUZZARD_SIM": "1"}
    subprocess.run([sys.executable, os.path.join(HERE, "..", "tools", "tv_fixtures.py"), out],
                   check=True, env=env, capture_output=True)
    fresh = sorted(os.listdir(out))
    assert fresh == sorted(f for f in os.listdir(FIXTURES) if f.endswith(".json"))
    for f in fresh:
        a, b = json.load(open(os.path.join(out, f))), json.load(open(os.path.join(FIXTURES, f)))
        a.pop("games", None); b.pop("games", None)          # the library list includes built-in games
        assert a == b, f"{f} changed: run software/tools/tv_fixtures.py ../appletv/Fixtures and commit"
