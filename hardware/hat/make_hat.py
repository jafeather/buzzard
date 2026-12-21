"""Builds the Buzzard HAT PCB with KiCad's Python API (KiCad 7+), autoroutes it with Freerouting,
pours ground on both layers, runs DRC and exports Gerbers.

    python3 make_hat.py place       # build/buzzard-hat-unrouted.kicad_pcb + build/buzzard-hat.dsn
    java -jar freerouting-1.9.0.jar -de build/buzzard-hat.dsn -do build/buzzard-hat.ses -mp 40
    KICAD7_FOOTPRINT_DIR=/usr/share/kicad/footprints python3 make_hat.py finish
                                    # buzzard-hat.kicad_pcb: routes, ground pours, drc-report.txt

Board: 65 x 56.5 mm, the Raspberry Pi HAT outline and mounting holes, with a 30 mm fan over the CPU and an
input for 5 V from a UPS / battery board mounted beside the Pi (XT30 + I2C). Coordinates below are mm
from the top-left corner, top view, 40-pin header along the top edge (the Pi's GPIO edge).
"""
from __future__ import annotations

import os
import re
import sys

import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
PCB = os.path.join(HERE, "buzzard-hat.kicad_pcb")
UNROUTED = os.path.join(HERE, "build", "buzzard-hat-unrouted.kicad_pcb")
DSN = os.path.join(HERE, "build", "buzzard-hat.dsn")
SES = os.path.join(HERE, "build", "buzzard-hat.ses")
FP = "/usr/share/kicad/footprints"

VERSION = "v0.5"
W, H, R = 65.0, 56.5, 3.0
HOLES = [(3.5, 3.5), (61.5, 3.5), (3.5, 52.5), (61.5, 52.5)]
HDR_X0, HDR_Y = 8.37, 3.5          # pin 1 column; header centreline (same line as the holes)

# Raspberry Pi 40-pin header: pin -> net (unused pins left unconnected)
PI_PINS = {2: "+5V", 4: "+5V", 5: "SHUTDOWN", 12: "FAN_PWM", 19: "RING_DIN", 35: "GPIO_R", 33: "GPIO_G",
           31: "GPIO_B", 29: "GPIO_Y", 37: "GPIO_A",
           36: "GPIO_CB", 38: "GPIO_CC", 40: "GPIO_CD",   # controller B C D = GPIO16/20/21
           8: "UART_TXD", 10: "UART_RXD",                 # GPIO14/15: optional PN532 NFC reader (J12)
           7: "SPARE_4", 11: "SPARE_17", 32: "SPARE_12",  # spare GPIO4/17/12 on J13
           15: "I2C6_SDA", 16: "I2C6_SCL", 17: "+3V3",     # GPIO22/23 = i2c6 (dtoverlay=i2c6,pins_22_23)
           **{p: "GND" for p in (6, 9, 14, 20, 25, 30, 34, 39)}}

# Controller (J2, 5-pin: A B C D GND): A on the old host-button pin (GPIO26), B C D on GPIO16/20/21.
CONTROLLER = [("A", "GPIO_A"), ("B", "GPIO_CB"), ("C", "GPIO_CC"), ("D", "GPIO_CD")]
PLAYERS = [("R", "GPIO_R"), ("G", "GPIO_G"), ("B", "GPIO_B"), ("Y", "GPIO_Y")]
POWER_NETS = ("GND", "+5V", "+5V_RING")
FILTER_ORDER = ["Y", "B", "G", "R", "A"]     # header pins 29 31 33 35 37 (GPIO 5 6 13 19 26)


def mm(x, y):
    return pcbnew.VECTOR2I(pcbnew.FromMM(x), pcbnew.FromMM(y))


class Builder:
    def __init__(self):
        os.makedirs(os.path.dirname(UNROUTED), exist_ok=True)
        self.board = pcbnew.NewBoard(UNROUTED)
        self.nets: dict[str, pcbnew.NETINFO_ITEM] = {}

    def net(self, name):
        if name not in self.nets:
            n = pcbnew.NETINFO_ITEM(self.board, name)
            self.board.Add(n)
            self.nets[name] = n
        return self.nets[name]

    def add(self, lib, name, ref, value, x, y, rot=0, back=False, pads=None):
        fp = pcbnew.FootprintLoad(os.path.join(FP, lib + ".pretty"), name)
        if fp is None:
            raise SystemExit(f"footprint not found: {lib}:{name}")
        fp.SetFPID(pcbnew.LIB_ID(lib, name))   # so KiCad links it to the standard library
        fp.SetReference(ref)
        fp.SetValue(value)
        fp.SetPosition(mm(x, y))
        self.board.Add(fp)              # must be on the board before Flip (KiCad 7 crashes otherwise)
        if back:
            fp.Flip(mm(x, y), False)
        fp.SetOrientationDegrees(rot)
        for num, netname in (pads or {}).items():
            pad = fp.FindPadByNumber(str(num))
            if pad is None:
                raise SystemExit(f"{ref} has no pad {num}")
            pad.SetNet(self.net(netname))
        return fp

    def line(self, layer, a, b, width=0.1):
        s = pcbnew.PCB_SHAPE(self.board)
        s.SetShape(pcbnew.SHAPE_T_SEGMENT)
        s.SetStart(mm(*a))
        s.SetEnd(mm(*b))
        s.SetLayer(layer)
        s.SetWidth(pcbnew.FromMM(width))
        self.board.Add(s)

    def arc(self, layer, start, mid, end, width=0.1):
        s = pcbnew.PCB_SHAPE(self.board)
        s.SetShape(pcbnew.SHAPE_T_ARC)
        s.SetArcGeometry(mm(*start), mm(*mid), mm(*end))
        s.SetLayer(layer)
        s.SetWidth(pcbnew.FromMM(width))
        self.board.Add(s)

    def text(self, txt, x, y, size=1.0, layer=pcbnew.F_SilkS, rot=0, bold=False):
        t = pcbnew.PCB_TEXT(self.board)
        t.SetText(txt)
        t.SetPosition(mm(x, y))
        t.SetLayer(layer)
        t.SetTextSize(mm(size, size))
        t.SetTextThickness(pcbnew.FromMM(size * (0.2 if bold else 0.15)))
        t.SetTextAngleDegrees(rot)
        if layer == pcbnew.B_SilkS:
            t.SetMirrored(True)
        self.board.Add(t)


