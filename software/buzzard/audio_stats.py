"""How long read-aloud audio takes to make: one record per game, for the health stats (metrics.py).

tts.Maker fills in a Job while it works on a game and hands over the finished record. A record holds
counts and times only: never text, game ids, file names, addresses or error messages.
docs/fleet-metrics.md (`audio_jobs`) says what every field means.
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import math
import re
import time

TRIGGERS = ("request", "startup", "settings", "background")
OUTCOMES = ("ready", "failed", "cancelled")

clock = time.monotonic                              # seconds; tests use their own


def required(texts: dict[str, str]) -> dict[str, str]:
    """The readings a game needs, out of tts.game_texts(): the ones with something to say."""
    return {name: text for name, text in texts.items() if text}


def questions(texts: dict[str, str]) -> int:
    """Clues plus the final clue, or a quiz ladder's questions: not the final's category, not the answers."""
    return sum(1 for name in texts if name == "final" or re.fullmatch(r"c\d+-\d+|q\d+", name))


def revision(texts: dict[str, str]) -> str:
    """Changes when what a game reads changes. Only compared on this hub, never sent."""
    return hashlib.sha256(json.dumps(sorted(texts.items())).encode()).hexdigest()


def _ms(value) -> float | None:
    ok = isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
    return float(value) if ok and 0 <= value < 3_600_000 else None


class Job:
    """One game's audio, from when it's first asked for until it's ready, failed or cancelled.
    The same Job goes on through pauses, retries and more urgent games."""

    def __init__(self, game: str = "board", trigger: str = "background", questions: int = 0, clips: int = 0):
        self.game, self.trigger = game, trigger
        self.questions, self.clips = questions, clips
        self.started = clock()
        self.slots: dict[str, str] = {}             # reading -> cached / remote / local, counted once
        self.counts = dict.fromkeys(("remote_failures", "fallbacks", "wav_fallbacks", "audio_ms", "rx_bytes",
                                     "stored_bytes", "vm_samples"), 0)
        self.seconds = dict.fromkeys(("queue", "paused", "remote", "local", "encode", "write"), 0.0)
        self.vm_wait = self.vm_synth = 0.0          # milliseconds, as the voice computer says them
        self._begun = False
        self._vm: tuple[float, float] | None = None     # the voice computer's times for the clip in hand

    def begin(self) -> None:
        """Work on it starts (only the first time counts: later waits aren't the queue's)."""
        if not self._begun:
            self._begun = True
            self.seconds["queue"] = clock() - self.started

    @contextlib.contextmanager
    def timing(self, phase: str):
        t = clock()
        try:
            yield
        finally:                                    # also what failed took time
            self.seconds[phase] += clock() - t

    def cached(self, slot: str) -> None:
        self.slots.setdefault(slot, "cached")       # not this job's own clip, seen again after a break

    def received(self, head: dict, size: int) -> None:
        """The voice computer sent a clip. Its own times are optional (software/tts/server.py)."""
        self.counts["rx_bytes"] += size
        wait, synth = _ms(head.get("wait_ms")), _ms(head.get("synth_ms"))
        self._vm = None if wait is None or synth is None else (wait, synth)

    def stored(self, slot: str, source: str, fallback: bool, ext: str, ms: int, size: int) -> None:
        """A new clip is on the hub: only now does it count."""
        vm, self._vm = self._vm, None
        if slot in self.slots:                      # its file was gone and it was made again
            return
        self.slots[slot] = source
        self.counts["fallbacks"] += fallback
        self.counts["wav_fallbacks"] += ext == "wav"
        self.counts["audio_ms"] += ms
        self.counts["stored_bytes"] += size
        if source == "remote" and vm:
            self.counts["vm_samples"] += 1
            self.vm_wait += vm[0]
            self.vm_synth += vm[1]

    def record(self, outcome: str) -> dict:
        sources = list(self.slots.values())
        return {"game": self.game, "trigger": self.trigger, "outcome": outcome,
                "questions": self.questions, "clips": self.clips,
                **{s: sources.count(s) for s in ("cached", "remote", "local")}, **self.counts,
                "elapsed_ms": round((clock() - self.started) * 1000),
                **{f"{k}_ms": round(s * 1000) for k, s in self.seconds.items()},
                "vm_wait_ms": round(self.vm_wait), "vm_synth_ms": round(self.vm_synth)}
