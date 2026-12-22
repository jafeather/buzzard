"""Optional NFC card reader: a PN532 module on a serial port (HAT header J12, docs/nfc.md).

Off unless BUZZARD_NFC names the port (/dev/ttyAMA0 on the Pi, or a USB serial adapter on a
laptop). The hub runs the same without one, and a reader that's missing, unplugged or miswired
only shows up as an error on /diag while this keeps trying to reach it.

Protocol: PN532 User Manual (NXP UM0701-02), HSU (serial) mode at 115200 baud. Every command is
framed, acknowledged with a fixed ACK frame, then answered with a frame of its own.
"""
from __future__ import annotations

import asyncio
import logging
import os
import select
import threading
import time

log = logging.getLogger("buzzard.nfc")

ACK = b"\x00\x00\xff\x00\xff\x00"
WAKE = b"\x55\x55" + bytes(14)               # wakes the chip's serial port after power-up
GET_FIRMWARE, SAM_CONFIG, RF_CONFIG, LIST_TARGET = 0x02, 0x14, 0x32, 0x4A

POLL_S = 0.1          # rest between looks for a card
GONE_S = 0.8          # a card counts as taken away after this long unseen
RETRY_S = 5.0         # between attempts to reach a reader that isn't answering


class ReaderError(Exception):
    """The reader didn't answer, or answered nonsense."""


# --- frames (pure) -----------------------------------------------------------
def frame(command: int, params: bytes = b"") -> bytes:
    """A host -> PN532 frame: preamble, length + checksum, 0xD4 + command + params, checksum."""
    data = bytes([0xD4, command]) + params
    return (b"\x00\x00\xff" + bytes([len(data), -len(data) & 0xFF]) + data
            + bytes([-sum(data) & 0xFF, 0x00]))


def parse_frame(buf: bytes) -> tuple[bytes | None, bytes]:
    """The first complete frame in buf: (its data, what follows it), or (None, buf) if more bytes
    are needed. An ACK comes back as empty data. Noise before a frame is skipped."""
    start = buf.find(b"\x00\xff")
    if start < 0 or len(buf) < start + 4:
        return None, buf
    size, check = buf[start + 2], buf[start + 3]
    if size == 0 and check == 0xFF:
        return b"", buf[start + 4:]
    if (size + check) & 0xFF:                 # not a frame after all: look further on
        return parse_frame(buf[start + 1:])
    end = start + 4 + size
    if len(buf) < end + 1:
        return None, buf
    data = buf[start + 4:end]
    if (sum(data) + buf[end]) & 0xFF:
        raise ReaderError("garbled answer (bad checksum); check the wires")
    return data, buf[end + 1:]


def parse_target(answer: bytes) -> str | None:
    """The card ID in an InListPassiveTarget answer, or None if there was no card."""
    from .cards import card_id
    if not answer or answer[0] == 0:
        return None
    # [count, target number, SENS_RES x2, SEL_RES, ID length, ID...]
    if len(answer) < 6 or len(answer) < 6 + answer[5]:
        raise ReaderError("card answer cut short")
    try:
        return card_id(answer[6:6 + answer[5]].hex())
    except ValueError as e:
        raise ReaderError(str(e)) from e


class TapFilter:
    """Turns "which card is there right now" into taps: one per card put down, however long it
    stays. The same card counts again only after it has been away for GONE_S."""

    def __init__(self, gone_s: float = GONE_S) -> None:
        self.gone_s = gone_s
        self.card: str | None = None
        self.last_seen = 0.0

    def see(self, card: str | None, now: float) -> bool:
        """Feed one look at the reader; True if it's a new tap."""
        if card is None:
            if self.card and now - self.last_seen >= self.gone_s:
                self.card = None
            return False
        new = card != self.card or now - self.last_seen >= self.gone_s
        self.card, self.last_seen = card, now
        return new