def outline(b: Builder):
    E = pcbnew.Edge_Cuts
    k = R * (1 - 0.70710678)
    b.line(E, (R, 0), (W - R, 0)); b.line(E, (W, R), (W, H - R))
    b.line(E, (W - R, H), (R, H)); b.line(E, (0, H - R), (0, R))
    b.arc(E, (W - R, 0), (W - k, k), (W, R)); b.arc(E, (W, H - R), (W - k, H - k), (W - R, H))
    b.arc(E, (R, H), (k, H - k), (0, H - R)); b.arc(E, (0, R), (k, k), (R, 0))


def header(b: Builder):
    """2x20 socket on the underside, plugging onto the Pi. Picks the rotation that puts pin 1,
    pin 2 and pin 3 where the Pi has them (odd row inside, even row at the edge, pin 1 at left)."""
    want = {1: (HDR_X0, HDR_Y + 1.27), 2: (HDR_X0, HDR_Y - 1.27), 3: (HDR_X0 + 2.54, HDR_Y + 1.27)}
    fp = b.add("Connector_PinSocket_2.54mm", "PinSocket_2x20_P2.54mm_Vertical", "J1",
               "Raspberry Pi GPIO (2x20 socket)", *want[1], back=True)
    for rot in (0, 90, 180, 270):
        fp.SetOrientationDegrees(rot)
        fp.SetPosition(mm(*want[1]))
        pos = {n: fp.FindPadByNumber(str(n)).GetPosition() for n in want}
        if all(abs(pcbnew.ToMM(pos[n].x) - want[n][0]) < 0.01 and abs(pcbnew.ToMM(pos[n].y) - want[n][1]) < 0.01
               for n in want):
            for num, netname in PI_PINS.items():
                pad = fp.FindPadByNumber(str(num))
                pad.SetNet(b.net(netname))
                if netname == "GND":     # edge-row pins have no room for thermal spokes
                    pad.SetZoneConnection(pcbnew.ZONE_CONNECTION_FULL)
            fp.Reference().SetPosition(mm(4.0, 9.2))
            fp.Reference().SetTextSize(mm(0.8, 0.8))
            fp.Reference().SetTextThickness(pcbnew.FromMM(0.12))
            return fp
    raise SystemExit("couldn't orient the 40-pin header")


FAN_C = (29.5, 31.0)     # over the Pi 4's CPU (BCM2711); check with fit-check-1to1.pdf
FAN_SIZE, FAN_HOLES, FAN_HOLE_D, FAN_CUTOUT_D = 30.0, 24.0, 3.2, 27.0


