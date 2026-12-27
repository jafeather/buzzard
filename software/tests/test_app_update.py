"""provision/update.sh: installs only what's on the deploy branch, and goes back when a step fails.
Runs the real script against a stand-in GitHub repository; the hub's commands are stand-ins too."""
import os
import pathlib
import shutil
import subprocess

import pytest

SCRIPT = pathlib.Path(__file__).parents[2] / "provision" / "update.sh"
pytestmark = pytest.mark.skipif(not all(map(shutil.which, ("git", "jq", "flock", "bash"))), reason="needs git, jq and flock")


def git(where, *args):
    env = {**os.environ, "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1"}
    for who in ("AUTHOR", "COMMITTER"):
        env |= {f"GIT_{who}_NAME": "t", f"GIT_{who}_EMAIL": "t@example.com"}
    return subprocess.run(["git", "-C", str(where), *args], check=True, capture_output=True, text=True, env=env).stdout.strip()


class Pi:
    def __init__(self, tmp):
        self.tmp, self.github, self.app = tmp, tmp / "github", tmp / "app"
        self.github.mkdir()
        git(self.github, "init", "-q", "-b", "main")
        self.first = self.commit("one")
        git(self.github, "branch", "deploy")
        git(tmp, "clone", "-q", str(self.github), str(self.app))
        git(self.app, "checkout", "-q", "--detach", "origin/deploy")
        self.script = tmp / "update.sh"
        self.script.write_text(SCRIPT.read_text().replace("/opt/buzzard/app", str(self.app))
                               .replace("/var/lib/", f"{tmp}/lib/").replace("/run/", f"{tmp}/").replace("/etc/buzzard", f"{tmp}/etc"))
        bin_ = tmp / "bin"
        bin_.mkdir()
        # The setup step writes down which version it ran, and fails for a version with a "broken" file.
        for name, body in {"ansible-playbook": f"git -C {self.app} log -1 --format=%s >>{tmp}/setup; ! [ -e {self.app}/broken ]",
                           "curl": "echo '{\"tv_connected_s\": 0, \"game\": {\"started\": false}}'",
                           "systemctl": "", "journalctl": "", "sleep": ""}.items():
            (bin_ / name).write_text(f"#!/bin/bash\n{body}\n")
            (bin_ / name).chmod(0o755)

    def commit(self, name):
        (self.github / name).write_text(name)
        git(self.github, "add", "-A")
        git(self.github, "commit", "-q", "-m", name)
        return git(self.github, "rev-parse", "HEAD")

    def update(self):
        r = subprocess.run(["bash", str(self.script)], capture_output=True, text=True, timeout=60,
                           env={**os.environ, "PATH": f"{self.tmp}/bin:{os.environ['PATH']}"})
        return r.returncode, r.stdout + r.stderr

    @property
    def running(self):
        return git(self.app, "rev-parse", "HEAD")

    def saved(self, name):
        f = self.tmp / "lib" / "buzzard-update" / name
        return f.read_text().strip() if f.exists() else None


@pytest.fixture
def pi(tmp_path):
    return Pi(tmp_path)


def test_installs_a_new_release_and_only_a_release(pi):
    new = pi.commit("two")
    assert pi.update()[0] == 0 and pi.running == pi.first           # only on main: the tests haven't passed yet
    git(pi.github, "branch", "-f", "deploy", "main")
    code, out = pi.update()
    assert code == 0 and pi.running == new == pi.saved("deployed"), out


def test_without_a_deploy_branch_it_stays_put(pi):
    pi.commit("two")
    git(pi.github, "branch", "-D", "deploy")
    git(pi.app, "update-ref", "-d", "refs/remotes/origin/deploy")
    code, out = pi.update()
    assert code == 1 and "staying on this version" in out
    assert pi.running == pi.first and not (pi.tmp / "setup").exists()


def test_a_failed_setup_goes_back(pi):
    bad = pi.commit("broken")
    git(pi.github, "branch", "-f", "deploy", "main")
    code, out = pi.update()
    assert code == 1 and pi.running == pi.first and pi.saved("failed") == bad, out


def test_a_version_that_cant_be_checked_out_isnt_called_installed(pi):
    new = pi.commit("two")
    git(pi.github, "branch", "-f", "deploy", "main")
    (pi.app / "two").write_text("in the way")                       # git refuses to overwrite it
    code, out = pi.update()
    assert code == 1 and pi.running == pi.first, out
    assert pi.saved("deployed") is None and pi.saved("failed") == new


def test_a_game_started_during_the_setup_is_not_cut_off(pi):
    """The setup takes minutes: the updater looks again right before it restarts the app."""
    new = pi.commit("two")
    git(pi.github, "branch", "-f", "deploy", "main")
    calm = (pi.tmp / "bin" / "curl").read_text()
    (pi.tmp / "bin" / "curl").write_text(
        f"#!/bin/bash\nif [ -e {pi.tmp}/setup ]; then echo '{{\"game\": {{\"started\": true, \"phase\": \"board\"}}, \"idle_s\": 5}}'\n"
        "else echo '{\"tv_connected_s\": 0, \"game\": {\"started\": false}}'; fi\n")
    (pi.tmp / "bin" / "systemctl").write_text(f"#!/bin/bash\necho \"$@\" >>{pi.tmp}/restarts\n")
    code, out = pi.update()
    assert code == 0 and "later" in out and pi.running == pi.first
    assert not (pi.tmp / "restarts").exists() and pi.saved("deployed") == pi.first and pi.saved("failed") is None
    assert pi.update()[0] == 0 and pi.running == pi.first            # still playing
    (pi.tmp / "bin" / "curl").write_text(calm)                       # the game is over
    assert pi.update()[0] == 0 and pi.running == new and pi.saved("deployed") == new
    assert "restart buzzard.service" in (pi.tmp / "restarts").read_text()
