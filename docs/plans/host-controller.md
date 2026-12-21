# Host controller: four answer buttons (plan)

Written 2026-12-21. Status: **researched, not built.** For the next hardware revision (HAT v0.5).

## The idea

The single host button becomes a hand-held **controller with four buttons, A B C D**, for a new
multiple-choice quiz game (a question, four answers, a ladder of rising prize levels, lifelines).
In the existing buzzer games the controller still does the host button's job, so nothing is lost.

- **Quiz game:** one player takes the "hot seat" and holds the controller (or the host keys in the
  answer the family agrees on). Pressing a letter selects that answer and lights it amber; the host
  locks it in on the phone ("final answer?"), then the right answer flashes green and a wrong pick
  turns red, on the controller, the TV and the lid ring.
- **Buzzer games (Jeopardy and the rest):** any of the four buttons acts as today's host button
  (open buzzing, early-buzz lockout), so one controller does both.
- The four player remotes don't change.

## Recommendation in one line

Four **30 mm clear arcade buttons** (Sanwa OBSC-30 type, 2×2 like the show's answer grid), each lit by
an **addressable RGB LED (WS2812-type)** that clips under the button, in a 3D-printed hand-held case,
joined to the box by **one 7-core cable and a GX12 7-pin plug** in the hole where the host socket is today.

## Buttons

| Option | What | Verdict |
|---|---|---|
| **Sanwa OBSC-30 (or similar clear 30 mm snap-in) + RGB LED module** | Clear button, removable cap takes a printed A/B/C/D insert; an addressable RGB LED board sits under the plunger ([Kaimana J2](https://paradisearcadeshop.com/products/paradise-kaimana-j2-rgb-led), about $3.25, or [Focus Attack 30 mm RGB LED](https://focusattack.com/fa-30mm-button-rgb-led-for-gp-2040-ce/), about $2.95, both 3-wire GND/data/5 V, daisy-chained) | **Recommended.** Any colour per button: amber for selected, green for right, red for wrong, off for answers removed by a 50:50 lifeline. Label inserts make the letters readable |
| Adafruit 30 mm arcade button with LED ([3489](https://www.adafruit.com/products/3489)) | Built-in single-colour LED (2 LEDs + 200 Ω, needs 5 V, ~10 mA), $2.50 | Good and cheap, but one colour only and every LED needs its own wire and GPIO (9 wires, see below) |
| Plain 30 mm arcade buttons (same as the remotes) | Unlit, 2 wires each | Cheapest and simplest (5 wires), but no "selected / right / wrong" feedback in the hand; the TV has to do it all |
| 24 mm versions of the above | Same choices | Pick these if the 2×2 case should fit one hand (about 80 × 80 mm instead of 105 × 105 mm) |

[Sanwa OBSC-30](https://paradisearcadeshop.com/collections/sanwa/products/sanwa-obsc-30-snap-in-button-clear-smoke):
30 mm hole, snap-in, SW-68 microswitch (1 million presses), about $4.45, "removable cap allows custom
artwork insertion". Check that the chosen RGB board fits the chosen button's housing before buying a set.

## Wires: 7, so a GX12 7-pin

| Pin | Signal | Notes |
|---|---|---|
| 1 | A | Switch to GND, 1 kΩ + 100 nF on the HAT like every button today |
| 2 | B | |
| 3 | C | |
| 4 | D | |
| 5 | +5 V | For the 4 LEDs (worst case 4 × 60 mA = 0.24 A, far less at the software's brightness cap). Own resettable fuse on the HAT |
| 6 | LED data | From the HAT's level shifter through 330 Ω, so the 2 m cable carries a clean 5 V signal |
| 7 (centre) | GND | Shared by the switches and LEDs |

Compared: unlit buttons need 5 (4 switches + GND: GX12-5); single-colour LED buttons need 9
(4 switches + 4 LEDs + GND: GX16-9 or a 10-pin, a bigger 16 mm hole and 4 more GPIO outputs).
Addressable LEDs give more for fewer wires.

- **Connector:** GX12 comes in 2 to 7 pins with the same 12 mm thread, so a **GX12-7 socket fits the
  existing H hole** in the case's back wall (12.2 mm); the case doesn't change. Sellers rate the 7-pin
  at 5 A per contact ([example](https://www.elecbee.com/en/product-detail/gx12-aviation-connector-male-7pin-straightpanel-mount-through-hole-connector_48433)); we need 0.25 A.
- **Cable:** 8-core 24 AWG. The cheapest is a cut **Cat5e/Cat6 patch lead**: put LED data and GND on one twisted pair, and use the spare 8th core as a second GND. Voltage drop over 2 m is under 0.1 V. Check the cable's outside diameter fits the GX12 plug's clamp (thin, about 5 mm, alarm cable fits best).
- **Plugging in:** like all aviation plugs, GX12 is not made for plugging in while powered (pins can
  touch others while you twist it in). Plug in with the box off; the fuse on +5 V protects the Pi if someone doesn't.

## On the Pi: GPIO and the LED channel

| Function | GPIO | Header pin |
|---|---|---|
| A (was host button H) | 26 | 37 |
| B | 16 | 36 |
| C | 20 | 38 |
| D | 21 | 40 |
| Controller LED data | 10 (SPI0 MOSI), gated by CE1 = GPIO7 | 19 (and 26) |

GPIO16/20/21 are free on the Pi 4 and the Zero 2 W (we don't use SPI1, whose pins would clash with GPIO19).

**Second LED channel without a new pin or library:** the HAT's 74AHCT125 already has three spare
gates. Feed GPIO10 into two of them and use the SPI chip-select lines as their enables (the '125's
enables are active low, just like chip-selects):

- Gate 1: GPIO10 in, **OE = CE0 (GPIO8)** → 330 Ω → lid ring (today OE is tied to GND).
- Gate 2: GPIO10 in, **OE = CE1 (GPIO7)** → 330 Ω → controller LED data.
- 10 kΩ pull-down on each gate's output, so a disabled output idles low (the WS2812 "latch").

Writing to `/dev/spidev0.0` then reaches only the ring and `/dev/spidev0.1` only the controller.
`dtparam=spi=on` already enables both devices. GPIO7 and GPIO8 have pull-ups at boot, so both outputs stay off until the hub starts.
Keep each frame under spidev's 4096-byte buffer (it is about 100 bytes for 4 LEDs) so one frame is one chip-select.

Other options looked at: chaining the controller's LEDs after the ring (needs a 4th wire up to the lid
and back, and the ring's 16 LEDs always go first); SPI1 (its MISO is GPIO19, the red remote); a PWM pin
with `rpi_ws281x` (a new library, and PWM is shared with the fan on GPIO18); a microcontroller in the
controller over USB or serial (4 wires, but presses would no longer come in on GPIO, and the hub's rule
is that every press is a timestamped GPIO edge).

## Changes by part

**HAT v0.5**
- J2 becomes a 7-pin side-entry JST-XH (A, B, C, D, +5 V, DATA, GND). It is about 20 mm wide instead
  of 7.5 mm, so check the left edge still fits J2–J6 or move J2 to top entry.
- Three more input channels (1 kΩ + 100 nF) on GPIO16, 20, 21.
- 74AHCT125: gate 1 OE to GPIO8 instead of GND; gate 2 from GPIO10 with OE to GPIO7, 330 Ω out;
  10 kΩ pull-downs on both outputs; the other two gates stay disabled.
- +5 V to J2 through its own ~0.5 A resettable fuse, 100 µF at the connector.

**Controller**
- 4 × Sanwa OBSC-30 (or 24 mm), 4 × RGB LED boards, daisy-chained A → B → C → D.
- 100 µF across +5 V/GND inside the controller.
- 3D-printed case (OpenSCAD in `hardware/controller/`), 2×2 buttons, strain relief for the cable,
  GX12-7 plug on the cable end. Printed A/B/C/D inserts for the caps.

**Case:** GX12-7 socket in the H hole; relabel H as Q (or "?"). No change to the print.

**Software** (later)
- `gpio.py`: four controller inputs (A–D). Buzzer games treat any of them as the host button.
- A controller LED driver on `/dev/spidev0.1` beside `ring.py`, with the same brightness cap and calibration.
- The new quiz game as a game module (pure rules, no I/O), with its game format, TV and host page views.
- MCP: the game type in `get_game_format`/`save_game`, controller presses and LEDs in
  `get_diagnostics`/`test_ring`, all in `docs/mcp.md` (AGENTS.md rule 1). The simulator gets A–D keys.

## Rough cost (controller)

4 × OBSC-30 (~$18) + 4 × RGB LED boards (~$12–13) + GX12-7 pair (~$3) + cable (~$5) + filament:
**about $40**. Plain buttons instead: about $15.

## Open questions

- Who holds it in the quiz: the hot-seat player (recommended) or the host?
- 30 mm (bigger, two hands) or 24 mm (one hand) buttons?
- Lifelines on the host phone only, or a fifth "lock in" button? (A fifth button means a GX12-7 is full
  and you'd need GX16-8.)
