# Built-in battery (designed, not built)

**Status (2026-12-20): hardware designed, not built.** Chosen: a **Waveshare UPS HAT (E)** mounted
*beside* the Pi (not under it on its pogo pins), wired to the Buzzard HAT v0.4, which got an XT30 5 V
input (J10) and an I2C plug for the fuel gauge (J11, GPIO22/23 = i2c6): see
[hardware/hat/README.md](../../hardware/hat/README.md#battery-input). The case has a battery version
(`battery = true` in `hardware/case/buzzer_hub_case.scad`): wider and taller, UPS bay on the left,
CHARGE and ON/OFF in the front wall, Pi USB-C closed. Still to do: measure a real UPS (E) and its
pads, build, and the software (battery level on `/diag`, the host page and MCP; low-battery shutdown).
Until it's built the hub runs from a long USB-C cable into the Pi's own USB-C port.
If the box drops HDMI, a Pi Zero 2 W with one cell is likely the better route: see
[hardware-v2.md](hardware-v2.md).

Why beside, not under: copying the UPS (E) circuit onto our HAT was looked at and dropped. Its chips
(Injoinic IP2368 PD charger, TI BQ4050 fuel gauge, an MCU, a 5 V 6 A buck) are all fine-pitch
surface-mount, the BQ4050 needs TI's EV2400 + bqStudio to configure, the MCU needs firmware, the HAT
has no room, and 3–4 W of charger/converter heat would sit right above the CPU.

## Requirements

- **USB-C charging is a must.** USB-C chargers are always around; no barrel-jack supplies.
- **At least 4–5 hours of play** on battery (Pi 4 + kiosk + ring + fan, roughly 5–7 W average).
- Plays while charging (true UPS); safe shutdown on low battery; battery level on `/diag`, the host
  page and through MCP (read-only, OK for cloud tools).
- Works with the HAT design (`hardware/hat/`), which frees the old perfboard space.

## Candidates reviewed

| Board | Verdict |
|---|---|
| **Waveshare UPS Module 3S** (3 × 18650 in series, 5 V 5 A, INA219, 60 × 93 mm) | **Rejected:** charges only from its own 12.6 V 2 A barrel supply. Otherwise a good fit electrically (about 33 Wh, roughly 4–5 h). |
| **Waveshare UPS HAT (E)** (4 × 21700, USB-C PD in/out up to 40 W, 5 V 6 A, fuel gauge on I2C, MCU auto-boot) | **Leading candidate:** meets USB-C charging and has more capacity (about 55–60 Wh with 4000 mAh cells, well over 5 h). But it mounts *under* the Pi on pogo pins, which raises the Pi and our HAT: the case needs a full redesign (port openings, height). |
| Waveshare UPS HAT (B) (2 × 18650, 8.4 V charger, pogo pins) | No USB-C charging; same under-Pi mounting. |
| Waveshare UPS Module Mini (5 V 2.5 A, 3 × 10440) | Too little current and capacity for a Pi 4 + ring. |
| PiSugar 3 Plus (one 5000 mAh cell, USB-C in, 5 V 3 A out, pogo pins under the Pi, RTC, I2C 0x57/0x68) | **Too small:** about 18.5 Wh, so roughly 2.5–3 h on our hub (the 8–10 h claim is for a lightly loaded Pi 3B). 3 A is tight with the ring and fan at peak, its I2C sits on GPIO2/3 next to our GPIO3 button, and it raises the Pi. Meets USB-C, cheap, small. PiSugar 2 Plus / S Plus: same 5000 mAh, older. |
| External USB-C power bank | No case work, but no monitoring or auto-shutdown; many banks can't hold 5 V 3 A. Fine as a stopgap. |

Re-check the market when this is picked up; newer boards may sit beside the Pi with USB-C PD input.

## Notes for whoever picks this up

- **Fit in today's case (150 × 100 × 45 mm inside):** the freed perfboard bay is 63.5 mm wide, but
  the lid posts take the front ~10 mm and the GX12 socket backs take ~20 mm at the back (~68 mm
  usable depth). 18650 holders stand ~25 mm and would hit the front shutdown button. Expect a
  deeper case and/or moving the shutdown button to the left wall.
- **I2C:** GPIO3 is the shutdown/wake button, so don't use I2C1 (GPIO2/3) for the battery monitor. Use
  the Pi 4's extra bus `dtoverlay=i2c6,pins_22_23` (GPIO22/23, header pins 15/16; both unused).
- **Power path:** if the UPS feeds 5 V into the header (through the HAT, with wide copper), block the
  Pi's USB-C opening so two supplies can't be connected at once. A pogo-pin board feeds the Pi the
  same way.
- **Power switch:** the case needs a reachable off switch; a halted Pi still drains the pack.
- **Cells and case:** matched cells (same brand and batch) from a reputable seller; separate battery bay;
  print in PETG or ASA rather than PLA.
