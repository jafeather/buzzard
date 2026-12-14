# Wiring

## GPIO map (BCM numbering)

| Function | GPIO | Header pin | Notes |
|---|---|---|---|
| Red remote (R) | 5 | 29 | Internal pull-up, active low |
| Green remote (G) | 6 | 31 | |
| Blue remote (B) | 13 | 33 | |
| Yellow remote (Y) | 19 | 35 | |
| Host button (H) | 26 | 37 | |
| Lid ring data | 10 (SPI0 MOSI) | 19 | Through 74AHCT125 to 5V logic, 330 Ω in series at the ring |
| Safe shutdown button | 3 | 5 | `dtoverlay=gpio-shutdown`; same press wakes the Pi from halt |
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
- Data: GPIO10 → 74AHCT125 (powered at 5V, OE tied low) → 330 Ω → ring DIN.
- Pi 4 SPI timing: add to `/boot/firmware/config.txt`:
  ```
  dtparam=spi=on
  core_freq=500
  core_freq_min=500
  ```
- Max draw ~1 A at full white; cap brightness in software anyway.

## Power

- 5V, 5A brick, 5.5×2.1 barrel → panel jack on the hub (prefer a 5.1–5.25V supply; the Pi 4 flags under-voltage at a flat 5.0V).
- Inline fuse at the barrel jack.
- 18 AWG from the jack to a pair of Wago lever nuts (5V / GND), branches to the Pi GPIO 5V pins, the 74AHCT125 and the ring.

## Perfboard (4×6 cm)

74AHCT125 (DIP-14), 5× 1k, 5× 100 nF, 330 Ω, ring capacitor, header to the Pi.