def fan(b: Builder):
    """30 mm fan on top: 4 mounting holes (24 mm square), a 27 mm air hole cut through the board,
    a keep-out so no copper goes near the hole, and its outline + courtyard so parts stay clear."""
    cx, cy = FAN_C
    fp = pcbnew.FOOTPRINT(b.board)
    fp.SetReference("FAN1")
    fp.SetValue("30x30 5V fan (3007/3010)")
    fp.SetPosition(mm(cx, cy))
    b.board.Add(fp)
    fp.Reference().SetPosition(mm(cx - 10.5, cy - FAN_SIZE / 2 + 0.75))
    fp.Reference().SetTextSize(mm(0.8, 0.8))
    fp.Reference().SetTextThickness(pcbnew.FromMM(0.12))
    fp.Value().SetVisible(False)
    h = FAN_HOLES / 2
    for i, (dx, dy) in enumerate(((-h, -h), (h, -h), (h, h), (-h, h)), 1):
        pad = pcbnew.PAD(fp)
        pad.SetNumber("")
        pad.SetAttribute(pcbnew.PAD_ATTRIB_NPTH)
        pad.SetShape(pcbnew.PAD_SHAPE_CIRCLE)
        pad.SetSize(mm(FAN_HOLE_D, FAN_HOLE_D))
        pad.SetDrillSize(mm(FAN_HOLE_D, FAN_HOLE_D))
        pad.SetLayerSet(pad.UnplatedHoleMask())
        pad.SetPos0(mm(dx, dy))          # relative to the footprint (KiCad 7)
        fp.Add(pad)
        pad.SetDrawCoord()
    hs = FAN_SIZE / 2
    for layer, grow, w in ((pcbnew.F_SilkS, 0, 0.15), (pcbnew.F_CrtYd, 0.25, 0.05)):
        sh = pcbnew.FP_SHAPE(fp)
        sh.SetShape(pcbnew.SHAPE_T_RECT)
        sh.SetStart0(mm(-hs - grow, -hs - grow))
        sh.SetEnd0(mm(hs + grow, hs + grow))
        sh.SetLayer(layer)
        sh.SetWidth(pcbnew.FromMM(w))
        fp.Add(sh)
        sh.SetDrawCoord()
    # air hole through the board (board-level Edge.Cuts circle = a cut-out)
    c = pcbnew.PCB_SHAPE(b.board)
    c.SetShape(pcbnew.SHAPE_T_CIRCLE)
    c.SetStart(mm(cx, cy))
    c.SetEnd(mm(cx + FAN_CUTOUT_D / 2, cy))
    c.SetLayer(pcbnew.Edge_Cuts)
    c.SetWidth(pcbnew.FromMM(0.1))
    b.board.Add(c)
    # keep tracks/vias/pour 1 mm clear of the hole (also tells the autorouter)
    z = pcbnew.ZONE(b.board)
    z.SetIsRuleArea(True)
    z.SetDoNotAllowTracks(True)
    z.SetDoNotAllowVias(True)
    z.SetDoNotAllowCopperPour(True)
    z.SetDoNotAllowPads(False)
    z.SetDoNotAllowFootprints(False)
    ls = pcbnew.LSET()
    ls.AddLayer(pcbnew.F_Cu)
    ls.AddLayer(pcbnew.B_Cu)
    z.SetLayerSet(ls)
    o = z.Outline()
    o.NewOutline()
    import math
    r = FAN_CUTOUT_D / 2 + 1.0
    for k in range(48):
        a = 2 * math.pi * k / 48
        o.Append(pcbnew.FromMM(cx + r * math.cos(a)), pcbnew.FromMM(cy + r * math.sin(a)))
    b.board.Add(z)
    b.text("AIRFLOW DOWN TO CPU", cx + 7.0, cy - FAN_SIZE / 2 + 0.75, 0.8)
    # Keep the fan mount in a small project library so KiCad can find it (and it's reusable).
    lib = os.path.join(HERE, "buzzard.pretty")
    os.makedirs(lib, exist_ok=True)
    fp.SetFPID(pcbnew.LIB_ID("buzzard", "Fan_30mm_Mount_CPU"))
    pcbnew.FootprintSave(lib, fp)
    table = '(fp_lib_table\n  (version 7)\n  (lib (name "buzzard")(type "KiCad")(uri "${KIPRJMOD}/buzzard.pretty")(options "")(descr "Buzzard HAT parts"))\n)\n'
    open(os.path.join(HERE, "fp-lib-table"), "w").write(table)
    open(os.path.join(os.path.dirname(UNROUTED), "fp-lib-table"), "w").write(table.replace("${KIPRJMOD}", "${KIPRJMOD}/.."))


LOGO_SRC = os.path.join(HERE, "..", "..", "software", "buzzard", "static", "img", "icon-512.png")
LOGO_PX = 0.15           # mm per pixel: the board houses' finest silkscreen line
LOGO_W = 49              # pixels across (7.35 mm)


def logo(b: Builder, x, y):
    """The Buzzard mascot's head as silkscreen line art, top-left corner at (x, y).

    Traced from the app icon: its dark outlines (thickened a little) become silk, sampled at
    LOGO_PX, and each run of pixels becomes one filled rectangle. Saved as buzzard:Buzzard_Logo."""
    import numpy as np
    from PIL import Image, ImageFilter
    a = np.asarray(Image.open(LOGO_SRC).convert("RGB")).astype(int)
    fg = np.abs(a - a[5, 5]).sum(axis=2) > 60             # anything that isn't the purple background
    lines = fg & (a.mean(axis=2) <= 80)                     # the drawing's dark outlines
    img = Image.fromarray((lines * 255).astype("uint8")).filter(ImageFilter.MaxFilter(7))
    box = (30, 30, 500, 450)                                # the head, beak and collar
    h = round(LOGO_W * (box[3] - box[1]) / (box[2] - box[0]))
    px = np.asarray(img.crop(box).resize((LOGO_W, h), Image.BOX)) > 100
    fp = pcbnew.FOOTPRINT(b.board)
    fp.SetReference("LOGO1")
    fp.SetValue("Buzzard logo")
    fp.Reference().SetVisible(False)
    fp.Value().SetVisible(False)
    fp.SetPosition(mm(x, y))
    b.board.Add(fp)
    # pixel runs per row, then stack identical runs from row to row into taller rectangles
    open_runs, rects = {}, []
    for r in range(h + 1):
        row = px[r] if r < h else np.zeros(LOGO_W, bool)
        runs, c = set(), 0
        while c < LOGO_W:
            if row[c]:
                c0 = c
                while c < LOGO_W and row[c]:
                    c += 1
                runs.add((c0, c))
            c += 1
        for run in list(open_runs):
            if run not in runs:
                rects.append((run, open_runs.pop(run), r))
        for run in runs:
            open_runs.setdefault(run, r)
    for (c0, c1), r0, r1 in rects:
        sh = pcbnew.FP_SHAPE(fp)
        sh.SetShape(pcbnew.SHAPE_T_RECT)
        sh.SetStart0(mm(c0 * LOGO_PX, r0 * LOGO_PX))
        sh.SetEnd0(mm(c1 * LOGO_PX, r1 * LOGO_PX))
        sh.SetFilled(True)
        sh.SetWidth(0)
        sh.SetLayer(pcbnew.F_SilkS)
        fp.Add(sh)
        sh.SetDrawCoord()
    fp.SetFPID(pcbnew.LIB_ID("buzzard", "Buzzard_Logo"))
    pcbnew.FootprintSave(os.path.join(HERE, "buzzard.pretty"), fp)
    return LOGO_W * LOGO_PX, h * LOGO_PX