# --- the reader ----------------------------------------------------------------
class PN532:
    """One PN532 on a serial port. Raises OSError (port) or ReaderError (reader)."""

    def __init__(self, port: str) -> None:
        import termios
        import tty
        self.fd = os.open(port, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
        try:
            tty.setraw(self.fd)
            attrs = termios.tcgetattr(self.fd)
            attrs[2] |= termios.CLOCAL | termios.CREAD
            attrs[4] = attrs[5] = termios.B115200
            termios.tcsetattr(self.fd, termios.TCSAFLUSH, attrs)
            os.write(self.fd, WAKE)
            self.command(SAM_CONFIG, b"\x01\x14\x01")            # normal mode, no secure module
            ic, ver, rev, _ = self.command(GET_FIRMWARE)[:4]
            self.firmware = f"PN5{ic:02X} v{ver}.{rev}"
            # Look for a card a few times per request, then answer "none" (the default is forever).
            self.command(RF_CONFIG, b"\x05\xff\x01\x02")
        except termios.error as e:
            self.close()
            raise OSError(f"{port} isn't a serial port ({e})") from e
        except ValueError as e:
            self.close()
            raise ReaderError("unexpected firmware answer") from e
        except BaseException:
            self.close()
            raise

    def close(self) -> None:
        os.close(self.fd)

    def _next_frame(self, buf: bytes, deadline: float) -> tuple[bytes, bytes]:
        while True:
            data, rest = parse_frame(buf)
            if data is not None:
                return data, rest
            left = deadline - time.monotonic()
            if left <= 0 or not select.select([self.fd], [], [], left)[0]:
                raise ReaderError("no answer from the reader; check its wires, and that its switches are set to HSU")
            got = os.read(self.fd, 256)
            if not got:
                raise ReaderError("the serial port closed")
            buf = rest + got

    def command(self, command: int, params: bytes = b"", timeout: float = 1.0) -> bytes:
        """Send a command, wait for its ACK and return the answer's payload."""
        import termios
        termios.tcflush(self.fd, termios.TCIFLUSH)               # leftovers of an earlier answer
        os.write(self.fd, frame(command, params))
        deadline = time.monotonic() + timeout
        data, rest = self._next_frame(b"", deadline)
        if data != b"":
            raise ReaderError("the reader didn't acknowledge a command")
        data, _ = self._next_frame(rest, deadline)
        if data[:2] != bytes([0xD5, command + 1]):
            raise ReaderError(f"unexpected answer to command {command:#04x}: {data.hex()}")
        return data[2:]

    def card(self) -> str | None:
        """The ID of the card on the reader now, or None."""
        found = parse_target(self.command(LIST_TARGET, b"\x01\x00"))   # one card, 106 kbit/s type A
        # Field off between looks: a card left on the reader starts afresh, so every look sees it.
        self.command(RF_CONFIG, b"\x01\x00")
        return found


class CardReader:
    """Background thread: cards on the reader -> hub.handle_card(id, monotonic ns)."""

    def __init__(self, hub, loop: asyncio.AbstractEventLoop, port: str) -> None:
        self.hub, self.loop, self.port = hub, loop, port
        self.error: str | None = None
        self.firmware: str | None = None
        self.connected = False
        self.taps = TapFilter()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="buzzard-nfc", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                self._read_cards()
            except (OSError, ReaderError) as e:
                self._failed(str(e))
            except Exception as e:           # noqa: BLE001 - a reader bug never stops the game
                log.exception("card reader failed")
                self._failed(f"{type(e).__name__}: {e}")
            self.connected = False
            self._stop.wait(RETRY_S)

    def _failed(self, why: str) -> None:
        if why != self.error:                # once, not every retry
            log.warning("card reader on %s: %s (will keep trying)", self.port, why)
        self.error = why

    def _read_cards(self) -> None:
        reader = PN532(self.port)
        try:
            self.firmware, self.connected, self.error = reader.firmware, True, None
            log.info("card reader ready on %s: %s", self.port, reader.firmware)
            while not self._stop.is_set():
                card, ts = reader.card(), time.monotonic_ns()
                if self.taps.see(card, ts / 1e9):
                    asyncio.run_coroutine_threadsafe(
                        self.hub.handle_card(card, ts, source="reader"), self.loop)
                self._stop.wait(POLL_S)
        finally:
            reader.close()

    def status(self) -> dict:
        return {"driver": "pn532", "port": self.port, "connected": self.connected,
                "firmware": self.firmware, "error": self.error,
                "card": self.taps.card if self.connected else None}

    def stop(self) -> None:
        self._stop.set()
        if self._thread.is_alive():
            self._thread.join(timeout=3)
