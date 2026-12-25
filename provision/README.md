# Setting up the Buzzard Pi, step by step

From a blank microSD card to the game on the TV. About 30 minutes, most of it waiting.

**You need**
- Raspberry Pi 4 in the case, its USB-C power supply (5.1 V 3 A), a micro-HDMI to HDMI cable
- A microSD card, 32 GB or larger, and a way to plug it into your computer
- Your home Wi-Fi name and password
- A computer with [Raspberry Pi Imager](https://www.raspberrypi.com/software/) and a terminal
- Your phone, logged in to Tailscale (for the QR code step)

The buttons and the light ring can be plugged in now or later; setup works without them.

---

## 1. Flash the SD card with Raspberry Pi Imager

1. Open Raspberry Pi Imager and insert the SD card.
2. **Device:** Raspberry Pi 4.
3. **Operating system:** *Raspberry Pi OS (other)* → **Raspberry Pi OS Lite (64-bit)**.
   It must be the Lite (no desktop) 64-bit version, based on Debian 13 "Trixie".
4. **Storage:** your SD card. Double-check it's not another drive.
5. When Imager offers to **customise the OS settings**, say yes and fill in:

   | Setting | Value |
   |---|---|
   | Hostname | `buzzard` |
   | Username / password | your choice (this is your SSH login) |
   | Wi-Fi | your home network name + password, country **US** (names are case-sensitive) |
   | Time zone / keyboard | `America/New_York`, `us` |
   | SSH | **On**, *public-key authentication*. Paste your computer's public key (on a Mac: `cat ~/.ssh/id_ed25519.pub`; no key yet? `ssh-keygen -t ed25519`) |
   | Raspberry Pi Connect | off |

6. Write the card and wait for it to finish verifying.

> If Ethernet is handy, plugging the Pi into the router for setup works too; Wi-Fi is set up either way.

## 2. First boot

1. Put the SD card in the Pi.
2. Connect HDMI to the TV using the **micro-HDMI port next to the USB-C port** (HDMI 0; sound only
   comes out of this one).
3. Plug in power. The TV shows boot text, then a login prompt. Give it **1–2 minutes** the first
   time (it resizes the card and joins Wi-Fi).

## 3. Log in over SSH

From your computer (same network):

```bash
ssh <your-username>@buzzard.local
```

- Answer `yes` to the fingerprint question the first time.
- `buzzard.local` not found? Find the Pi's address in your router's client list and use
  `ssh <your-username>@<that-ip>`.

## 4. Run the setup script

Paste this on the Pi:

```bash
curl -fsSL https://raw.githubusercontent.com/jafeather/buzzard/main/provision/bootstrap.sh | sudo bash
```

It installs a few packages, divides the card so it can hold two copies of the system (a bad system update can
then be undone), and **restarts**. Keep the power on. After about 5 minutes log in again (step 3) and **run the same
command again**.

> Moving an existing hub to this card? Copy its data over first: [Moving a hub to a new card](../docs/deploy.md#5d-moving-a-hub-to-a-new-card).

The second time it asks one thing:

- **GitHub token:** press **Enter** to skip. (Optional: a fine-grained token with *Commit statuses:
   read and write* on `jafeather/buzzard` lets the Pi report on GitHub whether each update worked.)

Then it sets up the Pi. **This takes 5–15 minutes** (Chromium and the other packages are large).
Lots of Ansible output scrolls by; green and yellow lines are fine. Red `fatal` means it stopped:
see *If something goes wrong* below.

## 5. Log in to Tailscale (scan a QR code)

Near the end it asks **"Log this hub in to Tailscale now?"** Press **Enter**.

1. A QR code and a `https://login.tailscale.com/...` link appear.
2. Scan the QR code with your phone (or open the link on any device) and log in to your Tailscale
   account to approve the hub.
3. The terminal says **Connected**.
4. In the [Tailscale admin console](https://login.tailscale.com/admin/machines), find `buzzard`,
   open its **⋯** menu and choose **Disable key expiry**, so it never has to log in again.

Skipped it or it timed out? Any time later, over SSH: `sudo tailscale up --ssh --hostname=buzzard --qr`

## 6. Reboot into Buzzard

The script reboots by itself (Ctrl-C within 5 seconds stays logged in instead; then `sudo reboot`).
About 30 seconds after the reboot the **TV shows the Buzzard title screen** with the hub's address
underneath.

## 7. Check the hardware

On your phone (same Wi-Fi), open **`http://buzzard.local/diag`**:

1. **Buttons:** press each remote and the host button. The matching circle lights while it's held.
   Wrong one lights? The plug is in the wrong socket (back of the case reads H R G B Y).
2. **Lid ring:** tap **Red**, **Green**, **Blue**, **Yellow**, **White**. The lid matches. Wrong
   colors or flicker: see `docs/wiring.md` (the diode fix first, then the 74AHCT125).
3. **System:** *Power / throttling* says **OK**, even with the ring on white.
4. **Sound:** open `http://buzzard.local/host`, start a game, select a clue and open buzzing; the TV
   should make sounds.
5. **Shutdown button:** press the front button. The Pi shuts down within a few seconds. Press it
   again and it boots back up.

## 8. Add your other Wi-Fi networks

Imager only set up one network. For any others (another network at home, family's houses):
host page → **Settings** → **Wi-Fi** → **Find networks nearby** → **Use** → password → **Save**. The hub then
joins whichever known network is in range.

## 9. Play

- **Host page:** `http://buzzard.local/host` on the host's phone (add it to the home screen).
- **AI assistants** (Claude etc.): see `docs/mcp.md`; the pairing code is on the TV and changes every boot.
- **Away from home:** if the hub finds none of its networks it starts its own Wi-Fi
  **BuzzardSetup** after 2 minutes. Join it on your phone (password `buzzard1`, the same on every hub; no TV
  needed). The settings page opens by itself (if not, open `10.42.0.1/settings`); add the local Wi-Fi in the **Wi-Fi** section.

---

## Afterwards

| To… | Do this |
|---|---|
| Get updates | Nothing: the Pi checks every 5 minutes and updates itself between games |
| See whether the hub took an update | On GitHub, the commit shows a **deploy/buzzard-hub** check: *Running on the hub* or *Rolled back* (only if you saved a GitHub token at setup) |
| Update right now | `ssh <you>@buzzard` (Tailscale) → `sudo buzzard-update` (shows progress, then "Done") |
| Update Raspberry Pi OS (off unless you [turn it on](../docs/deploy.md#5b-system-updates)) | [Copy a backup off the hub](../docs/deploy.md#5b-system-updates), then host page → **Settings** → **System** → **Update now** |
| See the two copies of the system, or go back to the other | `sudo buzzard-system status` / `sudo buzzard-system back` ([details](../docs/deploy.md#5c-two-copies-of-the-system)) |
| Pause updates | `sudo touch /etc/buzzard/hold` (resume: `sudo rm /etc/buzzard/hold`) |
| Add another Wi-Fi network (e.g. a second one at home) | Host page → **Settings** → **Wi-Fi** → pick it, enter the password → **Save** |
| Change a saved network's password | Host page → **Settings** → **Wi-Fi** → enter the same network name with the new password → **Save** |
| See what the app is doing | `journalctl -u buzzard -f` |
| Restart the app / TV screen | `sudo systemctl restart buzzard` / `sudo systemctl restart buzzard-kiosk` |
| Restart or shut down | Settings page → **System**; to shut down also the front button, or `sudo poweroff` |
| Re-run setup | Run the step 4 command again; it keeps your saved passwords unless you say otherwise |

## If something goes wrong

| Problem | Try |
|---|---|
| `ssh: Could not resolve hostname buzzard.local` | Wait another minute; use the IP from your router; check the Pi joined your Wi-Fi (TV shows its IP at the login prompt) |
| `Permission denied (publickey)` | The key pasted into Imager doesn't match this computer; re-flash with the right key |
| Setup says the card can't be divided | The reason is above it. Card smaller than 32 GB: use a larger one. Otherwise flash it again and retry |
| Setup stopped with red `fatal` | Read the message just above it. Network hiccup: run the step 4 command again. Otherwise copy the error to Claude |
| TV shows a desktop wallpaper, not the game | You flashed the desktop edition. Setup now switches it to console boot; on an older install: `sudo systemctl set-default multi-user.target && sudo systemctl disable --now lightdm && sudo reboot` |
| TV blank after reboot | Right TV input? Cable in the port **next to USB-C**? `systemctl status buzzard-kiosk` |
| TV shows "can't connect" | `systemctl status buzzard`, `journalctl -u buzzard -n 50` |
| No sound | TV volume; over SSH `speaker-test -c2 -t wav` (Ctrl-C to stop) |
| Lightning-bolt icon / under-voltage | Use the 5.1 V 3 A supply; a phone charger isn't enough |
| Anything else | `docs/deploy.md` (how it all fits together) and its Troubleshooting table |