def small_ref(fp, x, y):
    r = fp.Reference()
    r.SetPosition(mm(x, y))
    r.SetTextSize(mm(0.8, 0.8))
    r.SetTextThickness(pcbnew.FromMM(0.12))
    r.SetTextAngleDegrees(0)


def flat_ref(fp, x, y):
    """Visible reference, horizontal on the board whatever the part's rotation (KiCad 7 counts a
    footprint text's angle from the footprint's own)."""
    small_ref(fp, x, y)
    fp.Reference().SetVisible(True)
    fp.Reference().SetTextAngleDegrees((-fp.GetOrientationDegrees()) % 360)


def pin_labels(b, fp, labels, dx):
    """Silkscreen label beside each pad (to its right), taken from the real pad positions."""
    for num, txt in labels.items():
        p = fp.FindPadByNumber(str(num)).GetPosition()
        b.text(txt, pcbnew.ToMM(p.x) + dx, pcbnew.ToMM(p.y), 0.8)


def place():
    b = Builder()
    outline(b)
    header(b)
    for i, (x, y) in enumerate(HOLES, 1):
        h = b.add("MountingHole", "MountingHole_2.7mm_M2.5", f"H{i}", "M2.5", x, y)
        h.Reference().SetVisible(False)

    # --- fan: 30 x 30 mm 5 V fan on top, blowing down through a hole onto the Pi's CPU ------------
    fan(b)

    # Everything is through-hole (hand-solderable). Layout, top view, header along the top edge:
    #   left edge   : side-entry JST-PH button connectors, openings facing the case's open middle:
    #                 J2 = the 4-button controller (5 pin), J3-J6 = the player remotes (2 pin)
    #   left strip  : the controller's B C D filters, between the connectors and the fan
    #   top band    : the other 5 filters (1k + 100 nF), between the header and the fan
    #   right column: level shifter (DIP-14 socket) and the fan switch
    #   bottom band : power-button and ring connectors (top entry), ring fuse and bulk cap
    # JST-PH (2.0 mm), not XH: a 5-pin XH plus four 2-pin XH don't fit down the left edge.

    # --- button inputs: connector -> 1k series -> GPIO, 100 nF from GPIO to GND --------------
    # (the Pi's internal pull-ups do the rest; 1k + 100 nF = clean edges, ESD protection)
    jx = 6.8                                   # pad column: housings reach the board's left edge
    j2 = b.add("Connector_JST", "JST_PH_S5B-PH-K_1x05_P2.00mm_Horizontal", "J2", "Controller A B C D",
               jx, 9.5, rot=270, pads={1: "BTN_A", 2: "BTN_CB", 3: "BTN_CC", 4: "BTN_CD", 5: "GND"})
    for k, txt in enumerate(("A", "B", "C", "D", "G")):
        b.text(txt, 9.0, 9.5 + 2.0 * k, 0.8)      # pin names, right of the pads
    b.text("CTRL", 1.6, 13.5, 1.1, rot=90, bold=True)
    flat_ref(j2, 11.0, 9.5)
    for i, (label, gpio) in enumerate(PLAYERS):
        y = 22.8 + i * 7.25
        j = b.add("Connector_JST", "JST_PH_S2B-PH-K_1x02_P2.00mm_Horizontal", f"J{3 + i}", f"Button {label}",
                  jx, y, rot=270, pads={1: f"BTN_{label}", 2: "GND"})
        b.text(label, 1.6, y + 2.8, 1.4, bold=True)  # the big R G B Y, with the ref beside it
        flat_ref(j, 5.7, y + 3.5)
    # filters for the header-side inputs, ordered like their header pins (Y B G R A, left to right)
    for n, (label, gpio) in enumerate([CONTROLLER[0]] + PLAYERS):
        x = 15.2 + FILTER_ORDER.index(label) * 6.2
        r = b.add("Resistor_THT", "R_Axial_DIN0207_L6.3mm_D2.5mm_P2.54mm_Vertical", f"R{1 + n}", "1k",
                  x, 10.0, pads={1: gpio, 2: f"BTN_{label}"})
        small_ref(r, x + 0.3, 12.0)           # R ref and C ref share the gap between the two rows
        c = b.add("Capacitor_THT", "C_Disc_D3.0mm_W1.6mm_P2.50mm", f"C{1 + n}", "100n",
                  x, 14.0, pads={1: gpio, 2: "GND"})
        flat_ref(c, x + 2.6, 12.0)
        c.FindPadByNumber("2").SetZoneConnection(pcbnew.ZONE_CONNECTION_FULL)  # the 5 V trunk above leaves no room for spokes
        b.text(label, x - 1.9, 14.0, 0.8)
    # the controller's B C D filters, in the strip between the connectors and the fan
    for n, (label, gpio) in enumerate(CONTROLLER[1:]):
        y = 19.4 + n * 6.0
        r = b.add("Resistor_THT", "R_Axial_DIN0207_L6.3mm_D2.5mm_P2.54mm_Vertical", f"R{11 + n}", "1k",
                  10.3, y, rot=270, pads={1: gpio, 2: f"BTN_C{label}"})
        flat_ref(r, 9.9, y + 4.1)
        c = b.add("Capacitor_THT", "C_Disc_D3.0mm_W1.6mm_P2.50mm", f"C{9 + n}", "100n",
                  13.0, y, rot=270, pads={1: gpio, 2: "GND"})
        flat_ref(c, 12.8, y + 4.1)

    # --- optional PN532 NFC reader (J12): the Pi's UART on GPIO14/15, 3.3 V. Same order as the
    #     PN532 module's 4-pin header (GND VCC TXD RXD), so a straight 4-wire Dupont lead fits; TX and
    #     RX are named for the module's pins (module TXD -> Pi RXD, module RXD <- Pi TXD) --------------
    j12 = b.add("Connector_PinHeader_2.54mm", "PinHeader_1x04_P2.54mm_Vertical", "J12", "NFC (PN532, UART)",
                10.5, 37.0, pads={1: "GND", 2: "+3V3", 3: "UART_RXD", 4: "UART_TXD"})
    for k, txt in enumerate(("G", "3V3", "TX", "RX")):
        b.text(txt, 13.3, 37.0 + 2.54 * k, 0.8)
    b.text("NFC", 10.5, 47.2, 0.8, bold=True)
    small_ref(j12, 13.4, 47.2)
    # Drop the header's pin-1 corner mark (it runs into R13's ref; the "G" label marks pin 1) and keep
    # that variant in the project library, so DRC's library check still matches.
    for item in list(j12.GraphicalItems()):
        if item.GetLayer() == pcbnew.F_SilkS and pcbnew.ToMM(item.GetBoundingBox().GetTop()) < 37.0 - 1.35:
            j12.Remove(item)
    j12.SetFPID(pcbnew.LIB_ID("buzzard", "PinHeader_1x04_P2.54mm_NoPin1Mark"))
    pcbnew.FootprintSave(os.path.join(HERE, "buzzard.pretty"), j12)

    # --- LED ring: GPIO10 -> 74AHCT125 gate 1 (3.3 V -> 5 V) -> 330R -> DIN; spare gates
    #     disabled (OE high, inputs grounded); fused 5 V + bulk cap ----------------------------
    u1 = b.add("Package_DIP", "DIP-14_W7.62mm_Socket", "U1", "74AHCT125N", 47.6, 17.4,
               pads={1: "GND", 2: "RING_DIN", 3: "RING_BUF", 4: "+5V", 5: "GND", 7: "GND",
                     9: "GND", 10: "+5V", 12: "GND", 13: "+5V", 14: "+5V"})
    small_ref(u1, 51.4, 25.0)
    for n in ("5", "9", "12"):               # tied-off inputs of the spare gates: no thermal spokes needed
        u1.FindPadByNumber(n).SetZoneConnection(pcbnew.ZONE_CONNECTION_FULL)
    c6 = b.add("Capacitor_THT", "C_Disc_D3.0mm_W1.6mm_P2.50mm", "C6", "100n", 59.2, 19.2, rot=270,
               pads={1: "+5V", 2: "GND"})
    small_ref(c6, 57.4, 20.45)
    r6 = b.add("Resistor_THT", "R_Axial_DIN0207_L6.3mm_D2.5mm_P2.54mm_Vertical", "R6", "330",
               59.2, 25.0, rot=270, pads={1: "RING_BUF", 2: "RING_DATA"})
    small_ref(r6, 59.2, 29.4)
    j8 = b.add("Connector_JST", "JST_XH_B3B-XH-A_1x03_P2.50mm_Vertical", "J8", "LED ring",
               24.0, 52.2, pads={1: "+5V_RING", 2: "RING_DATA", 3: "GND"})
    flat_ref(j8, 21.7, 48.4)
    for k, txt in enumerate(("5V", "D", "G")):
        b.text(txt, 24.0 + 2.5 * k, 48.4, 0.8)
    f1 = b.add("Fuse", "Fuse_Bourns_MF-RHT070", "F1", "PTC 0.7A hold", 44.0, 51.0,   # MF-RHT100: same pads
               pads={1: "+5V", 2: "+5V_RING"})
    small_ref(f1, 46.5, 49.2)                    # above it: the band below holds the name
    c7 = b.add("Capacitor_THT", "CP_Radial_D8.0mm_P3.50mm", "C7", "470u 6.3V", 35.2, 51.4,
               pads={1: "+5V_RING", 2: "GND"})
    flat_ref(c7, 40.6, 47.6)                      # "+" on the footprint marks the long leg

    # --- shutdown / wake button: straight to GPIO3 (it has the Pi's 1.8k pull-up; a series
    #     resistor would stop a press from pulling it low enough) ----------------------------
    j7 = b.add("Connector_JST", "JST_XH_B2B-XH-A_1x02_P2.50mm_Vertical", "J7", "Power button",
               15.2, 52.2, pads={1: "SHUTDOWN", 2: "GND"})
    flat_ref(j7, 14.6, 48.4)
    b.text("PWR", 17.6, 48.4, 0.8)

    # --- fan switch: GPIO18 -> 330R (~7.5 mA base, within the Pi's 8 mA default drive) ->
    #     PN2222A (low side), 10k pull-down keeps it off at boot,
    #     1N5819 across the fan, jumper JP1 = always on -----------------------------------------
    parts = [
        ("Package_TO_SOT_THT", "TO-92", "Q1", "PN2222A", 47.0, 38.4, 0,   # staggered pads
         {1: "GND", 2: "FAN_BASE", 3: "FAN_LOW"}, (48.1, 35.0)),                 # E B C
        ("Resistor_THT", "R_Axial_DIN0207_L6.3mm_D2.5mm_P2.54mm_Vertical", "R7", "330", 52.6, 37.6, 0,
         {1: "FAN_PWM", 2: "FAN_BASE"}, (53.9, 35.4)),
        ("Resistor_THT", "R_Axial_DIN0207_L6.3mm_D2.5mm_P2.54mm_Vertical", "R8", "10k", 57.8, 37.6, 0,
         {1: "FAN_BASE", 2: "GND"}, (59.1, 35.4)),
        ("Diode_THT", "D_DO-41_SOD81_P2.54mm_Vertical_AnodeUp", "D1", "1N5819", 46.6, 43.4, 0,
         {1: "+5V", 2: "FAN_LOW"}, (47.9, 46.3)),                                 # pad 1 = cathode
        ("Capacitor_THT", "CP_Radial_D5.0mm_P2.00mm", "C8", "10u", 53.8, 43.4, 0,
         {1: "+5V", 2: "GND"}, (54.8, 46.8)),
    ]
    for lib, name, ref, val, x, y, rot, pads, rp in parts:
        f = b.add(lib, name, ref, val, x, y, rot=rot, pads=pads)
        small_ref(f, *rp)
    jp1 = b.add("Connector_PinHeader_2.54mm", "PinHeader_1x02_P2.54mm_Vertical", "JP1", "Fan always on",
                59.7, 42.0, rot=0, pads={1: "FAN_LOW", 2: "GND"})
    small_ref(jp1, 59.7, 39.3)
    b.text("ON", 59.7, 47.4, 0.8)
    j9 = b.add("Connector_PinHeader_2.54mm", "PinHeader_1x02_P2.54mm_Vertical", "J9", "Fan 5V",
               62.4, 31.6, rot=0, pads={1: "+5V", 2: "FAN_LOW"})
    small_ref(j9, 62.4, 29.4)
    b.text("+", 59.6, 31.6, 0.9); b.text("-", 59.6, 34.14, 0.9)
    b.text("FAN", 62.4, 36.3, 0.8)

    battery_input(b)
    ground_strip(b)

    # --- name, version and the mascot, bottom right of the top side ------------------------------
    # --- spare pins (J13, 2x3, bottom right): GPIO4, GPIO17, GPIO12 + 5 V, 3.3 V, GND, for later
    #     add-ons (a buzzer on GPIO12's PWM, status LEDs, a 1-Wire temperature sensor on GPIO4). They
    #     took the mascot's spot; the name stays on the back --------------------------------------
    j13 = b.add("Connector_PinHeader_2.54mm", "PinHeader_2x03_P2.54mm_Vertical", "J13", "Spare GPIO",
                53.2, 48.7, pads={1: "+5V", 2: "+3V3", 3: "GND", 4: "SPARE_4", 5: "SPARE_12", 6: "SPARE_17"})
    for k, (left, right) in enumerate((("5V", "3V3"), ("G", "4"), ("12", "17"))):
        b.text(left, 51.0, 48.7 + 2.54 * k, 0.8)
        b.text(right, 58.2, 48.7 + 2.54 * k, 0.8)
    small_ref(j13, 51.0, 46.9)

    # --- titles on the back (the front is busy), in the band under the fan ------------------------
    for txt, y, size in ((f"BUZZARD HAT {VERSION}", 46.9, 1.2), ("THT - untested - jafeather/buzzard", 48.4, 0.8),
                         ("ON BATTERY: NO PI USB-C", 49.8, 0.8)):
        b.text(txt, 29.5, y, size, layer=pcbnew.B_SilkS, bold=size > 1.0)

    ds = b.board.GetDesignSettings()
    ds.SetCopperLayerCount(2)
    ds.m_TrackMinWidth = pcbnew.FromMM(0.2)
    ds.m_MinClearance = pcbnew.FromMM(0.2)
    ds.m_ViasMinSize = pcbnew.FromMM(0.6)
    ds.m_MinThroughDrill = pcbnew.FromMM(0.3)
    ds.m_CopperEdgeClearance = pcbnew.FromMM(0.4)

    b.board.Save(UNROUTED)
    pcbnew.ExportSpecctraDSN(b.board, DSN)
    widen_power_in_dsn()
    print("placed; wrote", UNROUTED, "and", DSN)


