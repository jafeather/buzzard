"""Annotated drawing of the case's right wall (Pi USB + Ethernet openings).
Measured from the exported STL: python3 docs/img/make_side_openings.py (needs trimesh)."""
import json, sys
from pathlib import Path
import trimesh

ROOT = Path(__file__).resolve().parents[2]
m = trimesh.load(ROOT / "hardware/case/case_base.stl")
X = m.bounds[1, 0] - 1.2
holes = []
for e in m.section(plane_origin=[X, 0, 0], plane_normal=[1, 0, 0]).discrete:
    y0, y1, z0, z1 = e[:, 1].min(), e[:, 1].max(), e[:, 2].min(), e[:, 2].max()
    if y1 - y0 < 30 and z1 - z0 < 30:
        holes.append((y0, y1, z0, z1))
holes.sort()
D, Hc = m.bounds[1, 1], m.bounds[1, 2]
OLD = [(4.9, 19.9, 8.05, 25.55), (22.9, 37.9, 8.05, 25.55), (40.4, 57.9, 8.05, 23.05)]  # previous print (rev 2)
NAMES = ["USB pair 1", "USB pair 2", "Ethernet"]

S = 11            # px per mm
OX, OY = 110, 130  # drawing origin (case front-bottom corner on the page)
W = int(OX + D * S + 90)
Hpx = int(OY + Hc * S + 330)
INK, BLUE, RED, MUTED = "#2b142a", "#1e63c8", "#c8323b", "#6b4a6b"
F = "font-family:Helvetica,Arial,sans-serif"
o = []
px = lambda y: OX + y * S
pz = lambda z: OY + (Hc - z) * S


