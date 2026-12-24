"""Makes the Apple apps' bundled art from the hub's own artwork (software/buzzard/static).

    pip install cairocffi pillow fonttools brotli
    python3 appletv/Art/make_art.py

Writes appletv/Art/Assets.xcassets (layered app icon, Top Shelf images, launch image, offline
stage, logo and mascot) and appletv/Art/Fonts (TTF copies of the hub's web fonts, which tvOS
can't load as WOFF2), and Host.xcassets for the iPhone and iPad app. The background is drawn here,
not scaled up from stage.jpg, so it stays sharp at 4K and on the 3.2:1 Top Shelf. Re-run it after changing the hub's logo or mascot.
"""
from __future__ import annotations

import io
import json
import math
import random
import shutil
from pathlib import Path

import cairocffi as cairo
from PIL import Image

HERE = Path(__file__).resolve().parent
STATIC = HERE.parent.parent / "software" / "buzzard" / "static"
OUT = HERE / "Assets.xcassets"
FONTS = HERE / "Fonts"

# The classic theme (software/buzzard/static/theme.css).
NIGHT, PLUM, PLUM2, WING = "#07001f", "#23033a", "#351056", "#514083"
CORAL, GOLD, CREAM, ZAP = "#ff8067", "#ffbf3f", "#fcecc0", "#27c1a9"
PLAYERS = ["#e53935", "#43a047", "#1e88e5", "#fdd835"]      # red, green, blue, yellow buttons
INFO = {"author": "xcode", "version": 1}


def rgb(h: str, a: float = 1.0):
    h = h.lstrip("#")
    return (int(h[0:2], 16) / 255, int(h[2:4], 16) / 255, int(h[4:6], 16) / 255, a)


def surface(w: int, h: int):
    s = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
    c = cairo.Context(s)
    c.set_antialias(cairo.ANTIALIAS_BEST)
    return s, c


def to_pil(s: cairo.ImageSurface) -> Image.Image:
    buf = io.BytesIO()
    s.write_to_png(buf)
    return Image.open(io.BytesIO(buf.getvalue())).convert("RGBA")


def stage(w: int, h: int, seed: int = 7) -> Image.Image:
    """The game-show stage: dark purple, glowing elliptical swooshes in the corners, halftone
    dots low on the sides and two spotlights. Opaque."""
    s, c = surface(w, h)
    u = min(w, h)                                     # sizes follow the short side
    c.set_source_rgba(*rgb(NIGHT)); c.paint()
    g = cairo.RadialGradient(w / 2, h * .45, 0, w / 2, h * .45, max(w, h) * .62)
    g.add_color_stop_rgba(0, *rgb("#05001a")); g.add_color_stop_rgba(.6, *rgb(NIGHT))
    g.add_color_stop_rgba(1, *rgb(PLUM2))
    c.set_source(g); c.paint()
    haze = cairo.LinearGradient(0, h * .7, 0, h)        # purple haze along the floor
    haze.add_color_stop_rgba(0, *rgb(WING, 0)); haze.add_color_stop_rgba(1, *rgb(WING, .35))
    c.set_source(haze); c.paint()
    for x in (w * .2, w * .8):                        # spotlights from the top
        sp = cairo.RadialGradient(x, -h * .05, 0, x, -h * .05, u * .55)
        sp.add_color_stop_rgba(0, *rgb("#b07cff", .35)); sp.add_color_stop_rgba(1, *rgb("#b07cff", 0))
        c.set_source(sp); c.paint()

    # halftone dots, bigger toward the lower corners
    rnd = random.Random(seed)
    step = u * .022
    for side in (0, 1):
        for i in range(int(w * .22 / step)):
            for j in range(int(h * .55 / step)):
                x = i * step + step / 2
                y = h - (j * step + step / 2)
                d = math.hypot(x / (w * .22), (h - y) / (h * .55))
                if d > 1: continue
                r = step * .36 * (1 - d) ** .8
                if r < .4: continue
                col = CORAL if rnd.random() < .6 else GOLD
                c.set_source_rgba(*rgb(col, .75 * (1 - d) + .2))
                c.arc(w - x if side else x, y, r, 0, 2 * math.pi); c.fill()

    # swooshes: concentric ellipses bigger than the screen, so only their corners show
    def ring(k: float, col: str, width: float):
        c.save()
        c.translate(w / 2, h * .5)
        c.scale(w * (.56 + k), h * (.66 + k * 1.2))
        c.arc(0, 0, 1, 0, 2 * math.pi)
        c.restore()
        for lw, a in ((width * 4, .10), (width * 2, .2), (width, 1)):      # glow, then the line
            c.set_source_rgba(*rgb(col, a)); c.set_line_width(lw)
            c.stroke_preserve()
        c.new_path()
    for k, col, wd in ((0, CORAL, .022), (.03, GOLD, .026), (.062, ZAP, .03), (.1, CORAL, .012)):
        ring(k, col, u * wd)

    vig = cairo.RadialGradient(w / 2, h / 2, u * .2, w / 2, h / 2, max(w, h) * .75)
    vig.add_color_stop_rgba(0, 0, 0, 0, 0); vig.add_color_stop_rgba(1, 0, 0, 0, .35)
    c.set_source(vig); c.paint()
    return to_pil(s).convert("RGB")


