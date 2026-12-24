# Host controller: four answer buttons (plan)

Written 2026-12-21. Status: **researched, not built; unlit buttons chosen 2026-12-21.** For the next hardware revision (HAT v0.5).

## The idea

The single host button becomes a hand-held **controller with four buttons, A B C D**, for a new
multiple-choice quiz game (a question, four answers, a ladder of rising prize levels, lifelines).
In the existing buzzer games the controller still does the host button's job, so nothing is lost.

- **Quiz game:** one player takes the "hot seat" and holds the controller (or the host keys in the
  answer the family agrees on). Pressing a button selects that answer and highlights it on the TV; the
  host locks it in on the phone ("final answer?"), then the TV and lid ring show right or wrong.
- **Buzzer games (Jeopardy and the rest):** any of the four buttons acts as today's host button
  (open buzzing, early-buzz lockout), so one controller does both.
- The four player remotes don't change.

## Decision (Jason, 2026-12-21)

**Unlit coloured buttons**: four 30 mm arcade buttons, **red, blue, green and yellow**, one per
answer, in a 3D-printed hand-held case, joined to the box by **one 5-core cable and a GX12 5-pin plug**
in the hole where the host socket is today. No LEDs: fewer wires, nothing to power, simpler to build.
All "selected / right / wrong" feedback is on the TV (and the lid ring).

The TV shows each answer in its button's colour, so players match by colour as well as by letter.
These are the same four colours as the player remotes; that's fine because the quiz is played one
person at a time, but the TV should label answers with letters too (A red, B blue, C green, D yellow).

## Buttons

| Option | Link | Notes |
|---|---|---|
| **Sanwa OBSF-30** (recommended) | [The Pi Hut](https://thepihut.com/collections/all/products/official-sanwa-arcade-button) (about £2.25, red, blue, green, yellow and more), [Core Electronics](https://core-electronics.com.au/sanwa-obsf-30-yellow-round-arcade-button.html) | The standard Japanese arcade button: light, quiet, reliable. Snap-in, 30 mm hole, clips need a **2–4 mm** panel |
| Adafruit 30 mm translucent | [red 473](https://www.adafruit.com/products/473), [blue 476](https://www.adafruit.com/product/476), [green 475](https://www.adafruit.com/product/475), [yellow 474](https://www.adafruit.com/product/474) (about $5.95, US) | Microswitch with gold contacts, about 38 mm (1.5") deep below the panel (32 mm with the tabs bent over) |
| Generic 30 mm arcade buttons | Any "30mm arcade button" set | Cheapest; same size and wiring. Feel varies |

Each button has a 2-terminal microswitch (use the NO tab and COM), wired with quick-disconnect
terminals like the remotes. 24 mm versions fit a smaller case (about 80 × 80 mm for 2×2 instead of
about 105 × 105 mm).

## Wires: 5, so a GX12 5-pin

| Pin | Signal |
|---|---|
| 1 | A (red) |
| 2 | B (blue) |
| 3 | C (green) |
| 4 | D (yellow) |
| 5 | GND, shared by all four switches |

Each button is a switch between its pin and GND; the HAT gives each input the same 1 kΩ + 100 nF as
every button today.

- **Connector:** GX12 comes in 2 to 7 pins with the same 12 mm thread, so a **GX12-5 socket fits the
  existing H hole** in the case's back wall (12.2 mm); the case doesn't change.
- **Cable:** any 5- or 6-core cable, 22–26 AWG, about 5 mm across so it fits the GX12 plug's clamp
  (alarm/security cable, or a cut Cat5e lead with spare cores doubled up on GND).
- Nothing carries power, so plugging in while the box is on can't hurt anything (a stray press at most).

## On the Pi: GPIO

| Function | GPIO | Header pin |
|---|---|---|
| A (was host button H) | 26 | 37 |
| B | 16 | 36 |
| C | 20 | 38 |
| D | 21 | 40 |

GPIO16/20/21 are free on the Pi 4 and the Zero 2 W (we don't use SPI1, whose pins would clash with
GPIO19). Internal pull-ups, active low, like the other buttons.

Looked at and dropped: buttons with LEDs (one colour needs 9 wires and a GX16-9; addressable RGB needs
7 wires, 5 V and a second LED data line); a microcontroller in the controller (presses would no longer
come in on GPIO, and the hub's rule is that every press is a timestamped GPIO edge).

## Changes by part

**HAT v0.5** (done 2026-12-21 in `hardware/hat/`, DRC clean, not ordered)
- J2 is now a 5-pin side-entry socket (A, B, C, D, GND). The button sockets J2–J6 moved from JST-XH to
  **JST-PH** (2.0 mm): a 5-pin plus four 2-pin XH don't fit down the board's left edge.
- Three more input channels (1 kΩ + 100 nF, R11–R13 / C9–C11) on GPIO16, 20, 21; A keeps R1/C1 on GPIO26.
- The current perfboard build is unchanged: the 2-pin host button stays on GPIO26 until the HAT is built.

**Controller**
- 4 × 16 mm momentary panel pushbuttons (red, blue, green, yellow; changed from 30 mm Sanwa OBSF-30 on 2026-12-22), 2×2 like the show's answer grid (A B over C D).
- **Case: our own design, in [`hardware/controller/`](../../hardware/controller/README.md)** (started
  2026-12-21 on Jason's ask: simple rectangular box, 2 × 2 buttons, slightly rounded corners. Remade 2026-12-22 for
  **16 mm panel pushbuttons** (the buzzer-handle kind, ~20 mm deep; 30 mm inside): 76 × 76 × 36 mm,
  printed shell + screwed bottom plate, not printed yet). Searched first: No free design fits as-is. Closest
  found: the [Adafruit Arcade Button Control Box](https://learn.adafruit.com/arcade-button-control-box/3d-printing)
  2×2 (CC BY-SA, parametric Fusion 360, but drawn for 24 mm buttons), the
  [Arcade Button Macro Pad](https://www.printables.com/model/742282-arcade-button-macro-pad) (4 × 30 mm, licence not
  shown) and [Switch Box for 4 arcade-like buttons](https://printables.com/model/196815-switch-box-for-4-arcade-like-buttons) (not checked).
- Our case: OpenSCAD in `hardware/controller/`, top panel 3 mm thick for the snap-in clips,
  40 mm deep inside, zip-tie strain relief for the cable, GX12-5 plug on the cable end. A, B, C, D
  debossed next to the buttons.

**Case:** GX12-5 socket in the H hole; relabel H as Q (or "?"). No change to the print.

**Software** (later)
- `gpio.py`: four controller inputs (A–D). Buzzer games treat any of them as the host button.
- The quiz game: **built 2026-12-22**, played with the player buttons for now ([quiz-ladder.md](quiz-ladder.md)). For the
  controller it needs a setting for which host input is plugged in (A shares GPIO26 with the host button) and a
  way to open the lifeline menu, such as holding a button.
- MCP: the game type in `get_game_format`/`save_game`, controller presses in `get_diagnostics`, all in
  `docs/mcp.md` (AGENTS.md rule 1). The simulator gets A–D keys.

## Rough cost (controller)

4 × OBSF-30 (about £9 / $12) + GX12-5 pair (about $3) + cable (about $5) + filament: **about $20**.

## Open questions

- Who holds it in the quiz: the hot-seat player (recommended) or the host?
- 30 mm (bigger, two hands) or 24 mm (one hand) buttons?
- Lifelines on the host phone only, or a fifth "lock in" button? (That's 6 wires: a GX12-6, still fits the hole.)
