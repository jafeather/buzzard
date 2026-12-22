"""NFC cards without hardware: PN532 frames, tap filtering, saved cards, and the real serial
driver talking to a scripted PN532 at the other end of a pseudo-terminal."""
import asyncio
import json
import os
import threading
import time
import tty

import pytest

from buzzard import cards, nfc
from buzzard.hub import Hub, hub
from tests.test_mcp import call

CARD, OTHER = "04:A2:2B:C1:5D:6E:80", "04:11:22:33"


@pytest.fixture(autouse=True)
def no_cards():
    cards._file().unlink(missing_ok=True)
    hub.card_log.clear()
    yield
    cards._file().unlink(missing_ok=True)


# --- frames ----------------------------------------------------------------------
def answer(command, payload=b""):
    """A PN532 -> host frame."""
    data = bytes([0xD5, command + 1]) + payload
    return b"\x00\x00\xff" + bytes([len(data), -len(data) & 0xFF]) + data + bytes([-sum(data) & 0xFF, 0])


def test_frame_matches_the_manual():
    # GetFirmwareVersion as printed in the PN532 user manual
    assert nfc.frame(nfc.GET_FIRMWARE) == bytes.fromhex("0000ff02fed4022a00")


def test_parse_frame_handles_acks_noise_and_partial_reads():
    whole = b"\x55\x00" + nfc.ACK + answer(nfc.GET_FIRMWARE, b"\x32\x01\x06\x07")
    data, rest = nfc.parse_frame(whole)
    assert data == b""
    assert nfc.parse_frame(rest)[0] == b"\xd5\x03\x32\x01\x06\x07"
    one = answer(nfc.LIST_TARGET, b"\x00")
    for cut in range(len(one) - 1):                       # the last byte (postamble) is optional
        assert nfc.parse_frame(one[:cut])[0] is None
    bad = bytearray(one)
    bad[7] ^= 1
    with pytest.raises(nfc.ReaderError, match="checksum"):
        nfc.parse_frame(bytes(bad))


def test_parse_target():
    uid = bytes.fromhex(CARD.replace(":", ""))
    assert nfc.parse_target(b"\x01\x01\x00\x44\x00\x07" + uid) == CARD
    assert nfc.parse_target(b"\x00") is None
    with pytest.raises(nfc.ReaderError):
        nfc.parse_target(b"\x01\x01\x00\x44\x00\x07" + uid[:3])


def test_a_card_left_on_the_reader_is_one_tap():
    f = nfc.TapFilter(gone_s=0.8)
    assert f.see(CARD, 10.0)
    assert not f.see(CARD, 10.1)
    assert not f.see(None, 10.2)                          # one missed look isn't "taken away"
    assert not f.see(CARD, 10.3)
    assert f.see(OTHER, 10.4)                             # a different card counts at once
    assert not f.see(None, 11.3) and f.card is None
    assert f.see(OTHER, 11.4)                             # same card, put down again


# --- saved cards --------------------------------------------------------------------
def test_save_rename_and_forget():
    assert cards.set_name("04a22bc15d6e80", " Space ")["id"] == CARD
    saved = json.loads(cards._file().read_text())
    saved[CARD]["later"] = "kept"                         # what a card does will be stored here too
    cards._file().write_text(json.dumps(saved))
    assert cards.set_name(CARD, "Planets")["later"] == "kept"
    assert [c["name"] for c in cards.list_all()] == ["Planets"]
    cards.forget(CARD)
    assert cards.get(CARD) is None
    with pytest.raises(ValueError):
        cards.forget(CARD)


@pytest.mark.parametrize("cid,name", [("nope", "X"), ("04:11", "X"), (CARD, " "), (CARD, "x" * 61),
                                      ("08:11:22:33", "My phone")])
def test_cards_that_cant_be_saved(cid, name):
    with pytest.raises(ValueError):
        cards.set_name(cid, name)


# --- taps through the hub, the web API and MCP ------------------------------------------
def test_a_tap_is_logged_and_leaves_the_game_alone():
    before = hub.game.snapshot()
    assert asyncio.run(hub.handle_card(CARD, time.monotonic_ns()))["result"] == "new card"
    cards.set_name(CARD, "Space")
    entry = asyncio.run(hub.handle_card(CARD, time.monotonic_ns()))
    assert entry["name"] == "Space" and entry["result"] == "recognised"
    assert hub.game.snapshot() == before
    assert [t["name"] for t in hub.cards_status()["taps"]] == ["Space", None]     # newest first