def t(x, y, s, size=15, color=INK, anchor="middle", weight=700):
    o.append(f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{color}" text-anchor="{anchor}" font-weight="{weight}" style="{F}">{s}</text>')


def ln(x1, y1, x2, y2, c=INK, w=1.5, dash=""):
    o.append(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{c}" stroke-width="{w}" {dash}/>')


def dim_h(y0, y1, z, label, c=BLUE):   # horizontal dimension at page height z
    ln(px(y0), z, px(y1), z, c, 1.5)
    for y in (y0, y1):
        ln(px(y), z - 6, px(y), z + 6, c, 1.5)
    t((px(y0) + px(y1)) / 2, z - 8, label, 14, c)


def dim_v(x, z0, z1, label, c=BLUE, side="right"):
    ln(x, pz(z0), x, pz(z1), c, 1.5)
    for z in (z0, z1):
        ln(x - 6, pz(z), x + 6, pz(z), c, 1.5)
    if side == "right":
        t(x + 10, (pz(z0) + pz(z1)) / 2 + 5, label, 14, c, "start")
    else:  # rotated, reads bottom-to-top, just left of the line
        cy = (pz(z0) + pz(z1)) / 2
        o.append(f'<text x="{x-8:.1f}" y="{cy:.1f}" font-size="14" fill="{c}" text-anchor="middle" font-weight="700" '
                 f'transform="rotate(-90 {x-8:.1f} {cy:.1f})" style="{F}">{label}</text>')


o.append(f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{Hpx}" viewBox="0 0 {W} {Hpx}">')
o.append(f'<rect width="{W}" height="{Hpx}" fill="#ffffff"/>')
t(40, 42, "Case right wall: Pi USB + Ethernet openings (outside view)", 24, INK, "start", 900)
t(40, 68, "All sizes in mm, measured from the exported STL. Solid blue = new openings. Dashed red = previous size.", 14, MUTED, "start", 400)
t(40, 90, "Change since the last print: both USB openings 0.25 mm wider on each side (+0.5 mm). Ethernet and all heights unchanged.", 14, INK, "start", 700)

# wall outline + floor + top
o.append(f'<rect x="{px(0)}" y="{pz(Hc)}" width="{D*S:.1f}" height="{Hc*S:.1f}" fill="#f6efe2" stroke="{INK}" stroke-width="2.5"/>')
ln(px(0), pz(2.4), px(D), pz(2.4), MUTED, 1, 'stroke-dasharray="4 4"')
t(px(D) - 6, pz(2.4) - 6, "inside floor (2.4)", 12, MUTED, "end", 400)
t(px(0) - 12, pz(Hc / 2), "FRONT", 14, INK, "end", 900)
t(px(D) + 12, pz(Hc / 2), "BACK", 14, INK, "start", 900)

for (n, (y0, y1, z0, z1)), (a0, a1, b0, b1) in zip(enumerate(holes), OLD):
    o.append(f'<rect x="{px(a0)}" y="{pz(b1)}" width="{(a1-a0)*S:.1f}" height="{(b1-b0)*S:.1f}" fill="none" stroke="{RED}" stroke-width="1.5" stroke-dasharray="5 4"/>')
    o.append(f'<rect x="{px(y0)}" y="{pz(z1)}" width="{(y1-y0)*S:.1f}" height="{(z1-z0)*S:.1f}" fill="#dce8fb" fill-opacity="0.6" stroke="{BLUE}" stroke-width="2.5"/>')
    t((px(y0) + px(y1)) / 2, pz((z0 + z1) / 2) + 5, NAMES[n], 13, INK)
    dim_h(y0, y1, pz(z1) - 14, f"{y1-y0:.1f} wide")

# height dims on the first USB and the Ethernet opening
y0, y1, z0, z1 = holes[0]
dim_v(px(y0) - 10, z0, z1, f"{z1-z0:.2f} tall", side="left")
y0, y1, z0, z1 = holes[2]
dim_v(px(y1) + 14, z0, z1, f"{z1-z0:.2f} tall")
# bottom edge height
dim_v(px(holes[1][0]) + 30, 0, holes[1][2], f"{holes[1][2]:.2f} from bottom")

# positions from the front edge (chain below the wall)
base = pz(0) + 34
for i, (y0, y1, z0, z1) in enumerate(holes):
    zz = base + i * 30
    ln(px(0), zz, px(y0), zz, BLUE, 1.2)
    ln(px(0), zz - 5, px(0), zz + 5, BLUE, 1.2)
    ln(px(y0), zz - 5, px(y0), zz + 5, BLUE, 1.2)
    ln(px(y0), pz(z0), px(y0), zz, BLUE, 0.8, 'stroke-dasharray="2 3"')
    t(px(y0) + 8, zz + 5, f"{y0:.2f} from front edge to {NAMES[i]}", 13, BLUE, "start")

# table
ty = base + 3 * 30 + 30
t(40, ty, "Opening", 14, INK, "start", 900)
cols = [(260, "Previous (Y range × Z range)"), (620, "New (Y range × Z range)"), (980, "Size")]
for x, h in cols:
    t(x, ty, h, 14, INK, "start", 900)
for i, ((y0, y1, z0, z1), (a0, a1, b0, b1)) in enumerate(zip(holes, OLD)):
    yy = ty + 26 + i * 24
    t(40, yy, NAMES[i], 14, INK, "start", 400)
    t(260, yy, f"{a0:.2f}–{a1:.2f} × {b0:.2f}–{b1:.2f}", 14, RED, "start", 400)
    t(620, yy, f"{y0:.2f}–{y1:.2f} × {z0:.2f}–{z1:.2f}", 14, BLUE, "start", 700)
    t(980, yy, f"{a1-a0:.1f}×{b1-b0:.1f} → {y1-y0:.1f}×{z1-z0:.1f}", 14, INK, "start", 700)
t(40, ty + 26 + 3 * 24 + 8, "Y = distance from the case's outer front face. Z = height from the case's bottom face.", 12, MUTED, "start", 400)
o.append("</svg>")
(Path(__file__).with_name("case_side_openings.svg")).write_text("\n".join(o))
print(holes)
