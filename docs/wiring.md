# Wiring

![Hub wiring](img/wiring.svg)

Install, boot and updates: [deploy.md](deploy.md).

## GPIO map (BCM numbering)

| Function | GPIO | Header pin | Notes |
|---|---|---|---|
| Host button (H) | 26 | 37 | Internal pull-up, active low (all five) |
| Red remote (R) | 19 | 35 | |
| Green remote (G) | 13 | 33 | |
| Blue remote (B) | 6 | 31 | |
| Yellow remote (Y) | 5 | 29 | |
| Lid ring data | 10 (SPI0 MOSI) | 19 | 330 Ω straight to the ring's DIN (fallbacks below if it flickers) |
| Safe shutdown button | 3 | 5 | `dtoverlay=gpio-shutdown`; same press wakes the Pi from halt. GPIO3 has a built-in pull-up; keep I2C off |
| 5V out | — | 2 | To the ring's 5V (through the 1N4001 if fitted). The Pi itself is powered by its USB-C port |
| GND | — | 6, 9, 14, 20, 25, 30, 34, 39 | |

The four-button host controller (planned, [plans/host-controller.md](plans/host-controller.md)) needs the
HAT v0.5. It keeps A on GPIO26 and adds B, C, D on GPIO16, 20, 21 (pins 36, 38, 40); the perfboard
wiring above doesn't change. The HAT v0.5 also has an optional PN532 NFC reader header on the UART,
GPIO14/15 (pins 8, 10), and a spare-pins header (J13: 5V, 3V3, GND, GPIO4, GPIO12, GPIO17), see
`hardware/hat/README.md`.

## Button input protection (each of the 5 sockets)

```
GX12 pin 1 ──[1k]──┬── GPIO (internal pull-up)
                   └─[100nF]── GND
GX12 pin 2 ─────────────────── GND
```

Remotes: the two button wires go to the two plug pins (orientation doesn't matter).

## Lid ring (16x WS2812)

Default (first build): **direct connection, no level shifter.**

- Data: GPIO10 (pin 19) → **330 Ω** → ring DIN. Put the resistor near the Pi, keep the data wire short
  (the lid is about 10–15 cm away) and twist it with a ground wire if you can.
- Power: from the Pi's 5V pin [2] and a GND pin [6], with a 470–1000 µF capacitor across them at the ring.
- The ring's GND and the Pi's GND must connect.
- WS2812s keep their last color while powered, even after the Pi shuts down, so the app turns the ring
  off when it stops (`ExecStopPost` in `buzzard.service`).

Why it usually works: on 5V a WS2812 officially wants data of about 0.7 × 5V = 3.5V and the Pi sends 3.3V.
That's slightly out of spec, but most rings accept it over a short wire. If it doesn't, you'll see
flicker, random colors or a misbehaving first LED, not damage.

### Fallback 1: one diode (if the ring flickers)

Put a **1N4001** diode in the ring's 5V wire, stripe (cathode) toward the ring. It drops the ring's
supply to about 4.2V, so the data threshold falls to about 2.9V and 3.3V is comfortably valid. The LEDs
run fine on 4.2V, just slightly dimmer. One part, inline, heat-shrunk; nothing else changes.

### Fallback 2: 74AHCT125 level shifter (if it still misbehaves)

- Remove the diode. Data: GPIO10 → 74AHCT125 pin 2 (1A) → pin 3 (1Y) → 330 Ω → ring DIN.
- 74AHCT125 (DIP-14): pin 14 VCC → 5V, pin 7 → GND, pin 1 (1OE) → GND (enables channel 1).
  Unused channels: OE pins 4, 10, 13 → 5V (disabled), inputs 5, 9, 12 → GND.
- The chip's GND joins the common ground.

- Pi 4 SPI timing: add to `/boot/firmware/config.txt`:
  ```
  dtparam=spi=on
  core_freq=500
  core_freq_min=500
  ```
- Max draw ~1 A at full white, so the software caps brightness at about 50% to stay inside the Pi's 3 A supply.

## Power

- The Pi is powered through its own **USB-C port** (opening in the case's front wall) by a **5.1 V 3 A** supply. The official
  Raspberry Pi 15 W supply is ideal; generic 5.0 V chargers can trigger the under-voltage warning.
- The ring takes 5V from the Pi's pin [2] and ground from pin [6]; the five socket grounds join at pin [39] (any GND pin works).
  Budget: Pi about 1–1.5 A plus the ring under 0.5 A at capped brightness.
- If you fit the 74AHCT125, power it from the same 5V pin.
- No separate supply, fuse or distribution block needed.

## Perfboard (5×7 cm)

5× 1k, 5× 100 nF, 330 Ω, ring capacitor, header to the Pi. Leave room for a DIP-14 socket in case the level shifter is needed.
