# Deploying Buzzard to the Raspberry Pi

How the hub is wired, installed the first time, started on every boot, and updated afterwards.

> **Status:** the plan below is final, but the pieces marked *(to build)* don't exist yet:
> `provision/` (bootstrap script, Ansible playbook, systemd units), the GPIO and ring drivers,
> and the GitHub Actions workflow. Everything else (the app, MCP, simulator) runs today.

## 1. Wiring

![Hub wiring](img/wiring.svg)

Pin-by-pin details, parts and notes: [wiring.md](wiring.md). Diagram source: `img/make_wiring.py`.

| Function | GPIO (BCM) | Header pin |
|---|---|---|
| Host / Red / Green / Blue / Yellow buttons | 26 / 5 / 6 / 13 / 19 | 37 / 29 / 31 / 33 / 35 |
| Ring data (SPI MOSI, 330 Ω straight to DIN) | 10 | 19 |
| Shutdown / wake button | 3 | 5 |
| 5V out to the ring | | 2 |
| GND | | 6, 39 (any GND) |

## 2. The pieces on the Pi

```
Raspberry Pi OS Lite 64-bit (Debian 13 "Trixie")
├─ NetworkManager    Wi-Fi: Home WiFi → Upstairs → Garage → own hotspot "BuzzardSetup"
├─ tailscaled        remote SSH + admin over the tailnet (hostname: buzzard)
├─ buzzard.service   the app: web pages, MCP, GPIO buttons, light ring   (port 80)
├─ buzzard-kiosk     Chromium full-screen on the TV (HDMI), sound over HDMI
└─ buzzard-update    timer: pulls approved releases from GitHub when no game is running
```

| Path | What |
|---|---|
| `/opt/buzzard/app` | git checkout of this repo (the `deploy` branch) |
| `/opt/buzzard/venv` | Python virtualenv for the app |
| `/var/lib/buzzard` | `BUZZARD_DATA`: saved games, players, scores, settings, logs. Never touched by updates |
| `/etc/buzzard/buzzard.env` | non-secret settings (`BUZZARD_SIM=0`, port) |
| `/etc/buzzard/secrets.env` | Wi-Fi passwords, Tailscale key, GitHub status token (root only, mode 600). Never in git |

## 3. First-time install

0. Power: the Pi's own USB-C supply (5.1 V 3 A), plugged in through the front of the case.
1. **Flash the SD card** with Raspberry Pi Imager:
   - Device: Raspberry Pi 4. OS: **Raspberry Pi OS Lite (64-bit)**.
   - Edit settings: hostname `buzzard`, your username and password, **SSH with your public key**,
     Wi-Fi `Home WiFi` + password, time zone `America/New_York`.
2. **Boot it** connected to the TV and network. Wait about a minute.
3. **SSH in**: `ssh <you>@buzzard.local`
4. **Run the bootstrap** *(to build)*:

   ```bash
   curl -fsSL https://raw.githubusercontent.com/jafeather/buzzard/main/provision/bootstrap.sh | sudo bash
   ```

   It asks once for:
   - the Upstairs and Garage Wi-Fi passwords,
   - a **Tailscale auth key** (admin console → Settings → Keys: reusable off, pre-approved, tag `tag:buzzard`),
   - optional: a GitHub fine-grained token with *commit statuses: write* on this repo, so the Pi can
     report deploy results (lets Claude see whether a release worked).

   Then it writes `/etc/buzzard/secrets.env`, installs `git` and `ansible-core`, clones the repo,
   runs the playbook (below) once, and reboots.
5. **After the reboot** the TV shows the Buzzard title screen. Done.

### What the playbook sets up *(to build: `provision/site.yml`)*

Runs on first install and on every update; it only changes what's different, so re-running is safe.