TRUNK_W = 1.5      # mm; the battery feed carries the Pi's whole load (~3 A peak)


def battery_input(b: Builder):
    """5 V in from a UPS / battery board beside the Pi (Waveshare UPS HAT (E) or similar).

    J10 (XT30, keyed, 15 A+) feeds the header's 5 V pins 2 and 4 through a hand-routed 1.2-1.5 mm
    trunk (locked, so the autorouter leaves it alone): pin 2 -> round the left of pin 1 -> above J2
    -> down between J2 and R5 -> along the gap between the filter resistors and caps -> J10.
    J11 (JST-XH, 3 pin) is the battery monitor's I2C on the Pi's spare bus i2c6 (GPIO22/23; GPIO3
    is the power button so I2C1 is out), with 4.7k pull-ups to 3.3 V (R9, R10)."""
    # XT30 PCB male: pad 1 (square) is -, pad 2 is +. Turned 180 deg so + (pad 2) meets the trunk.
    j10 = b.add("Connector_AMASS", "AMASS_XT30UPB-M_1x02_P5.0mm_Vertical", "J10", "XT30 5V in (battery)",
                52.5, 12.0, rot=180, pads={1: "GND", 2: "+5V"})
    for n in ("1", "2"):                   # high current: solid joins to the pour, no thermal spokes
        j10.FindPadByNumber(n).SetZoneConnection(pcbnew.ZONE_CONNECTION_FULL)
    for item in list(j10.GraphicalItems()):   # the footprint's own +/- marks clash with J11: redo below
        if isinstance(item, pcbnew.FP_TEXT) and item.GetText() in ("+", "-"):
            j10.Remove(item)
    flat_ref(j10, 50.0, 8.3)
    b.text("+", 47.5, 8.3, 0.9, bold=True); b.text("-", 52.5, 8.3, 0.9, bold=True)
    b.text("BATT 5V IN", 50.0, 6.9, 0.8)
    j11 = b.add("Connector_JST", "JST_XH_B3B-XH-A_1x03_P2.50mm_Vertical", "J11", "Battery monitor I2C",
                59.7, 14.5, rot=90, pads={1: "GND", 2: "I2C6_SDA", 3: "I2C6_SCL"})
    flat_ref(j11, 59.4, 5.6)
    for k, txt in enumerate(("GND", "SDA", "SCL")):     # beside pins 1, 2, 3 (bottom to top)
        b.text(txt, 64.2, 14.5 - 2.5 * k, 0.8, rot=90)
    # pull-ups standing in the strip along the right edge, just below J11
    for ref, net, y in (("R9", "I2C6_SDA", 19.0), ("R10", "I2C6_SCL", 24.7)):
        r = b.add("Resistor_THT", "R_Axial_DIN0207_L6.3mm_D2.5mm_P2.54mm_Vertical", ref, "4.7k",
                  62.6, y, rot=270, pads={1: "+3V3", 2: net})
        small_ref(r, 61.0, y + 2.8)              # angle 0 = along the part (it's turned 270)
    # the trunk
    w = TRUNK_W
    for (a, c, width) in (((8.37, 2.23), (10.91, 2.23), w),     # pin 2 <-> pin 4
                          ((8.37, 2.23), (6.0, 2.23), w),
                          ((6.0, 2.23), (6.0, 7.4), 1.2),       # between H1 and pin 1
                          ((6.0, 7.4), (11.8, 7.4), 1.2),       # above J2's pads
                          ((11.8, 7.4), (12.4, 8.0), 1.2),
                          ((12.4, 8.0), (12.4, 12.0), 1.2),     # between J2 and R5/C5
                          ((12.4, 12.0), (47.5, 12.0), w)):     # between the 1k row and the 100n row
        t = pcbnew.PCB_TRACK(b.board)
        t.SetStart(mm(*a)); t.SetEnd(mm(*c)); t.SetLayer(pcbnew.F_Cu)
        t.SetWidth(pcbnew.FromMM(width)); t.SetNet(b.net("+5V")); t.SetLocked(True)
        b.board.Add(t)


