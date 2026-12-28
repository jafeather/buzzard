"""Makes the pixel-art pictures of the apps' startup intro (BuzzardKit's Intro.swift draws with them).

    pip install pillow
    python3 appletv/Art/make_intro.py [preview.png]

Shrinks the mascot to a 16-bit game's size and draws the chrome title letters, the four players'
buttons and the "press" line, all in one small palette. Writes one file,
BuzzardKit/Sources/BuzzardKit/Resources/intro.sprites:

    "BZS1", palette size n (1 byte), n × RGB, sprite count (1 byte), then for each sprite its name
    (length byte + ASCII), width and height (2 bytes each, big-endian) and one byte per pixel:
    0 is see-through, i is palette color i - 1.

Re-run it after changing the mascot.
"""
from __future__ import annotations

import struct
import sys
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

HERE = Path(__file__).resolve().parent
MASCOT = HERE / "Assets.xcassets" / "Mascot.imageset" / "Mascot@2x.png"
FONT = HERE / "Fonts" / "LilitaOne-Regular.ttf"
OUT = HERE.parent / "BuzzardKit" / "Sources" / "BuzzardKit" / "Resources" / "intro.sprites"

INK = (43, 20, 42)
PLAYERS = {"R": (229, 57, 53), "G": (67, 160, 71), "B": (30, 136, 229), "Y": (253, 216, 53)}
BAYER = [[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]]


def mix(a, b, f):
    return tuple(round(x + (y - x) * f) for x, y in zip(a, b))


def hard(im: Image.Image) -> Image.Image:
    """Pixels are there or not: no soft edges."""
    im = im.convert("RGBA")
    im.putalpha(im.getchannel("A").point(lambda a: 255 if a >= 128 else 0))
    return im


def outlined(im: Image.Image, r: int = 1) -> Image.Image:
    """An ink outline around the shape, r pixels wide."""
    big = Image.new("RGBA", (im.width + 2 * r, im.height + 2 * r))
    big.paste(im, (r, r), im)
    grown = big.getchannel("A")
    for _ in range(r):
        grown = ImageChops.lighter(grown, grown.filter(ImageFilter.MaxFilter(3)))
    out = Image.new("RGBA", big.size)
    out.paste(INK + (255,), (0, 0), grown)
    out.paste(big, (0, 0), big)
    return out


def mascot(height: int = 96) -> Image.Image:
    im = Image.open(MASCOT).convert("RGBA")
    im = im.crop(im.getbbox())
    small = im.resize((round(im.width * height / im.height), height), Image.Resampling.BOX)
    return outlined(hard(small))


# Gold chrome: a pale sky down to gold, a dark horizon, then coral ground up to cream.
CHROME = [(0, (255, 250, 224)), (.28, (255, 214, 92)), (.50, (255, 160, 44)), (.53, (110, 30, 84)),
          (.60, (196, 58, 96)), (.80, (255, 128, 103)), (1, (255, 226, 160))]


def chrome(f: float):
    for (a, ca), (b, cb) in zip(CHROME, CHROME[1:]):
        if f <= b:
            return mix(ca, cb, max(0, (f - a) / (b - a)))
    return CHROME[-1][1]


def letter(ch: str, size: int = 50) -> Image.Image:
    font = ImageFont.truetype(str(FONT), size * 4)
    l, t, r, b = font.getbbox(ch)
    mask = Image.new("L", (r - l, b - t))
    ImageDraw.Draw(mask).text((-l, -t), ch, font=font, fill=255)
    mask = mask.resize((round(mask.width / 4), round(mask.height / 4)), Image.Resampling.BOX).point(lambda a: 255 if a >= 128 else 0)
    face = Image.new("RGBA", mask.size)
    px, m = face.load(), mask.load()
    for y in range(mask.height):
        for x in range(mask.width):
            if m[x, y]:
                # A few bands with ordered dither between them, like a console with 16 colors to spend.
                f = y / (mask.height - 1) * 14 + (BAYER[y % 4][x % 4] / 16 - .5)
                c = chrome(max(0, min(1, round(f) / 14)))
                if not (x and y and m[x - 1, y] and m[x, y - 1]):
                    c = mix(c, (255, 255, 255), .7)             # lit from the top left
                px[x, y] = c + (255,)
    body = outlined(face, 2)
    out = Image.new("RGBA", (body.width + 3, body.height + 3))      # a solid block of shadow behind
    for d in (3, 2, 1):
        out.paste((81, 32, 110, 255) if d < 3 else INK + (255,), (d, d), body.getchannel("A"))
    out.paste(body, (0, 0), body)
    return out


