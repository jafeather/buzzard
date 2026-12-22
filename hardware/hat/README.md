# Buzzard HAT (concept, v0.5, all through-hole)

A board that plugs onto the Pi's 40-pin header and replaces the hand-wired perfboard: the button
inputs (a four-button A B C D controller in place of the host button, plus the four remotes), the power button, the LED ring driver and a CPU fan, with a connector for each wire to the
case's panel sockets. v0.5 replaces the host button's 2-pin socket with a **5-pin controller socket** (J2) for
the planned four-button controller ([docs/plans/host-controller.md](../../docs/plans/host-controller.md)), an optional
**NFC reader header** (J12) for a PN532 module, and a **spare-pins header** (J13). J13 took the mascot's spot, so the
front no longer carries the logo; the board name is on the back. v0.4 added a **battery input**: 5 V and I2C from a UPS board (Waveshare UPS HAT (E))
mounted *beside* the Pi instead of under it (see [Battery input](#battery-input)). **Not for the current build. It hasn't been ordered or tested.**

![Top](render-top.png)

| | |
|---|---|
| ![Bottom](render-bottom.png) | ![Schematic](schematic.png) |

## What's on it

| | |
|---|---|
| **Controller A B C D** (J2: A, B, C, D, GND) | 5-pin side-entry JST-PH at the top of the **left edge**, wired to a GX12-5 socket in the case's old H hole. A is on the old host button's pin, **GPIO26** (pin 37); B, C, D are on **GPIO16, 20, 21** (pins 36, 38, 40), which nothing used before. 1 kΩ in series + 100 nF to ground per input (R1/C1 for A; R11–R13 / C9–C11 for B–D, in the strip beside the connectors) |
| **Remotes R G B Y** (J3–J6) | 2-pin side-entry JST-PH on the left edge, openings facing the open middle of the case (towards the GX12 sockets), not the front wall. Same 1 kΩ + 100 nF per input as the perfboard design. GPIO 19, 13, 6, 5 (header pins 35, 33, 31, 29), unchanged |
| **Power button** (J7) | Top-entry JST-XH. Straight to GPIO3 for `dtoverlay=gpio-shutdown` (no resistor: GPIO3's 1.8k pull-up needs a hard short) |
| **LED ring** (J8: 5V, DIN, GND) | Top-entry JST-XH. GPIO10 → 74AHCT125 (DIP-14 in a socket, one of its 4 gates; the spare 3 are switched off) → 330 Ω → ring. The shifter is built in, so the flicker fallbacks in `docs/wiring.md` aren't needed. 5 V through a resettable fuse (MF-RHT070, 0.7 A hold; see [First build](#first-build)), 470 µF bulk cap |
| **CPU fan** (J9: +5V, −) | A 30 × 30 mm 5 V fan (3007 or 3010) screws on top, over a 27 mm hole, and blows straight down onto the Pi's CPU, the way the official PoE HAT's fan does. GPIO18 (pin 12) switches it through a PN2222A transistor (330 Ω base, about 7.5 mA from the pin, 10 kΩ pull-down so it's off at boot), with a 1N5819 across the fan and 10 µF on 5 V. Put a jumper cap on **JP1** and it simply runs whenever the Pi is on (then Q1, R7, R8 can be left off) |
| **Battery input** (J10: XT30; J11: GND, SDA, SCL) | Top-entry XT30 (keyed, so the plug can't go in backwards) at the top right, feeding header pins 2 + 4 through a hand-routed 1.2–1.5 mm 5 V trunk. Top-entry JST-XH for the battery monitor on the Pi's spare I2C bus (GPIO22/23 = header pins 15/16, `dtoverlay=i2c6,pins_22_23`), with 4.7 kΩ pull-ups (R9, R10) to 3.3 V (pin 17). Leave J10 empty to keep running from the Pi's own USB-C |
| **NFC reader, optional** (J12: GND, 3V3, TX, RX) | 1×4 2.54 mm pin header in the left strip, for a PN532 module (e.g. the common red "NFC Module V3") on the Pi's UART: GPIO14 TXD (pin 8) and GPIO15 RXD (pin 10), which nothing used before, powered from 3.3 V (pin 17, ~0.15 A while reading). The pins are in the same order as the module's 4-pin header and TX/RX are named for the module's pins, so a straight female-female 4-wire Dupont lead fits (module TX → Pi RXD). Leave J12 unfitted if you don't use it. Details below |
| **Spare pins, optional** (J13, 2×3: 5V, 3V3 / GND, GPIO4 / GPIO12, GPIO17) | 2.54 mm header at the bottom right for later add-ons: a buzzer or small speaker on GPIO12 (hardware PWM), status LEDs, a 1-Wire temperature sensor on GPIO4. Labels beside the pins. No resistors on these lines: add your own (e.g. a series resistor for an LED). GPIO27, 24 and 25 are also free on the Pi but didn't fit |
| **Connectors** | Button sockets J2–J6 are **JST-PH 2.0 mm** (a 5-pin plus four 2-pin JST-XH don't fit down the 56 mm edge); the rest are JST-XH 2.5 mm. Or solder the wires from the panel sockets straight into the holes |
| **Board** | 65 × 56.5 mm Raspberry Pi HAT outline, 4 × M2.5 holes, 2 layers, ground pour on both, all parts on top except the 2×20 socket underneath. **All through-hole** (standing ¼ W resistors, disc ceramics, DIP socket, TO-92): nothing needs surface-mount tools. No copper within 1 mm of the fan hole |

Not a certified HAT: no ID EEPROM (pins 27/28 unused). A no-tracks strip on the bottom layer along the top edge keeps the ground pour joined to every GND pin on the header's edge row.

## Files

| File | What |
|---|---|
| `buzzard-hat.kicad_pcb` / `.kicad_pro` | The board. Opens in KiCad 7, 8 or 9 |
| `buzzard.pretty/`, `fp-lib-table` | The fan-mount footprint (4 holes on a 24 mm square, 27 mm air hole, 30 mm outline) the silkscreen logo (the mascot's head, traced from the app icon; not placed since v0.5, its spot went to J13) and the NFC header without its pin-1 corner mark |
| `buzzard-hat-gerbers.zip` | Gerbers + drill files, ready to upload to JLCPCB, PCBWay, OSH Park… |
| `fit-check-1to1.pdf` | Print at **100 % (actual size)** and lay it on the Pi: the 40 header holes and 4 mounting holes should line up, and the fan's round hole should sit over the CPU (the big square chip with the metal lid) |
| `schematic.svg` / `.png` | The circuit (drawn by `make_schematic.py`; there's no KiCad schematic file) |
| `bom.csv` | Parts list |
| `fab-check.txt` | Plated-hole copper ring of every pad against JLCPCB's limits (1 oz passes; 2 oz doesn't) |
| `drc-report.txt` | KiCad design-rule check: 0 violations, 0 unconnected pads |
| `make_hat.py` | Builds the whole board from code: places parts, sets nets, autoroutes (Freerouting), pours ground, runs DRC |
| `render_hat.py` | The preview images |

## The fan

- **Position:** centred 29.5 mm from the left edge and 31 mm from the header edge, an estimate of the
  Pi 4's CPU position (not taken from a published drawing). An outside review against Raspberry Pi's
  mechanical drawing put the CPU centre about 7.5 mm away; laid on a real Pi 4, the 1:1 print shows
  it about 4 mm closer to the header than the hole's centre. That's well inside the 27 mm hole and
  cools fine, so it stays. Centring it would push the fan into the R1–R5 / C1–C5 filter rows.
  `FAN_C` in `make_hat.py` sets it.
- **Fan:** any 30 × 30 mm 5 V fan, 7 mm (3007) or 10 mm (3010) thick, up to about 0.2 A. Mount it
  label side up so it blows down; screws M3 (or M2.5) through the corner holes with nuts underneath.
- **Plug:** J9 is a 2-pin 2.54 mm header, which fits the Dupont plugs most Pi fans come with. Fans
  with a JST-PH plug: cut it off and solder the wires into J9 (red to +).
- **Control:** for the first build, put a jumper cap on **JP1** (always on) and leave Q1/R7/R8 off.
  With Q1 fitted, add `dtoverlay=gpio-fan,gpiopin=18,temp=60000` to `config.txt` and
  the kernel turns the fan on above 60 °C. Or put a jumper cap on JP1 for always on.
- **Case:** today's lid vents sit beside the fan, not over it. If this HAT gets built, add a vent
  grille in the lid above the fan so it pulls in cooler air.

## Battery input

For a built-in battery ([docs/plans/battery.md](../../docs/plans/battery.md)): a UPS board with its own
cells, charger and fuel gauge sits flat in a battery bay beside the Pi, and two short cables join it to
the HAT. The first choice is the **Waveshare UPS HAT (E)** (4 × 21700 in series, USB-C PD charging up to
40 W while playing, 5 V 6 A out, fuel gauge and auto-restart at I2C 0x2D). It's meant to sit *under* a Pi
on pogo pins; used beside it, the pogo pins aren't used and the cables are soldered to its pads instead.

| Cable | From the UPS board | To the HAT |
|---|---|---|
| Power: 16–18 AWG, about 15 cm, XT30 female on the HAT end | 5 V and GND pads (the pogo-pin / pin-header holes; Waveshare's FAQ suggests soldering a header there) | J10 (+ is the round pad on the left, marked on the silkscreen) |
| Monitor: 3 thin wires, JST-XH 3-pin on the HAT end | GND, SDA, SCL pads | J11 (marked GND, SDA, SCL; GND is the square pad at the bottom) |

Then add `dtoverlay=i2c6,pins_22_23` to `config.txt`; the UPS should show at 0x2D with
`sudo i2cdetect -y 6`. (Not I2C1: GPIO3 is the power button.)

- **Never plug in the Pi's own USB-C while J10 is connected.** The two supplies would push against each
  other. The case blocks the Pi's USB-C opening in the battery version; charge through the UPS board's USB-C.
- **Check the UPS board's pads with a meter before connecting.** Waveshare doesn't publish a schematic,
  so which pad carries 5 V, SDA and SCL must be confirmed on the real board, and so must the I2C pull-up
  voltage (it has to be 3.3 V, or nothing, because the Pi's pins aren't 5 V tolerant).
- **Current:** the Pi, ring and fan together peak around 3–3.5 A. The XT30 is good for 15 A+ and the
  trunk is 1.5 mm wide (1.2 mm where it squeezes past pin 1 and J2), roughly 3.5–4 A for a 20 °C rise on
  standard 1 oz copper (IPC-2221), so there's some margin. **Order 1 oz.** 2 oz isn't a drop-in upgrade:
  JLCPCB needs a wider ring around plated holes at 2 oz (0.254 mm), and the JST-PH pads have 0.225 mm
  (see `fab-check.txt`).
- Software: reading the battery level (for `/diag`, the host page and MCP) and the low-battery shutdown
  aren't written yet.

## NFC reader (optional)

For NFC cards that start a game (a card per topic, age group or school subject). The hub recognises
cards today; what they do comes later ([docs/nfc.md](../../docs/nfc.md)).

- **Why UART:** the Pi 4's I2C hardware has a clock-stretching bug that the PN532 trips over; its UART
  is the dependable link (libnfc's `pn532_uart` driver, or Adafruit's CircuitPython PN532 library over
  serial). The Pi's main I2C bus is out anyway (GPIO3 is the power button). If you'd rather try I2C,
  the module can share the battery monitor's bus on J11 (`i2c6`, PN532 at 0x24, UPS at 0x2D).
- **Module:** set its two interface switches to **HSU** (both off; check the silkscreen on yours) with
  the module unpowered. Power it from 3.3 V (J12 pin 2), so its signals stay at 3.3 V like the Pi's.
- **Pi OS:** set `"nfc_reader": true` in `secrets.json` and the installer does this part
  ([docs/nfc.md](../../docs/nfc.md)). By hand (`/boot/firmware/config.txt`): `enable_uart=1` and `dtoverlay=miniuart-bt` (Bluetooth moves
  to the mini UART), then turn off the serial console (`raspi-config` > Interface > Serial: login
  shell *no*, hardware *yes*). The reader is then `/dev/ttyAMA0` at 115200 baud.
- **In the case:** the module's antenna has to sit right under a thin wall (about 2 mm or less of
  plastic) where people tap cards, e.g. under the lid beside the ring. A plugged-in Dupont lead stands
  about 14 mm above J12, about 35 mm above the case floor, under the 43 mm lid. A right-angle header
  is lower if it's tight.

## Fit in the case

- **Orientation in the case:** the header edge faces the back wall (GX12 sockets), the bottom edge
  sits over the Pi's HDMI and USB-C ports by the front wall, and the right edge is by the
  USB/Ethernet stack. So the controller and remote plugs come in from the **left**, from the open middle of the
  case, with nothing against a wall. Only the power-button and ring plugs (top entry) are near the
  front, and they plug in from above.
- **J10 and J11** stand at the top right (the header edge); their cables run left across the HAT to
  the UPS bay in the battery case (`hardware/case`, `battery = true`). A mated XT30 reaches about 16 mm above the HAT (about 37 mm from the case floor),
  still under the 43 mm lid.
- Through-hole leads stick out about 1.5 mm under the HAT; trim them close. A CPU heatsink under the
  fan hole should be no taller than about 8 mm.

- Stacks on the Pi with **M2.5 × 11 mm standoffs** and a standard 8.5 mm 2×20 female socket.
  The HAT's top sits about 21 mm above the case floor; a 10 mm fan on top reaches about 31 mm, still
  well under the lid (about 43 mm inside) and the LED ring.
- It stops at 65 mm, so it doesn't cover the Pi's USB/Ethernet stack.
- The perfboard standoffs in the case would just go unused.

## Before ordering

1. Print `fit-check-1to1.pdf` at 100 % and check it against a real Pi 4: header holes, mounting holes,
   and where the CPU sits under the fan hole. It's made by the same build as the Gerbers.
2. Check `bom.csv` footprints against the actual parts you buy (especially the fuse and the cap's
   diameter and pin spacing, and that your XT30 PCB male has the same polarity as the footprint).
3. Open it in KiCad and look it over. The routing is the autorouter's; it's valid (DRC clean) but not
   hand-tuned.

Ordering (JLCPCB): upload `buzzard-hat-gerbers.zip`; 2 layers, 1.6 mm, **1 oz** outer copper, any
colour (renders show purple), HASL or ENIG. `fab-check.txt` is the plated-hole check for those rules. Five boards are typically a few dollars plus shipping.

## First build

Bring it up in steps, so a mistake in one part can't take out the Pi:

- **Fan:** jumper on JP1 (always on). The transistor's base drive is modest for a 0.2 A fan, so
  leave Q1, R7 and R8 off until the fan's real current is known; with Q1 fitted, check that the fan
  gets close to 5 V when it's on.
- **LED ring fuse:** the MF-RHT070 holds about 0.47 A when warm (70 °C), close to the ring's
  ~0.45 A at the app's brightness cap. With the lid closed, measure the ring's current and the 5 V at
  J8 on a bright, all-white scene. If it's near the fuse's limit, fit an **MF-RHT100** (1.0 A hold): it
  has the same pads (its body is 1.4 mm wider, towards C7, and still clears it).
- **Battery input:** leave **J10 and J11 unfitted**. J10 joins the UPS board straight to the Pi's
  5 V rail with nothing to stop the two supplies meeting, and the UPS board's I2C pull-up voltage
  isn't known yet (it must be 3.3 V or none). Fit them only after both are checked on the real board.
- **Q1 legs:** the footprint is the staggered TO-92 (middle leg bent back 1.27 mm), which leaves more
  copper around each hole than the inline one.

## Rebuilding

```bash
sudo apt install kicad kicad-footprints python3-pil python3-numpy   # KiCad 7+ with its Python module; Pillow + NumPy trace the logo
python3 make_hat.py place
java -jar freerouting-1.9.0.jar -de build/buzzard-hat.dsn -do build/buzzard-hat.ses -mp 40
KICAD7_FOOTPRINT_DIR=/usr/share/kicad/footprints python3 make_hat.py finish   # also writes fab-check.txt, fit-check-1to1.pdf
python3 render_hat.py && python3 make_schematic.py
kicad-cli pcb export gerbers --output gerbers/ buzzard-hat.kicad_pcb
kicad-cli pcb export drill --output gerbers/ buzzard-hat.kicad_pcb
```
