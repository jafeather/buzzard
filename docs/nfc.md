# NFC cards

An optional card reader for the hub: tap a card and the hub knows which one it is. **What a card does
isn't decided yet**, so for now a tap is recognised and logged and the game carries on. The hub runs
the same with no reader.

Status 2026-12-22: tested against a simulated reader, **not yet on a real PN532**.

## What works

- **Tap a card**: it shows up on `/diag` (*NFC cards*) with its ID, or its name if it's saved. A card left
  on the reader counts once; take it away for about a second and it counts again.
- **Name a card** (*Name it* on `/diag`), rename it or forget it. Names are in `cards.json` in the data
  folder, so they're in the nightly backup.
- **AI assistants** can do the same with the `nfc_cards` tool ([mcp.md](mcp.md)). It's local only, not for
  cloud assistants.
- **Simulator**: *Tap a test card* on `/diag`, `POST /api/cards/<id>/tap`, or `nfc_cards` with `tap`.

Cards are recognised by the ID they're made with. Nothing is read from or written to them, so any
ISO 14443A card or sticker works (NTAG213/215/216, MIFARE). Phones and some bank cards show a new
random ID on every tap; the hub won't save those.

## Setting up the reader (PN532)

1. With the power off, set the module's two switches to **HSU** (serial).
2. Connect it to HAT header J12, or without the HAT straight to the Pi's header:

   | Module | Pi |
   |---|---|
   | GND | GND (pin 6) |
   | VCC | 3.3 V (pin 1 or 17) |
   | TXD | GPIO15 RXD (pin 10) |
   | RXD | GPIO14 TXD (pin 8) |

3. Add `"nfc_reader": true` to `/etc/buzzard/secrets.json` on the hub:

   ```bash
   sudo sh -c 'umask 077 && jq ".nfc_reader = true" /etc/buzzard/secrets.json > /etc/buzzard/secrets.json.new && mv /etc/buzzard/secrets.json.new /etc/buzzard/secrets.json'
   sudo ansible-playbook -i localhost, -c local /opt/buzzard/app/provision/site.yml
   sudo reboot
   ```

   This turns on the serial port on GPIO14/15, moves Bluetooth (which Buzzard doesn't use) off it, takes
   the Linux serial console off it, and lets the app use it.
4. `/diag` says *Reader ready (PN532 v1.6 on /dev/ttyAMA0)*. Tap a card.

| `/diag` says | Check |
|---|---|
| no answer from the reader | Switches on HSU; TXD and RXD not swapped; 3.3 V and GND |
| No such file or directory | Reboot after step 3 |
| Permission denied | Run step 3 again: it adds the app to the `dialout` group |

The hub keeps trying every few seconds, so a reader plugged in later is picked up without a restart.

On a laptop, a PN532 on a USB serial adapter works with the simulator (Linux or macOS):
`BUZZARD_NFC=/dev/ttyUSB0 python -m buzzard`.

## For developers

- `software/buzzard/nfc.py`: the PN532 driver (serial, no extra packages), and `TapFilter`, which turns
  looks at the reader into taps. Runs in its own thread, only when `BUZZARD_NFC` names a port.
- `software/buzzard/cards.py`: the saved cards.
- `Hub.handle_card(card, ts, source)`: the one way in for every tap, real or simulated.
- **Adding what cards do:** `Hub._card_tapped(card)` in `hub.py` is the only place to change. It gets the
  saved card and returns what happened, for the log. Store what a card does as more keys on the card
  (renaming keeps them), act through `Hub.do()` so the game's rules apply, and add the setting to the
  `nfc_cards` tool.