def ground_strip(b: Builder):
    """No tracks or vias on the bottom layer between the header and the top edge, so the ground pour
    runs along there and joins every edge-row GND pin (6, 14, 20, 30, 34); routes boxed them in."""
    z = pcbnew.ZONE(b.board)
    z.SetIsRuleArea(True)
    z.SetDoNotAllowTracks(True)
    z.SetDoNotAllowVias(True)
    z.SetDoNotAllowCopperPour(False)
    z.SetDoNotAllowPads(False)
    z.SetDoNotAllowFootprints(False)
    ls = pcbnew.LSET()
    ls.AddLayer(pcbnew.B_Cu)
    z.SetLayerSet(ls)
    o = z.Outline()
    o.NewOutline()
    for x, y in ((6.5, 0.0), (58.5, 0.0), (58.5, 1.35), (6.5, 1.35)):
        o.Append(pcbnew.FromMM(x), pcbnew.FromMM(y))
    b.board.Add(z)


def widen_power_in_dsn():
    """Give GND / 5 V nets 0.6 mm tracks and set via + clearance rules for the autorouter."""
    s = open(DSN).read()
    nets = " ".join(f'"{n}"' if not n.isalnum() else n for n in POWER_NETS)
    power = (f"    (class power {nets}\n      (circuit (use_via Via[0-1]_600:300_um))\n"
             "      (rule (width 600) (clearance 250))\n    )\n")
    # Freerouting puts each net in one class: take the power nets out of the default class.
    def strip(m):
        body = m.group(0)
        for n in POWER_NETS:
            body = re.sub(rf'\s(?:"{re.escape(n)}"|{re.escape(n)})(?=[\s)])', "", body)
        return body
    s = re.sub(r"\(class kicad_default[^()]*", strip, s, count=1)
    s = s.replace("    (class kicad_default", power + "    (class kicad_default", 1)
    open(DSN, "w").write(s)


