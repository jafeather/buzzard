"""NFC cards the hub knows: $BUZZARD_DATA/cards.json, {card id: {"name": ..., "added": ...}}.

A card is recognised by the ID it's made with; nothing is read from or written to the card itself,
so any NFC card or sticker works and what a card means can change without touching it. What a card
*does* isn't decided yet (docs/nfc.md): when it is, it's stored here as more keys on the card.
"""
from __future__ import annotations

import json
import re
import time

from . import storage

MAX_NAME = 60


def _file():
    return storage.data_dir() / "cards.json"


def card_id(value) -> str:
    """The one spelling of a card ID used everywhere: "04:A2:2B:…" (4, 7 or 10 bytes)."""
    raw = re.sub(r"[\s:-]", "", str(value)).upper()
    if not re.fullmatch(r"[0-9A-F]{8}|[0-9A-F]{14}|[0-9A-F]{20}", raw):
        raise ValueError(f"{str(value)[:40]!r} isn't a card ID: it's 4, 7 or 10 bytes in hex, "
                         "like 04:A2:2B:C1:5D:6E:80 (tap the card to see its ID)")
    return ":".join(raw[i:i + 2] for i in range(0, len(raw), 2))


def is_random(cid: str) -> bool:
    """Phones and some bank cards make up a new 4-byte ID starting 08 on every tap (ISO 14443-3)."""
    return len(cid) == 11 and cid.startswith("08:")


def _load() -> dict[str, dict]:
    try:
        return json.loads(_file().read_text())
    except (FileNotFoundError, ValueError):
        return {}


def _save(all_cards: dict[str, dict]) -> None:
    tmp = _file().with_suffix(".tmp")        # never leave half a file if the power goes
    tmp.write_text(json.dumps(all_cards, indent=2))
    tmp.replace(_file())


def list_all() -> list[dict]:
    return sorted(({"id": cid, **c} for cid, c in _load().items()), key=lambda c: c["name"].lower())


def get(value) -> dict | None:
    cid = card_id(value)
    c = _load().get(cid)
    return {"id": cid, **c} if c else None


def set_name(value, name: str) -> dict:
    """Save a card under a name, or rename it (anything else stored on it is kept)."""
    cid, name = card_id(value), (name or "").strip()
    if not name or len(name) > MAX_NAME:
        raise ValueError(f"a card needs a name, {MAX_NAME} characters at most")
    if is_random(cid):
        raise ValueError("this looks like a phone or bank card, which shows a new ID on every tap, so the "
                         "hub couldn't recognise it again. Use an NFC card or sticker (e.g. NTAG215)")
    everything = _load()
    everything[cid] = {"added": time.time(), **everything.get(cid, {}), "name": name}
    _save(everything)
    return {"id": cid, **everything[cid]}


def forget(value) -> None:
    cid, everything = card_id(value), _load()
    if cid not in everything:
        raise ValueError(f"no saved card with ID {cid}")
    del everything[cid]
    _save(everything)
