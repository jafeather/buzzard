"""Realistic-looking top/bottom previews of the HAT (KiCad 7 has no 3D render on the command line).

Plots each layer to SVG with KiCad, rasterizes them as masks and composites them:
purple solder mask, lighter where copper is underneath, gold (ENIG) pads, white silkscreen.

    python3 render_hat.py      # -> render-top.png, render-bottom.png
"""
import io
import os
import tempfile

import cairosvg
import pcbnew
from PIL import Image, ImageChops, ImageDraw, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
PCB = os.path.join(HERE, "buzzard-hat.kicad_pcb")
W_MM, H_MM, PX = 65.0, 56.5, 20          # px per mm
MARGIN = 3.0

MASK = (64, 22, 98)          # purple solder mask
MASK_CU = (92, 42, 130)      # mask over copper
PAD = (222, 184, 92)         # ENIG gold
SILK = (245, 240, 230)
HOLE = (20, 12, 24)
BG = (255, 255, 255)


def plot_layers(board, layers, outdir):
    pc = pcbnew.PLOT_CONTROLLER(board)
    po = pc.GetPlotOptions()
    po.SetOutputDirectory(outdir)
    po.SetPlotFrameRef(False)
    po.SetBlackAndWhite(True)
    po.SetMirror(False)
    po.SetScale(1)
    po.SetAutoScale(False)
    po.SetDrillMarksType(pcbnew.DRILL_MARKS_NO_DRILL_SHAPE)
    po.SetSkipPlotNPTH_Pads(False)
    files = {}
    for name, layer in layers.items():
        pc.SetLayer(layer)
        pc.OpenPlotfile(name, pcbnew.PLOT_FORMAT_SVG, name)
        pc.PlotLayer()
        files[name] = pc.GetPlotFileName()
        pc.ClosePlot()
    return files


def mask_png(svg_path, page_w_mm, page_h_mm):
    """Rasterize a KiCad SVG plot; returns an 'L' mask (255 = drawn) cropped to the board."""
    png = cairosvg.svg2png(url=svg_path, output_width=int(page_w_mm * PX), output_height=int(page_h_mm * PX),
                           background_color="white")
    im = ImageChops.invert(Image.open(io.BytesIO(png)).convert("L"))   # invert first: crop pads with 0
    m = MARGIN * PX
    return im.crop((int(-m), int(-m), int(W_MM * PX + m), int(H_MM * PX + m)))


def board_shape(mirror=False):
    """Board outline with the fan's air hole cut out."""
    from make_hat import FAN_C, FAN_CUTOUT_D
    size = (int((W_MM + 2 * MARGIN) * PX), int((H_MM + 2 * MARGIN) * PX))
    m = Image.new("L", size, 0)
    o = MARGIN * PX
    d = ImageDraw.Draw(m)
    d.rounded_rectangle((o, o, o + W_MM * PX, o + H_MM * PX), radius=3 * PX, fill=255)
    cx = (W_MM - FAN_C[0]) if mirror else FAN_C[0]
    cx, cy, r = (cx + MARGIN) * PX, (FAN_C[1] + MARGIN) * PX, FAN_CUTOUT_D / 2 * PX
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=0)
    return m


def holes(board, mirror):
    size = (int((W_MM + 2 * MARGIN) * PX), int((H_MM + 2 * MARGIN) * PX))
    m = Image.new("L", size, 0)
    d = ImageDraw.Draw(m)

    def dot(x, y, r):
        x = W_MM - x if mirror else x
        cx, cy = (x + MARGIN) * PX, (y + MARGIN) * PX
        d.ellipse((cx - r * PX, cy - r * PX, cx + r * PX, cy + r * PX), fill=255)

    for fp in board.GetFootprints():
        for p in fp.Pads():
            ds = p.GetDrillSize()
            if ds.x > 0:
                pos = p.GetPosition()
                dot(pcbnew.ToMM(pos.x), pcbnew.ToMM(pos.y), pcbnew.ToMM(ds.x) / 2)
    for t in board.GetTracks():
        if t.GetClass() == "PCB_VIA":
            pos = t.GetPosition()
            dot(pcbnew.ToMM(pos.x), pcbnew.ToMM(pos.y), pcbnew.ToMM(t.GetDrillValue()) / 2)
    return m


def render(board, side, files, page):
    mirror = side == "bottom"
    cu, mk, sk = (files["F_Cu"], files["F_Mask"], files["F_Silk"]) if not mirror else \
                 (files["B_Cu"], files["B_Mask"], files["B_Silk"])
    cu_m, mask_open, silk_m = (mask_png(f, *page) for f in (cu, mk, sk))
    if mirror:
        cu_m, mask_open, silk_m = (im.transpose(Image.FLIP_LEFT_RIGHT) for im in (cu_m, mask_open, silk_m))
        # the margin is symmetric, so flipping the cropped image mirrors about the board centre
    shape = board_shape(mirror)
    img = Image.new("RGB", shape.size, BG)
    # soft shadow
    shadow = shape.filter(ImageFilter.GaussianBlur(PX * 0.6))
    img.paste((200, 196, 205), (int(PX * 0.4), int(PX * 0.6)), shadow)
    img.paste(MASK, (0, 0), shape)
    img.paste(MASK_CU, (0, 0), ImageChops.multiply(cu_m, shape))
    img.paste(PAD, (0, 0), ImageChops.multiply(mask_open, shape))
    img.paste(SILK, (0, 0), ImageChops.multiply(ImageChops.subtract(silk_m, mask_open), shape))
    img.paste(HOLE, (0, 0), ImageChops.multiply(holes(board, mirror), shape))
    return img


def main():
    board = pcbnew.LoadBoard(PCB)
    tmp = tempfile.mkdtemp()
    files = plot_layers(board, {"F_Cu": pcbnew.F_Cu, "F_Mask": pcbnew.F_Mask, "F_Silk": pcbnew.F_SilkS,
                                "B_Cu": pcbnew.B_Cu, "B_Mask": pcbnew.B_Mask, "B_Silk": pcbnew.B_SilkS}, tmp)
    page = (297.0, 210.0)  # A4 landscape, the default page; the board sits at the page origin
    for side in ("top", "bottom"):
        render(board, side, files, page).save(os.path.join(HERE, f"render-{side}.png"))
        print("wrote", f"render-{side}.png")


if __name__ == "__main__":
    main()
