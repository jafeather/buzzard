"""Builds the Buzzard HAT PCB with KiCad's Python API (KiCad 7+), autoroutes it with Freerouting,
pours ground on both layers, runs DRC and exports Gerbers.

    python3 make_hat.py place       # build/buzzard-hat-unrouted.kicad_pcb + build/buzzard-hat.dsn
    java -jar freerouting-1.9.0.jar -de build/buzzard-hat.dsn -do build/buzzard-hat.ses -mp 40
    KICAD7_FOOTPRINT_DIR=/usr/share/kicad/footprints python3 make_hat.py finish
                                    # buzzard-hat.kicad_pcb: routes, ground pours, drc-report.txt

Board: 65 x 56.5 mm, the Raspberry Pi HAT outline and mounting holes, with a 30 mm fan over the CPU. Coordinates below are mm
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

W, H, R = 65.0, 56.5, 3.0
HOLES = [(3.5, 3.5), (61.5, 3.5), (3.5, 52.5), (61.5, 52.5)]
HDR_X0, HDR_Y = 8.37, 3.5          # pin 1 column; header centreline (same line as the holes)

# Raspberry Pi 40-pin header: pin -> net (unused pins left unconnected)
PI_PINS = {2: "+5V", 4: "+5V", 5: "SHUTDOWN", 12: "FAN_PWM", 19: "RING_DIN", 29: "GPIO_R", 31: "GPIO_G",
           33: "GPIO_B", 35: "GPIO_Y", 37: "GPIO_H",
           **{p: "GND" for p in (6, 9, 14, 20, 25, 30, 34, 39)}}

BUTTONS = [("H", "GPIO_H"), ("R", "GPIO_R"), ("G", "GPIO_G"), ("B", "GPIO_B"), ("Y", "GPIO_Y")]
POWER_NETS = ("GND", "+5V", "+5V_RING")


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
            fp.Reference().SetPosition(mm(32.5, 8.6))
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


def small_ref(fp, x, y):
    r = fp.Reference()
    r.SetPosition(mm(x, y))
    r.SetTextSize(mm(0.8, 0.8))
    r.SetTextThickness(pcbnew.FromMM(0.12))
    r.SetTextAngleDegrees(0)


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

    # --- five button inputs: connector -> 1k series -> GPIO, 100 nF from GPIO to GND --------
    # (the Pi's internal pull-ups do the rest; 1k + 100 nF = clean edges, ESD protection).
    # Connectors along the bottom edge; the R/C pairs in a column right of the fan.
    for i, (label, gpio) in enumerate(BUTTONS):
        x = 11 + i * 10
        b.add("Connector_JST", "JST_XH_B2B-XH-A_1x02_P2.50mm_Vertical", f"J{2 + i}", f"Button {label}",
              x, 50.5, pads={1: f"BTN_{label}", 2: "GND"})
        b.text(label, x + 1.25, 55.1, 1.4, bold=True)
        y = 10.5 + i * 5.2
        b.add("Resistor_SMD", "R_0805_2012Metric_Pad1.20x1.40mm_HandSolder", f"R{1 + i}", "1k",
              50, y, pads={1: gpio, 2: f"BTN_{label}"})
        b.add("Capacitor_SMD", "C_0805_2012Metric_Pad1.18x1.45mm_HandSolder", f"C{1 + i}", "100n",
              56.2, y, pads={1: gpio, 2: "GND"})
        b.text(label, 46.9, y, 0.8)

    # --- shutdown / wake button: straight to GPIO3 (it has the Pi's 1.8k pull-up; a series
    #     resistor would stop a press from pulling it low enough) ----------------------------
    j7 = b.add("Connector_JST", "JST_XH_B2B-XH-A_1x02_P2.50mm_Vertical", "J7", "Power button",
               3.4, 38, rot=90, pads={1: "SHUTDOWN", 2: "GND"})
    j7.Reference().SetPosition(mm(3.6, 44.6))
    pin_labels(b, j7, {1: "SW", 2: "G"}, dx=4.7)
    b.text("PWR", 3.6, 31.8, 0.8)

    # --- LED ring: GPIO10 -> 74AHCT1G125 (3.3 V -> 5 V) -> 330R -> DIN; fused 5 V + bulk cap ---
    # A strip left of the fan, next to the ring connector.
    j8 = b.add("Connector_JST", "JST_XH_B3B-XH-A_1x03_P2.50mm_Vertical", "J8", "LED ring",
               4.3, 11, rot=270, pads={1: "+5V_RING", 2: "RING_DATA", 3: "GND"})
    j8.Reference().SetPosition(mm(3.6, 21.0))
    pin_labels(b, j8, {1: "5V", 2: "D", 3: "G"}, dx=3.9)
    strip = [
        ("Capacitor_SMD", "C_0805_2012Metric_Pad1.18x1.45mm_HandSolder", "C6", "100n", 9.0, 0,
         {1: "+5V", 2: "GND"}, 7.3),
        ("Package_TO_SOT_SMD", "SOT-23-5_HandSoldering", "U1", "74AHCT1G125", 13.5, 90,
         {1: "GND", 2: "RING_DIN", 3: "GND", 4: "RING_BUF", 5: "+5V"}, 10.95),
        ("Resistor_SMD", "R_0805_2012Metric_Pad1.20x1.40mm_HandSolder", "R6", "330", 18.8, 90,
         {1: "RING_BUF", 2: "RING_DATA"}, 16.4),
        ("Fuse", "Fuse_1206_3216Metric_Pad1.42x1.75mm_HandSolder", "F1", "PTC 0.75A hold", 24.6, 90,
         {1: "+5V", 2: "+5V_RING"}, 21.35),
        ("Capacitor_SMD", "C_1210_3225Metric_Pad1.33x2.70mm_HandSolder", "C7", "100u 10V", 31.0, 90,
         {1: "+5V_RING", 2: "GND"}, 27.9),
    ]
    for lib, name, ref, val, y, rot, pads, ref_y in strip:
        f = b.add(lib, name, ref, val, 11.4, y, rot=rot, pads=pads)
        small_ref(f, 11.4, ref_y)

    # --- fan switch: GPIO18 -> 100R -> N-MOSFET (low side), 100k pull-down keeps it off at boot,
    #     Schottky across the fan, solder jumper JP1 = always on (no MOSFET needed) -------------
    cluster = [
        ("Package_TO_SOT_SMD", "SOT-23", "Q1", "AO3400A", 50.0, 39.6, 0, {1: "FAN_GATE", 2: "GND", 3: "FAN_LOW"}, (50.0, 37.2)),
        ("Resistor_SMD", "R_0805_2012Metric_Pad1.20x1.40mm_HandSolder", "R7", "100", 50.0, 44.0, 0,
         {1: "FAN_PWM", 2: "FAN_GATE"}, (50.0, 45.9)),
        ("Resistor_SMD", "R_0805_2012Metric_Pad1.20x1.40mm_HandSolder", "R8", "100k", 46.9, 40.6, 90,
         {1: "FAN_GATE", 2: "GND"}, (46.9, 37.9)),
        ("Diode_SMD", "D_SOD-123", "D1", "B5819W", 56.0, 38.4, 0, {1: "+5V", 2: "FAN_LOW"}, (56.0, 36.6)),  # pad 1 = cathode
        ("Jumper", "SolderJumper-2_P1.3mm_Open_RoundedPad1.0x1.5mm", "JP1", "Fan always on", 55.4, 42.4, 0,
         {1: "FAN_LOW", 2: "GND"}, (55.4, 40.6)),
        ("Capacitor_SMD", "C_0805_2012Metric_Pad1.18x1.45mm_HandSolder", "C8", "10u", 56.0, 45.6, 0,
         {1: "+5V", 2: "GND"}, (59.4, 45.6)),
    ]
    for lib, name, ref, val, x, y, rot, pads, rp in cluster:
        f = b.add(lib, name, ref, val, x, y, rot=rot, pads=pads)
        small_ref(f, *rp)
    j9 = b.add("Connector_PinHeader_2.54mm", "PinHeader_1x02_P2.54mm_Vertical", "J9", "Fan 5V",
               62.2, 36.2, rot=0, pads={1: "+5V", 2: "FAN_LOW"})
    small_ref(j9, 62.2, 34.0)
    b.text("+", 60.4, 36.2, 0.9); b.text("-", 59.9, 38.74, 0.9)
    b.text("FAN", 62.2, 40.9, 0.8)

    # --- titles on the back (the front is busy) --------------------------------------------------
    for txt, x, size in (("BUZZARD HAT", 53.0, 2.2), ("v0.2  github.com/jafeather/buzzard", 57.0, 0.8),
                         ("concept - untested", 59.0, 0.8)):
        b.text(txt, x, 24.5, size, layer=pcbnew.B_SilkS, rot=90, bold=size > 2)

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
        o = z.Outline()
        o.NewOutline()
        for x, y in ((0.5, 0.5), (W - 0.5, 0.5), (W - 0.5, H - 0.5), (0.5, H - 0.5)):
            o.Append(pcbnew.FromMM(x), pcbnew.FromMM(y))
        board.Add(z)
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    board.Save(PCB)
    pcbnew.WriteDRCReport(board, os.path.join(HERE, "drc-report.txt"), pcbnew.EDA_UNITS_MILLIMETRES, True)
    print("routed + poured; DRC report written")


if __name__ == "__main__":
    {"place": place, "finish": finish}[sys.argv[1] if len(sys.argv) > 1 else "place"]()
