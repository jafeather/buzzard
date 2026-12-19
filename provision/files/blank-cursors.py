#!/usr/bin/env python3
"""Install an invisible cursor theme, "buzzard-blank", for the TV.

The TV page hides the pointer with CSS, but the compositor (cage) and Chromium still draw one at
startup, after a page reload, or when a mouse or a remote with a touchpad is plugged in. With
XCURSOR_THEME=buzzard-blank (set in buzzard-kiosk.service) every cursor is a single transparent
pixel, so nothing ever shows on the TV.

Usage: blank-cursors.py [icons dir, default /usr/share/icons]
"""
import os
import struct
import sys

NAMES = """default left_ptr arrow top_left_arrow pointer hand hand1 hand2 text xterm ibeam vertical-text
wait watch progress left_ptr_watch half-busy crosshair cross tcross move fleur grab grabbing
openhand closedhand dnd-move dnd-copy dnd-link dnd-none not-allowed no-drop forbidden circle help
question_arrow whats_this context-menu cell plus alias copy link col-resize row-resize all-scroll
size_all size_hor size_ver size_bdiag size_fdiag split_h split_v n-resize e-resize s-resize
w-resize ne-resize nw-resize se-resize sw-resize ew-resize ns-resize nesw-resize nwse-resize
top_side bottom_side left_side right_side top_left_corner top_right_corner bottom_left_corner
bottom_right_corner sb_h_double_arrow sb_v_double_arrow h_double_arrow v_double_arrow zoom-in
zoom-out pirate X_cursor right_ptr center_ptr draft pencil color-picker""".split()

IMAGE = 0xFFFD0002


def xcursor(size: int = 24) -> bytes:
    """An Xcursor file holding one fully transparent 1x1 image."""
    toc_pos = 16 + 12                                  # file header, then one table entry
    header = struct.pack("<4sIII", b"Xcur", 16, 0x10000, 1)
    toc = struct.pack("<III", IMAGE, size, toc_pos)
    # image chunk: header size, type, subtype (nominal size), version, w, h, xhot, yhot, delay
    image = struct.pack("<IIIIIIIII", 36, IMAGE, size, 1, 1, 1, 0, 0, 0) + struct.pack("<I", 0)
    return header + toc + image


def main() -> int:
    root = os.path.join(sys.argv[1] if len(sys.argv) > 1 else "/usr/share/icons", "buzzard-blank")
    cur = os.path.join(root, "cursors")
    os.makedirs(cur, exist_ok=True)
    data = xcursor()
    with open(os.path.join(cur, "default"), "wb") as f:
        f.write(data)
    for name in NAMES:
        path = os.path.join(cur, name)
        if name != "default" and not os.path.lexists(path):
            os.symlink("default", path)
    with open(os.path.join(root, "index.theme"), "w") as f:
        f.write("[Icon Theme]\nName=buzzard-blank\nComment=Invisible cursors for the Buzzard TV\n")
    print(f"installed {root} ({len(NAMES)} cursor names)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