def sexpr(text):
    """Tiny s-expression reader for the Specctra session file."""
    tokens = re.findall(r'"[^"]*"|\(|\)|[^\s()]+', text)
    stack, cur = [], []
    for t in tokens:
        if t == "(":
            stack.append(cur)
            cur = []
        elif t == ")":
            done, cur = cur, stack.pop()
            cur.append(done)
        else:
            cur.append(t.strip('"'))
    return cur[0]


def find(node, key):
    return [c for c in node if isinstance(c, list) and c and c[0] == key]


def import_ses(board):
    """Tracks and vias from Freerouting's .ses (KiCad 7's importer needs the GUI)."""
    ses = sexpr(open(SES).read())
    routes = find(ses, "routes")[0]
    res = find(routes, "resolution")[0]
    per_mm = {"um": 1000.0, "mm": 1.0, "mil": 1 / 0.0254}[res[1]] * float(res[2])
    to = lambda x, y: mm(float(x) / per_mm, -float(y) / per_mm)
    layers = {"F.Cu": pcbnew.F_Cu, "B.Cu": pcbnew.B_Cu}
    n_tracks = n_vias = 0
    for net in find(find(routes, "network_out")[0], "net"):
        ni = board.FindNet(net[1])
        for wire in find(net, "wire"):
            path = find(wire, "path")[0]
            layer, width, pts = layers[path[1]], float(path[2]) / per_mm, path[3:]
            xy = [to(pts[i], pts[i + 1]) for i in range(0, len(pts) - 1, 2)]
            for a, b in zip(xy, xy[1:]):
                t = pcbnew.PCB_TRACK(board)
                t.SetStart(a); t.SetEnd(b); t.SetLayer(layer)
                t.SetWidth(pcbnew.FromMM(width)); t.SetNet(ni)
                board.Add(t)
                n_tracks += 1
        for via in find(net, "via"):
            v = pcbnew.PCB_VIA(board)
            v.SetPosition(to(via[2], via[3]))
            v.SetWidth(pcbnew.FromMM(0.6)); v.SetDrill(pcbnew.FromMM(0.3))
            v.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu); v.SetNet(ni)
            board.Add(v)
            n_vias += 1
    print(f"imported {n_tracks} track segments, {n_vias} vias")


