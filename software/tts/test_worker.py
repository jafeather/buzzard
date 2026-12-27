# SPDX-License-Identifier: GPL-3.0-or-later
"""The voice service's protocol, end to end with the app's client (buzzard/tts.py), using a stand-in
voice (CI has no Piper voice). Run: cd software && python -m pytest -q tts"""
import asyncio
import io
import os
import sys
import tempfile
import threading
import time
import wave

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
os.environ.setdefault("BUZZARD_DATA", tempfile.mkdtemp(prefix="buzzard-tts-test-"))

import server  # noqa: E402
import worker  # noqa: E402


class FakeVoice(worker.Voice):
    def __init__(self):
        self.threads = 1
        self.info = {"id": "fake", "sha256": "abc", "name": "Fake", "license": "none", "threads": 1}

    def say(self, text, length_scale=1.0):
        out = io.BytesIO()
        with wave.open(out, "wb") as w:
            w.setnchannels(1), w.setsampwidth(2), w.setframerate(16000)
            w.writeframes(b"\0\1" * int(1600 * length_scale * len(text)))
        return out.getvalue()


def test_handle_rejects_bad_requests():
    v = FakeVoice()
    assert worker.handle(v, b'{"op": "info"}')[0]["id"] == "fake"
    for bad in (b"nope", b'{"op": "rm"}', b'{"op": "say", "text": ""}',
                b'{"op": "say", "text": "x", "length_scale": 9}', b'{"op": "say", "text": 5}'):
        head, body = worker.handle(v, bad)
        assert head["ok"] is False and body == b""


def test_switching_voices(tmp_path, monkeypatch):
    class Piper:
        def __init__(self, path):
            self.path = path

        def synthesize_wav(self, text, w, syn_config):
            w.setnchannels(1), w.setsampwidth(2), w.setframerate(16000)
            w.writeframes(b"\0\1" * 10)

    def load(path):
        if "broken" in path:
            raise RuntimeError("bad model")
        return Piper(path), lambda length_scale: None
    monkeypatch.setattr(worker, "load_voice", load)
    monkeypatch.setattr(worker, "limit_threads", lambda n: None)
    more = tmp_path / "more"
    more.mkdir()
    for p in (tmp_path / "a.onnx", more / "b.onnx", more / "broken.onnx"):
        p.write_bytes(p.name.encode())
    v = worker.Voice(str(tmp_path / "a.onnx"), 1, (str(more),))
    assert worker.handle(v, b'{"op": "info"}')[0]["id"] == "a"
    assert worker.handle(v, b'{"op": "info", "voice": "b"}')[0]["id"] == "b"
    assert worker.handle(v, b'{"op": "info"}')[0]["id"] == "b"              # stays
    for bad in (b'"nope"', b'"../a"', b'"broken"', b"5"):
        assert worker.handle(v, b'{"op": "say", "text": "x", "voice": ' + bad + b"}")[0]["ok"] is False
        assert v.voice.path.endswith("b.onnx") and v.info["id"] == "b"       # the old one is back
    assert worker.handle(v, b'{"op": "say", "text": "x", "voice": "a"}')[0]["ok"] and v.info["id"] == "a"


def test_socket_round_trip_with_the_app_client():
    from buzzard import tts
    path = os.path.join(tempfile.mkdtemp(), "tts.sock")
    threading.Thread(target=worker.serve, args=(FakeVoice(), path), daemon=True).start()
    for _ in range(50):
        if os.path.exists(path):
            break
        time.sleep(0.02)
    assert oct(os.stat(path).st_mode & 0o777) == "0o660"
    old, tts.SOCKET = tts.SOCKET, path
    try:
        info = asyncio.run(tts.socket_info())
        assert info["id"] == "fake" and info["sha256"] == "abc"
        wav = asyncio.run(tts.socket_synth("Hello there.", 1.15))
        with wave.open(io.BytesIO(wav)) as r:
            assert r.getnframes() == int(1600 * 1.15 * len("Hello there."))
        try:
            asyncio.run(tts.socket_synth("", 1.0))
            raise AssertionError("empty text should fail")
        except RuntimeError as e:
            assert "text" in str(e)
    finally:
        tts.SOCKET = old


def test_voice_computer_with_the_app_client(tmp_path, monkeypatch):
    """server.py over TCP, asked by the hub's client, which finds it by its Tailscale name."""
    from buzzard import tailnet, tts, voices
    assert server.BASE == voices.BASE                # one pinned revision
    monkeypatch.setattr(server, "download", lambda voice, folder: (_ for _ in ()).throw(OSError("offline")))
    fake = {"id": "fake", "sha256": "abc"}
    with server.Server(("127.0.0.1", 0), FakeVoice(), str(tmp_path)) as srv:
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        monkeypatch.setattr(tts, "COMPUTER_PORT", srv.server_address[1])
        asked = []
        monkeypatch.setattr(tailnet, "find", lambda status, name: asked.append(name) or ("127.0.0.2", "127.0.0.1", ""))

        async def go():
            pc = tts.VoiceComputer()
            await pc.check()
            assert pc.view()["up"] and asked == ["buzzard-voice"]
            wavs = await asyncio.gather(*(pc.synth("Hello there.", 1.0, fake) for _ in range(5)))
            assert all(w and wave.open(io.BytesIO(w)).getnframes() == 19200 for w in wavs) and pc.made == 5
            # how long it waited for its turn and took, for the hub's health stats
            head, _ = srv.answer(b'{"op": "say", "text": "Hi"}')
            assert head["wait_ms"] >= 0 and head["synth_ms"] >= 0 and "wait_ms" not in srv.answer(b'{"op": "info"}')[0]
            srv.speaking.acquire()
            threading.Timer(0.05, srv.speaking.release).start()
            head, _ = await asyncio.to_thread(srv.answer, b'{"op": "say", "text": "Hi"}')
            assert 30 < head["wait_ms"] < 5000 and head["synth_ms"] < head["wait_ms"]
            # the same voice id with another file: the audio would be saved under the wrong name
            assert await pc.synth("Hello.", 1.0, {"id": "fake", "sha256": "other"}) is None
            assert not pc.view()["up"] and "different version" in pc.note
            await pc.check()
            # a listed voice that isn't there yet: the hub makes this one, and nobody waits
            assert await pc.synth("Hello.", 1.0, {"id": "en_US-joe-medium", "sha256": "x"}) is None
            assert "still downloading en_US-joe-medium" in pc.note
        asyncio.run(go())
        srv.shutdown()


def test_voice_computer_keeps_only_a_matching_download(tmp_path, monkeypatch):
    monkeypatch.setattr(server.urllib.request, "urlopen", lambda url, timeout: io.BytesIO(b"tampered"))
    try:
        server.download("en_US-joe-medium", str(tmp_path))
        raise AssertionError("a wrong checksum should fail")
    except RuntimeError as e:
        assert "checksum" in str(e)
    assert not list(tmp_path.glob("*.onnx")) and not list(tmp_path.glob("*.part"))
