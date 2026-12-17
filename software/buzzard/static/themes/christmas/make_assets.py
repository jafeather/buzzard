"""Draws the Christmas theme's pictures from the classic art (run once; outputs are committed):
   mascot.webp  the buzzard in a Santa hat
   logo.webp    Santa hat on the logo buzzard, snow piled on the BUZZARD letters
   stage.jpg    winter-night stage: snowy hills, pines, string-light swooshes, bokeh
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


def surface_to_pil(s):
    buf = io.BytesIO()
    s.write_to_png(buf)
    return Image.open(io.BytesIO(buf.getvalue())).convert("RGBA")


def santa_hat(w):
    """A cartoon Santa hat (outlined like the mascot art), tip flopping to the right. ~w x 0.8w."""
    h = int(w * 0.82)
    s = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
    c = cairo.Context(s)
    lw = w * 0.035
    # cone
    c.move_to(w * 0.10, h * 0.78)
    c.curve_to(w * 0.18, h * 0.30, w * 0.45, h * 0.05, w * 0.72, h * 0.12)
    c.curve_to(w * 0.86, h * 0.16, w * 0.93, h * 0.30, w * 0.90, h * 0.44)
    c.curve_to(w * 0.80, h * 0.30, w * 0.70, h * 0.32, w * 0.66, h * 0.40)
    c.curve_to(w * 0.72, h * 0.55, w * 0.82, h * 0.70, w * 0.86, h * 0.78)
    c.close_path()
    g = cairo.LinearGradient(0, 0, w, h)
    g.add_color_stop_rgb(0, 0.95, 0.20, 0.22)
    g.add_color_stop_rgb(1, 0.62, 0.05, 0.12)
    c.set_source(g); c.fill_preserve()
    c.set_source_rgb(*INK); c.set_line_width(lw); c.stroke()
    # shading stripe
    c.move_to(w * 0.30, h * 0.70); c.curve_to(w * 0.36, h * 0.40, w * 0.50, h * 0.22, w * 0.62, h * 0.18)
    c.set_source_rgba(1, 1, 1, 0.22); c.set_line_width(w * 0.04); c.stroke()
    # fur band
    c.new_path()
    x0, x1, y0, y1 = w * 0.04, w * 0.92, h * 0.68, h * 0.92
    r = (y1 - y0) / 2
    c.arc(x0 + r, y0 + r, r, math.pi / 2, 3 * math.pi / 2)
    c.arc(x1 - r, y0 + r, r, -math.pi / 2, math.pi / 2)
    c.close_path()
    c.set_source_rgb(0.99, 0.96, 0.90); c.fill_preserve()
    c.set_source_rgb(*INK); c.set_line_width(lw); c.stroke()
    for i in range(9):                                     # fluffy texture
        c.arc(x0 + r + i * (x1 - x0 - 2 * r) / 8, y0 + r * (0.8 + 0.4 * (i % 2)), r * 0.22, 0, 2 * math.pi)
        c.set_source_rgba(0.85, 0.82, 0.80, 0.55); c.fill()
    # pompom
    c.arc(w * 0.88, h * 0.47, w * 0.09, 0, 2 * math.pi)
    c.set_source_rgb(0.99, 0.96, 0.90); c.fill_preserve()
    c.set_source_rgb(*INK); c.set_line_width(lw); c.stroke()
    return surface_to_pil(s)


def put_hat(src, hat_w, cx, top, angle, pad_top):
    """Composite a hat centred at cx with its band bottom near `top` (source px), tilted by angle."""
    img = Image.open(src).convert("RGBA")
    out = Image.new("RGBA", (img.width, img.height + pad_top), (0, 0, 0, 0))
    out.alpha_composite(img, (0, pad_top))
    hat = santa_hat(hat_w).rotate(angle, resample=Image.BICUBIC, expand=True)
    out.alpha_composite(hat, (int(cx - hat.width / 2), int(pad_top + top - hat.height * 0.78)))
    return out


def snow_on_letters(img, x_from, x_to):
    """Pile snow on the top edge of the logo's letters (everything right of x_from)."""
    a = img.split()[3].load()
    w, h = img.size
    tops = {}
    for x in range(x_from, min(x_to, w)):
        for y in range(h):
            if a[x, y] > 200:
                tops[x] = y
                break
    s = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
    c = cairo.Context(s)
    rnd = random.Random(7)
    xs = sorted(tops)
    for x in xs[::6]:
        # only on fairly flat tops: compare with neighbours
        left, right = tops.get(x - 12), tops.get(x + 12)
        if left is None or right is None or abs(left - right) > 26:
            continue
        r = rnd.uniform(9, 15)
        c.arc(x, tops[x] + r * 0.35, r, 0, 2 * math.pi)
        c.set_source_rgb(0.97, 0.99, 1.0); c.fill()
    snow = surface_to_pil(s)
    shade = snow.copy().filter(ImageFilter.GaussianBlur(2))
    edge = Image.new("RGBA", (w, h), (0x2B, 0x14, 0x2A, 0))
    edge.putalpha(shade.split()[3].point(lambda v: min(255, v)))
    out = img.copy()
    out.alpha_composite(edge, (0, 3))                     # outline under the snow, like the art
    tint = Image.new("RGBA", (w, h), (205, 228, 255, 0))
    tint.putalpha(snow.split()[3].point(lambda v: v // 3))
    out.alpha_composite(snow)
    out.alpha_composite(tint, (0, 5))                     # blue shade at the bottom of each lump
    return out


def stage(w=1920, h=1080):
    s = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
    c = cairo.Context(s)
    g = cairo.RadialGradient(w / 2, h * 0.42, h * 0.1, w / 2, h * 0.5, h * 0.95)
    g.add_color_stop_rgb(0, 0.04, 0.10, 0.22)
    g.add_color_stop_rgb(0.6, 0.02, 0.05, 0.13)
    g.add_color_stop_rgb(1, 0.01, 0.02, 0.06)
    c.set_source(g); c.paint()
    rnd = random.Random(3)
    for _ in range(260):                                   # stars
        c.arc(rnd.uniform(0, w), rnd.uniform(0, h * 0.7), rnd.uniform(0.6, 1.8), 0, 2 * math.pi)
        c.set_source_rgba(1, 1, 1, rnd.uniform(0.2, 0.8)); c.fill()
    # swooshes framing the stage like the classic one, in holiday colours (an oval, corners only)
    for i, col in enumerate([(0.93, 0.18, 0.24), (0.98, 0.82, 0.35), (0.18, 0.72, 0.42), (0.95, 0.97, 1.0)]):
        k = 1 + i * 0.022
        for a0, a1 in ((math.pi * 0.86, math.pi * 1.22), (math.pi * 1.78, math.pi * 2.14),
                       (math.pi * 0.06, math.pi * 0.3), (math.pi * 0.7, math.pi * 0.94)):
            c.save(); c.translate(w / 2, h / 2); c.scale(w * 0.53 * k, h * 0.6 * k)
            c.new_path(); c.arc(0, 0, 1, a0, a1); c.restore()
            c.set_source_rgba(*col, 0.95); c.set_line_width(16 - i * 2.5); c.stroke()
    img = surface_to_pil(s)
    # soft bokeh lights
    bok = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    bs = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
    bc = cairo.Context(bs)
    for _ in range(60):
        x = rnd.choice([rnd.uniform(0, w * 0.22), rnd.uniform(w * 0.78, w)])
        y = rnd.uniform(h * 0.05, h * 0.75)
        col = rnd.choice([(1, 0.3, 0.3), (1, 0.85, 0.4), (0.4, 1, 0.6), (0.6, 0.85, 1)])
        bc.arc(x, y, rnd.uniform(10, 34), 0, 2 * math.pi)
        bc.set_source_rgba(*col, rnd.uniform(0.12, 0.35)); bc.fill()
    bok = surface_to_pil(bs).filter(ImageFilter.GaussianBlur(6))
    img.alpha_composite(bok)
    # snowy hills + pines at the bottom
    hs = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
    hc = cairo.Context(hs)
    for layer, (base, amp, col) in enumerate([(0.86, 40, (0.55, 0.68, 0.86)), (0.92, 30, (0.86, 0.92, 1.0))]):
        hc.move_to(0, h)
        for x in range(0, w + 40, 40):
            hc.line_to(x, h * base - amp * math.sin(x / w * math.pi * (2 + layer) + layer))
        hc.line_to(w, h); hc.close_path()
        hc.set_source_rgb(*col); hc.fill()
        if layer == 0:                                     # pines on the far hills
            for x in list(range(30, int(w * 0.2), 70)) + list(range(int(w * 0.8), w, 70)):
                y = h * base - amp * math.sin(x / w * math.pi * 2) + 6
                t = rnd.uniform(60, 120)
                for k in range(3):
                    hc.move_to(x, y - t + k * t * 0.25)
                    hc.line_to(x - t * (0.22 + k * 0.08), y - t * 0.35 + k * t * 0.25)
                    hc.line_to(x + t * (0.22 + k * 0.08), y - t * 0.35 + k * t * 0.25)
                    hc.close_path()
                    hc.set_source_rgb(0.05, 0.22, 0.17); hc.fill()
    img.alpha_composite(surface_to_pil(hs))
    return img.convert("RGB")


if __name__ == "__main__":
    put_hat(IMG / "mascot.webp", hat_w=255, cx=338, top=46, angle=-10, pad_top=170).save(HERE / "mascot.webp", quality=90)
    logo = put_hat(IMG / "logo.webp", hat_w=170, cx=255, top=50, angle=-12, pad_top=115)
    snow_on_letters(logo, 470, 1395).save(HERE / "logo.webp", quality=90)
    stage().save(HERE / "stage.jpg", quality=86)
    print("wrote mascot.webp, logo.webp, stage.jpg")