- **Packages:** `chromium`, `cage` (minimal kiosk compositor), `python3-venv`, `python3-libgpiod`,
  `cec-utils`, `fonts-noto-color-emoji`, `tailscale` (from Tailscale's apt repo).
- **`/boot/firmware/config.txt`:**

  ```ini
  dtparam=spi=on              # ring data on GPIO10
  core_freq=500               # Pi 4: fixed core clock keeps SPI (ring) timing steady
  core_freq_min=500
  dtoverlay=gpio-shutdown     # GPIO3 button: shutdown / wake
  disable_splash=1
  ```

  `cmdline.txt` gains `quiet` and `video=HDMI-A-1:1920x1080@60D`, so the Pi outputs video even if
  the TV was off when it booted.
- **Users:** `buzzard` (runs the app; groups `gpio`, `spi`) and `kiosk` (runs the browser; groups
  `video`, `render`, `audio`, `input`).
- **Wi-Fi:** NetworkManager profiles with autoconnect priorities 30 / 20 / 10 for Home WiFi,
  Upstairs, Garage (passwords from `secrets.env`). Ethernet always wins when plugged in.
- **Hotspot fallback:** `buzzard-hotspot.service` waits 2 minutes after boot; if no network is up, it
  starts an access point `BuzzardSetup` (password on the TV) so phones can still host, and you can add
  a network from the host page.
- **Tailscale:** `tailscale up --ssh --hostname=buzzard --advertise-tags=tag:buzzard --authkey=…`
  (Funnel stays off).
- **App:** clone/checkout `/opt/buzzard/app`, build the venv
  (`--system-site-packages` so it sees `python3-libgpiod`), `pip install -r software/requirements.txt`.
- **Services and timers** below.

## 4. What happens at boot

| Time (approx.) | Step |
|---|---|
| 0 s | Power on. Firmware applies `config.txt` (SPI, shutdown button). |
| ~8 s | Linux starts. systemd launches NetworkManager, tailscaled, and `buzzard.service` **in parallel**. The app does not wait for the network, so the game works offline. |
| ~12 s | `buzzard.service` is up: web pages, MCP (new PIN), GPIO buttons, ring (plays a short boot sweep). |
| ~15 s | `buzzard-kiosk.service` starts Chromium full-screen on tty1 once the app answers. |
| ~25–35 s | TV shows the title screen. Phones can open `http://buzzard.local/host`. |
| +2 min | If no Wi-Fi joined: hotspot `BuzzardSetup` starts. |

### `buzzard.service` *(to build)*

```ini
[Unit]
Description=Buzzard game hub
After=local-fs.target
Wants=network-online.target

[Service]
User=buzzard
EnvironmentFile=/etc/buzzard/buzzard.env
Environment=BUZZARD_DATA=/var/lib/buzzard BUZZARD_PORT=80 BUZZARD_SIM=0
WorkingDirectory=/opt/buzzard/app/software
ExecStart=/opt/buzzard/venv/bin/python -m buzzard
ExecStopPost=/opt/buzzard/venv/bin/python -m buzzard.ring off   # ring keeps its last color while powered
AmbientCapabilities=CAP_NET_BIND_SERVICE
Restart=always
RestartSec=2

[Install]
WantedBy=multi-user.target
```

### `buzzard-kiosk.service` *(to build)*

```ini
[Unit]
Description=Buzzard TV screen
After=buzzard.service systemd-user-sessions.service
Conflicts=getty@tty1.service

[Service]
User=kiosk
PAMName=login
TTYPath=/dev/tty1
ExecStartPre=/bin/sh -c 'until curl -sf http://localhost/api/state >/dev/null; do sleep 1; done'
ExecStart=/usr/bin/cage -s -- /usr/bin/chromium --kiosk --noerrdialogs --disable-infobars \
  --autoplay-policy=no-user-gesture-required --check-for-update-interval=31536000 http://localhost/
Restart=always

[Install]
WantedBy=graphical.target
```

`--autoplay-policy=no-user-gesture-required` lets sound effects play without clicking the TV first.

### Shutting down

- **Front button:** clean shutdown (the kernel handles it, no app needed). Press again to boot.
- Over SSH: `sudo poweroff`.
- Pulling the plug mid-game is usually fine but risks the SD card; saved data is written as it
  happens, and `/var/lib/buzzard` is backed up nightly to `/var/lib/buzzard/backups`.

## 5. Updates (pull-based, no inbound access needed)

```
Claude/you push to main ──▶ GitHub Actions: tests ──pass──▶ fast-forward `deploy` branch
                                                                  │
Pi: buzzard-update.timer (every 5 min) ─── git fetch deploy ◀─────┘
    new commit? AND no game in progress?
      ├─ yes ▶ ansible-pull site.yml ▶ restart buzzard ▶ health check (/api/state within 30 s)
      │          ├─ healthy  ▶ report "deployed ✓" to GitHub (commit status)
      │          └─ unhealthy ▶ roll back to previous commit, re-run, report "failed ✗" + log tail
      └─ no  ▶ try again next time
```

- **Never mid-game:** the updater skips while a game is started and not finished.
- **Force it now** (over Tailscale SSH): `sudo systemctl start buzzard-update`.
- **Pin a version:** `sudo touch /etc/buzzard/hold` stops automatic updates until removed.
- **Why pull-based:** nothing on the home network is exposed, and no GitHub runner executes code
  on the Pi (unsafe for a public repo).
- **Secrets** stay in `/etc/buzzard/secrets.env`; a deploy never needs them in GitHub.

*(to build)* `provision/update.sh`, `buzzard-update.service` + `.timer`, `.github/workflows/ci.yml`.

## 6. App changes needed for hardware *(to build)*

- `buzzard/gpio.py`: open the 5 button lines with **libgpiod**, bias pull-up, falling edge,
  ~5 ms debounce; pass each event's **kernel timestamp** (`CLOCK_MONOTONIC`, same clock as
  `time.monotonic_ns()`) to `Hub.handle_press()`. Started by the app when `BUZZARD_SIM=0`.
- `buzzard/ring.py`: drive the 16 LEDs over SPI (`/dev/spidev0.0`) with Adafruit's
  `neopixel_spi`; follow `Game.ring()` (off / dim / pulse / solid color), brightness capped
  at about 50%; `python -m buzzard.ring off` for shutdown.
- `/diag` page: live button presses with timestamps and ring test patterns for bench testing.

## 7. Troubleshooting

| Symptom | Check |
|---|---|
| TV blank | `systemctl status buzzard-kiosk`; TV on the right HDMI input (use the port next to USB-C) |
| No sound | TV volume; HDMI audio is the default output under `cage` |
| A button does nothing | `/diag` page; GX12 plug seated; `journalctl -u buzzard` |
| Ring wrong colors / flicker | `core_freq` lines in `config.txt`; common ground; then the 1N4001 diode, then the 74AHCT125 (see wiring.md) |
| Can't reach `buzzard.local` | Phone on the same Wi-Fi; or use the Tailscale name `buzzard`; or join `BuzzardSetup` |
| Lightning bolt / under-voltage | Use a 5.1 V 3 A USB-C supply (official one is ideal); keep ring brightness capped |
| Update didn't apply | Game in progress? `/etc/buzzard/hold`? `journalctl -u buzzard-update` |
