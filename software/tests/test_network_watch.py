import asyncio

from buzzard import diag
from buzzard.hub import Hub


def test_screens_updated_when_address_appears(monkeypatch):
    """At boot the IP isn't known yet; once it is, the screens get a fresh state."""
    seen = iter([{"host": "buzzard.local", "ip": None},
                 {"host": "buzzard.local", "ip": "192.168.1.23"}])
    current = {"v": next(seen)}
    monkeypatch.setattr(diag, "network", lambda: current["v"])
    monkeypatch.setattr(diag, "forget_network_cache", lambda: None)
    hub = Hub()
    sent = []

    async def fake_broadcast():
        sent.append(current["v"])
    hub.broadcast = fake_broadcast

    async def run():
        task = asyncio.create_task(hub.watch_network(every=0.01))
        await asyncio.sleep(0.05)
        assert sent == []                    # nothing changed: no update
        current["v"] = next(seen)
        await asyncio.sleep(0.05)
        task.cancel()
    asyncio.run(run())
    assert sent == [{"host": "buzzard.local", "ip": "192.168.1.23"}]
