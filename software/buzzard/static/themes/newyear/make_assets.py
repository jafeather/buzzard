"""Draws the New Year's theme pictures from the classic art (run once; outputs are committed):
   mascot.webp  the buzzard in a gold-striped party hat
   logo.webp    party hat on the logo buzzard, gold confetti over the BUZZARD letters
   stage.jpg    midnight-blue stage: city skyline, fireworks, gold swooshes, confetti
   python3 make_assets.py   (needs pillow + cairocffi)
"""
import io
import math
import random
from pathlib import Path

import cairocffi as cairo
from PIL import Image, ImageFilter

HERE = Path(__file__).parent
IMG = HERE.parents[1] / "img"
INK = (0x2B / 255, 0x14 / 255, 0x2A / 255)
GOLD = (1.0, 0.83, 0.35)
CONFETTI = [(1.0, 0.83, 0.35), (0.98, 0.95, 0.85), (0.50, 0.85, 1.0), (1.0, 0.44, 0.57), (0.75, 0.62, 1.0)]


def surface_to_pil(s):
    buf = io.BytesIO()
    s.write_to_png(buf)
    return Image.open(io.BytesIO(buf.getvalue())).convert("RGBA")


def party_hat(w):
    """A cartoon cone party hat (outlined like the mascot art): midnight blue with gold stripes,
    a gold pompom on top and a tinsel fringe at the brim. ~w x 1.05w."""
    h = int(w * 1.05)
    s = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
    c = cairo.Context(s)
    lw = w * 0.035
    tip, bl, br = (w * 0.52, h * 0.16), (w * 0.12, h * 0.86), (w * 0.88, h * 0.86)

    def cone():
        c.move_to(*tip); c.line_to(*br)
        c.curve_to(w * 0.70, h * 0.93, w * 0.30, h * 0.93, *bl)
        c.close_path()

    cone()
    g = cairo.LinearGradient(0, 0, w, 0)
    g.add_color_stop_rgb(0, 0.10, 0.17, 0.45)
    g.add_color_stop_rgb(1, 0.03, 0.06, 0.22)
    c.set_source(g); c.fill_preserve()
    c.save(); c.clip()                                     # diagonal gold stripes, inside the cone
    for k in range(-3, 8):
        y = h * (0.12 + k * 0.13)
        c.move_to(0, y + w * 0.25); c.line_to(w, y - w * 0.10)
        c.line_to(w, y - w * 0.10 + h * 0.05); c.line_to(0, y + w * 0.25 + h * 0.05); c.close_path()
        c.set_source_rgb(*GOLD); c.fill()
    for _ in range(18):                                    # little stars on the blue
        x, y = random.uniform(w * 0.2, w * 0.8), random.uniform(h * 0.3, h * 0.85)
        c.arc(x, y, w * 0.012, 0, 2 * math.pi); c.set_source_rgba(1, 1, 1, 0.8); c.fill()
    c.move_to(w * 0.40, h * 0.80); c.line_to(w * 0.50, h * 0.24)   # shine
    c.set_source_rgba(1, 1, 1, 0.22); c.set_line_width(w * 0.05); c.stroke()
    c.restore()
    cone(); c.set_source_rgb(*INK); c.set_line_width(lw); c.stroke()
    # tinsel fringe along the brim
    for i in range(15):
        t = i / 14
        x = bl[0] + (br[0] - bl[0]) * t
        y = bl[1] + math.sin(t * math.pi) * h * 0.055
        c.move_to(x, y); c.line_to(x + w * 0.015 * (1 if i % 2 else -1), y + h * 0.07)
        c.set_source_rgb(*(GOLD if i % 2 else (0.95, 0.95, 1.0))); c.set_line_width(w * 0.03); c.stroke()
    # pompom: a gold starburst
    cx, cy, r = tip[0], tip[1] - w * 0.04, w * 0.11
    c.new_path()
    for k in range(16):
        a = k * math.pi / 8
        rr = r if k % 2 == 0 else r * 0.55
        c.line_to(cx + rr * math.cos(a), cy + rr * math.sin(a))
    c.close_path()
    c.set_source_rgb(*GOLD); c.fill_preserve()
    c.set_source_rgb(*INK); c.set_line_width(lw * 0.7); c.stroke()
    return surface_to_pil(s)


def put_hat(src, hat_w, cx, top, angle, pad_top):
    """Composite a hat centred at cx with its brim near `top` (source px), tilted by angle."""
    img = Image.open(src).convert("RGBA")
    out = Image.new("RGBA", (img.width, img.height + pad_top), (0, 0, 0, 0))
    out.alpha_composite(img, (0, pad_top))
    hat = party_hat(hat_w).rotate(angle, resample=Image.BICUBIC, expand=True)
    out.alpha_composite(hat, (int(cx - hat.width / 2), int(pad_top + top - hat.height * 0.86)))
    return out


