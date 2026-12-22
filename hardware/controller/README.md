# Host controller case

OpenSCAD source: `controller_case.scad` (every dimension is a parameter at the top). A hand-held box
for the four-button host controller ([plan](../../docs/plans/host-controller.md)): four 30 mm arcade
buttons in a 2 × 2 grid, A B on the far row, C D nearest the player, cable out of the back.

![Controller case with the four buttons](controller_preview.png)

Outside **110 × 110 × 46 mm** (shell 43 mm + 3 mm bottom plate), 6 mm corner radius, rounded top edge.
Buttons on a 46 mm grid (12 mm between bezels). A, B, C and D are debossed beside each button.

| File | Print | Notes |
|---|---|---|
| `controller_shell.stl` | **top face down** (as exported) | Top panel 3 mm for the snap-in clips, 4 button holes (30.2 mm), corner posts for M3 inserts, cable hole in the back wall |
| `controller_bottom.stl` | flat (as exported) | Locating lip, 4 counterbored screw holes, zip-tie anchor for the cable, recesses for 4 rubber feet |

PLA or PETG, 0.2 mm layers, 3–4 walls, 20% infill. No supports. Print the shell in black (or any
colour that doesn't fight the buttons); fill the letters with paint or a paint pen if you want them to pop.

![Exploded view: shell over the bottom plate, zip-tie anchor at the cable hole](controller_exploded.png)

## Parts

| What | Part | Notes |
|---|---|---|
| Buttons (×4) | **Sanwa OBSF-30**, red, blue, green, yellow | Snap-in, 30 mm hole, panel 2–3.9 mm (ours is 3). Other 30 mm arcade buttons fit; screw-nut ones too |
| Screws (×4) | **M3 heat-set insert** in each post + **M3 × 8 button-head** (ISO 7380) | Insert hole 4.0 mm Ø, 6 mm deep (same inserts as the hub case). The plate is 3 mm, so 8 mm screws reach 5 mm into the insert |
| Cable | 5- or 6-core, 22–26 AWG, about 5–6 mm across | 6.0 mm hole in the back wall. A zip tie (up to 3.6 mm wide) through the anchor on the plate, round the cable, takes the pull |
| Plug | GX12-5 **plug** on the hub end | Pin 1 A (red), 2 B (blue), 3 C (green), 4 D (yellow), 5 GND |
| Feet (×4) | 10 mm self-adhesive rubber bumpers | Optional, 0.6 mm recesses |
| Wiring | 2.8 mm (0.110") quick-disconnect terminals | One wire from each button's NO tab to its pin; COM tabs daisy-chained to GND |

## Build

1. Press the inserts into the four posts with a soldering iron, flush with the open edge.
2. Snap the buttons in from the top: **A red** back left, **B blue** back right, **C green** front
   left, **D yellow** front right (seen from above, cable away from you).
3. Feed the cable in through the back hole, leave about 10 cm inside, and zip-tie it to the anchor on
   the bottom plate. Crimp the terminals and push them onto the switches.
4. Check each button with a meter between its pin and GND on the plug, then screw the plate on.

## Changing it

- **Detachable cable:** `gx12_socket = true` swaps the cable hole for a 12.2 mm GX12 socket hole
  (then use a plug-to-plug lead).
- **24 mm buttons:** set `btn_hole = 24.2`, `btn_bezel = 28`, `btn_pitch = 38`, and shrink `out_w` /
  `out_d` to about 92.
- **Deeper buttons:** `btn_depth` (36) is checked against `in_h` (40 mm inside, 2 mm spare).
  Adafruit's 30 mm buttons are about 38 mm deep: set `btn_depth = 38`, which still fits.

Rebuild:

```bash
openscad -D 'part="shell"'  -o controller_shell.stl  controller_case.scad
openscad -D 'part="bottom"' -o controller_bottom.stl controller_case.scad
openscad -o controller_preview.png --imgsize=1600,1200 --camera=55,55,20,55,0,25,320 --colorscheme=Tomorrow controller_case.scad
```
