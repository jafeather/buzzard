"""Draws schematic.svg/.png for the HAT (same circuit as make_hat.py), and writes bom.csv."""
import csv
import os

import cairosvg

HERE = os.path.dirname(os.path.abspath(__file__))
W, H = 1620, 1000
INK, MUTED, RED, BLUE, PURPLE = "#1d1a22", "#6b6470", "#c62828", "#1565c0", "#5b2a86"
F = "font-family:Helvetica,Arial,sans-serif"
o = []


def t(x, y, s, size=14, color=INK, anchor="start", weight=400):
    o.append(f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" text-anchor="{anchor}" font-weight="{weight}" style="{F}">{s}</text>')


def ln(*pts, c=INK, w=2):
    d = " ".join(f"{x},{y}" for x, y in pts)
    o.append(f'<polyline points="{d}" fill="none" stroke="{c}" stroke-width="{w}" stroke-linejoin="round"/>')


def dot(x, y):
    o.append(f'<circle cx="{x}" cy="{y}" r="4" fill="{INK}"/>')


def res(x, y, label, value, vertical=False):
    """IEC resistor between (x,y) and (x+60,y) or (x,y+60)."""
    if vertical:
        ln((x, y), (x, y + 15)); ln((x, y + 45), (x, y + 60))
        o.append(f'<rect x="{x-8}" y="{y+15}" width="16" height="30" fill="white" stroke="{INK}" stroke-width="2"/>')
        t(x + 14, y + 28, label, 12, MUTED); t(x + 14, y + 43, value, 13, INK, weight=700)
    else:
        ln((x, y), (x + 15, y)); ln((x + 45, y), (x + 60, y))
        o.append(f'<rect x="{x+15}" y="{y-8}" width="30" height="16" fill="white" stroke="{INK}" stroke-width="2"/>')
        t(x + 30, y - 14, f"{label} {value}", 12, INK, "middle", 700)


def cap(x, y, label, value, polar=False):
    """Capacitor from (x,y) down to ground symbol."""
    ln((x, y), (x, y + 18))
    ln((x - 14, y + 18), (x + 14, y + 18), w=3)
    if polar:
        o.append(f'<path d="M{x-14},{y+30} Q{x},{y+22} {x+14},{y+30}" fill="none" stroke="{INK}" stroke-width="3"/>')
        t(x - 22, y + 16, "+", 13)
    else:
        ln((x - 14, y + 26), (x + 14, y + 26), w=3)
    ln((x, y + 26 + (2 if polar else 0)), (x, y + 44))
    gnd(x, y + 44)
    t(x + 18, y + 18, label, 12, MUTED); t(x + 18, y + 33, value, 13, INK, weight=700)


def gnd(x, y):
    ln((x - 12, y), (x + 12, y)); ln((x - 7, y + 5), (x + 7, y + 5)); ln((x - 3, y + 10), (x + 3, y + 10))


def conn(x, y, ref, title, pins):
    """Connector box; pins = [(num, name)], pin stubs on the left, returns pin y coords."""
    h = 26 * len(pins) + 14
    o.append(f'<rect x="{x}" y="{y}" width="92" height="{h}" rx="6" fill="#f6f1fb" stroke="{PURPLE}" stroke-width="2"/>')
    t(x + 104, y + 20, ref, 13, PURPLE, "start", 700); t(x + 104, y + 36, title, 12, MUTED, "start")
    ys = []
    for i, (num, name) in enumerate(pins):
        py = y + 20 + 26 * i
        ln((x - 18, py), (x, py))
        t(x + 8, py + 5, f"{num}", 12, MUTED); t(x + 26, py + 5, name, 13, INK, weight=700)
        ys.append(py)
    return ys


def label(x, y, s, color=BLUE, anchor="start"):
    t(x, y - 6, s, 13, color, anchor, 700)


o.append(f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">')
o.append(f'<rect width="{W}" height="{H}" fill="white"/>')
t(40, 46, "Buzzard HAT v0.1 – schematic", 26, INK, weight=800)
t(40, 72, "Raspberry Pi 4 add-on: 5 button inputs, power button, LED ring driver. Concept, not built or tested. "
          "Same circuit as buzzard-hat.kicad_pcb (made by make_hat.py).", 14, MUTED)

# --- J1: the Pi header (left), joined to the rest by net names --------------------------------
hx, hy = 60, 150
pins = [("2, 4", "5V", "+5V", RED), ("37", "GPIO26", "GPIO_H", BLUE), ("29", "GPIO5", "GPIO_R", BLUE),
        ("31", "GPIO6", "GPIO_G", BLUE), ("33", "GPIO13", "GPIO_B", BLUE), ("35", "GPIO19", "GPIO_Y", BLUE),
        ("5", "GPIO3 (SCL)", "PWR_BTN", BLUE), ("19", "GPIO10 (MOSI)", "RING_IN", BLUE),
        ("6 9 14 20 25 30 34 39", "GND", None, INK)]
o.append(f'<rect x="{hx}" y="{hy}" width="230" height="{len(pins)*52+16}" rx="8" fill="#eef4fb" stroke="{BLUE}" stroke-width="2"/>')
t(hx + 115, hy - 24, "J1 – Raspberry Pi 40-pin header", 14, BLUE, "middle", 700)
t(hx + 115, hy - 8, "2×20 socket on the HAT's underside", 12, MUTED, "middle")
for i, (num, name, net, col) in enumerate(pins):
    py = hy + 38 + 52 * i
    t(hx + 12, py - 6, f"pin {num}", 11, MUTED); t(hx + 12, py + 11, name, 14, INK, weight=700)
    ln((hx + 230, py), (hx + 270, py))
    if net:
        label(hx + 276, py + 5, net, col)
    else:
        gnd(hx + 270, py)

# --- button channels (one row each) ----------------------------------------------------------------
bx, by0, step = 480, 150, 92
t(bx - 20, 118, "Button inputs ×5   (Pi internal pull-ups on; pressed = low)", 16, INK, weight=700)
for i, (key, gp) in enumerate([("H", "GPIO26"), ("R", "GPIO5"), ("G", "GPIO6"), ("B", "GPIO13"), ("Y", "GPIO19")]):
    y = by0 + i * step
    label(bx - 20, y + 5, f"GPIO_{key}", BLUE, "end")
    ln((bx - 14, y), (bx + 80, y)); dot(bx + 40, y)
    cap(bx + 40, y, f"C{i+1}", "100n")
    res(bx + 80, y, f"R{i+1}", "1k")
    ln((bx + 140, y), (bx + 200, y))
    ys = conn(bx + 218, y - 20, f"J{i+2}", f"button {key}", [(1, "SIG"), (2, "GND")])
    ln((bx + 200, ys[1]), (bx + 186, ys[1]), (bx + 186, ys[1] + 8)); gnd(bx + 186, ys[1] + 8)
    t(bx + 420, y + 5, f"→ GX12 {key} → remote", 13, MUTED)
t(bx - 20, by0 + 5 * step - 6, "1k + 100 nF filter and protect each long remote cable; software debounces too.", 12, MUTED)

# --- power button ------------------------------------------------------------------------------------
y = by0 + 5 * step + 50
t(bx - 20, y - 34, "Power button", 16, INK, weight=700)
label(bx - 20, y + 5, "PWR_BTN", BLUE, "end")
ln((bx - 14, y), (bx + 200, y))
ys = conn(bx + 218, y - 20, "J7", "power button", [(1, "SW"), (2, "GND")])
ln((bx + 200, ys[1]), (bx + 186, ys[1]), (bx + 186, ys[1] + 8)); gnd(bx + 186, ys[1] + 8)
t(bx + 420, y + 5, "→ front 16 mm button", 13, MUTED)
t(bx + 420, y + 22, "(shutdown / wake)", 12, MUTED)
t(bx - 20, y + 62, "No series resistor here: GPIO3 has a 1.8k pull-up, so a press must short it firmly.", 12, MUTED)

# --- LED ring driver ----------------------------------------------------------------------------------
rx, y = 1140, 380
t(rx - 60, 118, "LED ring (16× WS2812 in the lid)", 16, INK, weight=700)
label(rx - 66, y + 5, "RING_IN", BLUE, "end")
ln((rx - 60, y), (rx, y))
o.append(f'<polygon points="{rx},{y-30} {rx},{y+30} {rx+60},{y}" fill="white" stroke="{INK}" stroke-width="2"/>')
t(rx + 30, y + 74, "U1 74AHCT1G125", 13, INK, "middle", 700)
t(rx + 5, y + 4, "A", 10, MUTED); t(rx + 40, y - 8, "Y", 10, MUTED)
ln((rx + 20, y + 22), (rx + 20, y + 44)); gnd(rx + 20, y + 44); t(rx - 50, y + 40, "OE̅, GND", 11, MUTED)
t(rx + 30, y + 92, "lifts 3.3 V logic to 5 V for the LEDs", 12, MUTED, "middle")
ln((rx + 30, y - 15), (rx + 30, y - 90), (rx - 60, y - 90)); label(rx - 66, y - 85, "+5V", RED, "end")
dot(rx - 20, y - 90); cap(rx - 20, y - 90, "C6", "100n")
t(rx + 36, y - 60, "VCC", 11, MUTED)
res(rx + 60, y, "R6", "330")
ln((rx + 120, y), (rx + 200, y))
ys = conn(rx + 218, y - 46, "J8", "LED ring", [(1, "5V"), (2, "DIN"), (3, "GND")])
ln((rx + 200, y), (rx + 200, ys[1]))
ln((rx + 200, ys[2]), (rx + 186, ys[2]), (rx + 186, ys[2] + 26)); gnd(rx + 186, ys[2] + 26)
fy = 220
label(rx - 66, fy + 5, "+5V", RED, "end")
ln((rx - 60, fy), (rx + 20, fy))
o.append(f'<rect x="{rx+20}" y="{fy-8}" width="44" height="16" rx="8" fill="white" stroke="{INK}" stroke-width="2"/>')
t(rx + 42, fy - 16, "F1 PTC 0.75 A", 12, INK, "middle", 700)
ln((rx + 64, fy), (rx + 170, fy), (rx + 170, ys[0]), (rx + 200, ys[0]))
dot(rx + 120, fy); cap(rx + 120, fy, "C7", "470µ", polar=True)
t(rx + 176, fy - 8, "+5V_RING", 13, RED, weight=700)

# --- notes ----------------------------------------------------------------------------------------
ny = 840
t(40, ny, "Notes", 16, INK, weight=700)
notes = [
    "• Power: everything runs from the Pi's own 5 V (USB-C supply). F1 protects the Pi's 5 V rail if the ring cable shorts; app caps ring brightness at ~50 % (~0.45 A).",
    "• Ring data: the 74AHCT1G125 lifts GPIO10's 3.3 V signal to 5 V (the 'fallback 2' level shifter in docs/wiring.md, built in). R6 damps the cable; C7 is the ring's bulk cap.",
    "• Not a certified HAT: no ID EEPROM (pins 27/28 unused). Header pins 1/17 (3.3 V) unused.",
    "• Connectors: JST-XH (2.5 mm). Wires from the panel sockets can also be soldered straight into the holes.",
]
for i, n in enumerate(notes):
    t(40, ny + 28 + 22 * i, n, 13, INK)
o.append("</svg>")
svg = "\n".join(o)
open(os.path.join(HERE, "schematic.svg"), "w").write(svg)
cairosvg.svg2png(bytestring=svg.encode(), write_to=os.path.join(HERE, "schematic.png"), output_width=W)

BOM = [
    ("J1", 1, "2×20 female socket, 2.54 mm, 8.5 mm tall (stacking or standard)", "Connector_PinSocket_2.54mm:PinSocket_2x20_P2.54mm_Vertical", "Underside; plugs onto the Pi"),
    ("J2–J7", 6, "JST-XH 2-pin vertical header (B2B-XH-A)", "Connector_JST:JST_XH_B2B-XH-A_1x02_P2.50mm_Vertical", "Buttons H R G B Y + power button; or solder wires"),
    ("J8", 1, "JST-XH 3-pin vertical header (B3B-XH-A)", "Connector_JST:JST_XH_B3B-XH-A_1x03_P2.50mm_Vertical", "LED ring"),
    ("R1–R5", 5, "1 kΩ 0805", "Resistor_SMD:R_0805_2012Metric (hand-solder pads)", "Button series"),
    ("R6", 1, "330 Ω 0805", "Resistor_SMD:R_0805_2012Metric (hand-solder pads)", "Ring data"),
    ("C1–C6", 6, "100 nF 0805 X7R", "Capacitor_SMD:C_0805_2012Metric (hand-solder pads)", "Button filters + U1 decoupling"),
    ("C7", 1, "470 µF 6.3 V+ electrolytic, 8 mm dia, 3.5 mm pitch", "Capacitor_THT:CP_Radial_D8.0mm_P3.50mm", "Ring bulk cap"),
    ("U1", 1, "74AHCT1G125 (SOT-23-5), e.g. SN74AHCT1G125DBVR", "Package_TO_SOT_SMD:SOT-23-5", "3.3→5 V buffer"),
    ("F1", 1, "PTC resettable fuse 1206, 0.75 A hold, e.g. Bourns MF-NSMF075", "Fuse:Fuse_1206_3216Metric", "Ring 5 V"),
    ("–", 4, "M2.5 × 11 mm standoffs (Pi ↔ HAT) + M2.5 screws", "–", "With a standard 8.5 mm socket"),
    ("–", "1 set", "JST-XH 2-pin and 3-pin housings + crimps", "–", "Cable side"),
]
with open(os.path.join(HERE, "bom.csv"), "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["Ref", "Qty", "Part", "Footprint", "Notes"])
    w.writerows(BOM)
print("wrote schematic.svg, schematic.png, bom.csv")
