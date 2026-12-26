# Who can host

Out of the box, anyone on your home network can open the host page, run the game, change settings and
see the answers. To allow only your own phones: host page → **Settings → Who can host → Only paired
phones: On**. In the Buzzard app for iPhone and iPad it's under **Settings → Who can host**. Turning it on pairs the phone you do it on.

**Pair another phone, tablet or computer** (once each):

- scan the **Host the game** QR code on the TV's title screen, which has the code in it, or
- open `http://buzzard.local/host` and type the 6-digit code from the TV, or
- in the Buzzard app for iPhone and iPad, choose the hub and type the code.

No TV? A phone that's already paired shows the code under **Settings → Who can host**. The code changes
every time the hub starts; paired phones stay paired. After five wrong codes the hub waits 10 minutes.

**Remove a phone** in the same place; it's locked out at once. Every paired phone can do everything: there
is one level. AI assistants are separate: they have their own keys ([mcp.md](mcp.md)).

**Lost every paired phone?** The TV shows the code on its title screen and under the board, so plug the hub into a TV and pair again.

## What others still see

A screen that isn't paired gets what the TV shows: the game, scores and players. No birthdays, no game list,
no answer before it's on the screen. The Apple TV app needs no pairing. The physical buttons always work.
On the hub's own setup Wi-Fi (BuzzardSetup), adding a Wi-Fi network works without pairing, so a new hub can
be set up with no TV.

## How it works

`software/buzzard/access.py`. The setting is `pair_to_host`. Pairing (`POST /api/phones/pair` with the code)
gives a random key: a browser gets it as an HttpOnly, SameSite=Strict cookie, the app (`"app": true`) in the
answer, and sends it as `Authorization: Bearer` on requests and on `/ws`. The hub stores only the key's hash
(`phones.json`). With the setting on, everything under `/api/` needs a key unless `access.OPEN` lists it, so
a new address is protected by default. A browser's cookie belongs to one address: opening the hub by another
name (`buzzard.local`, its IP, its HTTPS name) needs pairing there too.

On a plain `http://` address a key can be read by someone who can listen in on the network's traffic; the
hub's HTTPS name ([deploy.md](deploy.md)) prevents that.
