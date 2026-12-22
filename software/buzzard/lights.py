"""What the 16-LED lid ring shows, frame by frame. Pure functions, no hardware.

`frame()` turns the game's ring state (Game.ring()), the latest game event and
the time into 16 (r, g, b) tuples, 0-255, before the brightness cap. ring.py
sends the frames to the LEDs; the simulator and the /diag page show the same frames.
"""
from __future__ import annotations

import colorsys
import math

N = 16
OFF = (0, 0, 0)
Pixel = tuple[int, int, int]


def hex_rgb(color: str) -> Pixel:
    c = color.lstrip("#")
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


def scale(p: Pixel, k: float) -> Pixel:
    k = max(0.0, min(1.0, k))
    return int(p[0] * k), int(p[1] * k), int(p[2] * k)


def fill(p: Pixel) -> list[Pixel]:
    return [p] * N


def rainbow(t: float, k: float = 1.0, speed: float = 0.15) -> list[Pixel]:
    out = []
    for i in range(N):
        r, g, b = colorsys.hsv_to_rgb((i / N + t * speed) % 1.0, 1.0, 1.0)
        out.append(scale((int(r * 255), int(g * 255), int(b * 255)), k))
    return out


def chase(p: Pixel, t: float, speed: float = 16.0, tail: int = 5) -> list[Pixel]:
    head = int(t * speed) % N
    out = [OFF] * N
    for j in range(tail):
        out[(head - j) % N] = scale(p, 1 - j / tail)
    return out


def sweep(p: Pixel, progress: float) -> list[Pixel]:
    """Fill clockwise from the top: progress 0..1."""
    lit = int(math.ceil(max(0.0, min(1.0, progress)) * N))
    return [p if i < lit else OFF for i in range(N)]


def drain(p: Pixel, left: float) -> list[Pixel]:
    """A countdown: all lit at left=1, going out LED by LED clockwise from the top, dark at 0.
    The LED whose turn it is fades out, so it moves smoothly."""
    lit = max(0.0, min(1.0, left)) * N
    return [scale(p, lit - (N - 1 - i)) for i in range(N)]


def pulse_level(t: float, hz: float = 1.0) -> float:
    return 0.2 + 0.8 * (0.5 - 0.5 * math.cos(2 * math.pi * hz * t))


# Test patterns for /diag and the MCP test_ring tool.
PATTERNS = ("red", "green", "blue", "yellow", "white", "rainbow", "chase", "off")
_PATTERN_COLORS = {"red": "#e53935", "green": "#43a047", "blue": "#1e88e5",
                   "yellow": "#fdd835", "white": "#ffffff"}


def pattern(name: str, t: float) -> list[Pixel]:
    if name in _PATTERN_COLORS:
        return fill(hex_rgb(_PATTERN_COLORS[name]))
    if name == "rainbow":
        return rainbow(t)
    if name == "chase":
        return chase((255, 255, 255), t)
    if name == "off":
        return fill(OFF)
    raise ValueError(f"unknown pattern {name!r}: use {', '.join(PATTERNS)}")


EVENT_FLASH_S = 0.6   # how long an event animation runs
TOP_FLASH_S = 4.0     # the quiz ladder's top question won


def twinkle(colors: list[Pixel], t: float, brightness: float = 0.5) -> list[Pixel]:
    """Christmas-style string lights: each LED its own colour from the list, gently twinkling."""
    out = []
    for i in range(N):
        c = colors[i % len(colors)]
        k = brightness * (0.55 + 0.45 * math.sin(t * (1.3 + (i * 7 % 5) * 0.37) + i * 2.1))
        out.append(tuple(int(v * k) for v in c))
    return out


COUNTDOWN_S = 10.0     # one New Year's countdown, then the burst
BURST_S = 2.0


def countdown(colors: list[Pixel], t: float, brightness: float = 0.5) -> list[Pixel]:
    """New Year's countdown: the ring starts full in the first colour and goes out LED by LED,
    clockwise, over COUNTDOWN_S; then a BURST_S firework of all the colours; then again."""
    phase = t % (COUNTDOWN_S + BURST_S)
    if phase < COUNTDOWN_S:
        return drain(scale(colors[0], brightness), 1 - phase / COUNTDOWN_S)
    b = (phase - COUNTDOWN_S) / BURST_S                      # 0..1 through the burst
    out = []
    for i in range(N):
        c = colors[(i * 3 + int(b * 12)) % len(colors)]
        sparkle = 0.6 + 0.4 * math.sin(b * 40 + i * 2.3)
        out.append(scale(c, min(1.0, brightness * 1.6) * (1 - b) * sparkle))
    return out


