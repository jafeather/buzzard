import os
import tempfile

# Isolate saved games and fix the PIN before buzzard modules are imported.
os.environ.setdefault("BUZZARD_DATA", tempfile.mkdtemp(prefix="buzzard-test-"))
os.environ.setdefault("BUZZARD_PIN", "123456")
os.environ.setdefault("BUZZARD_SIM", "1")


import pytest  # noqa: E402


@pytest.fixture(scope="session")
def client():
    # The MCP session manager can only start once per process, so every test shares one client.
    from fastapi.testclient import TestClient
    from buzzard.server import app
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="session")
def ai_key():
    """A paired AI assistant's key."""
    from buzzard import agents
    return agents.pair("Test assistant")[1]
