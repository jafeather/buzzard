# Hub case

OpenSCAD source: `buzzer_hub_case.scad` (every dimension is a parameter at the top).
Outside size about 155 × 105 × 47 mm (lid adds 3 mm). Interior 150 × 100 × 45 mm. A battery
version is in the same file (`battery = true`, [below](#battery-version)).

| File | Print | Notes |
|---|---|---|
| `case_base.stl` | as-is (floor down) | Pi standoffs, perfboard standoffs, port openings, 5 GX12 holes on the back |
| `case_lid.stl` | plate down | 4 counterbored screw holes, vents over the Pi, hole for the lens |
| `case_lens.stl` | flange down, **white** (or natural) filament | 1 mm over the LEDs; the 16-LED ring sits in its pocket |
| `case_fit_test.stl` | as-is | bottom 30 mm of the base only: check ports and standoffs before the full print |

### Battery version

![Battery version, lid off (orange: the UPS board and cells; purple: the Buzzard HAT with its fan)](buzzer_hub_battery_preview.png)

Set `battery = true` (or pass `-D battery=true`) for the build with a built-in battery: a
**Waveshare UPS HAT (E)** with 4 × 21700 cells standing in a bay on the left, *beside* the Pi.
It needs the Buzzard HAT v0.4+ (`hardware/hat`): the UPS feeds 5 V into the HAT's XT30 (J10) and its
fuel gauge talks to the Pi over the HAT's I2C plug (J11).

| File | Print | Notes |
|---|---|---|
| `case_base_battery.stl` | as-is (floor down) | UPS bay with a locating fence, the UPS's USB-C (CHARGE) and ON/OFF switch in the front wall, shutdown button moved to the front right, Pi's own USB-C closed |
| `case_lid_battery.stl` | plate down | adds a grille over the HAT's fan and vents over the UPS board |
| `case_fit_test_battery.stl` | as-is | bottom 30 mm: Pi ports, standoffs, the UPS fence |
| `case_lens.stl` | as above | unchanged |

- **Size:** outside about 202 × 105 × 64 mm (lid adds 3 mm), up from 155 × 105 × 47. Wider for the
  UPS plus a 20 mm gap for the HAT's side-entry button plugs, taller because the cells sit two deep
  under the UPS board (about 56 mm in all).
- **Measure your UPS first.** Waveshare gives only the board's 88 × 56 mm outline, so `ups_board_z`
  (board top above the floor, 47 mm here) and `ups_top` (its tallest part, 56 mm) are estimates from
  photos. They set the height of the CHARGE and switch openings and the inside height. Print
  `case_fit_test_battery.stl`, or just the front wall, before the whole base.
- **The UPS sits with its ports edge against the front wall** (USB-C 1.5 mm behind it, the switch
  knob just proud of the outside). The fence stops it sliding and the lid stops it lifting: add a
  strip of foam on top if it rattles. Remove the four standoffs on top of the UPS board (they're for a
  Pi on top).
- **Charging:** plug a USB-C PD charger (Waveshare suggests 40 W, or the Pi's 27 W supply) into
  CHARGE. The Pi's own USB-C is covered on purpose: on battery, power must only come through the HAT.
- **Turning it off:** press the shutdown button, wait for the Pi to halt, then slide the UPS to OFF.
  A halted Pi still drains the cells.
- **Cells:** 4 matched 21700s (same brand and batch) from a reputable seller; print the base in PETG
  or ASA rather than PLA, since the UPS board warms up while charging.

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
