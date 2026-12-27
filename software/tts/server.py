# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (c) 2026 the Buzzard contributors. See worker.py and LICENSE in this folder.
"""The voice computer: worker.py's voice service for hubs elsewhere on the owner's Tailscale network.

Runs on any always-on computer as the machine `buzzard-voice` (provision/voice/compose.yaml,
docs/read-aloud.md). Hubs ask it first and make the audio themselves when it can't. The protocol is
worker.py's, over TCP. It listens on this computer only; Tailscale brings the hubs' requests in.

A voice from buzzard/voices.json is downloaded the first time a hub asks for it; the hub is told to
make that reading itself meanwhile. Only listed voices, only with the pinned SHA-256.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import socketserver
import threading
import time
import urllib.request

import worker

# Piper's engine (onnxruntime) reports usage to Microsoft unless told not to. On a hub the voice
# service has no network, so it can't.
os.environ["ORT_DISABLE_TELEMETRY"] = "1"

HERE = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(HERE, "..", "buzzard", "voices.json")) as _f:
    CATALOG: dict[str, dict] = json.load(_f)
# Keep the revision the same as in buzzard/voices.py (test_worker.py checks).
BASE = "https://huggingface.co/rhasspy/piper-voices/resolve/97f2183611472245675bc257b5849a85ad0e853e"
DEFAULT = "en_US-norman-medium"


def download(voice: str, folder: str) -> str:
    """The path of a listed voice's model, downloaded if it isn't here yet. The model gets its real
    name last, once it's complete and matches its SHA-256."""
    path = os.path.join(folder, voice + ".onnx")
    if os.path.exists(path):
        return path
    url, sha = f"{BASE}/{CATALOG[voice]['path']}/{voice}.onnx", hashlib.sha256()
    with urllib.request.urlopen(url + ".json", timeout=30) as r, open(path + ".json", "wb") as f:
        f.write(r.read())
    with urllib.request.urlopen(url, timeout=30) as r, open(path + ".part", "wb") as f:
        while block := r.read(1 << 20):
            f.write(block)
            sha.update(block)
    if sha.hexdigest() != CATALOG[voice]["sha256"]:
        os.unlink(path + ".part")
        raise RuntimeError(f"{voice}: the download doesn't match its checksum")
    os.replace(path + ".part", path)
    print(f"voice {voice} downloaded", flush=True)
    return path


class Server(socketserver.ThreadingTCPServer):
    """Hubs may connect at the same time; readings are made one after the other."""
    allow_reuse_address = daemon_threads = True

    def __init__(self, address: tuple[str, int], voice: worker.Voice, folder: str):
        self.voice, self.folder = voice, folder
        self.speaking, self.lock = threading.Lock(), threading.Lock()
        self.downloading: set[str] = set()
        super().__init__(address, Handler)

    def _download(self, voice: str) -> None:
        try:
            download(voice, self.folder)
        except Exception as e:              # noqa: BLE001 - offline, disk full: the next request tries again
            print(f"downloading {voice} failed: {e}", flush=True)
        finally:
            with self.lock:
                self.downloading.discard(voice)

    def missing(self, voice: str) -> bool:
        """Is this a listed voice that isn't here yet? Then its download is started."""
        if voice not in CATALOG or os.path.exists(os.path.join(self.folder, voice + ".onnx")):
            return False
        with self.lock:
            if voice not in self.downloading:
                self.downloading.add(voice)
                threading.Thread(target=self._download, args=(voice,), daemon=True).start()
        return True

    def answer(self, line: bytes) -> tuple[dict, bytes]:
        try:
            voice = json.loads(line).get("voice")
        except (ValueError, AttributeError):
            voice = None
        if isinstance(voice, str) and self.missing(voice):
            return {"ok": False, "error": f"buzzard-voice is still downloading {voice}"}, b""
        t = time.monotonic()
        with self.speaking:
            waited = time.monotonic() - t
            head, body = worker.handle(self.voice, line)
        # With synth_ms, for the hub's health stats (docs/fleet-metrics.md). Nothing is kept here.
        return ({**head, "wait_ms": round(waited * 1000, 3)} if body else head), body


class Handler(socketserver.StreamRequestHandler):
    timeout = 30

    def handle(self):
        try:
            line = self.rfile.readline(worker.MAX_LINE)
            if line:
                head, body = self.server.answer(line)
                self.wfile.write(json.dumps(head).encode() + b"\n" + body)
        except OSError:                     # the hub went away
            pass


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--voices", default="/voices", help="folder for downloaded voices")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=5170)
    ap.add_argument("--threads", type=int, default=min(4, os.cpu_count() or 1))
    a = ap.parse_args()
    voice = worker.Voice(download(DEFAULT, a.voices), a.threads)
    with Server((a.host, a.port), voice, a.voices) as server:
        print(f"buzzard-voice ready on {a.host}:{a.port} ({a.threads} thread(s))", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
