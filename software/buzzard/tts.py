"""Read clues aloud: audio made ahead of time, played by the TV (docs/read-aloud.md).

The voice itself (Piper) runs as its own program, buzzard-tts.service (software/tts/, GPL-3.0),
and this module talks to it over a Unix socket. It only ever sends text and gets WAV back, so the
app stays MIT and never imports Piper. If the owner runs a faster computer for this (`buzzard-voice` on
their Tailscale network, software/tts/server.py), it's asked first and the hub's own voice is the backup.

    game saved / loaded / found at startup -> queue -> voice service -> <data>/tts/<key>.mp3

Files are named by content (voice, voice file hash, speed, prepared text), so an unchanged clue is
never made twice and an edit only re-makes what changed. Nothing is made while a clue waits: the
hub only tells the TV which file to play (Hub.read). If the voice service is down, the queue waits
and retries; the game never notices.
"""
from __future__ import annotations

import array
import asyncio
import hashlib
import io
import json
import logging
import math
import os
import re
import shutil
import time
import wave
from pathlib import Path
from typing import Awaitable, Callable

from . import storage, tailnet, voices
from .audio_stats import Job, questions, required, revision

log = logging.getLogger("buzzard.tts")

SOCKET = os.environ.get("BUZZARD_TTS_SOCK", "/run/buzzard-tts/tts.sock")
SPEEDS = {"normal": 1.0, "slower": 1.15}           # Piper length_scale per voice_speed setting
END_PAD_S = 0.25                                    # silence after the clue, so it isn't clipped
RETRY_S = 60.0                                      # voice service down: try again this often
COMPUTER_PORT = 5170                                # the voice computer (software/tts/server.py)
COMPUTER_CHECK_S = 300.0                            # look for it this often when there's nothing to make
MAX_WAV = 50_000_000                                # no reading is anywhere near this long


# --- text preparation ---------------------------------------------------------------------
_ONES = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
         "fifteen sixteen seventeen eighteen nineteen").split()
_TENS = "_ _ twenty thirty forty fifty sixty seventy eighty ninety".split()


