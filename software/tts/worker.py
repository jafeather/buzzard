# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (c) 2026 the Buzzard contributors.
#
# This program is free software: you can redistribute it and/or modify it under the terms of the
# GNU General Public License as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version. It uses Piper (piper-tts, GPL-3.0-or-later).
# See LICENSE in this folder. The rest of Buzzard (MIT) never imports this; it talks to it over a
# Unix socket.
"""Buzzard's voice service: turns clue text into speech with Piper, nothing else.

Keeps one voice loaded and answers requests on a Unix socket, one at a time:

    -> {"op": "info"}\\n
    <- {"ok": true, "bytes": 0, "id": ..., "sha256": ..., "name": ..., "license": ..., "threads": n}\\n
    -> {"op": "say", "text": "...", "length_scale": 1.0}\\n
    <- {"ok": true, "bytes": N, "id": ..., "sha256": ..., "synth_ms": t}\\n + N bytes of WAV (mono, 16-bit)
    <- {"ok": false, "error": "..."}\\n on a bad request

Both take an optional "voice": "<id>": if another voice is loaded, that one is loaded first, from
the folder of --voice or from --voices (where the app downloads the voices the host picks).

server.py does the same on a faster computer, for hubs on the owner's Tailscale network.

Runs as buzzard-tts.service (provision/systemd): low priority, limited CPU and memory, no network.

    python3 worker.py --voice /opt/buzzard/voices/en_US-norman-medium.onnx --socket /tmp/tts.sock
    python3 worker.py --voice ... --bench [--threads 2]     # time a whole game (docs/read-aloud.md)
"""
from __future__ import annotations

import argparse
import gc
import glob
import hashlib
import io
import json
import os
import re
import socket
import socketserver
import sys
import time
import wave

MAX_LINE = 8192
MAX_TEXT = 1000


def limit_threads(n: int) -> None:
    """Piper makes its own onnxruntime session: give every session this many threads."""
    import onnxruntime
    real = onnxruntime.SessionOptions

    def options():
        o = real()
        o.intra_op_num_threads = n
        o.inter_op_num_threads = 1
        return o
    onnxruntime.SessionOptions = options


def load_voice(path: str):
    try:
        from piper_tts import PiperVoice, SynthesisConfig
    except ImportError:                     # piper-tts before the rename
        from piper import PiperVoice, SynthesisConfig
    return PiperVoice.load(path), SynthesisConfig


def file_sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def sidecar(path: str, ext: str) -> str:
    """Optional text next to the voice (written at provisioning): <voice>.onnx.name / .license."""
    try:
        with open(path + ext) as f:
            return f.read().strip()[:200]
    except OSError:
        return ""


