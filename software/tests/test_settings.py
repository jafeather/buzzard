import asyncio

import pytest

from buzzard.hub import hub


def test_sound_settings():
    async def run():
        await hub.do("settings", sound_on=False, volume=35)
        assert hub.game.snapshot()["settings"]["sound_on"] is False
        assert hub.settings["volume"] == 35
        await hub.do("settings", buzz_timeout_s=5)          # others untouched
        assert hub.settings["volume"] == 35 and hub.settings["sound_on"] is False
        with pytest.raises(ValueError):
            await hub.do("settings", volume=101)
        with pytest.raises(ValueError):
            await hub.do("settings")
        await hub.do("settings", sound_on=True, volume=80)
    asyncio.run(run())
