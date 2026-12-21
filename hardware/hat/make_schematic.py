"""Draws schematic.svg/.png for the HAT (same circuit as make_hat.py), and writes bom.csv."""
import csv
import os

import cairosvg

HERE = os.path.dirname(os.path.abspath(__file__))
W, H = 1620, 1640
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
t(40, 46, "Buzzard HAT v0.5 – schematic (all through-hole)", 26, INK, weight=800)
t(40, 72, "Raspberry Pi 4 add-on: 8 button inputs (controller + remotes), power button, LED ring driver, CPU fan, battery input, NFC reader, spare pins. Concept, not built or tested. "
          "Same circuit as buzzard-hat.kicad_pcb (made by make_hat.py).", 14, MUTED)

# --- J1: the Pi header (left), joined to the rest by net names --------------------------------
hx, hy = 60, 150
pins = [("2, 4", "5V", "+5V", RED), ("37", "GPIO26", "GPIO_A", BLUE), ("36", "GPIO16", "GPIO_CB", BLUE),
        ("38", "GPIO20", "GPIO_CC", BLUE), ("40", "GPIO21", "GPIO_CD", BLUE), ("35", "GPIO19", "GPIO_R", BLUE),
        ("33", "GPIO13", "GPIO_G", BLUE), ("31", "GPIO6", "GPIO_B", BLUE), ("29", "GPIO5", "GPIO_Y", BLUE),
        ("5", "GPIO3 (SCL)", "PWR_BTN", BLUE), ("19", "GPIO10 (MOSI)", "RING_IN", BLUE),
        ("12", "GPIO18", "FAN_PWM", BLUE),
        ("15", "GPIO22", "SDA6", BLUE), ("16", "GPIO23", "SCL6", BLUE),
        ("8", "GPIO14 (TXD)", "UART_TXD", BLUE), ("10", "GPIO15 (RXD)", "UART_RXD", BLUE),
        ("7", "GPIO4", "SPARE_4", BLUE), ("11", "GPIO17", "SPARE_17", BLUE), ("32", "GPIO12", "SPARE_12", BLUE),
        ("17", "3.3V", "+3V3", RED),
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
bx, by0, step = 510, 150, 70
t(bx - 20, 118, "Button inputs ×8   (Pi internal pull-ups on; pressed = low)", 16, INK, weight=700)
CHANNELS = [("A", "GPIO_A"), ("B", "GPIO_CB"), ("C", "GPIO_CC"), ("D", "GPIO_CD"),
            ("R", "GPIO_R"), ("G", "GPIO_G"), ("B", "GPIO_B"), ("Y", "GPIO_Y")]
REFS = [(1, 1), (11, 9), (12, 10), (13, 11), (2, 2), (3, 3), (4, 4), (5, 5)]    # (R, C) per channel
jy = by0 + 4                                       # controller connector J2, pins 1-4 = A-D
jys = conn(bx + 218, jy, "J2", "controller A B C D", [(1, "A"), (2, "B"), (3, "C"), (4, "D"), (5, "GND")])
ln((bx + 200, jys[4]), (bx + 194, jys[4]), (bx + 194, jys[4] + 8)); gnd(bx + 194, jys[4] + 8)
t(bx + 420, jys[1] + 5, "→ GX12-5 → controller", 13, MUTED)
for i, (key, net) in enumerate(CHANNELS):
    y = by0 + i * step
    rn, cn = REFS[i]
    label(bx - 20, y + 5, net, BLUE, "end")
    ln((bx - 14, y), (bx + 80, y)); dot(bx + 40, y)
    cap(bx + 40, y, f"C{cn}", "100n")
    res(bx + 80, y, f"R{rn}", "1k")
    if i < 4:                                      # jog to the controller connector's pin
        xj = bx + 146 + 10 * i
        ln((bx + 140, y), (xj, y), (xj, jys[i]), (bx + 200, jys[i]))
    else:
        ln((bx + 140, y), (bx + 200, y))
        ys = conn(bx + 218, y - 20, f"J{i - 1}", f"button {key}", [(1, "SIG"), (2, "GND")])
        ln((bx + 200, ys[1]), (bx + 186, ys[1]), (bx + 186, ys[1] + 8)); gnd(bx + 186, ys[1] + 8)
        t(bx + 420, y + 5, f"→ GX12-2 {key} → remote", 13, MUTED)
t(bx - 20, by0 + 8 * step - 6, "1k + 100 nF filter and protect each long cable; software debounces too.", 12, MUTED)

# --- power button ------------------------------------------------------------------------------------
y = by0 + 8 * step + 70
t(bx - 20, y - 34, "Power button", 16, INK, weight=700)
label(bx - 20, y + 5, "PWR_BTN", BLUE, "end")
ln((bx - 14, y), (bx + 200, y))
ys = conn(bx + 218, y - 20, "J7", "shutdown / wake", [(1, "SW"), (2, "GND")])
ln((bx + 200, ys[1]), (bx + 186, ys[1]), (bx + 186, ys[1] + 8)); gnd(bx + 186, ys[1] + 8)
t(bx - 20, y + 62, "J7 → front 16 mm button. No series resistor here: GPIO3 has a 1.8k pull-up, so a press must short it firmly.", 12, MUTED)

# --- LED ring driver ----------------------------------------------------------------------------------
rx, y = 1140, 380
t(rx - 60, 118, "LED ring (16× WS2812 in the lid)", 16, INK, weight=700)
label(rx - 66, y + 5, "RING_IN", BLUE, "end")
ln((rx - 60, y), (rx, y))
o.append(f'<polygon points="{rx},{y-30} {rx},{y+30} {rx+60},{y}" fill="white" stroke="{INK}" stroke-width="2"/>')
t(rx + 30, y + 74, "U1 74AHCT125N (gate 1 of 4)", 13, INK, "middle", 700)
t(rx + 5, y + 4, "A", 10, MUTED); t(rx + 40, y - 8, "Y", 10, MUTED)
ln((rx + 20, y + 22), (rx + 20, y + 44)); gnd(rx + 20, y + 44); t(rx - 50, y + 40, "OE̅, GND", 11, MUTED)
t(rx + 30, y + 92, "lifts 3.3 V logic to 5 V for the LEDs; spare gates: OE̅ to 5 V, inputs to GND", 12, MUTED, "middle")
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
t(rx + 42, fy - 16, "F1 PTC 0.7 A", 12, INK, "middle", 700)
ln((rx + 64, fy), (rx + 170, fy), (rx + 170, ys[0]), (rx + 200, ys[0]))
dot(rx + 120, fy); cap(rx + 120, fy, "C7", "470µ", polar=True)
t(rx + 176, fy - 8, "+5V_RING", 13, RED, weight=700)

# --- fan switch ---------------------------------------------------------------------------------
t(1060, 560, "CPU fan (30 mm, 5 V)", 16, INK, weight=700)
gy = 780                                  # gate line
label(1054, gy + 5, "FAN_PWM", BLUE, "end")
res(1060, gy, "R7", "330")
ln((1120, gy), (1180, gy)); dot(1140, gy)
res(1140, gy, "R8", "10k", vertical=True); gnd(1140, gy + 60)
o.append(f'<rect x="1180" y="{gy-30}" width="64" height="60" rx="6" fill="white" stroke="{INK}" stroke-width="2"/>')
t(1212, gy - 2, "Q1", 13, INK, "middle", 700); t(1212, gy + 14, "PN2222A", 11, MUTED, "middle")
t(1184, gy + 4, "B", 10, MUTED); t(1216, gy - 20, "C", 10, MUTED); t(1216, gy + 27, "E", 10, MUTED)
ln((1212, gy + 30), (1212, gy + 56)); gnd(1212, gy + 56)
low = gy - 70                             # fan's low side
ln((1212, gy - 30), (1212, low), (1420, low))
t(1260, low - 8, "FAN−", 11, MUTED)
ys = conn(1438, low - 100, "J9", "fan", [(1, "+5V"), (2, "−")])
ln((1420, low), (1420, ys[1]))
ln((1420, ys[0]), (1340, ys[0])); label(1300, ys[0] + 5, "+5V", RED, "end"); ln((1306, ys[0]), (1340, ys[0]))
# D1: anode on the fan's low side, cathode on +5V
dx = 1370
o.append(f'<polygon points="{dx-8},{low-16} {dx+8},{low-16} {dx},{low-30}" fill="white" stroke="{INK}" stroke-width="2"/>')
ln((dx - 10, low - 31), (dx + 10, low - 31), w=3)
ln((dx, low), (dx, low - 16)); ln((dx, low - 31), (dx, ys[0])); dot(dx, low); dot(dx, ys[0])
t(dx - 12, low - 20, "D1 1N5819", 11, INK, "end", 700)
# JP1 to ground = always on
jx = 1290
dot(jx, low); ln((jx, low), (jx, low + 18))
ln((jx - 8, low + 18), (jx + 8, low + 18), w=3); ln((jx - 8, low + 24), (jx + 8, low + 24), w=3)
ln((jx, low + 24), (jx, low + 40)); gnd(jx, low + 40)
t(jx + 12, low + 26, "JP1: jumper cap = always on", 11, MUTED)
t(1060, gy + 100, "Off at boot (R8 holds the base low). C8 10 µF on +5V next to J9.", 12, MUTED)
t(1060, gy + 118, "Pi OS: dtoverlay=gpio-fan,gpiopin=18,temp=60000  (on above 60 °C)", 12, MUTED)

# --- battery input ------------------------------------------------------------------------------
bx2, y = 480, 990
t(bx2 - 20, y - 40, "Battery input (UPS board beside the Pi, e.g. Waveshare UPS HAT (E))", 16, INK, weight=700)
ys = conn(bx2 + 218, y - 20, "J10", "XT30, 5 V in", [(2, "+5V"), (1, "GND")])
ln((bx2 + 200, ys[0]), (bx2 - 14, ys[0])); label(bx2 - 20, ys[0] + 5, "+5V", RED, "end")
ln((bx2 + 200, ys[1]), (bx2 + 186, ys[1]), (bx2 + 186, ys[1] + 8)); gnd(bx2 + 186, ys[1] + 8)
t(bx2 + 420, ys[0] + 5, "→ UPS 5 V out (pogo / header pads)", 13, MUTED)
t(bx2 + 420, ys[0] + 22, "1.2–1.5 mm trunk to header pins 2 + 4", 12, MUTED)
iy = y + 110
ys = conn(bx2 + 218, iy - 20, "J11", "battery monitor I2C", [(1, "GND"), (2, "SDA"), (3, "SCL")])
ln((bx2 + 200, ys[0]), (bx2 + 170, ys[0]), (bx2 + 170, ys[0] + 6)); gnd(bx2 + 170, ys[0] + 6)
for k, (net, ref) in enumerate((("SDA6", "R9"), ("SCL6", "R10"))):
    py = ys[1 + k]
    xk = bx2 + 60 + 70 * k
    ln((bx2 - 14, py), (bx2 + 200, py)); label(bx2 - 20, py + 5, net, BLUE, "end"); dot(xk, py)
    ln((xk, py), (xk, iy - 34))
    o.append(f'<rect x="{xk-8}" y="{iy-66}" width="16" height="30" fill="white" stroke="{INK}" stroke-width="2"/>')
    t(xk + 12, iy - 50, f"{ref} 4.7k", 12, INK, weight=700)
    ln((xk, iy - 66), (xk, iy - 80))
ln((bx2 + 60, iy - 80), (bx2 + 130, iy - 80)); label(bx2 + 136, iy - 75, "+3V3", RED)
t(bx2 + 420, ys[1] + 5, "→ UPS I2C (0x2D)", 13, MUTED)
t(bx2 + 420, ys[1] + 22, "dtoverlay=i2c6,pins_22_23  (I2C1 is out: GPIO3 = power button)", 12, MUTED)

# --- optional NFC reader -------------------------------------------------------------------------
nx, ny0 = 1330, 990
t(nx - 60, 950, "NFC reader (optional, PN532 on UART)", 16, INK, weight=700)
ys = conn(nx, ny0 - 20, "J12", "1×4 pin header", [(1, "GND"), (2, "3V3"), (3, "TX"), (4, "RX")])
ln((nx - 18, ys[0]), (nx - 70, ys[0])); gnd(nx - 70, ys[0])
for k, (net, col) in enumerate((("+3V3", RED), ("UART_RXD", BLUE), ("UART_TXD", BLUE))):
    ln((nx - 18, ys[1 + k]), (nx - 40, ys[1 + k])); label(nx - 46, ys[1 + k] + 5, net, col, "end")
for k, line in enumerate(("Same order as the module's 4-pin header,", "so a straight 4-wire lead fits.",
                          "TX/RX are the module's pins (its TX → Pi RXD).", "Module switches: HSU (both off).",
                          "enable_uart=1, dtoverlay=miniuart-bt", "→ /dev/ttyAMA0 at 115200")):
    t(nx - 60, ys[3] + 36 + 17 * k, line, 12, MUTED)

# --- spare pins ----------------------------------------------------------------------------------
sx, sy0 = 760, 1250
t(sx - 60, sy0 - 40, "Spare pins (J13, 2×3)", 16, INK, weight=700)
ys = conn(sx, sy0 - 20, "J13", "for later add-ons", [(1, "5V"), (2, "3V3"), (3, "GND"), (4, "GPIO4"), (5, "GPIO12"), (6, "GPIO17")])
for k, (net, col) in enumerate((("+5V", RED), ("+3V3", RED))):
    ln((sx - 18, ys[k]), (sx - 40, ys[k])); label(sx - 46, ys[k] + 5, net, col, "end")
ln((sx - 18, ys[2]), (sx - 70, ys[2])); gnd(sx - 70, ys[2])
for k, net in enumerate(("SPARE_4", "SPARE_12", "SPARE_17")):
    ln((sx - 18, ys[3 + k]), (sx - 40, ys[3 + k])); label(sx - 46, ys[3 + k] + 5, net, BLUE, "end")
t(sx - 60, ys[5] + 36, "Buzzer (GPIO12 PWM), LEDs, 1-Wire sensor (GPIO4).", 12, MUTED)

# --- notes ----------------------------------------------------------------------------------------
ny = 1450
t(40, ny, "Notes", 16, INK, weight=700)
notes = [
    "• Power: from the Pi's USB-C supply, or from a UPS board into J10. On battery, never also plug in the Pi's USB-C: the two supplies would fight.",
    "• F1 protects the Pi's 5 V rail if the ring cable shorts; app caps ring brightness at ~50 % (~0.45 A). A 30 mm fan adds ~0.1–0.2 A.",
    "• Ring data: the 74AHCT125 lifts GPIO10's 3.3 V signal to 5 V (the 'fallback 2' level shifter in docs/wiring.md, built in). R6 damps the cable; C7 is the ring's bulk cap.",
    "• Not a certified HAT: no ID EEPROM (pins 27/28 unused). Pin 17 (3.3 V) feeds the I2C pull-ups and the optional NFC reader (~0.15 A).",
    "• Connectors: button sockets J2–J6 are JST-PH (2.0 mm, to fit five down the edge); the rest JST-XH (2.5 mm). Wires can also be soldered into the holes.",
    "• Fan: GPIO18 (pin 12) switches a 30 mm 5 V fan through Q1; a 27 mm hole under it lets the air reach the CPU.",
    "• Everything is through-hole. J2 (controller, 5 pin) and J3–J6 (remotes) are side-entry on the board's left edge. A stays on the old host pin (GPIO26).",
]
for i, n in enumerate(notes):
    t(40, ny + 28 + 22 * i, n, 13, INK)
o.append("</svg>")
svg = "\n".join(o)
open(os.path.join(HERE, "schematic.svg"), "w").write(svg)
cairosvg.svg2png(bytestring=svg.encode(), write_to=os.path.join(HERE, "schematic.png"), output_width=W)

BOM = [
    ("J1", 1, "2×20 female socket, 2.54 mm, 8.5 mm tall", "Connector_PinSocket_2.54mm:PinSocket_2x20_P2.54mm_Vertical", "Underside; plugs onto the Pi"),
    ("J2", 1, "JST-PH 5-pin side entry (S5B-PH-K)", "Connector_JST:JST_PH_S5B-PH-K_1x05_P2.00mm_Horizontal", "Controller A B C D + GND, left edge"),
    ("J3–J6", 4, "JST-PH 2-pin side entry (S2B-PH-K)", "Connector_JST:JST_PH_S2B-PH-K_1x02_P2.00mm_Horizontal", "Remotes R G B Y, left edge"),
    ("J7", 1, "JST-XH 2-pin top entry (B2B-XH-A)", "Connector_JST:JST_XH_B2B-XH-A_1x02_P2.50mm_Vertical", "Power button"),
    ("J8", 1, "JST-XH 3-pin top entry (B3B-XH-A)", "Connector_JST:JST_XH_B3B-XH-A_1x03_P2.50mm_Vertical", "LED ring"),
    ("J10", 1, "XT30 PCB male, vertical (AMASS XT30UPB-M)", "Connector_AMASS:AMASS_XT30UPB-M_1x02_P5.0mm_Vertical", "5 V in from the UPS board; keyed, 15 A+"),
    ("J11", 1, "JST-XH 3-pin top entry (B3B-XH-A)", "Connector_JST:JST_XH_B3B-XH-A_1x03_P2.50mm_Vertical", "Battery monitor I2C (GND, SDA, SCL)"),
    ("J13", 1, "2×3 pin header 2.54 mm, straight", "Connector_PinHeader_2.54mm:PinHeader_2x03_P2.54mm_Vertical", "Spare pins: 5V, 3V3, GND, GPIO4, GPIO12, GPIO17; fit only if used"),
    ("J12", 1, "1×4 pin header 2.54 mm, straight", "buzzard:PinHeader_1x04_P2.54mm_NoPin1Mark", "Optional PN532 NFC reader (GND, 3V3, TX, RX); fit only if used"),
    ("J9, JP1", 2, "1×2 pin header 2.54 mm (+ 1 jumper cap for JP1)", "Connector_PinHeader_2.54mm:PinHeader_1x02_P2.54mm_Vertical", "Fan plug; fan always-on jumper"),
    ("R1–R5, R11–R13", 8, "1 kΩ ¼ W", "Resistor_THT:R_Axial_DIN0207 (standing, 2.54 mm)", "Button series"),
    ("R6", 1, "330 Ω ¼ W", "Resistor_THT:R_Axial_DIN0207 (standing, 2.54 mm)", "Ring data"),
    ("R7", 1, "330 Ω ¼ W", "Resistor_THT:R_Axial_DIN0207 (standing, 2.54 mm)", "Fan transistor base"),
    ("R9, R10", 2, "4.7 kΩ ¼ W", "Resistor_THT:R_Axial_DIN0207 (standing, 2.54 mm)", "I2C6 pull-ups to 3.3 V"),
    ("R8", 1, "10 kΩ ¼ W", "Resistor_THT:R_Axial_DIN0207 (standing, 2.54 mm)", "Base pull-down (fan off at boot)"),
    ("C1–C6, C9–C11", 9, "100 nF ceramic, 2.5 mm lead spacing", "Capacitor_THT:C_Disc_D3.0mm_W1.6mm_P2.50mm", "Button filters + U1 decoupling"),
    ("C7", 1, "470 µF 6.3 V+ electrolytic, 8 mm dia, 3.5 mm spacing", "Capacitor_THT:CP_Radial_D8.0mm_P3.50mm", "Ring bulk cap"),
    ("C8", 1, "10 µF 10 V+ electrolytic, 5 mm dia, 2 mm spacing", "Capacitor_THT:CP_Radial_D5.0mm_P2.00mm", "Fan supply"),
    ("U1", 1, "74AHCT125N (DIP-14) + 14-pin socket", "Package_DIP:DIP-14_W7.62mm_Socket", "3.3→5 V buffer for the ring"),
    ("Q1", 1, "PN2222A NPN (TO-92, pins E-B-C; bend the middle leg back 1.27 mm)", "Package_TO_SOT_THT:TO-92", "Fan switch"),
    ("D1", 1, "1N5819 Schottky (DO-41), standing", "Diode_THT:D_DO-41_SOD81_P2.54mm_Vertical_AnodeUp", "Fan flyback"),
    ("F1", 1, "PTC resettable fuse, radial: Bourns MF-RHT070 (0.7 A hold); MF-RHT100 (1.0 A) fits if the measured ring current is near 0.45 A", "Fuse:Fuse_Bourns_MF-RHT070 (MF-RHT100 has the same pads, body 1.4 mm wider to the left)", "Ring 5 V"),
    ("FAN1", 1, "30 × 30 mm 5 V fan, 7 or 10 mm thick (3007 / 3010), ≤ 0.2 A", "buzzard:Fan_30mm_Mount_CPU", "Mounted on top, label side up, blowing down"),
    ("–", 4, "M3 × 12 (3007) or × 16 (3010) screws + nuts, or M2.5", "–", "Fan mounting, 24 mm hole square"),
    ("–", 4, "M2.5 × 11 mm standoffs (Pi ↔ HAT) + M2.5 screws", "–", "With a standard 8.5 mm socket"),
    ("–", "1 set", "JST-PH 2-pin and 5-pin housings + crimps (or pre-crimped PH leads)", "–", "Cable side, buttons"),
    ("–", "1 set", "JST-XH 2-pin and 3-pin housings + crimps", "–", "Cable side, power button, ring, I2C"),
    ("–", 1, "4-wire female–female Dupont lead, ~20 cm", "–", "J12 → PN532 module (NFC build only)"),
    ("–", 1, "XT30 female pigtail, 16–18 AWG, ~15 cm", "–", "UPS 5 V out → J10 (battery build only)"),
]
with open(os.path.join(HERE, "bom.csv"), "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["Ref", "Qty", "Part", "Footprint", "Notes"])
    w.writerows(BOM)
print("wrote schematic.svg, schematic.png, bom.csv")