def led_ring(w: int, h: int, diameter: float) -> Image.Image:
    """The buzzer's 16-LED ring, glowing gold: the icon's middle parallax layer."""
    s, c = surface(w, h)
    R = diameter / 2
    for i in range(16):
        a = i / 16 * 2 * math.pi - math.pi / 2
        x, y = w / 2 + R * math.cos(a), h / 2 + R * math.sin(a)
        dot = diameter * .045
        glow = cairo.RadialGradient(x, y, 0, x, y, dot * 3.2)
        glow.add_color_stop_rgba(0, *rgb(GOLD, .9)); glow.add_color_stop_rgba(1, *rgb(GOLD, 0))
        c.set_source(glow); c.arc(x, y, dot * 3.2, 0, 2 * math.pi); c.fill()
        c.set_source_rgba(*rgb("#fff3c4")); c.arc(x, y, dot, 0, 2 * math.pi); c.fill()
    return to_pil(s)


def fit(img: Image.Image, w: int, h: int, box_w: float, box_h: float, cx=.5, cy=.5) -> Image.Image:
    """img scaled to fit a box_w x box_h box, placed with its centre at (cx, cy), on a clear w x h."""
    k = min(box_w / img.width, box_h / img.height)
    im = img.resize((round(img.width * k), round(img.height * k)), Image.LANCZOS)
    out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    out.alpha_composite(im, (round(w * cx - im.width / 2), round(h * cy - im.height / 2)))
    return out


def buttons(img: Image.Image, cy: float, d: float) -> None:
    """Four glowing player buttons in a row (Top Shelf)."""
    w, h = img.size
    s, c = surface(w, h)
    gap = d * 1.9
    for i, col in enumerate(PLAYERS):
        x, y = w / 2 + (i - 1.5) * gap, cy
        g = cairo.RadialGradient(x, y, 0, x, y, d * 1.3)
        g.add_color_stop_rgba(0, *rgb(col, .7)); g.add_color_stop_rgba(1, *rgb(col, 0))
        c.set_source(g); c.arc(x, y, d * 1.3, 0, 2 * math.pi); c.fill()
        c.set_source_rgba(*rgb("#170a12")); c.arc(x, y, d * .55, 0, 2 * math.pi); c.fill()
        c.set_source_rgba(*rgb(col)); c.arc(x, y, d * .47, 0, 2 * math.pi); c.fill()
        c.set_source_rgba(1, 1, 1, .35); c.arc(x - d * .12, y - d * .14, d * .16, 0, 2 * math.pi); c.fill()
    img.alpha_composite(to_pil(s))


