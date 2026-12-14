# Wiring

![Hub wiring](img/wiring.svg)

Install, boot and updates: [deploy.md](deploy.md).

## GPIO map (BCM numbering)

| Function | GPIO | Header pin | Notes |
|---|---|---|---|
| Red remote (R) | 5 | 29 | Internal pull-up, active low |
| Green remote (G) | 6 | 31 | |
| Blue remote (B) | 13 | 33 | |
| Yellow remote (Y) | 19 | 35 | |
| Host button (H) | 26 | 37 | |
| Lid ring data | 10 (SPI0 MOSI) | 19 | 330 Ω straight to the ring's DIN (fallbacks below if it flickers) |
| Safe shutdown button | 3 | 5 | `dtoverlay=gpio-shutdown`; same press wakes the Pi from halt. GPIO3 has a built-in pull-up; keep I2C off |
| 5V in | — | 2, 4 | From the supply rail (bypasses the Pi's input fuse, so fuse the barrel jack) |
| GND | — | 6, 9, 14, 20, 25, 30, 34, 39 | |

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
- Power: 5V and GND from the supply rail, 470–1000 µF capacitor across them at the ring.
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
- Max draw ~1 A at full white; cap brightness in software anyway.

## Power

- 5V, 5A brick, 5.5×2.1 barrel → panel jack on the hub (prefer a 5.1–5.25V supply; the Pi 4 flags under-voltage at a flat 5.0V).
- Inline fuse at the barrel jack: 5 A slow-blow (the Pi's own input fuse is bypassed).
- 18 AWG from the jack to a pair of Wago lever nuts (5V / GND), branches to the Pi GPIO 5V pins and the ring (and the 74AHCT125, if fitted).

## Perfboard (4×6 cm)

5× 1k, 5× 100 nF, 330 Ω, ring capacitor, header to the Pi. Leave room for a DIP-14 socket in case the level shifter is needed.