def _two(n: int) -> str:
    if n < 20:
        return _ONES[n]
    return _TENS[n // 10] + (f"-{_ONES[n % 10]}" if n % 10 else "")


def year_words(y: int) -> str:
    """1969 -> nineteen sixty-nine, 1205 -> twelve oh five, 1900 -> nineteen hundred,
    2005 -> two thousand five, 2024 -> twenty twenty-four."""
    if 2000 <= y <= 2009:
        return "two thousand" + (f" {_ONES[y - 2000]}" if y > 2000 else "")
    hi, lo = divmod(y, 100)
    if lo == 0:
        return f"{_two(hi)} hundred"
    if lo < 10:
        return f"{_two(hi)} oh {_ONES[lo]}"
    return f"{_two(hi)} {_two(lo)}"


def _plural(word: str) -> str:
    return word[:-1] + "ies" if word.endswith("y") else word + "s"


def decade_words(y: int) -> str:
    """1800s -> eighteen hundreds, 1960s -> nineteen sixties, 2000s -> two thousands."""
    if y == 2000:
        return "two thousands"
    hi, lo = divmod(y, 100)
    return f"{_two(hi)} hundreds" if lo == 0 else f"{_two(hi)} {_plural(_two(lo))}"


_ABBR = [(r"\bU\.\s?S\.(?=\s|$|[,;:!?])", "U S"), (r"\bU\.\s?S\.\s?A\.", "U S A"),
         (r"\bU\.\s?K\.", "U K"), (r"\bD\.\s?C\.", "D C"),
         (r"\bDr\.", "Doctor"), (r"\bSt\.", "Saint"), (r"\bMt\.", "Mount"), (r"\bMr\.", "Mister"),
         (r"\bMrs\.", "Missus"), (r"\bJr\.", "Junior"), (r"\bvs\.?(?=\s)", "versus"),
         (r"\betc\.", "et cetera"), (r"\be\.g\.", "for example"), (r"\bi\.e\.", "that is")]
_BIG = r"(?:\s*(thousand|million|billion|trillion))?"
_YEAR = r"(?<![\d.,$#'])\b(1[1-9]\d\d|20\d\d)\b(?![\d]|[.,]\d|\s*%)"


def prepare(text: str) -> str:
    """Clue text -> what the voice should say. Fixes trivia's usual suspects that espeak misreads.
    A clue's own `say` field (see speech_text) wins over all of this."""
    t = " ".join(str(text).split())
    t = re.sub(r"_{2,}", " blank ", t)
    for pat, rep in _ABBR:                          # before quote/punctuation clean-up
        t = re.sub(pat, rep, t)
    t = re.sub(r"\s*&\s*", " and ", t)
    t = re.sub(r"\$\s?(\d[\d,]*(?:\.\d+)?)" + _BIG,
               lambda m: f"{m[1]} {m[2] + ' ' if m[2] else ''}dollar{'' if m[1] == '1' and not m[2] else 's'}", t)
    t = re.sub(r"(\d)\s?%", r"\1 percent", t)
    t = re.sub(r"#\s?(\d+)", r"number \1", t)
    t = re.sub(r"\s?°\s?F\b", " degrees Fahrenheit", t)
    t = re.sub(r"\s?°\s?C\b", " degrees Celsius", t)
    t = re.sub(r"\s?°", " degrees", t)
    t = re.sub(r"(?<![\d'])\b(1[1-9]\d0|2000)s\b", lambda m: decade_words(int(m[1])), t)
    t = re.sub(r"[‘’']([2-9]0)s\b", lambda m: _plural(_two(int(m[1]))), t)
    t = re.sub(_YEAR, lambda m: year_words(int(m[1])), t)
    t = re.sub(r"[\"“”«»*]|(?<!\w)_|_(?!\w)", "", t)
    t = re.sub(r"\s*\(\s*([^()]*?)\s*\)\s*", lambda m: f", {m[1]}, " if m[1] else " ", t)
    t = re.sub(r"\s+([,.;:!?])", r"\1", t)
    t = re.sub(r",\s*([,.;:!?])", r"\1", t)
    t = " ".join(t.split()).strip(" ,")
    if t and t[-1] not in ".!?":
        t += "."
    return t


def speech_text(item: dict, field: str = "clue") -> str:
    """What to read for a clue (or the final): its `say` when given, else the prepared clue."""
    if field == "clue" and str(item.get("say") or "").strip():
        return " ".join(str(item["say"]).split())
    return prepare(item.get(field, ""))


def question_text(q: dict) -> str:
    """What to read for a quiz ladder question: its `say` when given."""
    return speech_text({"clue": q["question"], "say": q.get("say")})


def final_category_text(final: dict) -> str:
    return prepare(f"The final category is: {final.get('category', '')}")


def game_texts(data: dict) -> dict[str, str]:
    """Everything a game may read: {"c<col>-<row>": text, "final_category": …, "final": …}, or for a
    quiz ladder {"q<n>": question, "q<n>-<i>": answer}."""
    if storage.game_type(data) == "ladder":
        out = {}
        for i, q in enumerate(data["questions"]):
            out[f"q{i}"] = question_text(q)
            out |= {f"q{i}-{j}": prepare(str(a)) for j, a in enumerate([q["correct"], *q["wrong"]])}
        return out
    out = {f"c{ci}-{qi}": speech_text(q)
           for ci, c in enumerate(data.get("categories", [])) for qi, q in enumerate(c.get("clues", []))}
    if data.get("final"):
        out["final_category"] = final_category_text(data["final"])
        out["final"] = speech_text(data["final"])
    return out


# --- cache ------------------------------------------------------------------------------
def cache_dir() -> Path:
    d = storage.data_dir() / "tts"
    d.mkdir(parents=True, exist_ok=True)
    return d


def key(voice: dict, speed: float, text: str) -> str:
    """The cache file name for one reading. Changes with the voice, its file, the speed or the text."""
    raw = json.dumps([voice.get("id"), voice.get("sha256"), round(float(speed), 3), text])
    return hashlib.sha256(raw.encode()).hexdigest()[:40]


def lookup(k: str) -> dict | None:
    """{"key", "ms", "ext", "url"} for a finished file, or None."""
    try:
        meta = json.loads((cache_dir() / f"{k}.json").read_text())
    except (FileNotFoundError, ValueError):
        return None
    if not (cache_dir() / f"{k}.{meta.get('ext', 'mp3')}").exists():
        return None
    ext = meta.get("ext", "mp3")
    return {"key": k, "ms": int(meta.get("ms", 0)), "ext": ext, "url": f"/tts/{k}.{ext}"}


def file_for(name: str) -> Path | None:
    """The audio file for a /tts/<name> request (only <hex key>.mp3 / .wav)."""
    if not re.fullmatch(r"[0-9a-f]{40}\.(mp3|wav)", name or ""):
        return None
    p = cache_dir() / name
    return p if p.exists() else None


def _pad_wav(wav: bytes, seconds: float) -> tuple[bytes, int]:
    """Add silence at the end; returns (wav, length in ms)."""
    with wave.open(io.BytesIO(wav)) as r:
        params, frames = r.getparams(), r.readframes(r.getnframes())
    pad = b"\0" * (int(params.framerate * seconds) * params.sampwidth * params.nchannels)
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setparams(params)
        w.writeframes(frames + pad)
    n = (len(frames) + len(pad)) // (params.sampwidth * params.nchannels)
    return out.getvalue(), round(n * 1000 / params.framerate)


async def _encode_mp3(wav: bytes) -> bytes | None:
    """WAV -> mono 48 kbps MP3 with ffmpeg; None if ffmpeg is missing or fails."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return None
    proc = await asyncio.create_subprocess_exec(
        ffmpeg, "-hide_banner", "-loglevel", "error", "-f", "wav", "-i", "pipe:0",
        "-ac", "1", "-b:a", "48k", "-f", "mp3", "pipe:1",
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    out, err = await proc.communicate(wav)
    if proc.returncode != 0 or not out:
        log.warning("ffmpeg failed (%s): %s", proc.returncode, err.decode(errors="replace")[:200])
        return None
    return out


async def store(k: str, wav: bytes, job: Job) -> tuple[str, int, int]:
    """Save one reading (MP3 if ffmpeg works, else WAV) with its length: (ext, length in ms, bytes)."""
    with job.timing("encode"):
        wav, ms = _pad_wav(wav, END_PAD_S)
        mp3 = await _encode_mp3(wav)
    ext, data = ("mp3", mp3) if mp3 else ("wav", wav)
    with job.timing("write"):
        d = cache_dir()
        tmp = d / f".{k}.{ext}.part"
        tmp.write_bytes(data)
        tmp.replace(d / f"{k}.{ext}")
        (d / f"{k}.json").write_text(json.dumps({"ms": ms, "ext": ext, "made": int(time.time())}))
    return ext, ms, len(data)


# --- the voice service ----------------------------------------------------------------------
class VoiceDown(Exception):
    """The voice service isn't running (or isn't installed)."""


class NoComputer(VoiceDown):
    """The owner has no voice computer (or this hub isn't on their Tailscale network)."""


class _Changed(Exception):
    """The host picked another voice while this one was downloading."""


async def _ask(req: dict, timeout: float = 120.0, tcp: tuple[str, str] | None = None) -> tuple[dict, bytes]:
    """One request to the voice service: a JSON line out, a JSON line (+ N bytes) back.
    tcp: (our address, its address) for the voice computer, instead of the hub's own socket."""
    where = f"{tcp[1]}:{COMPUTER_PORT}" if tcp else SOCKET
    try:
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection(tcp[1], COMPUTER_PORT, local_addr=(tcp[0], 0)) if tcp
            else asyncio.open_unix_connection(SOCKET), 3)
    except (OSError, asyncio.TimeoutError) as e:
        raise VoiceDown(f"voice service not reachable at {where}: {e or 'no answer'}") from e
    try:
        writer.write(json.dumps(req).encode() + b"\n")
        await writer.drain()
        head = json.loads(await asyncio.wait_for(reader.readline(), timeout))
        if not head.get("ok"):
            raise RuntimeError(head.get("error") or "voice service error")
        size = int(head.get("bytes", 0))
        if not 0 <= size <= MAX_WAV:
            raise ValueError("bad length")
        body = await asyncio.wait_for(reader.readexactly(size), timeout)
        return head, body
    except (OSError, asyncio.IncompleteReadError, ValueError, asyncio.TimeoutError) as e:
        raise VoiceDown(f"voice service failed: {e}") from e
    finally:
        writer.close()


