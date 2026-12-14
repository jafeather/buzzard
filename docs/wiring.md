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
| Lid ring data | 10 (SPI0 MOSI) | 19 | Through 74AHCT125 to 5V logic, then 330 Ω to the ring's DIN |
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

- 5V and GND straight from the supply rail, 470–1000 µF capacitor across them at the ring.
- Data: GPIO10 → 74AHCT125 pin 2 (1A) → pin 3 (1Y) → 330 Ω → ring DIN. Put the resistor near the chip.
- 74AHCT125 (DIP-14): pin 14 VCC → 5V, pin 7 → GND, pin 1 (1OE) → GND (enables channel 1).
  Unused channels: OE pins 4, 10, 13 → 5V (disabled), inputs 5, 9, 12 → GND.
- The ring's GND, the chip's GND and the Pi's GND must all connect.
- WS2812s keep their last color while powered, even after the Pi shuts down, so the app turns the ring
  off when it stops (`ExecStopPost` in `buzzard.service`).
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
- 18 AWG from the jack to a pair of Wago lever nuts (5V / GND), branches to the Pi GPIO 5V pins, the 74AHCT125 and the ring.

## Perfboard (4×6 cm)

74AHCT125 (DIP-14), 5× 1k, 5× 100 nF, 330 Ω, ring capacitor, header to the Pi.