def heartbeat(colors: list[Pixel], t: float, brightness: float = 0.5) -> list[Pixel]:
    """Valentine's: the whole ring beats twice, softly, then rests; each heartbeat in the next colour."""
    n, phase = divmod(t, 2.4)
    beat = max(math.exp(-((phase - at) / 0.16) ** 2) * k for at, k in ((0.4, 1.0), (0.85, 0.7)))
    return fill(scale(colors[int(n) % len(colors)], brightness * (0.12 + 0.88 * beat)))


def march(colors: list[Pixel], t: float, brightness: float = 0.5) -> list[Pixel]:
    """Fourth of July: equal blocks of the colours walk slowly round the ring."""
    pos = t * 2.0
    out = []
    for i in range(N):
        a = (i - pos) % N * len(colors) / N
        k = min(1.0, 4 * min(a % 1, 1 - a % 1) + 0.25)            # softer where two blocks meet
        out.append(scale(colors[int(a) % len(colors)], brightness * k))
    return out


IDLES = ("rainbow", "twinkle", "countdown", "heartbeat", "march")


def idle(theme_ring: dict | None, t: float) -> list[Pixel]:
    """What the ring does on the title screen, per theme (theme.json "ring")."""
    r = theme_ring or {}
    if r.get("idle") == "twinkle" and r.get("colors"):
        return twinkle([hex_rgb(c) for c in r["colors"]], t)
    if r.get("idle") in ("heartbeat", "march") and r.get("colors"):
        return {"heartbeat": heartbeat, "march": march}[r["idle"]]([hex_rgb(c) for c in r["colors"]], t)
    if r.get("idle") == "countdown" and r.get("colors"):
        return countdown([hex_rgb(c) for c in r["colors"]], t)
    return rainbow(t, 0.35)


# The reading countdown ("wait…"): violet, so it can't be mistaken for a player's colour or for
# the white that means buzzing is open.
READING = (158, 0, 191)


def frame(ring: dict, started: bool, event: dict | None, event_age: float, t: float,
          colors: dict[str, str], remaining: float | None = None, limit: float | None = None,
          theme_ring: dict | None = None, reading_left: float | None = None) -> list[Pixel]:
    """One frame of the ring.

    ring:       Game.ring(), e.g. {"mode": "pulse", "color": "#ffffff"}
    started:    False on the title screen (slow rainbow)
    event:      the game's latest event {"type", "player"}; event_age = seconds since it arrived
    t:          seconds, any running clock (animations)
    remaining/limit: buzz-in timer, seconds left / total, when buzzing is open with a limit
    reading_left: 1 -> 0 while a clue is read and buzzing will open by itself; None = no countdown
    """
    mode, color = ring.get("mode", "off"), hex_rgb(ring.get("color", "#000000"))
    kind = (event or {}).get("type")
    who = (event or {}).get("player")

    # Short event animations on top of the steady state.
    if kind == "top" and event_age < TOP_FLASH_S:  # quiz ladder: all the way up
        return rainbow(t, 1.0, speed=1.5)
    if event and event_age < EVENT_FLASH_S:
        if kind == "early" and who in colors:      # buzzed too early: two quick blinks
            on = int(event_age / (EVENT_FLASH_S / 4)) % 2 == 0
            return fill(hex_rgb(colors[who]) if on else OFF)
        if kind == "joined" and who in colors:     # pressed to join: their color sweeps round
            return sweep(hex_rgb(colors[who]), event_age / 0.4)
        if kind == "buzz" and who in colors:       # someone won the buzz: fast fill
            return sweep(hex_rgb(colors[who]), event_age / 0.25)
        if kind == "wrong":
            return fill((255, 0, 0) if int(event_age / 0.15) % 2 == 0 else OFF)
        if kind == "select" and who in colors:     # quiz ladder: an answer was chosen
            return sweep(hex_rgb(colors[who]), event_age / 0.25)
        if kind == "lifeline":
            return chase((255, 255, 255), event_age, speed=N / EVENT_FLASH_S)
        if kind in ("daily_double", "safe"):
            return rainbow(t, 1.0, speed=1.5)

    if not started:
        return idle(theme_ring, t)
    if reading_left is not None:
        return drain(READING, reading_left)
    if mode == "solid":
        return fill(color)
    if mode == "dim":
        return fill(scale(color, 0.12))
    if mode == "pulse":
        px = scale(color, pulse_level(t))
        if remaining is not None and limit:
            return sweep(px, remaining / limit)   # buzz-in countdown: LEDs go out as time runs down
        return fill(px)
    return fill(OFF)