async def socket_info(voice: str | None = None) -> dict:
    """Which voice is loaded; with `voice`, load that one first (a few seconds on the Pi)."""
    head, _ = await _ask({"op": "info", "voice": voice} if voice else {"op": "info"},
                         timeout=120 if voice else 10)
    listed = voices.CATALOG.get(head.get("id"), {})  # downloaded voices have no name file beside them
    return {**{k: head.get(k) for k in ("id", "sha256", "threads")},
            **{k: head.get(k) or listed.get(k, "") for k in ("name", "license")}}


async def socket_synth(text: str, length_scale: float, voice: str | None = None) -> bytes:
    # The voice goes with every request: a voice service that restarted would otherwise answer
    # in its default voice, and that audio would be saved as this one's.
    _, wav = await _ask({"op": "say", "text": text, "length_scale": length_scale, "voice": voice})
    return wav


class VoiceComputer:
    """The owner's faster computer for making audio: the machine called `buzzard-voice` on their
    Tailscale network (docs/read-aloud.md). Nothing to set up on the hub, and nothing depends on it:
    synth() returns None whenever it can't help, and the hub's own voice makes that reading."""

    def __init__(self):
        self.addresses: tuple[str, str] | None = None      # (the hub's, its) while it works
        self.note = "not looked for yet"                   # why it isn't used
        self.exists = False                                # there is one, working or not
        self.made = 0                                      # readings it made since start
        self._retry_at = 0.0                               # monotonic time to try again after a failure

    async def _request(self, req: dict, timeout: float) -> tuple[dict, bytes]:
        if not self.addresses:
            me, it, why = await asyncio.to_thread(tailnet.find, None, tailnet.VOICE)
            if why:
                raise (VoiceDown if why == tailnet.off(tailnet.VOICE) else NoComputer)(why)
            self.addresses = (me, it)
        return await _ask(req, timeout, self.addresses)

    def _failed(self, e: Exception) -> None:
        note = str(e)[:200] or type(e).__name__
        if note != self.note:
            log.info("voice computer not used, making audio on the hub: %s", note)
        self.addresses, self.note = None, note
        self.exists = not isinstance(e, NoComputer)
        # It answered but can't do it yet (fetching the voice): ask again sooner.
        self._retry_at = time.monotonic() + (RETRY_S if isinstance(e, VoiceDown) else RETRY_S / 4)

    async def synth(self, text: str, length_scale: float, voice: dict, job: Job | None = None) -> bytes | None:
        """The WAV, or None if the hub has to make it. job: where the time it took is counted."""
        if time.monotonic() < self._retry_at:
            return None
        job = job or Job()
        spent = job.seconds["remote"]
        try:
            with job.timing("remote"):
                head, wav = await self._request({"op": "say", "text": text, "length_scale": length_scale,
                                                 "voice": voice.get("id")}, 30)
            job.received(head, len(wav))
            # Files are named after the hub's voice file, so it has to be the very same voice.
            if (head.get("id"), head.get("sha256")) != (voice.get("id"), voice.get("sha256")):
                raise VoiceDown(f"{tailnet.VOICE} has a different version of this voice")
            try:
                with wave.open(io.BytesIO(wav)) as w:
                    if not w.getnframes():
                        raise ValueError("no sound")
            except (wave.Error, EOFError, ValueError) as e:
                raise VoiceDown(f"{tailnet.VOICE} sent a broken recording: {e}") from e
        except Exception as e:              # noqa: BLE001 - whatever it is, the hub makes this one
            self._failed(e)
            if self.exists:
                job.counts["remote_failures"] += 1
            else:                           # no such computer: looking for it wasn't an attempt
                job.seconds["remote"] = spent
            return None
        self.note, self.exists = "", True
        self.made += 1
        return wav

    async def check(self) -> None:
        """Is it there? For /diag, and so that it's used again soon after it comes back."""
        try:
            await self._request({"op": "info"}, 30)
            self.note, self.exists, self._retry_at = "", True, 0.0
        except Exception as e:              # noqa: BLE001
            self._failed(e)

    async def watch(self) -> None:
        while True:
            await self.check()
            await asyncio.sleep(COMPUTER_CHECK_S)

    def view(self) -> dict:
        return {"name": tailnet.VOICE, "up": bool(self.addresses) and not self.note, "note": self.note,
                "made": self.made}