class Voice:
    def __init__(self, path: str, threads: int, folders: tuple[str, ...] = ()):
        self.threads, self.folders = threads, (os.path.dirname(path), *folders)
        limit_threads(threads)
        self.load(path)

    def load(self, path: str) -> None:
        self.voice, self.Config = load_voice(path)
        self.path = path
        vid = os.path.basename(path)
        self.info = {"id": vid[:-5] if vid.endswith(".onnx") else vid, "sha256": file_sha256(path),
                     "name": sidecar(path, ".name"), "license": sidecar(path, ".license"),
                     "threads": self.threads}

    def use(self, vid: str | None) -> None:
        """Switch to another voice by id. The old one is let go first: two don't fit in the
        service's memory limit. If the new one won't load, the old one comes back."""
        if vid is None or vid == self.info["id"]:
            return
        if not isinstance(vid, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", vid):
            raise ValueError("bad voice id")
        path = next((p for d in self.folders if os.path.exists(p := os.path.join(d, vid + ".onnx"))), None)
        if not path:
            raise ValueError(f"voice {vid} isn't installed")
        old, self.voice = self.path, None
        gc.collect()
        try:
            self.load(path)
        except Exception:
            self.load(old)
            raise
        print(f"voice {vid} loaded", flush=True)

    def say(self, text: str, length_scale: float = 1.0) -> bytes:
        out = io.BytesIO()
        with wave.open(out, "wb") as w:
            self.voice.synthesize_wav(text, w, syn_config=self.Config(length_scale=length_scale))
        return out.getvalue()


def handle(voice: Voice, line: bytes) -> tuple[dict, bytes]:
    try:
        req = json.loads(line)
        op = req.get("op")
        if op == "info":
            voice.use(req.get("voice"))
            return {"ok": True, "bytes": 0, **voice.info}, b""
        if op == "say":
            text = req.get("text")
            scale = float(req.get("length_scale", 1.0))
            if not isinstance(text, str) or not text.strip() or len(text) > MAX_TEXT:
                raise ValueError(f"text must be 1 to {MAX_TEXT} characters")
            if not 0.5 <= scale <= 2.0:
                raise ValueError("length_scale must be 0.5 to 2.0")
            voice.use(req.get("voice"))
            t = time.monotonic()
            wav = voice.say(text, scale)
            return {"ok": True, "bytes": len(wav), "id": voice.info["id"], "sha256": voice.info["sha256"],
                    "synth_ms": round((time.monotonic() - t) * 1000, 3)}, wav
        raise ValueError("op must be info or say")
    except Exception as e:                  # noqa: BLE001 - one bad request never stops the service
        return {"ok": False, "error": str(e)[:300]}, b""


def serve(voice: Voice, path: str) -> None:
    class Handler(socketserver.StreamRequestHandler):
        def handle(self):
            line = self.rfile.readline(MAX_LINE)
            head, body = handle(voice, line)
            self.wfile.write(json.dumps(head).encode() + b"\n" + body)

    if os.path.exists(path):
        os.unlink(path)
    with socketserver.UnixStreamServer(path, Handler) as server:   # one request at a time
        os.chmod(path, 0o660)                                     # the app's group may connect
        print(f"voice {voice.info['id']} ready on {path} ({voice.threads} thread(s))", flush=True)
        server.serve_forever()


def bench(voice: Voice, games: list[str]) -> None:
    """Time every clue of the given games (default: Buzzard's built-in games)."""
    texts = []
    for g in games:
        with open(g) as f:
            data = json.load(f)
        texts += [q.get("say") or q["clue"] for c in data.get("categories", []) for q in c["clues"]]
        for q in data.get("questions", []):                    # a quiz ladder: its answers are read too
            texts += [q.get("say") or q["question"], str(q["correct"]), *map(str, q["wrong"])]
        if data.get("final"):
            texts += [data["final"]["category"], data["final"].get("say") or data["final"]["clue"]]
    audio = 0.0
    t0 = time.monotonic()
    for t in texts:
        with wave.open(io.BytesIO(voice.say(t))) as r:
            audio += r.getnframes() / r.getframerate()
    took = time.monotonic() - t0
    print(f"{voice.info['id']}, {voice.threads} thread(s): {len(texts)} readings, {audio:.0f} s of "
          f"audio in {took:.1f} s ({took / max(1, len(texts)):.2f} s each, {audio / took:.1f}x real time)")
    try:
        with open("/sys/class/thermal/thermal_zone0/temp") as f:
            print(f"CPU temperature now: {int(f.read()) / 1000:.1f} °C")
    except OSError:
        pass


def main() -> None:
    here = os.path.dirname(os.path.abspath(__file__))
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--voice", default=os.environ.get("BUZZARD_VOICE"), help="path to a Piper .onnx voice")
    ap.add_argument("--voices", default="",
                    help="another folder with voices that requests may ask for")
    ap.add_argument("--socket", default=os.environ.get("BUZZARD_TTS_SOCK", "/run/buzzard-tts/tts.sock"))
    ap.add_argument("--threads", type=int, default=int(os.environ.get("BUZZARD_TTS_THREADS", "1")))
    ap.add_argument("--bench", nargs="*", metavar="GAME.json",
                    help="time whole games instead of serving (default: the built-in games)")
    a = ap.parse_args()
    if not a.voice or not os.path.exists(a.voice):
        sys.exit(f"voice not found: {a.voice!r} (provisioning downloads it to /opt/buzzard/voices)")
    voice = Voice(a.voice, max(1, a.threads), (a.voices,) if a.voices else ())
    if a.bench is not None:
        bench(voice, a.bench or sorted(glob.glob(os.path.join(here, "..", "buzzard", "games", "*.json"))))
    else:
        socket.setdefaulttimeout(30)
        serve(voice, a.socket)


if __name__ == "__main__":
    main()