# ---- asset catalog helpers -------------------------------------------------------------------

def write_json(p: Path, obj) -> None:
    p.mkdir(parents=True, exist_ok=True)
    (p / "Contents.json").write_text(json.dumps(obj, indent=2) + "\n")


def imageset(path: Path, images: dict[str, Image.Image], idiom="tv") -> None:
    """images: {"1x": img, "2x": img}."""
    entries = []
    for scale, img in images.items():
        name = f"{path.stem}@{scale}.png" if scale != "1x" else f"{path.stem}.png"
        path.mkdir(parents=True, exist_ok=True)
        img.save(path / name)
        entries.append({"filename": name, "idiom": idiom, "scale": scale})
    write_json(path, {"images": entries, "info": INFO})


def imagestack(path: Path, layers: list[tuple[str, dict[str, Image.Image]]]) -> None:
    write_json(path, {"info": INFO, "layers": [{"filename": f"{n}.imagestacklayer"} for n, _ in layers]})
    for n, imgs in layers:
        lp = path / f"{n}.imagestacklayer"
        write_json(lp, {"info": INFO})
        imageset(lp / "Content.imageset", imgs)


def icon_layers(w: int, h: int) -> dict[str, Image.Image]:
    mascot = Image.open(STATIC / "img" / "mascot.webp").convert("RGBA")
    return {
        "Front": fit(mascot, w, h, w * .62, h * .80, cy=.52),
        "Middle": led_ring(w, h, h * .84),
        "Back": stage(w, h).convert("RGBA"),
    }


def colors(out: Path) -> None:
    """Named colors, so SwiftUI can use Color("Gold") and the like."""
    for name, hexv in {"Night": NIGHT, "Plum": PLUM, "Plum2": PLUM2, "Wing": WING, "Coral": CORAL,
                       "Gold": GOLD, "Cream": CREAM, "Zap": ZAP}.items():
        r, g, b, _ = rgb(hexv)
        write_json(out / f"{name}.colorset", {"colors": [{"idiom": "universal", "color": {
            "color-space": "srgb", "components": {"red": f"{r:.3f}", "green": f"{g:.3f}", "blue": f"{b:.3f}", "alpha": "1.000"}}}],
            "info": INFO})


def host_art() -> None:
    """Host.xcassets, for the iPhone and iPad app: the icon (one 1024 px square; iOS cuts the
    corners and makes the small sizes), the logo, a small logo for the launch screen, and the
    mascot and stage for the game screen (Play on this iPad)."""
    out = HERE / "Host.xcassets"
    shutil.rmtree(out, ignore_errors=True)
    write_json(out, {"info": INFO})
    logo = Image.open(STATIC / "img" / "logo.webp").convert("RGBA")
    mascot = Image.open(STATIC / "img" / "mascot.webp").convert("RGBA")
    n = 1024
    icon = stage(n, n).convert("RGBA")
    icon.alpha_composite(led_ring(n, n, n * .86))
    icon.alpha_composite(fit(mascot, n, n, n * .72, n * .72, cy=.51))
    write_json(out / "AppIcon.appiconset", {"images": [
        {"filename": "AppIcon.png", "idiom": "universal", "platform": "ios", "size": "1024x1024"}], "info": INFO})
    icon.convert("RGB").save(out / "AppIcon.appiconset" / "AppIcon.png")
    small = lambda w: logo.resize((w, round(logo.height * w / logo.width)), Image.LANCZOS)
    imageset(out / "Logo.imageset", {"2x": logo}, idiom="universal")
    imageset(out / "Mascot.imageset", {"2x": mascot}, idiom="universal")
    imageset(out / "Stage.imageset", {"2x": stage(1920, 1080)}, idiom="universal")
    imageset(out / "LaunchLogo.imageset", {"2x": small(480), "3x": small(720)}, idiom="universal")
    colors(out)


