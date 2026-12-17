"""Colour calibration for the lid's WS2812 ring, so the LEDs match what people expect.

Two things make LEDs look "off" compared with the screen:
  * LED brightness is linear, screens aren't: the small green/blue in the TV's red (#e53935)
    shows up clearly on an LED and turns red into pink/orange. A gamma curve fixes that.
  * Each channel differs in brightness (green is much brighter than red or blue), so each
    player colour gets its own LED value, tuned by eye on /diag, plus an overall white balance.

Saved in the hub settings under "ring":
  {"colors": {"R": "#ff0000", ...}, "gamma": 2.6, "balance": [1.0, 1.0, 1.0]}
"""
from __future__ import annotations

import re

from .engine import COLORS, PLAYERS

DEFAULT = {
    # Pure LED colours. With gamma on, a colour picked to look right on a screen looks about
    # right on the LEDs too (yellow #ffcc00 sends roughly 255/140/0 to the LEDs).
    "colors": {"R": "#ff0000", "G": "#00ff00", "B": "#0000ff", "Y": "#ffcc00"},
    "gamma": 2.6,
    "balance": [1.0, 1.0, 1.0],      # per channel r, g, b multipliers (white point)
}
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def current(settings: dict) -> dict:
    cal = settings.get("ring") or {}
    return {"colors": {**DEFAULT["colors"], **(cal.get("colors") or {})},
            "gamma": float(cal.get("gamma", DEFAULT["gamma"])),
            "balance": list(cal.get("balance", DEFAULT["balance"]))}


def update(settings: dict, colors: dict | None = None, gamma: float | None = None,
           balance: list | None = None, reset: bool = False) -> dict:
    """Validate and merge a change into settings["ring"]; returns the new calibration."""
    cal = dict(DEFAULT) if reset else current(settings)
    cal["colors"] = dict(cal["colors"])
    for p, c in (colors or {}).items():
        if p not in PLAYERS:
            raise ValueError(f"unknown player {p!r}")
        if not isinstance(c, str) or not _HEX.match(c):
            raise ValueError(f"colour for {p} must look like #ff0000")
        cal["colors"][p] = c.lower()
    if gamma is not None:
        if not 1.0 <= float(gamma) <= 3.5:
            raise ValueError("gamma must be 1.0 to 3.5 (1.0 = off)")
        cal["gamma"] = round(float(gamma), 2)
    if balance is not None:
        if len(balance) != 3 or not all(0.2 <= float(v) <= 1.0 for v in balance):
            raise ValueError("balance is three numbers (red, green, blue), each 0.2 to 1.0")
        cal["balance"] = [round(float(v), 2) for v in balance]
    settings["ring"] = cal
    return cal


def led_colors(cal: dict) -> dict[str, str]:
    """Player id -> the colour to show on the ring for them."""
    return dict(cal["colors"])


def screen_to_led(cal: dict) -> dict[str, str]:
    """The game asks for screen colours (COLORS); swap in each player's LED colour."""
    return {COLORS[p].lower(): cal["colors"][p] for p in PLAYERS}


def table(cal: dict) -> list[bytes]:
    """Per-channel lookup tables 0-255 -> LED value (gamma, then balance)."""
    g = cal["gamma"]
    return [bytes(min(255, round(255 * (i / 255) ** g * b)) for i in range(256))
            for b in cal["balance"]]
