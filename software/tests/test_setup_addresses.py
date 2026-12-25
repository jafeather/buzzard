"""bootstrap.sh: addresses pasted at setup, with https:// or the hub's own name in the wrong place."""
import re
import subprocess
from pathlib import Path

import pytest

SCRIPT = (Path(__file__).parents[2] / "provision/bootstrap.sh").read_text()


def setup(*answers: str) -> dict:
    """Run setup's questions with these answers (GitHub token first) and return the saved settings."""
    helpers = SCRIPT[SCRIPT.index("host_only() {"):SCRIPT.index('say "Packages')]
    questions = SCRIPT[SCRIPT.index('if [ "$keep" != y ]'):SCRIPT.index("  umask 077")]
    ask = 'say() { :; }\nask() { local __v; read -r __v || exit 9; printf -v "$1" "%s" "$__v"; }\n'
    show = 'fi\nprintf "%s\\n" "=$HTTPS_NAME" "=$HTTPS_DOMAIN" "=$RELAY" "=$ENROLL"\n'
    p = subprocess.run(["bash", "-euo", "pipefail", "-c", "keep=n\n" + ask + helpers + questions + show],
                       input="".join(a + "\n" for a in answers), capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
    return dict(zip(("name", "domain", "relay", "enroll"), re.findall(r"^=(.*)$", p.stdout, re.M)))


@pytest.mark.parametrize("domain,name,relay", [
    ("buzzard.example.com", "s1", "https://relay.example.com"),
    ("https://s1.buzzard.example.com", "s1", "relay.example.com"),          # what happened on a real hub
    ("HTTPS://Buzzard.example.com/", "https://s1.buzzard.example.com/", "http://relay.example.com/health"),
    (" buzzard.example.com. ", "S1", " relay.example.com/ "),
])
def test_addresses_are_tidied(domain, name, relay):
    assert setup("", domain, "token", name, relay, "secret") == {
        "name": "s1", "domain": "buzzard.example.com", "relay": "https://relay.example.com", "enroll": "secret"}


def test_everything_skipped():
    assert setup("", "", "") == {"name": "", "domain": "", "relay": "", "enroll": ""}


def test_asks_again_for_nonsense():
    got = setup("", "buzzard", "buzzard.example.com", "token", "my_hub", "s1", "relay", "relay.example.com", "secret")
    assert got["name"] == "s1" and got["domain"] == "buzzard.example.com" and got["relay"] == "https://relay.example.com"