def button(color) -> Image.Image:
    """A player's buzzer: a colored dome on a dark base."""
    k, w, h = 8, 52, 38
    im = Image.new("RGBA", (w * k, h * k))
    d = ImageDraw.Draw(im)
    d.polygon([(5 * k, 21 * k), (47 * k, 21 * k), (51 * k, 36 * k), (1 * k, 36 * k)], fill=(53, 16, 86, 255))
    d.ellipse([4 * k, 16 * k, 48 * k, 27 * k], fill=(252, 236, 192, 255))
    d.pieslice([8 * k, 1 * k, 44 * k, 43 * k], 180, 360, fill=color + (255,))
    d.ellipse([8 * k, 18 * k, 44 * k, 26 * k], fill=mix(color, INK, .25) + (255,))
    d.rectangle([8 * k, 17 * k, 44 * k - 1, 22 * k], fill=color + (255,))
    d.ellipse([14 * k, 4 * k, 24 * k, 11 * k], fill=mix(color, (255, 255, 255), .75) + (255,))
    for x in (11, 22, 33):
        d.rounded_rectangle([x * k, 29 * k, (x + 8) * k, 33 * k], 2 * k, fill=(255, 191, 63, 255))
    return outlined(hard(im.resize((w, h), Image.Resampling.BOX)))


GLYPHS = {
    "A": "01110 10001 10001 11111 10001 10001 10001", "B": "11110 10001 10001 11110 10001 10001 11110",
    "E": "11111 10000 10000 11110 10000 10000 11111", "N": "10001 11001 11001 10101 10011 10011 10001",
    "O": "01110 10001 10001 10001 10001 10001 01110", "P": "11110 10001 10001 11110 10000 10000 10000",
    "R": "11110 10001 10001 11110 10100 10010 10001", "S": "01111 10000 10000 01110 00001 00001 11110",
    "T": "11111 00100 00100 00100 00100 00100 00100", "U": "10001 10001 10001 10001 10001 10001 01110",
    "Y": "10001 10001 01010 00100 00100 00100 00100",
}


def line(text: str) -> Image.Image:
    im = Image.new("RGBA", (len(text) * 7 - 2, 7))
    for i, ch in enumerate(text):
        for y, row in enumerate(GLYPHS[ch].split() if ch != " " else []):
            for x, bit in enumerate(row):
                if bit == "1":
                    im.putpixel((i * 7 + x, y), (252, 236, 192, 255))
    return outlined(im)


def few_colors(im: Image.Image, n: int) -> Image.Image:
    flat = Image.new("RGB", im.size, INK)
    flat.paste(im, (0, 0), im)
    flat = flat.quantize(n, dither=Image.Dither.NONE).convert("RGB")
    flat.putalpha(im.getchannel("A"))
    return flat


def teal_bolts(im: Image.Image) -> Image.Image:
    """The mascot's little bolts lose their color when shrunk. They are left of its hand."""
    px = im.load()
    for y in range(im.height * 46 // 100, im.height * 65 // 100):
        for x in range(im.width * 15 // 100):
            r, g, _, a = px[x, y]
            if a and g > r + 4:
                px[x, y] = (39, 193, 169, 255)
    return im


def main() -> None:
    sprites = {"mascot": mascot(), "press": line("PRESS ANY BUTTON")}
    sprites |= {f"letter-{ch}": letter(ch) for ch in "BUZARD"}
    sprites |= {f"button-{p}": button(c) for p, c in PLAYERS.items()}

    # One palette for everything: each shrunk picture's own best colors, then the drawn ones' exact colors.
    sprites = {name: few_colors(im, 64 if name == "mascot" else 20) if name.startswith(("mascot", "button")) else im
               for name, im in sprites.items()}
    teal_bolts(sprites["mascot"])
    palette: dict[tuple, int] = {}
    data = b""
    for name, im in sprites.items():
        body = bytearray()
        for y in range(im.height):
            for x in range(im.width):
                r, g, b, a = im.getpixel((x, y))
                body.append(palette.setdefault((r, g, b), len(palette) + 1) if a else 0)
        data += bytes([len(name)]) + name.encode() + struct.pack(">HH", *im.size) + body
    assert len(palette) < 256, len(palette)
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_bytes(b"BZS1" + bytes([len(palette)]) + b"".join(bytes(c) for c in palette)
                    + bytes([len(sprites)]) + data)
    print(f"{OUT.name}: {OUT.stat().st_size} bytes, {len(palette)} colors")

    if len(sys.argv) > 1:
        sheet = Image.new("RGBA", (400, 250), (70, 40, 110, 255))
        x = y = row = 0
        for im in sprites.values():
            if x + im.width > sheet.width:
                x, y, row = 0, y + row + 2, 0
            sheet.paste(im, (x, y), im)
            x, row = x + im.width + 2, max(row, im.height)
        sheet.resize((1600, 1000), Image.Resampling.NEAREST).save(sys.argv[1])


if __name__ == "__main__":
    main()
