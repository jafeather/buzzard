"""Player avatars: a small square picture per saved player (by name), shown on the TV and the
leaderboard. Uploaded from the host page or sent by an AI assistant (picture, SVG drawing or link).

Every picture is decoded and re-encoded here (256x256 WebP), which drops anything that isn't
pixels: camera metadata such as GPS location, embedded scripts, odd formats.
"""
from __future__ import annotations

import asyncio
import hashlib
import io
import ipaddress
import os
import socket
import time
from pathlib import Path
from urllib.parse import urlparse

from . import history
from .storage import data_dir

SIZE = 256
MAX_BYTES = 6 * 1024 * 1024          # an uploaded or downloaded picture
MAX_SVG = 300 * 1024
MAX_PIXELS = 50_000_000              # a phone's biggest photos; more could use up the hub's memory
FORMATS = {"PNG", "JPEG", "WEBP", "GIF", "BMP"}


def folder() -> Path:
    d = data_dir() / "avatars"
    d.mkdir(exist_ok=True)
    return d


def _key(name: str) -> str:
    return hashlib.sha256(name.strip().lower().encode()).hexdigest()[:16]


def process_image(data: bytes) -> bytes:
    """Any common picture -> a 256x256 WebP, centre-cropped. ValueError if it isn't one."""
    from PIL import Image, ImageOps
    if not data:
        raise ValueError("the picture is empty")
    if len(data) > MAX_BYTES:
        raise ValueError(f"the picture is too big (max {MAX_BYTES // 1024 // 1024} MB)")
    Image.MAX_IMAGE_PIXELS = MAX_PIXELS
    try:
        img = Image.open(io.BytesIO(data))
        if img.format not in FORMATS:
            raise ValueError(f"unsupported picture type {img.format}; use PNG, JPEG, WebP or GIF")
        if img.width * img.height > MAX_PIXELS:        # Pillow itself only refuses twice this
            raise ValueError(f"the picture is too big (max {MAX_PIXELS // 1_000_000} megapixels)")
        img.seek(0)                                    # first frame of an animation
        img = ImageOps.exif_transpose(img)             # phone photos: upright
        img = img.convert("RGBA")
    except ValueError:
        raise
    except Exception as e:                             # truncated, not a picture, bomb…
        raise ValueError(f"that isn't a picture the hub can read ({type(e).__name__})") from e
    img = ImageOps.fit(img, (SIZE, SIZE), method=Image.LANCZOS, centering=(0.5, 0.4))
    out = io.BytesIO()
    img.save(out, "WEBP", quality=86, method=4)
    return out.getvalue()


def render_svg(svg: str) -> bytes:
    """An SVG drawing (e.g. written by an AI) -> picture. External files and links are not loaded."""
    if len(svg.encode()) > MAX_SVG:
        raise ValueError(f"the SVG is too big (max {MAX_SVG // 1024} KB)")
    if "<svg" not in svg:
        raise ValueError("that doesn't look like an SVG drawing")
    try:
        import cairosvg
        png = cairosvg.svg2png(bytestring=svg.encode(), output_width=SIZE * 2, output_height=SIZE * 2,
                               unsafe=False)
    except Exception as e:
        raise ValueError(f"couldn't draw that SVG ({type(e).__name__}: {str(e)[:120]})") from e
    return process_image(png)


def _public_host(host: str) -> None:
    """Refuse links that point into the home network (the hub must not fetch local devices)."""
    try:
        infos = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except OSError as e:
        raise ValueError(f"can't find {host}") from e
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if not ip.is_global:
            raise ValueError("that link points to a private or local address; use a public https link")


async def fetch(url: str) -> bytes:
    """Download a picture from a public https link (redirects checked the same way)."""
    import httpx
    for _ in range(4):
        u = urlparse(url)
        if u.scheme != "https" or not u.hostname:
            raise ValueError("the picture link must start with https://")
        await asyncio.to_thread(_public_host, u.hostname)
        async with httpx.AsyncClient(timeout=10, follow_redirects=False) as c:
            async with c.stream("GET", url, headers={"User-Agent": "Buzzard-hub/1 (avatar)"}) as r:
                if r.status_code in (301, 302, 303, 307, 308) and r.headers.get("location"):
                    url = str(httpx.URL(url).join(r.headers["location"]))
                    continue
                if r.status_code != 200:
                    raise ValueError(f"the picture link answered {r.status_code}")
                buf = bytearray()
                async for chunk in r.aiter_bytes():
                    buf += chunk
                    if len(buf) > MAX_BYTES:
                        raise ValueError("the picture at that link is too big")
                return bytes(buf)
    raise ValueError("too many redirects")


def save(name: str, webp: bytes) -> str:
    """Store a processed picture for a player name; returns its URL."""
    if not history.is_real_name(name):
        raise ValueError("give this player a name first (avatars are saved with the name)")
    fname = f"{_key(name)}.webp"
    tmp = folder() / f".{fname}.tmp"
    tmp.write_bytes(webp)
    os.replace(tmp, folder() / fname)
    history.save_player(name)
    history.set_avatar(name, fname, int(time.time()))
    return url_for(name)


def remove(name: str) -> None:
    rec = history.get_player(name)
    if rec and rec.get("avatar"):
        (folder() / rec["avatar"]).unlink(missing_ok=True)
    history.set_avatar(name, None, None)


def url_for(name: str) -> str | None:
    rec = history.get_player(name) if history.is_real_name(name) else None
    if rec and rec.get("avatar") and (folder() / rec["avatar"]).exists():
        return f"/avatars/{rec['avatar']}?v={rec.get('avatar_v') or 0}"
    return None
