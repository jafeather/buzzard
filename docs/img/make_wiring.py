"""Generates docs/img/wiring.svg. Run: python3 docs/img/make_wiring.py"""
import math
from pathlib import Path

W, H = 1500, 1080
INK = "#2b142a"
MUTED = "#6b4a6b"
RED5V = "#d63a2a"
TEAL = "#1fa892"
F = "font-family:Nunito,Helvetica,Arial,sans-serif"
o = []


def add(s): o.append(s)


def text(x, y, t, size=16, color=INK, anchor="start", weight=700):
    add(f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" text-anchor="{anchor}" font-weight="{weight}" style="{F}">{t}</text>')


def line(pts, color=INK, w=3):
    add(f'<polyline points="{" ".join(f"{x},{y}" for x, y in pts)}" fill="none" stroke="{color}" '
        f'stroke-width="{w}" stroke-linejoin="round" stroke-linecap="round"/>')


def dot(x, y, c=INK): add(f'<circle cx="{x}" cy="{y}" r="5" fill="{c}"/>')


def res(x, y, label):  # horizontal resistor from x to x+60
    add(f'<rect x="{x}" y="{y-9}" width="60" height="18" rx="3" fill="#fff" stroke="{INK}" stroke-width="2.5"/>')
    text(x + 30, y - 14, label, 13, anchor="middle")


def gnd(x, y):
    add(f'<line x1="{x-12}" y1="{y}" x2="{x+12}" y2="{y}" stroke="{INK}" stroke-width="3"/>'
        f'<line x1="{x-7}" y1="{y+5}" x2="{x+7}" y2="{y+5}" stroke="{INK}" stroke-width="3"/>'
        f'<line x1="{x-3}" y1="{y+10}" x2="{x+3}" y2="{y+10}" stroke="{INK}" stroke-width="3"/>')


def v5(x, y):
    add(f'<polygon points="{x-8},{y+8} {x+8},{y+8} {x},{y-4}" fill="{RED5V}"/>')
    text(x, y - 10, "5V", 13, RED5V, "middle", 900)


def cap_down(x, y, label):
    line([(x, y), (x, y + 14)])
    add(f'<line x1="{x-12}" y1="{y+14}" x2="{x+12}" y2="{y+14}" stroke="{INK}" stroke-width="3"/>'
        f'<line x1="{x-12}" y1="{y+22}" x2="{x+12}" y2="{y+22}" stroke="{INK}" stroke-width="3"/>')
    line([(x, y + 22), (x, y + 32)])
    gnd(x, y + 32)
    text(x + 16, y + 22, label, 12)


def gx12(x, y, label, color):
    add(f'<circle cx="{x}" cy="{y}" r="26" fill="#f3eadf" stroke="{INK}" stroke-width="3"/>'
        f'<circle cx="{x}" cy="{y-10}" r="5" fill="{INK}"/><circle cx="{x}" cy="{y+10}" r="5" fill="{INK}"/>')
    text(x - 14, y - 6, "1", 11, anchor="end")
    text(x - 14, y + 15, "2", 11, anchor="end")
    add(f'<circle cx="{x+62}" cy="{y}" r="17" fill="{color}" stroke="{INK}" stroke-width="3"/>')
    text(x + 62, y + 6, label, 16, INK if label in "YH" else "#fff", "middle", 900)


def pinbox(x, y, label, w=170):
    add(f'<rect x="{x}" y="{y-20}" width="{w}" height="40" rx="8" fill="{INK}"/>')
    text(x + w / 2, y + 6, label, 16, "#fcecc0", "middle", 900)


def section(x, y, w, h, title):
    add(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="16" fill="#fffaf0" stroke="#e2d3b8" stroke-width="2"/>')
    text(x + 18, y + 30, title, 19, INK, weight=900)


add(f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">')
add(f'<rect width="{W}" height="{H}" fill="#fcecc0"/>')
text(40, 52, "Buzzard hub wiring", 32, INK, weight=900)
text(40, 80, "Raspberry Pi 4 · BCM GPIO numbers · physical header pin numbers in [brackets]", 16, MUTED)

# --- Buttons -------------------------------------------------------------------
section(40, 100, 860, 560, "Buttons: 5 GX12 sockets (each remote is a plain 2-wire switch)")
rows = [("H", "Host", 26, 37, "#9e9e9e"), ("R", "Red", 19, 35, "#e53935"), ("G", "Green", 13, 33, "#43a047"),
        ("B", "Blue", 6, 31, "#1e88e5"), ("Y", "Yellow", 5, 29, "#f2c200")]
for i, (k, name, g, pin, c) in enumerate(rows):
    y = 175 + i * 95
    pinbox(70, y, f"GPIO{g} [{pin}]")
    line([(240, y), (400, y)], c, 4)
    dot(400, y)
    cap_down(400, y, "100 nF")
    line([(400, y), (470, y)], c, 4)
    res(470, y, "1 kΩ")
    line([(530, y), (650, y - 10)], c, 4)
    gx12(676, y, k, c)
    line([(690, y + 10), (720, y + 10), (720, y + 30)])
    gnd(720, y + 30)
    text(800, y + 6, name, 15, MUTED)
text(70, 640, "Internal pull-up on each GPIO (set in software). Pressed = pin pulled to GND. "
     "1 kΩ + 100 nF guard against static on long cables.", 13, MUTED)

# --- Ring -----------------------------------------------------------------------
section(930, 100, 530, 560, "Light ring: 16× WS2812 under the lid")
ry = 250
pinbox(950, ry, "GPIO10 [19]", 150)
text(1025, ry + 34, "SPI MOSI", 12, TEAL, "middle", 900)
line([(1100, ry), (1140, ry)], TEAL, 4)
res(1140, ry, "330 Ω")
rx, rr = 1360, 56
line([(1200, ry), (rx - rr, ry)], TEAL, 4)
text(rx - rr - 8, ry - 10, "DIN", 13, INK, "end", 900)
add(f'<circle cx="{rx}" cy="{ry}" r="{rr}" fill="none" stroke="{INK}" stroke-width="14"/>')
cols = ["#e53935", "#43a047", "#1e88e5", "#f2c200"]
for i in range(16):
    a = i / 16 * 2 * math.pi
    add(f'<circle cx="{rx+rr*math.cos(a):.1f}" cy="{ry+rr*math.sin(a):.1f}" r="5.5" fill="{cols[i//4]}"/>')
# ring power: 5V via optional diode, GND
dy = ry + rr + 50
line([(rx - 16, ry + rr + 6), (rx - 16, dy - 14)], RED5V, 3)
add(f'<rect x="{rx-36}" y="{dy-16}" width="40" height="32" rx="6" fill="#fff" stroke="{INK}" stroke-width="2.5" stroke-dasharray="5 4"/>')
# diode pointing up: anode (supply) below, cathode bar toward the ring
add(f'<polygon points="{rx-25},{dy+8} {rx-7},{dy+8} {rx-16},{dy-6}" fill="{INK}"/><line x1="{rx-26}" y1="{dy-7}" x2="{rx-6}" y2="{dy-7}" stroke="{INK}" stroke-width="3"/>')
text(rx - 44, dy + 5, "1N4001", 12, INK, "end", 900)
text(rx - 44, dy + 21, "optional", 11, MUTED, "end")
line([(rx - 16, dy + 16), (rx - 16, dy + 52)], RED5V, 3)
v5(rx - 16, dy + 58)
line([(rx + 20, ry + rr + 6), (rx + 20, dy + 30)])
gnd(rx + 20, dy + 30)
text(950, 470, "Default: direct. 330 Ω near the Pi, short data wire,", 13, INK, weight=900)
text(950, 490, "1000 µF across the ring's 5V and GND, common ground.", 13, MUTED)
text(950, 520, "Flicker or wrong colors?", 13, INK, weight=900)
text(950, 540, "1. Add a 1N4001 in the ring's 5V wire (stripe to ring):", 13, MUTED)
text(950, 558, "   ring runs at ~4.2 V, so 3.3 V data is plenty.", 13, MUTED)
text(950, 580, "2. Still flaky: 74AHCT125 level shifter between the", 13, MUTED)
text(950, 598, "   330 Ω and GPIO10 (see wiring.md), diode removed.", 13, MUTED)

# --- Power ----------------------------------------------------------------------
section(40, 690, 860, 350, "Power: the Pi's own USB-C supply")
add(f'<rect x="70" y="780" width="150" height="80" rx="10" fill="#fff" stroke="{INK}" stroke-width="3"/>')
text(145, 812, "USB-C supply", 15, INK, "middle", 900)
text(145, 834, "5.1 V 3 A", 13, INK, "middle")
line([(220, 820), (330, 820)], INK, 6)
text(275, 808, "USB-C", 12, MUTED, "middle")
add(f'<rect x="330" y="760" width="170" height="200" rx="12" fill="#2f7d46" stroke="{INK}" stroke-width="3"/>')
text(415, 795, "Raspberry Pi 4", 15, "#fff", "middle", 900)
text(415, 815, "USB-C power in", 12, "#e6ffe9", "middle")
for j, (pin, lab, col) in enumerate([("5V [2]", "Ring 5V (via 1N4001 if fitted)", RED5V),
                                      ("GND [6]", "Ring GND", INK),
                                      ("GND [39]", "Socket pin 2s (common ground)", INK)]):
    y = 850 + j * 36
    add(f'<rect x="420" y="{y-13}" width="80" height="26" rx="6" fill="{INK}"/>')
    text(460, y + 5, pin, 13, "#fcecc0", "middle", 900)
    line([(500, y), (580, y)], col, 4)
    text(592, y + 5, lab, 14)
text(70, 990, "Budget: Pi about 1–1.5 A + ring under 0.5 A (brightness capped at about 50% in software) stays inside 3 A.", 13, MUTED)
text(70, 1010, "Use a 5.1 V supply (the official Pi one is ideal): generic 5.0 V chargers can trigger the Pi's under-voltage warning.", 13, MUTED)

# --- Shutdown -----------------------------------------------------------------------
section(930, 690, 530, 350, "Safe shutdown / wake button (front panel)")
pinbox(960, 810, "GPIO3 [5]")
line([(1130, 810), (1220, 810)])
add(f'<circle cx="1225" cy="810" r="5" fill="#fff" stroke="{INK}" stroke-width="2.5"/>'
    f'<circle cx="1290" cy="810" r="5" fill="#fff" stroke="{INK}" stroke-width="2.5"/>'
    f'<line x1="1222" y1="790" x2="1293" y2="790" stroke="{INK}" stroke-width="3"/>'
    f'<line x1="1257" y1="790" x2="1257" y2="772" stroke="{INK}" stroke-width="3"/>')
text(1257, 760, "12 mm momentary", 13, INK, "middle")
line([(1295, 810), (1360, 810), (1360, 830)])
gnd(1360, 830)
text(960, 880, "config.txt: dtoverlay=gpio-shutdown", 14, INK, weight=900)
text(960, 906, "Press while running: clean shutdown (protects the SD card).", 13, MUTED)
text(960, 928, "Press while halted: the Pi boots again.", 13, MUTED)
text(960, 950, "GPIO3 has its own pull-up; leave I2C turned off.", 13, MUTED)
add('</svg>')

Path(__file__).with_name("wiring.svg").write_text("\n".join(o))
