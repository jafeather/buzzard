# Hub case

OpenSCAD source: `buzzer_hub_case.scad` (every dimension is a parameter at the top).
Outside size about 155 × 105 × 47 mm (lid adds 3 mm). Interior 150 × 100 × 45 mm.

| File | Print | Notes |
|---|---|---|
| `case_base.stl` | as-is (floor down) | Pi standoffs, perfboard standoffs, port openings, 5 GX12 holes on the back |
| `case_lid.stl` | plate down | 4 counterbored screw holes, vents over the Pi, hole for the lens |
| `case_lens.stl` | flange down, **white** (or natural) filament | 1 mm over the LEDs; the 16-LED ring sits in its pocket |
| `case_fit_test.stl` | as-is | bottom 30 mm of the base only: check ports and standoffs before the full print |

PLA or PETG, 0.2 mm layers, 3–4 walls (the screw bosses and standoffs take load), 20% infill.
No supports needed.

## Fasteners

| What | Fastener | Hole in the print | Notes |
|---|---|---|---|
| Lid → base (×4) | **M3 heat-set insert** in each corner post + **M3 × 6 button-head** screw (ISO 7380) | Insert hole 4.0 mm Ø, 6 mm deep. Lid: 3.4 mm clearance, 6.4 mm Ø × 1.4 mm counterbore | Insert: M3, outer Ø about 4.5–4.7 mm, length **≤ 5.7 mm** (e.g. the common "M3 × 5.7 × 4.6" or M3 × 4 × 5 sizes); press flush with a soldering iron. **Use 6 mm screws**: an 8 or 10 mm screw bottoms out in the 6 mm hole before the lid is tight |
| Pi → standoffs (×4) | **M2.5 × 6** pan/button head, self-tapping into the plastic | 2.2 mm pilot, 6.4 mm deep, 5 mm standoffs | M2.5 × 8 is too long (bottoms out). Brass M2.5 heat-set inserts won't fit these pilots |
| Perfboard → standoffs (×4) | **M2 × 5** (M2 × 6 also fits), self-tapping | 2.0 mm pilot, 6.4 mm deep, 5 mm standoffs | Standoffs assume holes 46 × 66 mm apart (2 mm in from each edge of a 5 × 7 cm board): measure yours |
| GX12 sockets (×5) | the socket's own M12 nut | 12.2 mm Ø, 2.4 mm wall | Back wall, labeled H R G B Y from the back |
| Shutdown button | the button's own nut | 16.2 mm Ø, front wall | Spare 16 mm buzzer-handle button |
| Feet (×4) | 10 mm self-adhesive rubber bumpers | 10.4 mm Ø × 0.6 mm recesses | Optional |

Pilot holes are sized for screws driven straight into the plastic: go slowly, don't over-tighten.
If a standoff hole strips, a drop of CA glue and a fresh pass fixes it.

## Assembly order

1. Press the 4 heat-set inserts into the base's corner posts (soldering iron at about 220 °C for
   PLA, a little hotter for PETG), flush with the top of the posts.
2. Mount the GX12 sockets and the shutdown button; wire them to the perfboard (`docs/wiring.md`).
3. Screw down the perfboard, then the Pi.
4. Press the LED ring into the lens pocket, LEDs facing the lens; drop the lens into the lid from
   above (the flange sits on top).
5. Connect the ring wires, then screw the lid on with the M3 × 6 screws.
