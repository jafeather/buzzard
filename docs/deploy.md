# Deploying Buzzard to the Raspberry Pi

How the hub is wired, installed the first time, started on every boot, and updated afterwards.

> **Status:** everything below is built: `provision/` (bootstrap, playbook, systemd units, updater),
> the GPIO and ring drivers, the `/diag` page and the CI workflow. Not yet tried on a real Pi, so
> expect a fix or two on the first install (sound over HDMI and the kiosk are the likeliest).

## 1. Wiring

![Hub wiring](img/wiring.svg)

Pin-by-pin details, parts and notes: [wiring.md](wiring.md). Diagram source: `img/make_wiring.py`.

| Function | GPIO (BCM) | Header pin |
|---|---|---|
| Host / Red / Green / Blue / Yellow buttons | 26 / 19 / 13 / 6 / 5 | 37 / 35 / 33 / 31 / 29 |
| Ring data (SPI MOSI, 330 Ω straight to DIN) | 10 | 19 |
| Shutdown / wake button | 3 | 5 |
| 5V out to the ring | | 2 |
| GND | | 6, 39 (any GND) |

## 2. The pieces on the Pi

```
Raspberry Pi OS Lite 64-bit (Debian 13 "Trixie")
├─ NetworkManager    Wi-Fi: the network set in Pi Imager + any added on the settings page → own hotspot "BuzzardSetup"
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
| `/etc/buzzard/buzzard.env` | non-secret settings (`BUZZARD_SIM=0`, port, branch, ring brightness) |
| `/etc/buzzard/secrets.json` | Optional keys: GitHub status token, Tailscale key, Cloudflare and relay tokens (root only, mode 600). Never in git |
| `/var/lib/buzzard-os` | system updates: last result, and one under way |
| `/etc/buzzard/hold` | if present, automatic updates pause |

## 3. First-time install

> **Step-by-step version (start here):** [`provision/README.md`](../provision/README.md). This section explains what each step does.

0. Power: the Pi's own USB-C supply (5.1 V 3 A), plugged in through the front of the case.
1. **Flash the SD card** with Raspberry Pi Imager:
   - Device: Raspberry Pi 4. OS: **Raspberry Pi OS Lite (64-bit)**.
   - Edit settings: hostname `buzzard`, your username and password, **SSH with your public key**,
     your home Wi-Fi + password, time zone `America/New_York`.
2. **Boot it** connected to the TV and network. Wait about a minute.
3. **SSH in**: `ssh <you>@buzzard.local`
4. **Run the bootstrap**:

   ```bash
   curl -fsSL https://raw.githubusercontent.com/jafeather/buzzard/main/provision/bootstrap.sh | sudo bash
   ```

   It asks only for an optional GitHub fine-grained token with *commit statuses: write* on this repo,
   so the Pi can report deploy results (lets Claude see whether a release worked). No Wi-Fi
   details: the first network comes from Imager, more are added on the settings page.

   First it installs `git`, `ansible-core` and disk tools, clones the repo to `/opt/buzzard/app` (the
   `deploy` branch) and **divides the card** for two copies of the
   system (§5c). That needs a restart: log in again after about 5 minutes and **run the same command
   again**. Then it asks its questions, writes `/etc/buzzard/secrets.json`, runs the playbook (below) and
   makes the spare copy. Moving a hub from another card: §5d.

   **Tailscale, no key to type:** at the end it shows a **QR code and a login link**. Scan it with
   your phone (or open the link anywhere) and log in to Tailscale; the hub joins your tailnet as
   `buzzard` with Tailscale SSH on. It waits up to 10 minutes; you can skip it and run
   `sudo tailscale up --ssh --hostname=buzzard --qr` later. Afterwards, in the Tailscale admin console,
   consider *Disable key expiry* for `buzzard` so it never needs logging in again.

   Then it reboots. Running it again keeps your saved secrets unless you say otherwise.
5. **After the reboot** the TV shows the Buzzard title screen. Done.

### What the playbook sets up (`provision/site.yml`)

Runs on first install and on every update; it only changes what's different, so re-running is safe.

- **Packages:** `chromium`, `cage` (minimal kiosk compositor), `python3-venv`, `python3-libgpiod`,
  `python3-spidev`, `cec-utils`, `alsa-utils`, `fonts-noto-color-emoji`, `jq`, `avahi-daemon`,
  `tailscale` (from Tailscale's apt repo).
- **`/boot/firmware/config.txt`:**

  ```ini
  dtparam=spi=on              # ring data on GPIO10
  core_freq=500               # Pi 4: fixed core clock keeps SPI (ring) timing steady
  core_freq_min=500
  dtoverlay=gpio-shutdown     # GPIO3 button: shutdown / wake
  dtparam=audio=off           # no headphone jack, so HDMI is the only sound card
  disable_splash=1
  ```

  `cmdline.txt` gains `quiet` and `video=HDMI-A-1:1920x1080@60D`, so the Pi outputs video even if
  the TV was off when it booted.
- **Users:** `buzzard` (runs the app; groups `gpio`, `spi`) and `kiosk` (runs the browser; groups
  `video`, `render`, `audio`, `input`).
- **Sound:** `/etc/asound.conf` points the default output at HDMI 0 (the port next to USB-C).
- **Wi-Fi:** the playbook doesn't add networks. The first is the one set in Raspberry Pi Imager;
  more are added on the settings page (same priority, so NetworkManager prefers whichever was used
  last). No network names or passwords are in this repo. Ethernet always wins when plugged in.
- **Wi-Fi from the settings page:** a polkit rule (`files/buzzard-network.rules`) lets the app's user add,
  join and forget Wi-Fi networks through NetworkManager, and nothing else.
- **Hotspot fallback** (`files/hotspot.sh`): `buzzard-hotspot.service` waits 2 minutes after boot; if
  there's no network, it starts the access point `BuzzardSetup`, password `buzzard1`. Join it on a phone and the
  settings page opens by itself, at the **Wi-Fi** section, to add a network (see below). If it doesn't, open
  `10.42.0.1/settings`. It works like a hotel's sign-in page: on this Wi-Fi every name leads to the hub
  (`files/dnsmasq-setup.conf`), which answers the phone's internet check with that page (`portal.py`). No TV or cable is needed;
  if a TV is connected, its title screen says the same.
  The password is the same on every hub and public, on purpose (Jason, 2026-12-24). While the hotspot is on,
  anyone in range can join it and use the hub, and someone recording the radio traffic could read the
  house's Wi-Fi password as it's sent. A `hotspot_password` in an older hub's `secrets.json` is ignored.
  It stays up until the hub joins a network or reboots.
- **Tailscale:** installed from Tailscale's apt repo; logged in by the bootstrap's QR code (above).
  If `secrets.json` has a `tailscale_authkey` (for an unattended reinstall) the playbook uses it
  instead. Funnel stays off.
- **App:** build the venv at `/opt/buzzard/venv` (`--system-site-packages` so it sees
  `python3-libgpiod` and `python3-spidev`), `pip install -r software/requirements.txt`.
- **Services and timers** (`provision/systemd/`): below, plus `buzzard-backup.timer` (nightly copy of
  `/var/lib/buzzard`, last 14 kept in `/var/lib/buzzard/backups`).
- If `config.txt` or `cmdline.txt` changed it leaves `/run/buzzard-reboot-required`; the updater
  reboots (never mid-game).

## 4. What happens at boot

| Time (approx.) | Step |
|---|---|
| 0 s | Power on. Firmware applies `config.txt` (SPI, shutdown button). |
| ~8 s | Linux starts. systemd launches NetworkManager, tailscaled, and `buzzard.service` **in parallel**. The app does not wait for the network, so the game works offline. |
| ~12 s | `buzzard.service` is up: web pages, MCP (new PIN), GPIO buttons, ring (plays a short boot sweep). |
| ~15 s | `buzzard-kiosk.service` starts Chromium full-screen on tty1 once the app answers. |
| ~25–35 s | TV shows the title screen. Phones can open `http://buzzard.local/host`. |
| +2 min | If no Wi-Fi joined: hotspot `BuzzardSetup` (password `buzzard1`) starts. |

