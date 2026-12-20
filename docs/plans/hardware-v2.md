# Hardware v2: a screenless, battery-powered box (options)

Written 2026-12-20. Status: **exploring, nothing decided.** Depends on the TV apps (Apple TV first)
and the web TV page proving out, as in [battery.md](battery.md).

## The idea

The box stops driving a TV. It becomes:

- the five button inputs (buzz timestamps stay on the box, so Wi-Fi lag can't make a buzz unfair),
- the lid's winner ring,
- the game server: web pages, WebSocket, MCP, HTTPS, storage, read-aloud audio,
- on Wi-Fi (or its own hotspot), running on a battery with USB-C charging, for at least 4–5 hours.

The board and sound move to a client: the Apple TV app, or the web TV page in any browser (a smart TV,
a laptop on HDMI, a tablet). The phone host page stays as it is.

What that removes: HDMI, the Chromium kiosk (the biggest memory and power user), and HDMI audio.

## Options for the computer

| Option | Power (headless) | Fit for Buzzard | Verdict |
|---|---|---|---|
| **Raspberry Pi Zero 2 W** (4 × A53 1 GHz, 512 MB, 2.4 GHz Wi-Fi) | ~0.6 W idle, ~0.2 W shut down; up to ~2.5–3 W flat out | Same OS, Python stack, libgpiod, SPI ring, 40-pin header, Ansible. Only the kiosk goes | **Recommended** |
| Raspberry Pi 4 (today), headless | ~2.5–3 W idle, ~1.2 W even when shut down | Works unchanged, but needs a big multi-cell pack (see battery.md) | Keep for the HDMI build only |
| Raspberry Pi 3 A+ | ~1–1.5 W | Same chip class and RAM as the Zero 2 W, but bigger and hungrier | No reason to pick it |
| Raspberry Pi 5 / CM5 | 3 W+ | Far more than needed | No |
| Radxa Zero 3W, Orange Pi Zero 2W (RK3566 / H618, 1–4 GB) | ~1 W+ | More RAM and speed, but different OS images, overlays and GPIO/SPI setup; weaker support | Fallback only if 512 MB proves too small |
| ESP32-S3 (microcontroller) | ~0.3–0.5 W with Wi-Fi | Perfect buttons and ring, instant on, days on a cell. But it can't run the Python hub: no FastAPI, MCP server, Let's Encrypt, SQLite games or Piper. The brain would move to the Apple TV app or a cloud/homelab server, which breaks offline play and browser-only use | Only if the architecture moves the brain off the box (a rewrite) |

### Zero 2 W: what to check before committing

- **Memory (512 MB):** the hub (uvicorn + FastAPI + MCP) plus the Piper worker while it renders. Without
  Chromium it should fit; measure peak use on a real board, and add zram swap.
- **Piper speed:** a few times slower than the Pi 4. Audio is rendered when a game is saved, not
  during play, so this is only a wait after saving; time a full game with `worker.py --bench`.
- **Wi-Fi:** 2.4 GHz only; fine for a handful of clients and for the setup hotspot.
- **Install:** 64-bit Raspberry Pi OS; the lock already installs binary wheels only. First provisioning
  is slower.
- **Ports:** power is micro-USB on the board; USB-C comes from the battery board instead.

## Battery for a Zero 2 W

Budget about 1–1.5 W on average (Zero 2 W serving a game, ring effects; cap ring brightness, since full
white on 16 LEDs is ~1 A at peak). 4–5 h is then about 6–8 Wh: **one 18650 or 21700 cell** (about
11–18 Wh), not a 3–4 cell pack.

| Option | Verdict |
|---|---|
| One 18650/21700 + an off-the-shelf USB-C charge/boost module (5 V 2–3 A, pass-through charging) | **Likely pick:** roughly 6–10 h. Add an I2C fuel gauge or INA219 breakout for battery %. |
| PiSugar 3 for Zero (1200 mAh, USB-C, I2C, RTC, pogo pins) | Too small: about 3 h. |
| Waveshare UPS HAT (C) (1000 mAh, micro-USB) | Too small, and no USB-C. |

- **I2C:** keep GPIO3 for the power button. The Zero 2 W has no `i2c6`, so put the fuel gauge on
  `dtoverlay=i2c-gpio` (e.g. GPIO22/23).
- **Power button:** with a battery, the button should also cut power after shutdown (a halted Zero
  2 W still draws ~0.2 W) and turn it back on. Many charge modules have a key input; otherwise a
  latching switch.
- Separate battery bay, matched cell from a reputable seller, PETG or ASA case.

## What changes elsewhere

- **HAT:** a smaller board in the Zero outline (65 × 30 mm), same 40-pin pinout and circuits
  (buttons, ring shifter, power button); no fan needed. Adds the fuel gauge connector.
- **Case:** much smaller, no HDMI/USB/Ethernet openings; USB-C charge port, power button, battery bay,
  GX12 sockets, lid ring. Could also gain a small piezo or speaker for a buzz sound when no TV is
  connected (optional).
- **Software:** drop the kiosk and HDMI audio units; the TV page and app play sound (already true for
  the Apple TV app). Show battery % on the host page, TV and `/diag`, and through MCP (read-only; fine
  for cloud tools). Low-battery warning and safe shutdown.
- **Offline play:** with no house Wi-Fi, the TV or Apple TV joins the box's hotspot.

## Suggested order

1. Finish and test the Apple TV app and the web TV page against the current Pi 4 (no HDMI used).
2. Bench a Zero 2 W: run the hub, measure memory, Piper time and power over a full game.
3. If it passes: Zero HAT, battery board choice, new case.