def test_web_api_and_diag(client):
    assert client.post(f"/api/cards/{CARD}/tap").json()["card"] == CARD
    assert client.put(f"/api/cards/{CARD}", json={"name": "Space"}).status_code == 200
    out = client.get("/api/cards").json()
    assert out["cards"][0]["name"] == "Space" and out["reader"]["driver"] == "simulator"
    assert client.get("/api/diag").json()["nfc"]["cards"] == out["cards"]
    assert client.post("/api/cards/junk/tap").status_code == 400
    assert client.put(f"/api/cards/{CARD}", json={"name": ""}).status_code == 400
    assert client.delete(f"/api/cards/{CARD}").status_code == 200
    assert client.delete(f"/api/cards/{CARD}").status_code == 404


def test_mcp_tool():
    from buzzard.mcp_server import CLOUD_HOST_TOOLS, CLOUD_TOOLS, mcp
    call("nfc_cards", action="tap", card=CARD)
    tool = lambda **args: asyncio.run(mcp.call_tool("nfc_cards", args))      # call() has its own "name"
    tool(action="name", card=CARD, name="Space")
    assert hub.cards_status()["cards"][0]["name"] == "Space"
    call("nfc_cards", action="forget", card=CARD)
    assert cards.list_all() == []
    with pytest.raises(Exception, match="needs card"):
        tool(action="name", name="Space")
    assert "nfc_cards" not in CLOUD_TOOLS | CLOUD_HOST_TOOLS


# --- the serial driver, against a scripted PN532 -----------------------------------------
class FakePN532:
    """Answers like the chip on the far end of a pty. card: the ID on it now, or None."""

    def __init__(self):
        self.card, self.mute, self.seen = None, False, []
        self.fd, slave = os.openpty()
        tty.setraw(slave)
        self.port, self._slave = os.ttyname(slave), slave
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        buf = b""
        while True:
            try:
                buf += os.read(self.fd, 256)
                while True:
                    data, buf = nfc.parse_frame(buf)
                    if not data:
                        break
                    self.seen.append(data)
                    if not self.mute:
                        os.write(self.fd, nfc.ACK)
                        os.write(self.fd, self.reply(data[1]))
            except OSError:
                return

    def reply(self, command):
        if command == nfc.GET_FIRMWARE:
            return answer(command, b"\x32\x01\x06\x07")
        if command == nfc.LIST_TARGET:
            uid = bytes.fromhex(self.card.replace(":", "")) if self.card else b""
            return answer(command, b"\x01\x01\x00\x44\x00" + bytes([len(uid)]) + uid if uid else b"\x00")
        return answer(command)

    def close(self):
        os.close(self._slave)
        os.close(self.fd)


async def until(check):
    for _ in range(300):
        if check():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("timed out")


def test_reader_end_to_end(monkeypatch):
    monkeypatch.setattr(nfc, "POLL_S", 0.01)
    monkeypatch.setattr(nfc, "RETRY_S", 0.05)
    chip, h = FakePN532(), Hub()

    async def run():
        r = nfc.CardReader(h, asyncio.get_running_loop(), chip.port)
        r.taps.gone_s = 0.1
        r.start()
        try:
            await until(lambda: r.connected)
            assert r.status()["firmware"] == "PN532 v1.6" and r.status()["error"] is None
            chip.card = CARD
            await until(lambda: h.card_log)
            await asyncio.sleep(0.2)
            assert len(h.card_log) == 1                    # still lying there: one tap
            chip.card = None
            await until(lambda: r.taps.card is None)
            chip.card = CARD
            await until(lambda: len(h.card_log) == 2)
            assert {t["source"] for t in h.card_log} == {"reader"}
        finally:
            r.stop()
    asyncio.run(run())
    chip.close()


def test_reader_missing_or_silent_is_only_an_error(monkeypatch):
    monkeypatch.setattr(nfc, "RETRY_S", 0.05)
    chip, h = FakePN532(), Hub()
    chip.mute = True

    async def run():
        gone = nfc.CardReader(h, asyncio.get_running_loop(), "/dev/no-such-port")
        quiet = nfc.CardReader(h, asyncio.get_running_loop(), chip.port)
        gone.start()
        quiet.start()
        try:
            await until(lambda: gone.error and quiet.error)
            assert "no-such-port" in gone.error and "HSU" in quiet.error
            assert not gone.connected and not quiet.connected
            chip.mute = False                              # plugged in properly: recovers by itself
            await until(lambda: quiet.connected and quiet.error is None)
        finally:
            gone.stop()
            quiet.stop()
    asyncio.run(run())
    chip.close()