### `buzzard.service`

Abridged; the real units are in `provision/systemd/` (the app's also has systemd sandboxing).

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
ExecStopPost=-/opt/buzzard/venv/bin/python -m buzzard.ring off   # ring keeps its last color while powered
AmbientCapabilities=CAP_NET_BIND_SERVICE
Restart=always
RestartSec=2

[Install]
WantedBy=multi-user.target
```

### `buzzard-kiosk.service`

Abridged; see `provision/systemd/buzzard-kiosk.service`.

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
- **Settings page:** **System** → **Restart** or **Shut down**, or the MCP tool `hub_power`. A polkit rule
  (`files/buzzard-power.rules`) lets the app do that and nothing more. It's refused while an update is being installed,
  and asks first when a game is being played, because that game stops (it can be resumed afterwards). After a shutdown, press the front button or
  unplug the power and plug it back in.
- Over SSH: `sudo poweroff`.
- Pulling the plug mid-game is usually fine but risks the SD card; saved data is written as it
  happens, and `/var/lib/buzzard` is backed up nightly to `/var/lib/buzzard/backups`.

## 5. Updates (pull-based, no inbound access needed)

```
Claude/you push to main ──▶ GitHub Actions: tests ──pass──▶ fast-forward `deploy` branch
                                                                  │
Pi: buzzard-update.timer (every 5 min) ─── git fetch deploy ◀─────┘
    new commit? AND no game in progress? AND not on hold? AND not a commit that already failed?
      ├─ yes ▶ checkout + ansible-playbook site.yml ▶ restart buzzard ▶ health check (/api/state within 30 s, then the TV screen)
      │          ├─ healthy  ▶ report "deployed ✓" to GitHub (commit status)
      │          └─ unhealthy ▶ roll back to previous commit, re-run, report "failed ✗" + log tail
      └─ no  ▶ try again next time
```

- **Never mid-game:** the updater skips while a game is started and not finished, unless nobody has touched it for 30
  minutes. The setup takes minutes, so it looks again right before it restarts the app: if a game was started meanwhile, it
  goes back to the running version and tries again after the game. A game that is cut off anyway can be
  [resumed](hosting.md#resuming-a-game-that-was-cut-off).
- **Force it now** (over Tailscale SSH): `sudo buzzard-update`. It shows each step and ends with "Done" (and the version now running) or "Update failed". Ctrl-C stops watching, not the update.
- **Only from `deploy`:** if that branch can't be fetched, the hub stays on the version it has.
- **Pin a version:** `sudo touch /etc/buzzard/hold` stops automatic updates until removed.
- **Why pull-based:** nothing on the home network is exposed, and no GitHub runner executes code
  on the Pi (unsafe for a public repo).
- **Secrets** stay in `/etc/buzzard/secrets.json`; a deploy never needs them in GitHub.

- **A failed commit isn't retried:** it's recorded in `/var/lib/buzzard-update/failed`; the next push gets a fresh try. To retry the same commit now (say, after fixing `secrets.json`): `sudo rm /var/lib/buzzard-update/failed && sudo buzzard-update`.
- **CI** (`.github/workflows/ci.yml`): app tests, shellcheck, playbook syntax check, systemd unit check;
  on `main` it then fast-forwards `deploy`.

- **The TV screen counts too:** if the TV's browser had the game page open before the update, it must
  open it again within 90 seconds, or the release is rolled back.

Files: `provision/update.sh`, `provision/systemd/buzzard-update.{service,timer}`, `.github/workflows/ci.yml`.

## 5b. System updates

Raspberry Pi OS and its packages (Chromium, the kernel…). On a hub with **two copies of the system** (§5c) this needs nobody:

- **Every month, at night.** `buzzard-os-monthly.timer` looks at 4 AM whether the last good update is 30 days old, and
  updates if so. A hub that's off then tries the next night it's on, **never right after being switched on**. After an
  update that failed it waits a week. After 45 days without one, the host page and settings page suggest leaving the hub on overnight.
- **Or now:** settings page → **System** → **Update now**, or the MCP tool `os_update`.
- **A bad update is undone.** It's installed on the spare copy while the hub keeps working; then the hub restarts into that
  copy once, checks everything, and keeps it or goes back by itself.
- **Go back to the previous system** (same place, or `os_update` with `back`) for a problem the check can't see. Games, scores
  and settings stay. The previous system is checked the same way.
- No updates at all: `sudo touch /etc/buzzard/hold` (stops Buzzard's own updates too).

On a hub with **one copy** there are no monthly updates, and *Update now* is hidden until the owner turns it on with
`sudo touch /etc/buzzard/allow-os-update`. Only do that on a hub whose card you can reinstall yourself:

> **There, a system update can't be undone.** If the check afterwards fails, the hub says what isn't working
> but keeps the new packages. If it can't start at all, it can't send an alert either, and the card has to be
> reinstalled. So copy a backup off the hub first (the nightly ones are on the same card):
>
> ```bash
> ssh <you>@buzzard 'sudo sh -c "cat \$(ls -t /var/lib/buzzard/backups/buzzard-*.tgz | head -1)"' > buzzard-backup.tgz
> ```

1. The app creates `/var/lib/buzzard/os-update.request`; `buzzard-os-update.path` sees it and runs
   `provision/files/os-update.py run` as root. The app itself can't install anything.
2. It stops, changing nothing, if a game is being played, `/etc/buzzard/hold` exists, less than 1.5 GB is free, the
   power is weak, the app, TV screen, saved games or packages aren't healthy already, or the update would
   remove a package Buzzard needs.
3. It backs up the games and downloads everything. Two copies: it makes the spare one the same as the running one and
   installs there (`apt-get full-upgrade` in a chroot). One copy: it installs on the running system. The boot chip's
   firmware, `rpi-eeprom`, is left alone. Then it waits for a game that started meanwhile, and restarts.
4. `buzzard-os-check.service` then checks for up to 10 minutes, shows the result on the settings page and
   sends it to your inbox (§6c), if there is one. Not good, and two copies: another restart, back to the old one.

| Check | Passes when | |
|---|---|---|
| App | running for 3 minutes without a restart, and answering | must pass |
| TV screen | the hub's own browser has had the page open for a minute | must pass |
| Saved games | the library and scores open, with no fewer games than before | must pass |
| Packages, kernel | nothing half-installed; the newest kernel is running | must pass |
| Buttons, ring, sound, voice, network, Tailscale, HTTPS, relay | no driver error / present / makes a test sentence / connected | must pass if it did before |

It can't tell whether a button physically works, the ring's colors are right, or the TV can be heard: look at `/diag`.

Only one updater runs at a time (`/run/buzzard-update.lock`), and app updates wait until the check is done. A power
cut while installing does nothing to a hub with two copies; with one, the install is finished at the next start. Check now, changing nothing:
`sudo python3 /usr/local/lib/buzzard/os-update.py check`. Logs: `journalctl -u buzzard-os-update -u buzzard-os-monthly -u buzzard-os-check`.

A new major version (Debian 14) needs a fresh install.

## 5c. Two copies of the system

So that a bad system update can be undone, the card holds the system twice and starts one of the two. Games,
scores and settings are on a partition both use. `provision/files/buzzard-system` (on the hub:
`sudo buzzard-system`) does all of it; the layout is described at its top.

| Command | Does |
|---|---|
| `status` | which copy is running, and the card's layout |
| `copy` | makes the spare copy the same as the running one (a few minutes; the game keeps working) |
| `try` | checks the hub, copies, restarts into the spare copy **once**, and checks again (as in §5b). Works: it becomes the normal one. Doesn't work, or never starts: the hub goes back to the old copy by itself |
| `back` | restarts into the other copy and stays there. Games, scores, settings, Wi-Fi networks and sign-ins come along |

- **Only at first setup.** `bootstrap.sh` divides a new card of 32 GB or more. A hub already in use can't be
  divided; it keeps working with one copy. To set up a smaller card with one copy, see the message
  `bootstrap.sh` shows (`BUZZARD_ONE_COPY=1`).
- **How the one-time start works:** the Pi's own `tryboot`. `autoboot.txt` on partition 1 names the normal copy and the
  one to try. Any start other than that one restart uses the normal copy, so a power cut also goes back.
- **A copy that hangs** while it's being tried also ends by itself: the Pi's watchdog restarts it if it doesn't reach systemd
  within 90 seconds (`kernel_watchdog_timeout`, in the `[tryboot]` part of `config.txt`), systemd's own watchdog takes over
  from there, and emergency mode restarts after 10 seconds. None of it applies to a normal start. Not seen on a real Pi yet.
- **What it doesn't cover:** the bootloader is in a chip on the Pi, not on the card.
- Copying, keeping a good copy and undoing a broken one passed on a real Pi 4 (2026-12-25). Updating the spare copy (§5b) has
  only been tried in virtual machines.

## 5d. Moving a hub to a new card

Games, players, history, settings, sign-ins (Tailscale, ChatGPT, relay), certificates and saved Wi-Fi networks move along.
The two cards are the same hub to Tailscale and the relay, so **never run both at once**.

1. **Save, on the old card.** Don't play on it afterwards; keep the card in case the new one doesn't work.
   ```bash
   ssh -t <you>@buzzard.local sudo buzzard-move save buzzard-move.tgz
   scp <you>@buzzard.local:buzzard-move.tgz .
   ssh -t <you>@buzzard.local sudo poweroff
   ```
2. **Flash the new card and log in** ([steps 1–3](../provision/README.md)). The old card's fingerprint has to go first:
   ```bash
   ssh-keygen -R buzzard.local
   scp buzzard-move.tgz <you>@buzzard.local:
   ```
3. **Run the setup command** (step 4 there), and again after the restart. The second time it finds the file and offers to restore it;
   say yes, and yes to keeping the settings. No Tailscale login is needed.
4. **When it works, delete the file** on both: it holds passwords and sign-ins.
   ```bash
   ssh <you>@buzzard.local rm buzzard-move.tgz && rm buzzard-move.tgz
   ```

## 6. Hardware in the app

- `software/buzzard/gpio.py`: opens the 5 button lines with **libgpiod** (pull-ups, both edges) and
  passes each press's **kernel timestamp** (`CLOCK_MONOTONIC`, the same clock as
  `time.monotonic_ns()`) to `Hub.handle_press()`, so the order of presses is exact no matter how
  busy Python is. Contact bounce is filtered in software (a press needs the line released for
  20 ms first), keeping the first edge's time. A button held down when the app starts is ignored
  until released. Started when `BUZZARD_SIM=0`.
- `software/buzzard/ring.py`: the 16 LEDs over SPI (`/dev/spidev0.0`) with `spidev` directly (one SPI
  byte per LED bit at 6.4 MHz, the same trick as Adafruit's `neopixel_spi`, without its dependencies).
  Brightness capped at 50% (`BUZZARD_RING_BRIGHTNESS`). `python -m buzzard.ring test` cycles the
  colors; `python -m buzzard.ring off` blanks it.
- `software/buzzard/lights.py`: what the ring shows. Title screen: slow rainbow. Clue being read:
  dark. Buzzing open: all white at once, and with the buzz-in timer the LEDs then go out one by one as time
  runs down. Someone buzzes: a fast fill in their color, then solid. Early buzz: two blinks in that
  player's color. Wrong: red flashes. Daily Double: fast rainbow. Game over: the winner's color pulses.
  Boot: a white chase.
- **`/diag` page** (`http://buzzard.local/diag`, linked at the bottom of the host and settings pages): each button
  lights while held down, the buzzer test ([hosting.md](hosting.md#are-the-buzzers-fair)), recent presses with what the game did and the lag, the ring's live colors
  with test patterns, and CPU temperature, under-voltage/throttling, addresses, version. **Storage** shows
  how full the microSD card is, split into system, voice and game data, and clears games' voice
  audio ([read-aloud.md](read-aloud.md#clearing-audio)). The same
  data is in the `get_diagnostics` MCP tool, and `test_ring` runs the patterns.

### Wi-Fi from the settings page

The settings page has a **Wi-Fi** section (host page → **Settings** → **Wi-Fi**, or `http://buzzard.local/settings#wifi`):

- shows the network the hub is on, its saved networks (with **Forget**), and **Find networks nearby**;
- type or pick a network, enter the password, then **Save** (use it later, e.g. at Grandma's) or
  **Save & join** (switch now);
- joining happens in the background. If it fails (wrong password, out of range) the hub goes back to
  the network it was on, or to its hotspot, and the page says why;
- from the **BuzzardSetup** hotspot (password `buzzard1`): Save & join turns the hotspot off, so reconnect your phone to the
  new network and open `buzzard.local/host`. If the hub can't join, the hotspot comes back and the TV
  says what went wrong;
- passwords are never shown again or sent back to the page. AI assistants can do the same with the
  `wifi_status`, `add_wifi` and `forget_wifi` MCP tools.

### First power-up checklist

1. Open `/diag` on your phone. Press each remote: the matching circle lights while held.
2. Tap **Red**, **Green**, **Blue**, **Yellow** under *Lid ring*: the lid matches. Wrong colors or
   flicker: see Troubleshooting.
3. *Power / throttling* says **OK** with the ring on white.
4. Press the front button: the Pi shuts down. Press again: it boots.

## 6b. HTTPS (optional)

Turned on by two entries in `/etc/buzzard/secrets.json`: `https_domain` (e.g. `buzzard.example.com`)
and `cloudflare_api_token` (Cloudflare: *My Profile → API Tokens → Edit zone DNS* template, plus
*Zone · Zone · Read*, for that one zone). Setup asks for both; they are never in this repo.

- **Name:** `https://<name>.<https_domain>`. `<name>` is `https_name` in `secrets.json`, a short
  label you choose (for example `s1`). It must be unique among your hubs, and use only letters,
  digits and dashes. Without it, the name is the hub's permanent random ID
  (`/etc/buzzard/device.json`). The ID stays the hub's identity at the relay and on the fleet
  dashboard either way, so renaming changes only the web address.
- **DNS:** `buzzard-dns.timer` (every 5 min) and a NetworkManager hook (on every network change) run
  `dns-update.py`, which keeps an **A record → the hub's LAN IP** (not proxied, TTL 120). It follows
  the hub to any network; on its own hotspot it leaves the record alone. Status: `/run/buzzard/dns.json`.
- **Certificate:** certbot, Let's Encrypt, **DNS challenge** through Cloudflare (no ports opened, the
  hub never needs to be reachable from the internet), named after the hub's HTTPS name. Debian's
  `certbot.timer` renews it from 30 days before expiry; the deploy hook copies the public certificate
  for the app and reloads nginx.
- **nginx** listens on 443 only and passes everything (pages, WebSocket, `/mcp`) to the app on port 80.
  A reload swaps certificates without touching the app, so a renewal never interrupts a game.
  `http://buzzard.local` keeps working (the app still owns port 80).
- **The TV's QR code** for *Connect an AI* uses the HTTPS address; `/diag` shows the name, days left on
  the certificate and the DNS record's state (also in the `get_diagnostics` MCP tool).
- **Bonjour:** the hub announces `_buzzard._tcp` with `id=` and, with HTTPS, `https=` in its TXT
  record, for future phone and TV apps.
- `.dev` and some other domains are HTTPS-only in browsers, so `http://<id>...` never works; use
  `https://`, or `http://buzzard.local` / the IP as fallbacks.
- **Routers with DNS-rebinding protection** refuse public names that point at private addresses. If
  the name doesn't resolve at home, allow the domain in the router's DNS settings.

Turning it on for an existing hub:

```bash
sudo sh -c 'umask 077 && jq ".https_domain = \"buzzard.example.com\"" /etc/buzzard/secrets.json > /etc/buzzard/secrets.json.new && mv /etc/buzzard/secrets.json.new /etc/buzzard/secrets.json'
# (cloudflare_api_token the same way, typed in with read -s; see provision/README.md)
sudo ansible-playbook -i localhost, -c local /opt/buzzard/app/provision/site.yml
```

| Problem | Try |
|---|---|
| `/diag` says *no certificate yet* | `sudo certbot certificates`; re-run the playbook; look for `certbot:` in its output |
| DNS record shows an error | `sudo systemctl start buzzard-dns && journalctl -u buzzard-dns -n 20` |
| Name doesn't resolve at home | `dig +short <id>.buzzard.example.com` from a laptop; router DNS-rebinding protection |
| Changed `https_domain` or `https_name` | Re-run the playbook. It gets a certificate for the new name, points it at the hub, then deletes the old certificate and DNS record |

Renaming an existing hub (for example to `s1`):

```bash
sudo sh -c 'umask 077 && jq ".https_name = \"s1\"" /etc/buzzard/secrets.json > /etc/buzzard/secrets.json.new && mv /etc/buzzard/secrets.json.new /etc/buzzard/secrets.json'
sudo ansible-playbook -i localhost, -c local /opt/buzzard/app/provision/site.yml
```

## 6c. Feedback and alerts: your inbox on Tailscale (optional)

Bug reports and ideas sent from the settings page (**Feedback**) or by an AI assistant (MCP
`send_feedback`, including from claude.ai and ChatGPT) are kept on the hub (`feedback.jsonl` in the data
folder) and sent to **your inbox**, together with the results of system updates (§5b). They only travel over
Tailscale, never over the public internet.

- **Hubs need no setup.** They look for a machine called `buzzard-inbox` on their Tailscale network and send to it.
  Every hub gets this with its normal updates.
- **Tailscale is required.** A hub that isn't logged in keeps its messages. So does one that can't reach the inbox;
  it tries again every 10 minutes.
- An older `feedback_ntfy_url` in `secrets.json` is ignored.

**Set up the inbox once,** on a computer that's usually on and has Docker. It runs
[ntfy](https://ntfy.sh), a small notification server, as its own machine on your Tailscale network:

```bash
cd provision/inbox
docker compose up -d
docker compose logs tailscale        # open the login link it shows
```

In the [Tailscale admin console](https://login.tailscale.com/admin/machines) the machine must be called exactly
`buzzard-inbox`; choose **Disable key expiry** for it.

**On your phone,** with Tailscale on: install the ntfy app, add a subscription to topic `buzzard`, choose **Use another
server** and enter `http://buzzard-inbox`. Or open `http://buzzard-inbox/buzzard` in a browser.

- **iPhone:** messages show when you open the app; notifications can come hours late. Apple only allows instant notifications through a public server, so
  they're off. To allow them, add `NTFY_UPSTREAM_BASE_URL: https://ntfy.sh` in `compose.yaml`: ntfy.sh then learns that a
  message arrived, not what it says.
- **Who can read it:** everyone on your Tailscale network, hubs included. If a hub lives in someone else's home, limit
  what it can reach with a rule in Tailscale's access controls.

## 7. Troubleshooting

| Symptom | Check |
|---|---|
| TV blank | `systemctl status buzzard-kiosk`; TV on the right HDMI input (use the port next to USB-C) |
| No sound | TV volume; over SSH `speaker-test -c2 -t wav`; `aplay -l` should list `vc4hdmi0` |
| Card reader not found | `/diag`, *NFC cards*; see [nfc.md](nfc.md) |
| A button does nothing | `/diag` page; GX12 plug seated; `journalctl -u buzzard` |
| Ring wrong colors / flicker | `core_freq` lines in `config.txt`; common ground; then the 1N4001 diode, then the 74AHCT125 (see wiring.md) |
| Can't reach `buzzard.local` | Phone on the same Wi-Fi; or use the Tailscale name `buzzard`; or join `BuzzardSetup` |
| Lightning bolt / under-voltage | Use a 5.1 V 3 A USB-C supply (official one is ideal); keep ring brightness capped |
| Update didn't apply | Game in progress? `/etc/buzzard/hold`? Failed before (`/var/lib/buzzard-update/failed`)? `journalctl -u buzzard-update` |