# Fab rules for plated holes (JLCPCB 2-layer): copper ring around each drill, per side.
# 1 oz is what we order; the 2 oz column shows why 2 oz isn't a drop-in upgrade.
RING_MIN = {"1 oz": 0.18, "2 oz": 0.254}


def fab_check(board):
    """Write fab-check.txt: the narrowest copper ring of every plated hole against RING_MIN."""
    rows, worst = [], None
    for fp in board.GetFootprints():
        for pad in fp.Pads():
            if pad.GetAttribute() != pcbnew.PAD_ATTRIB_PTH:
                continue
            sx, sy = (pcbnew.ToMM(v) for v in (pad.GetSize().x, pad.GetSize().y))
            dx, dy = (pcbnew.ToMM(v) for v in (pad.GetDrillSize().x, pad.GetDrillSize().y))
            ring = min(sx - dx, sy - dy) / 2
            rows.append((ring, f"{fp.GetReference()}.{pad.GetNumber()}", sx, sy, dx))
    vias = [t for t in board.GetTracks() if t.Type() == pcbnew.PCB_VIA_T]
    rows.sort()
    out = ["Buzzard HAT fab check: plated-hole copper ring (pad minus drill, per side)", ""]
    for name, lim in RING_MIN.items():
        bad = [r for r in rows if r[0] < lim - 1e-6]
        out.append(f"{name} copper (min {lim:.3f} mm): {'PASS' if not bad else f'{len(bad)} pads under'}")
        out += [f"  {n}: {sx:.2f} x {sy:.2f} pad, {d:.2f} drill, ring {r:.3f} mm" for r, n, sx, sy, d in bad]
    out += ["", f"Narrowest component ring: {rows[0][1]} {rows[0][0]:.3f} mm ({len(rows)} plated pads)"]
    if vias:
        v = vias[0]
        out.append(f"Vias: {len(vias)}, {pcbnew.ToMM(v.GetWidth()):.2f} mm pad / "
                   f"{pcbnew.ToMM(v.GetDrillValue()):.2f} mm drill (JLCPCB min 0.3 drill, 0.15 ring)")
    out.append("Order: 2 layers, 1.6 mm, 1 oz outer copper.")
    with open(os.path.join(HERE, "fab-check.txt"), "w") as f:
        f.write("\n".join(out) + "\n")
    print("\n".join(out[:4]))


def fit_check_pdf():
    """fit-check-1to1.pdf: outline, silkscreen, part outlines, pads and real-size holes, 1:1 on A4,
    moved in from the page corner so a printer's margin doesn't clip it."""
    import subprocess
    import tempfile
    board = pcbnew.LoadBoard(PCB)
    for z in list(board.Zones()):          # outline view: no copper pours
        board.Remove(z)
    board.Move(mm(40, 40))
    tmp = os.path.join(tempfile.mkdtemp(), "fit-check.kicad_pcb")
    board.Save(tmp)
    subprocess.run(["kicad-cli", "pcb", "export", "pdf", "--black-and-white", "--include-border-title",
                    "--layers", "Edge.Cuts,F.Silkscreen,F.Fab,F.Cu", "--drill-shape-opt", "2",
                    "-o", os.path.join(HERE, "fit-check-1to1.pdf"), tmp], check=True, capture_output=True)
    print("wrote fit-check-1to1.pdf")


def finish():
    board = pcbnew.LoadBoard(UNROUTED)       # always start from the unrouted board
    import_ses(board)
    gnd = board.FindNet("GND")
    for layer in (pcbnew.F_Cu, pcbnew.B_Cu):
        z = pcbnew.ZONE(board)
        z.SetLayer(layer)
        z.SetNet(gnd)
        z.SetLocalClearance(pcbnew.FromMM(0.3))
        z.SetMinThickness(pcbnew.FromMM(0.25))
        z.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL)
        z.SetThermalReliefGap(pcbnew.FromMM(0.4))
        z.SetThermalReliefSpokeWidth(pcbnew.FromMM(0.5))
        z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)   # no floating copper scraps
        o = z.Outline()
        o.NewOutline()
        for x, y in ((0.5, 0.5), (W - 0.5, 0.5), (W - 0.5, H - 0.5), (0.5, H - 0.5)):
            o.Append(pcbnew.FromMM(x), pcbnew.FromMM(y))
        board.Add(z)
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    board.Save(PCB)
    pcbnew.WriteDRCReport(board, os.path.join(HERE, "drc-report.txt"), pcbnew.EDA_UNITS_MILLIMETRES, True)
    fab_check(board)
    fit_check_pdf()
    print("routed + poured; DRC report written")


if __name__ == "__main__":
    {"place": place, "finish": finish}[sys.argv[1] if len(sys.argv) > 1 else "place"]()
