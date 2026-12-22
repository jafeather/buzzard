"""The voices the host can pick for reading clues aloud (docs/read-aloud.md).

voices.json is the whole list, shared with provisioning (provision/site.yml): each Piper voice's
folder in rhasspy/piper-voices, the SHA-256 of its model, its size and its licence. Provisioning
installs one voice; any other is downloaded here the first time it's picked, into BUZZARD_VOICES
(on the Pi /var/lib/buzzard-voices: the voice service reads that folder, never the app's data). Only listed voices, only with the pinned SHA-256.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
from pathlib import Path
from typing import Awaitable, Callable

import httpx

from . import storage

CATALOG: dict[str, dict] = json.loads((Path(__file__).parent / "voices.json").read_text())
# A fixed revision: voices are sometimes replaced on `main`, which would fail their SHA-256.
# Keep it the same as tts_revision in provision/site.yml (a test checks).
REVISION = "97f2183611472245675bc257b5849a85ad0e853e"
BASE = f"https://huggingface.co/rhasspy/piper-voices/resolve/{REVISION}"
PROVISIONED = Path("/opt/buzzard/voices")           # what provision/site.yml installed
SPARE_MB = 300                                      # always leave this much of the SD card free


def folder() -> Path:
    d = Path(os.environ.get("BUZZARD_VOICES") or storage.data_dir() / "voices")
    d.mkdir(exist_ok=True)
    return d


def check(voice: str) -> str:
    if voice not in CATALOG:
        raise ValueError(f"unknown voice {voice!r}: use one of {', '.join(CATALOG)}")
    return voice


def installed(voice: str) -> bool:
    return any((d / f"{voice}.onnx").exists() and (d / f"{voice}.onnx.json").exists()
               for d in (PROVISIONED, folder()))


def public_list() -> list[dict]:
    """For the settings page and assistants: [{"id", "name", "license", "mb", "installed"}]."""
    return [{"id": k, "name": v["name"], "license": v["license"], "mb": v["mb"],
             "installed": installed(k)} for k, v in CATALOG.items()]


async def install(voice: str, progress: Callable[[int], Awaitable[None]],
                  client: httpx.AsyncClient | None = None) -> None:
    """Download a listed voice if it isn't here yet. The model appears under its real name only
    once it's complete and matches its SHA-256, so a cut-off download is never used."""
    if installed(check(voice)):
        return
    v, d = CATALOG[voice], folder()
    if shutil.disk_usage(d).free < (v["mb"] + SPARE_MB) * 1e6:
        raise RuntimeError(f"not enough free space for this voice ({v['mb']} MB)")
    url, part = f"{BASE}/{v['path']}/{voice}.onnx", d / f".{voice}.part"
    own = client is None
    client = client or httpx.AsyncClient(timeout=30, follow_redirects=True)
    try:
        r = await client.get(url + ".json")
        r.raise_for_status()
        if "phoneme_id_map" not in r.json():
            raise RuntimeError("the voice's settings file looks wrong")
        sha, got = hashlib.sha256(), 0
        async with client.stream("GET", url) as m:
            m.raise_for_status()
            with part.open("wb") as f:
                async for block in m.aiter_bytes(1 << 18):
                    f.write(block)
                    sha.update(block)
                    got += len(block)
                    if got > (v["mb"] + 5) * 1e6:
                        raise RuntimeError("the download is bigger than it should be")
                    await progress(min(99, int(got / (v["mb"] * 1e4))))
        if sha.hexdigest() != v["sha256"]:
            raise RuntimeError("the download doesn't match its checksum")
        (d / f"{voice}.onnx.json").write_bytes(r.content)
        part.replace(d / f"{voice}.onnx")
    except httpx.HTTPError as e:
        raise RuntimeError(f"couldn't download the voice ({e or type(e).__name__})") from e
    finally:
        part.unlink(missing_ok=True)
        if own:
            await client.aclose()