# --- the queue ----------------------------------------------------------------------------
class Work:
    """A queued game's audio in one version: its text, voice and speed. If any of them changes, the
    game gets a new Work, and the old one (and its Job) is given up."""

    def __init__(self, texts: dict[str, str], speed: float, voice: tuple):
        self.revision, self.speed, self.voice = revision(texts), speed, voice
        self.texts = required(texts)
        self.begun = False
        self.job: Job | None = None         # None: not measured (health stats were off when it began)


class Maker:
    """Works through games in priority order and makes any reading that's missing.

    Order: the loaded game, then games just saved, then everything else (newest first).
    The host's voice (`choose`) is downloaded if needed, then loaded by the voice service. Until
    that's done, and if it fails, the voice in use stays: its ready audio keeps playing.

    synth/info/install are swappable for tests (a fake voice that answers with a beep)."""

    def __init__(self, synth: Callable[[str, float, str | None], Awaitable[bytes]] = socket_synth,
                 info: Callable[[str | None], Awaitable[dict]] = socket_info,
                 paused: Callable[[], bool] = lambda: False,
                 install: Callable[[str, Callable], Awaitable[None]] = voices.install,
                 computer: VoiceComputer | None = None,
                 on_job: Callable[[dict], None] | None = None,
                 measuring: Callable[[], bool] = lambda: False):
        self.synth, self.info, self.paused, self.install = synth, info, paused, install
        self.computer = computer           # asked first; `synth` is the hub's own voice, the backup
        self.choice: str | None = None     # the voice the host picked; None = the installed default
        self.switching = False             # picked, not in use yet
        self.percent: int | None = None    # download progress of the picked voice
        self.voice_error = ""              # why the picked voice isn't in use
        self.voice: dict | None = self._saved_voice()
        self.up = False                    # the voice service answered last time we asked
        self.error = ""
        self.speed = 1.0
        self.order: list[str] = []         # game ids still to check, first = next
        self.current: str | None = None    # game being worked on
        self.work: dict[str, Work] = {}    # game id -> what's being made for it, while it's queued
        self.on_job, self.measuring = on_job, measuring    # how long it took, for the health stats
        self.made = 0                      # readings made since start (/diag)
        self._wake = asyncio.Event()
        self._task: asyncio.Task | None = None
        self._watch: asyncio.Task | None = None    # looks for the voice computer
        self._status: dict[str, tuple] = {}       # game id -> (signature, scan)
        self._last_gc = -1e9               # monotonic time of the last clean-up (once a day, when idle)
        self.on_progress: Callable[[], Awaitable[None]] | None = None   # e.g. tell the host page

    # voice identity is remembered, so ready audio still plays while the service is down
    def _saved_voice(self) -> dict | None:
        try:
            v = json.loads((cache_dir() / "voice.json").read_text())
            return v if v.get("id") else None
        except (FileNotFoundError, ValueError):
            return None

    def _set_voice(self, v: dict) -> None:
        if v != self.voice:
            self.voice = v
            self._status.clear()
            (cache_dir() / "voice.json").write_text(json.dumps(v))
            log.info("voice: %s", v.get("id"))

    def set_speed(self, setting: str | None) -> None:
        s = SPEEDS.get(setting or "normal", 1.0)
        if s != self.speed:
            self.speed = s
            self._status.clear()
            self.queue_all("settings")

    def choose(self, voice: str | None) -> None:
        """Use this voice from now on (None: whatever the voice service was installed with).
        Picking the same voice again retries it after a failure."""
        if voice == self.choice and not self.voice_error:
            return
        self.choice, self.voice_error, self.switching = voice, "", True
        for g in self.order:
            self._plan(g, "settings")
        self._wake.set()

    # what's ready
    def find(self, text: str) -> dict | None:
        return lookup(key(self.voice, self.speed, text)) if self.voice else None

    def _scan(self, game_id: str) -> dict:
        """{"ready", "total", "urls", "cleared"} for one game, cached until its file, the voice or the speed
        changes, or new audio for it is made (the state is sent on every press: keep this cheap)."""
        try:
            path, _ = storage.find(game_id)
            sig = (path.stat().st_mtime_ns, self.speed, self.voice and self.voice.get("id"))
        except (OSError, ValueError):
            return {"ready": 0, "total": 0, "urls": {}, "files": 0, "cleared": False}
        hit = self._status.get(game_id)
        if hit and hit[0] == sig:
            return hit[1]
        try:
            texts = required(game_texts(storage.load(game_id)))
        except (ValueError, FileNotFoundError):
            texts = {}
        urls = {}
        for name, text in texts.items():
            f = self.find(text)
            if f:
                urls[name] = f["url"]
        out = {"ready": len(urls), "total": len(texts), "urls": urls, "files": len(set(texts.values())),
               "cleared": game_id in storage.audio_cleared()}
        self._status[game_id] = (sig, out)
        return out

    def status(self, game_id: str) -> dict:
        """{"ready", "total", "making", "cleared", "voice"} for one game."""
        if not self.voice:
            return {"ready": 0, "total": 0, "making": False, "cleared": False, "voice": None}
        scan = self._scan(game_id)
        return {"ready": scan["ready"], "total": scan["total"], "making": self.current == game_id,
                "cleared": scan["cleared"], "voice": self.voice.get("id")}

    def urls(self, game_id: str) -> dict[str, str]:
        """The game's ready readings, {"c0-1": "/tts/<key>.mp3", …}, for the TV to fetch ahead."""
        return dict(self._scan(game_id)["urls"]) if self.voice else {}

    def files(self, game_id: str) -> tuple[int, frozenset[str]]:
        """How many different files the game needs, and the ones that are there."""
        scan = self._scan(game_id)
        return scan["files"], frozenset(scan["urls"].values())

    def readings(self, game_id: str) -> dict[str, dict]:
        """urls() with each reading's length, {"c0-1": {"url", "ms"}, …}, for an app that keeps the game."""
        out = {}
        for name, url in self.urls(game_id).items():
            f = lookup(url.rsplit("/", 1)[-1].split(".")[0])
            if f:
                out[name] = {"url": f["url"], "ms": f["ms"]}
        return out

    # clearing a game's audio
    def _keys(self, game_id: str) -> set[str]:
        """The file names of a game's readings in the voice in use, at every speed."""
        try:
            texts = game_texts(storage.load(game_id))
        except (ValueError, FileNotFoundError):
            return set()
        return {key(self.voice, s, t) for s in set(SPEEDS.values()) for t in texts.values()} if self.voice else set()

    def _delete_cleared(self, game_ids: set[str]) -> None:
        """Delete these games' files, except readings that a game with audio also uses."""
        cleared = storage.audio_cleared()
        keep = set().union(*(self._keys(g["id"]) for g in storage.list_all(include_archived=True)
                             if g["id"] not in cleared))
        for k in set().union(*(self._keys(g) for g in game_ids)) - keep:
            for ext in ("json", "mp3", "wav"):
                (cache_dir() / f"{k}.{ext}").unlink(missing_ok=True)
        self._status.clear()

    def clear(self, game_ids: set[str]) -> None:
        """Delete games' audio and don't make it again until restore() (remembered over restarts;
        otherwise the next start would make it all again)."""
        storage.save_audio_cleared(storage.audio_cleared() | game_ids)
        self.order = [g for g in self.order if g not in game_ids]
        for g in game_ids:
            self._finish(g, "cancelled")
        self._delete_cleared(game_ids)

    def restore(self, game_id: str) -> None:
        """The game is wanted again (loaded, started, saved, or asked for): make its audio."""
        cleared = storage.audio_cleared()
        if game_id in cleared:
            storage.save_audio_cleared(cleared - {game_id})
            self._status.clear()

    def usage(self) -> dict[str, int]:
        """Bytes of audio per game (a reading shared by two games counts for both), and "" = files
        no game uses any more (deleted by collect_garbage)."""
        sizes: dict[str, int] = {}
        for p in cache_dir().iterdir():
            k = p.name.split(".")[0]
            if re.fullmatch(r"[0-9a-f]{40}", k):
                try:
                    sizes[k] = sizes.get(k, 0) + p.stat().st_blocks * 512
                except FileNotFoundError:           # deleted meanwhile
                    pass
        out, used = {}, set()
        for g in storage.list_all(include_archived=True):
            keys = self._keys(g["id"])
            used |= keys
            out[g["id"]] = sum(sizes.get(k, 0) for k in keys)
        out[""] = sum(n for k, n in sizes.items() if k not in used)
        return out

    # what's being made, and how long it takes (audio_stats.py)
    def _target(self) -> tuple:
        """(id, sha256) of the voice that new audio will be in; None for what isn't known yet."""
        if self.switching:
            return self.choice, None
        return (self.voice.get("id"), self.voice.get("sha256")) if self.voice else (None, None)

    def _plan(self, game_id: str, trigger: str, texts: dict[str, str] | None = None) -> None:
        """Note what a queued game needs. Goes on with the work in hand if nothing changed; otherwise
        that is cancelled and new work starts. texts: the game as it is now, if it may have changed."""
        old, voice = self.work.get(game_id), self._target()
        if texts is None and old:
            texts = old.texts
        if texts is None:
            try:
                texts = game_texts(storage.load(game_id))
            except (ValueError, FileNotFoundError):
                texts = {}
        texts = required(texts)
        if old:
            same_voice = all(a is None or b is None or a == b for a, b in zip(old.voice, voice))
            if (old.revision, old.speed) == (revision(texts), self.speed) and same_voice:
                old.voice = tuple(b if a is None else a for a, b in zip(old.voice, voice))
                return
            self._finish(game_id, "cancelled")
        new = self.work[game_id] = Work(texts, self.speed, voice)
        if texts and self.measuring():
            new.job = Job("ladder" if "q0" in texts else "board", trigger, questions(texts), len(texts))

    def _finish(self, game_id: str, outcome: str) -> None:
        w = self.work.pop(game_id, None)
        if w and w.job and self.on_job:
            self.on_job(w.job.record(outcome))

    def forget_jobs(self) -> None:
        """Health stats were switched off: drop what was measured. The audio is still made."""
        for w in self.work.values():
            w.job = None

    def forget_queue(self) -> None:
        self.order.clear()
        self.work.clear()

    def queued(self) -> int:
        """Games waiting for audio, the one being worked on included."""
        return len({*self.order, *([self.current] if self.current else [])})

    # queueing
    def queue(self, game_id: str, front: bool = False, trigger: str = "request") -> None:
        """trigger: why (audio_stats.TRIGGERS), if it isn't queued already."""
        if game_id in storage.audio_cleared():
            return
        try:
            texts = game_texts(storage.load(game_id))
        except (ValueError, FileNotFoundError):
            texts = {}
        self._plan(game_id, trigger, texts)
        if game_id in self.order:
            self.order.remove(game_id)
        if front:
            self.order.insert(0, game_id)
        else:                               # after the front game (the loaded one), before the rest
            self.order.insert(1 if self.order else 0, game_id)
        self._wake.set()

    def queue_all(self, trigger: str = "background") -> None:
        """Every game in the library, newest file first (the loaded game is bumped separately)."""
        cleared = storage.audio_cleared()
        items = [g for g in storage.list_all(include_archived=False) if g["id"] not in cleared]
        def mtime(g):
            try:
                return storage.find(g["id"])[0].stat().st_mtime
            except (OSError, ValueError):
                return 0
        for g in sorted(items, key=mtime, reverse=True):
            if g["id"] not in self.order:
                self.order.append(g["id"])
        for g in self.order:                # also those queued before, if the voice or the speed changed
            self._plan(g, trigger)
        self._wake.set()

    # the worker loop
    def start(self) -> None:
        if not self._task:
            self._task = asyncio.get_running_loop().create_task(self.run())
            if self.computer:
                self._watch = asyncio.get_running_loop().create_task(self.computer.watch())

    async def stop(self) -> None:
        if self._watch:
            self._watch.cancel()
            self._watch = None
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):
                pass
            self._task = None

    async def _install_progress(self, voice: str, percent: int) -> None:
        if voice != self.choice:
            raise _Changed
        if self.percent is None or percent >= self.percent + 5:
            self.percent = percent
            if self.on_progress:
                await self.on_progress()

    async def _load_choice(self, voice: str) -> dict | None:
        """Download (if needed) and load the picked voice; None if that fails (voice_error)."""
        try:
            await self.install(voice, lambda pct: self._install_progress(voice, pct))
            self.percent = None
            v = await self.info(voice)
            if v.get("id") != voice:
                raise RuntimeError("the voice service didn't switch voices (is it up to date?)")
            self.voice_error = ""
            return v
        except (VoiceDown, _Changed):
            raise
        except Exception as e:              # noqa: BLE001 - offline, disk full, bad file
            log.warning("voice %s not used: %s", voice, e)
            self.voice_error = str(e)[:200]
            return None
        finally:
            self.percent = None

    async def connect(self) -> bool:
        choice, before = self.choice, self.voice
        try:
            v = await self._load_choice(choice) if choice else None
            self._set_voice(v or await self.info(None))
            if choice == self.choice:       # else picked again meanwhile: go round once more
                self.switching = False
            self.up, self.error = True, ""
            for w in self.work.values():    # nothing made yet: it's simply made in this voice
                if not w.begun:
                    w.voice = self._target()
            if before and self.voice != before:
                self.queue_all("settings")  # every game again, in the new voice
            else:
                for g in self.order:
                    self._plan(g, "settings")
        except _Changed:
            return False
        except Exception as e:              # noqa: BLE001 - service missing, starting, crashed
            if self.up or not self.error:
                log.info("read-aloud waiting for the voice service: %s", e)
            self.up, self.error = False, str(e)[:200]
        return self.up

    async def run(self) -> None:
        while True:
            if not self.order and self.up and time.monotonic() - self._last_gc > 86400:
                self._last_gc = time.monotonic()
                try:
                    n = await asyncio.to_thread(self.collect_garbage)
                    if n:
                        log.info("deleted %d readings no game uses any more", n)
                except Exception:           # noqa: BLE001
                    log.exception("cleaning up old audio failed")
            if not self.order and not self.switching:
                self._wake.clear()
                await self._wake.wait()
                continue
            if self.switching or not self.up:
                choice = self.choice
                ok = await self.connect()
                if self.on_progress:
                    await self.on_progress()
                if not ok and choice == self.choice:
                    await self._sleep(RETRY_S)
                continue
            game_id = self.order[0]
            self.current, work = game_id, self.work.get(game_id)
            try:
                done = await self.make_game(game_id)
            except VoiceDown as e:
                log.info("voice service went away: %s", e)
                self.up, self.error = False, str(e)[:200]
                done = False
            except Exception:               # noqa: BLE001 - one bad game mustn't stop the queue
                log.exception("making audio for %s failed", game_id)
                done = self.work.get(game_id) is work       # else it was changed meanwhile: try that
                if done:
                    self._finish(game_id, "failed")
            finally:
                self.current = None
            if game_id in storage.audio_cleared():      # cleared while it was being made
                self._delete_cleared({game_id})
            if done and game_id in self.order:              # perhaps no longer first
                self.order.remove(game_id)
            self._status.pop(game_id, None)
            if self.on_progress:
                await self.on_progress()

    async def _sleep(self, seconds: float) -> None:
        self._wake.clear()
        try:
            await asyncio.wait_for(self._wake.wait(), seconds)
        except asyncio.TimeoutError:
            pass

    async def make_game(self, game_id: str) -> bool:
        """Make every missing reading of one game. Returns False if it was interrupted to let a
        more urgent game go first, or if the game, the voice or the speed changed meanwhile (it stays
        in the queue)."""
        try:
            texts = required(game_texts(storage.load(game_id)))
        except (ValueError, FileNotFoundError):
            self._finish(game_id, "cancelled")
            return True
        if game_id in self.work:
            self._plan(game_id, "background", texts)    # its file was changed without a save
        work = self.work.get(game_id)
        if work:
            work.begun = True
            if work.job:
                work.job.begin()
        for name, text in texts.items():
            if game_id in storage.audio_cleared():
                return True                 # cleared meanwhile
            job = work and work.job or Job()            # looked up each time: stats may be switched off
            if self.paused():
                with job.timing("paused"):
                    while self.paused():
                        await asyncio.sleep(0.5)
            if self.switching or (self.order and self.order[0] != game_id) or self.work.get(game_id) is not work:
                return False                # another voice, something more urgent, or a changed game
            if self.find(text):
                job.cached(name)
                continue
            k = key(self.voice, self.speed, text)
            wav = await self.computer.synth(text, self.speed, self.voice, job) if self.computer else None
            source, fallback = "remote", False
            if wav is None:
                source, fallback = "local", bool(self.computer and self.computer.exists)
                with job.timing("local"):
                    wav = await self.synth(text, self.speed, self.voice.get("id"))
            ext, ms, size = await store(k, wav, job)
            job.stored(name, source, fallback, ext, ms, size)
            self.made += 1
            self._status.pop(game_id, None)
            if self.on_progress:
                await self.on_progress()
        if game_id in storage.audio_cleared():
            return True
        if self.switching or self.work.get(game_id) is not work:
            return False                    # changed during the last reading: go through it again
        self._finish(game_id, "ready" if all(map(self.find, texts.values())) else "failed")
        return True

    def collect_garbage(self) -> int:
        """Delete readings no saved game (archived ones included, cleared ones not) uses any more."""
        if not self.voice:
            return 0
        keep, cleared = set(), storage.audio_cleared()
        for g in storage.list_all(include_archived=True):
            if g["id"] in cleared:
                continue
            try:
                texts = game_texts(storage.load(g["id"]))
            except (ValueError, FileNotFoundError):
                continue
            for speed in set(SPEEDS.values()):
                keep |= {key(self.voice, speed, t) for t in texts.values()}
        n = 0
        self._status.clear()
        for p in cache_dir().iterdir():
            k = p.name.split(".")[0]
            if re.fullmatch(r"[0-9a-f]{40}", k) and k not in keep:
                p.unlink(missing_ok=True)
                n += p.suffix == ".json"
        return n

    def view(self) -> dict:
        """For /diag and the host page."""
        return {"up": self.up, "voice": self.voice and self.voice.get("id"),
                "voice_name": self.voice and self.voice.get("name"),
                "license": self.voice and self.voice.get("license"),
                "error": self.error, "queue": len(self.order), "making": self.current,
                "made": self.made, "speed": self.speed, "choice": self.choice,
                "switching": self.switching, "percent": self.percent, "voice_error": self.voice_error,
                "computer": self.computer and self.computer.view()}


def beep_wav(text: str, length_scale: float = 1.0, rate: int = 22050) -> bytes:
    """A stand-in voice for tests and the simulator: a short tone, longer for longer text."""
    secs = min(4.0, 0.2 + 0.01 * len(text)) * length_scale
    n = int(rate * secs)
    samples = array.array("h", (int(4000 * math.sin(2 * math.pi * 440 * i / rate)) for i in range(n)))
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(rate)
        w.writeframes(samples.tobytes())
    return out.getvalue()


async def beep_synth(text: str, length_scale: float, voice: str | None = None) -> bytes:
    return beep_wav(text, length_scale)


async def beep_info(voice: str | None = None) -> dict:
    return {"id": voice or "beep", "sha256": "0", "name": "Test beep (no voice installed)", "license": "n/a"}


async def beep_install(voice: str, progress: Callable) -> None:
    pass                                            # the simulator never downloads voices