def confetti_over(img, x_from, seed=11, n=70):
    """Scatter outlined confetti pieces in the band above the logo's letters."""
    w, h = img.size
    s = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
    c = cairo.Context(s)
    rnd = random.Random(seed)
    for _ in range(n):
        x, y = rnd.uniform(x_from, w - 10), rnd.uniform(4, h * 0.30)
        c.save(); c.translate(x, y); c.rotate(rnd.uniform(0, math.pi))
        if rnd.random() < 0.7:
            c.rectangle(-9, -4, 18, 8)
        else:
            c.arc(0, 0, 5.5, 0, 2 * math.pi)
        c.set_source_rgb(*rnd.choice(CONFETTI)); c.fill_preserve()
        c.set_source_rgb(*INK); c.set_line_width(2); c.stroke()
        c.restore()
    out = img.copy()
    out.alpha_composite(surface_to_pil(s))
    return out


def firework(c, x, y, r, col, rnd):
    """A burst: rays of dots fading outwards, and a bright core."""
    rays = rnd.randint(18, 28)
    for k in range(rays):
        a = k * 2 * math.pi / rays + rnd.uniform(-0.05, 0.05)
        for j in range(1, 9):
            d = r * j / 8
            c.arc(x + d * math.cos(a), y + d * math.sin(a) + d * d / r * 0.08, 2.6 * (1 - j / 11), 0, 2 * math.pi)
            c.set_source_rgba(*col, 0.95 * (1 - j / 10)); c.fill()
    c.arc(x, y, r * 0.06, 0, 2 * math.pi); c.set_source_rgba(1, 1, 1, 0.9); c.fill()


def stage(w=1920, h=1080):
    s = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
    c = cairo.Context(s)
    g = cairo.RadialGradient(w / 2, h * 0.42, h * 0.1, w / 2, h * 0.5, h * 0.95)
    g.add_color_stop_rgb(0, 0.07, 0.11, 0.32)
    g.add_color_stop_rgb(0.6, 0.03, 0.05, 0.18)
    g.add_color_stop_rgb(1, 0.01, 0.02, 0.08)
    c.set_source(g); c.paint()
    rnd = random.Random(2027)
    for _ in range(240):                                   # stars
        c.arc(rnd.uniform(0, w), rnd.uniform(0, h * 0.7), rnd.uniform(0.6, 1.8), 0, 2 * math.pi)
        c.set_source_rgba(1, 1, 1, rnd.uniform(0.2, 0.8)); c.fill()
    # swooshes framing the stage like the classic one, in gold, champagne and ice blue
    for i, col in enumerate([(1.0, 0.83, 0.35), (0.98, 0.93, 0.78), (0.50, 0.85, 1.0), (0.85, 0.66, 0.20)]):
        k = 1 + i * 0.022
        for a0, a1 in ((math.pi * 0.86, math.pi * 1.22), (math.pi * 1.78, math.pi * 2.14),
                       (math.pi * 0.06, math.pi * 0.3), (math.pi * 0.7, math.pi * 0.94)):
            c.save(); c.translate(w / 2, h / 2); c.scale(w * 0.53 * k, h * 0.6 * k)
            c.new_path(); c.arc(0, 0, 1, a0, a1); c.restore()
            c.set_source_rgba(*col, 0.95); c.set_line_width(16 - i * 2.5); c.stroke()
    img = surface_to_pil(s)
    # fireworks in the upper corners, softly glowing
    fs = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
    fc = cairo.Context(fs)
    for x, y, r in ((w * 0.10, h * 0.20, 150), (w * 0.24, h * 0.10, 95), (w * 0.88, h * 0.18, 160),
                    (w * 0.75, h * 0.08, 85), (w * 0.05, h * 0.48, 80), (w * 0.95, h * 0.46, 90)):
        firework(fc, x, y, r, rnd.choice(CONFETTI), rnd)
    fw = surface_to_pil(fs)
    img.alpha_composite(fw.filter(ImageFilter.GaussianBlur(8)))
    img.alpha_composite(fw)
    # city skyline with lit windows at the bottom
    ks = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
    kc = cairo.Context(ks)
    for layer, (col, hmin, hmax) in enumerate([((0.08, 0.11, 0.30), 90, 230), ((0.03, 0.04, 0.14), 50, 160)]):
        x = -20
        while x < w:
            bw, bh = rnd.uniform(50, 130), rnd.uniform(hmin, hmax)
            if w * 0.28 < x < w * 0.72:
                bh *= 0.55                                   # lower in the middle: the board sits there
            kc.rectangle(x, h - bh, bw, bh); kc.set_source_rgb(*col); kc.fill()
            if layer == 1:
                for wy in range(int(h - bh + 12), h - 10, 18):
                    for wx in range(int(x + 8), int(x + bw - 10), 16):
                        if rnd.random() < 0.35:
                            kc.rectangle(wx, wy, 7, 9); kc.set_source_rgba(1, 0.86, 0.5, rnd.uniform(0.4, 0.9)); kc.fill()
            x += bw + rnd.uniform(-10, 6)
    img.alpha_composite(surface_to_pil(ks))
    return img.convert("RGB")


if __name__ == "__main__":
    random.seed(1)
    put_hat(IMG / "mascot.webp", hat_w=230, cx=338, top=50, angle=-10, pad_top=230).save(HERE / "mascot.webp", quality=90)
    logo = put_hat(IMG / "logo.webp", hat_w=150, cx=255, top=54, angle=-12, pad_top=150)
    confetti_over(logo, 470).save(HERE / "logo.webp", quality=90)
    stage().save(HERE / "stage.jpg", quality=86)
    print("wrote mascot.webp, logo.webp, stage.jpg")