def main() -> None:
    shutil.rmtree(OUT, ignore_errors=True)
    write_json(OUT, {"info": INFO})
    logo = Image.open(STATIC / "img" / "logo.webp").convert("RGBA")
    mascot = Image.open(STATIC / "img" / "mascot.webp").convert("RGBA")

    # App icon (400x240 pt, @1x and @2x) and the App Store icon (1280x768, @1x only).
    brand = OUT / "App Icon & Top Shelf Image.brandassets"
    small = {"1x": icon_layers(400, 240), "2x": icon_layers(800, 480)}
    imagestack(brand / "App Icon.imagestack",
               [(n, {s: small[s][n] for s in small}) for n in ("Front", "Middle", "Back")])
    big = icon_layers(1280, 768)
    imagestack(brand / "App Icon - App Store.imagestack", [(n, {"1x": big[n]}) for n in ("Front", "Middle", "Back")])

    # Top Shelf (1920x720 and wide 2320x720 pt): stage, logo, the four player buttons.
    def shelf(w: int, h: int) -> Image.Image:
        img = stage(w, h).convert("RGBA")
        img.alpha_composite(fit(logo, w, h, w * .52, h * .56, cy=.42))
        buttons(img, h * .82, h * .085)
        return img.convert("RGB")
    imageset(brand / "Top Shelf Image.imageset", {"1x": shelf(1920, 720), "2x": shelf(3840, 1440)})
    imageset(brand / "Top Shelf Image Wide.imageset", {"1x": shelf(2320, 720), "2x": shelf(4640, 1440)})
    write_json(brand, {"assets": [
        {"filename": "App Icon - App Store.imagestack", "idiom": "tv", "role": "primary-app-icon", "size": "1280x768"},
        {"filename": "App Icon.imagestack", "idiom": "tv", "role": "primary-app-icon", "size": "400x240"},
        {"filename": "Top Shelf Image Wide.imageset", "idiom": "tv", "role": "top-shelf-image-wide", "size": "2320x720"},
        {"filename": "Top Shelf Image.imageset", "idiom": "tv", "role": "top-shelf-image", "size": "1920x720"},
    ], "info": INFO})

    # Launch image and the offline stage (hub picker / connecting screens), 1920x1080 pt.
    def launch(w: int, h: int) -> Image.Image:
        img = stage(w, h).convert("RGBA")
        img.alpha_composite(fit(logo, w, h, w * .5, h * .3, cy=.46))
        return img.convert("RGB")
    imageset(OUT / "Launch.imageset", {"1x": launch(1920, 1080), "2x": launch(3840, 2160)})
    imageset(OUT / "Stage.imageset", {"1x": stage(1920, 1080), "2x": stage(3840, 2160)})
    # Logo and mascot at their own resolution, as @2x (so the logo is 700 pt wide, the mascot 400).
    imageset(OUT / "Logo.imageset", {"2x": logo})
    imageset(OUT / "Mascot.imageset", {"2x": mascot})

    colors(OUT)
    host_art()

    # Fonts: WOFF2 -> TTF (tvOS can't load WOFF2). Licences travel with them.
    from fontTools.ttLib import TTFont
    FONTS.mkdir(exist_ok=True)
    src = STATIC / "fonts"
    for woff, ttf in (("lilita-one.woff2", "LilitaOne-Regular.ttf"), ("nunito-400.woff2", "Nunito-Regular.ttf"),
                      ("nunito-700.woff2", "Nunito-Bold.ttf"), ("nunito-900.woff2", "Nunito-Black.ttf")):
        f = TTFont(src / woff)
        f.flavor = None
        f.save(FONTS / ttf)
    for lic in src.glob("OFL-*.txt"):
        shutil.copy(lic, FONTS / lic.name)
    print("wrote", OUT.relative_to(HERE.parent.parent), "and", FONTS.relative_to(HERE.parent.parent))


if __name__ == "__main__":
    main()
