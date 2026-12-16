# Buzzard HAT (concept, v0.2)

A board that plugs onto the Pi's 40-pin header and replaces the hand-wired perfboard: the five button
inputs, the power button, the LED ring driver and a CPU fan, with a connector for each wire to the
case's panel sockets. **Not for the current build. It hasn't been ordered or tested.**

![Top](render-top.png)

| | |
|---|---|
| ![Bottom](render-bottom.png) | ![Schematic](schematic.png) |

## What's on it

| | |
|---|---|
| **Buttons H R G B Y** (J2–J6) | 1 kΩ in series + 100 nF to ground per input, same as the perfboard design. GPIO 26, 5, 6, 13, 19 |
| **Power button** (J7) | straight to GPIO3 for `dtoverlay=gpio-shutdown` (no resistor: GPIO3's 1.8k pull-up needs a hard short) |
| **LED ring** (J8: 5V, DIN, GND) | GPIO10 → 74AHCT1G125 level shifter → 330 Ω → ring. The shifter is built in, so the flicker fallbacks in `docs/wiring.md` aren't needed. 5 V through a 0.75 A resettable fuse, 100 µF ceramic bulk cap |
| **CPU fan** (J9: +5V, −) | A 30 × 30 mm 5 V fan (3007 or 3010) screws on top, over a 27 mm hole, and blows straight down onto the Pi's CPU, the way the official PoE HAT's fan does. GPIO18 (pin 12) switches it through an AO3400A MOSFET (100 Ω gate, 100 kΩ pull-down so it's off at boot), with a Schottky across the fan and 10 µF on 5 V. Bridge solder jumper **JP1** and it simply runs whenever the Pi is on (then Q1, R7, R8 can be left off) |
| **Connectors** | JST-XH 2.5 mm, or solder the wires from the panel sockets straight into the holes |
| **Board** | 65 × 56.5 mm Raspberry Pi HAT outline, 4 × M2.5 holes, 2 layers, ground pour on both, all parts on top except the 2×20 socket underneath. 0805 parts with hand-solder pads. No copper within 1 mm of the fan hole |

Not a certified HAT: no ID EEPROM (pins 27/28 unused).

## Files

| File | What |
|---|---|
| `buzzard-hat.kicad_pcb` / `.kicad_pro` | The board. Opens in KiCad 7, 8 or 9 |
| `buzzard.pretty/`, `fp-lib-table` | The fan-mount footprint (4 holes on a 24 mm square, 27 mm air hole, 30 mm outline) |
| `buzzard-hat-gerbers.zip` | Gerbers + drill files, ready to upload to JLCPCB, PCBWay, OSH Park… |
| `fit-check-1to1.pdf` | Print at **100 % (actual size)** and lay it on the Pi: the 40 header holes and 4 mounting holes should line up, and the fan's round hole should sit over the CPU (the big square chip with the metal lid) |
| `schematic.svg` / `.png` | The circuit (drawn by `make_schematic.py`; there's no KiCad schematic file) |
| `bom.csv` | Parts list |
| `drc-report.txt` | KiCad design-rule check: 0 violations, 0 unconnected pads |
| `make_hat.py` | Builds the whole board from code: places parts, sets nets, autoroutes (Freerouting), pours ground, runs DRC |
| `render_hat.py` | The preview images |

## The fan

- **Position:** centred 29.5 mm from the left edge and 31 mm from the header edge, my estimate of the
  Pi 4's CPU position from its standard layout (not taken from a published drawing). The 27 mm hole
  is much bigger than the 15 mm CPU, so a few mm off still blows on it, but check with the 1:1 print.
  To move it, change `FAN_C` in `make_hat.py` and rebuild.
- **Fan:** any 30 × 30 mm 5 V fan, 7 mm (3007) or 10 mm (3010) thick, up to about 0.2 A. Mount it
  label side up so it blows down; screws M3 (or M2.5) through the corner holes with nuts underneath.
- **Plug:** J9 is a 2-pin 2.54 mm header, which fits the Dupont plugs most Pi fans come with. Fans
  with a JST-PH plug: cut it off and solder the wires into J9 (red to +).
- **Control:** with Q1 fitted, add `dtoverlay=gpio-fan,gpiopin=18,temp=60000` to `config.txt` and
  the kernel turns the fan on above 60 °C. Or bridge JP1 for always on.
- **Case:** today's lid vents sit beside the fan, not over it. If this HAT gets built, add a vent
  grille in the lid above the fan so it pulls in cooler air.

## Fit in the case

- Stacks on the Pi with **M2.5 × 11 mm standoffs** and a standard 8.5 mm 2×20 female socket.
  The HAT's top sits about 21 mm above the case floor; a 10 mm fan on top reaches about 31 mm, still
  well under the lid (about 43 mm inside) and the LED ring.
- It stops at 65 mm, so it doesn't cover the Pi's USB/Ethernet stack.
- The perfboard standoffs in the case would just go unused.

## Before ordering

1. Print `fit-check-1to1.pdf` at 100 % and check it against a real Pi 4: header holes and mounting holes.
2. Check `bom.csv` footprints against the actual parts you buy (especially the fuse and the cap's
   diameter and pin spacing).
3. Open it in KiCad and look it over. The routing is the autorouter's; it's valid (DRC clean) but not
   hand-tuned.

Ordering: upload `buzzard-hat-gerbers.zip`; 2 layers, 1.6 mm, any colour (renders show purple),
HASL or ENIG. Five boards are typically a few dollars plus shipping.

## Rebuilding

```bash
sudo apt install kicad kicad-footprints        # KiCad 7+, with its Python module
python3 make_hat.py place
java -jar freerouting-1.9.0.jar -de build/buzzard-hat.dsn -do build/buzzard-hat.ses -mp 40
KICAD7_FOOTPRINT_DIR=/usr/share/kicad/footprints python3 make_hat.py finish
python3 render_hat.py && python3 make_schematic.py
kicad-cli pcb export gerbers --output gerbers/ buzzard-hat.kicad_pcb
kicad-cli pcb export drill --output gerbers/ buzzard-hat.kicad_pcb
```
