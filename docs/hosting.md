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

## Multi-round games: everyone hosts a round

Host page → **Choose a game → New multi-round game**: choose 2, 3 or 4 rounds, a board for each, and who hosts it (or let the players
take turns). An AI assistant can write the boards and set it up too ([mcp.md](mcp.md#multi-round-games)).

- Whoever hosts a round doesn't play in it, since they see the answers. Their score waits, and all scores carry on to the next round.
- When a round is over, the TV shows the scores and who hosts next. Tap **Next** on the host page or press the host button.
- The host page then asks you to **hand the phone over**, and shows nothing until the new host taps their name. Anyone else
  who has the host page open can see the answers, so close it on the players' phones.
- Someone else wants to host this round? Change **Host** on the title screen; if they had a later round, the two swap.
- Stop between two rounds and go on another day: the scores are kept, and **Play** goes on with the next round.
- Cut off in the middle of a round? The TV comes back at the start of that round. **Resume game** on the host page goes on where it was.

The Buzzard app for iPhone and iPad does all of this too: **Games → New multi-round game**, and the round's host and **Next** on the
Play tab. The Apple TV app shows the round, its host and the scores so far. Playing on an iPad without a hub has single boards only.

## Resuming a game that was cut off

The hub saves the game after every change: each right or wrong answer, wager and score fix. If it crashes, restarts or
loses power, open the host page when it's back: **Unfinished game** at the top shows the title, scores and how many clues
were played. **Resume game** goes on at the clue it was at. If buzzing was open, open it again. **Throw away** forgets it.

Putting another game on halfway keeps the old one there too. **End game** doesn't: that throws the progress away. The last
three are kept, for a week. In the Buzzard app for iPhone and iPad it's on the **Play** tab.

## Who buzzed when

During each clue the TV shows by the players' names how the race went:

- **1ST** for the winner, and **+84 ms** for someone who pressed that much later. Presses count up to 3 seconds after the winner's.
- **TOO EARLY** (red) for pressing while the clue is still being read. That locks the button for 250 ms. **EARLY +84 ms**: they
  buzzed in properly afterwards. **LOCKED OUT**: their only press after buzzing opened came while the button was still locked.

The times include handicaps, since that's what decides who answers. When a wrong answer reopens buzzing, the
times start over for the next race. The Apple TV app shows it too, and so does an iPad showing the hub's game (not a game played without a hub).

## Player stats

Host page → **All player stats** (under All-time, or `http://buzzard.local/stats`): how many games were played in all, and for
each player their games, wins, right answers, streak, best score, Daily Doubles and finals, and the categories
they're best at. **Show everyone on the TV** puts them side by side; open a player and choose **Show … on the TV**
for their own page. **Take off the TV** or the physical host button goes back to the game, which waits behind them. Not during a clue.

- **Streak**: right answers in a row, from game to game. A wrong answer ends it; not buzzing doesn't. The longest one is kept too.
- **Best at**: categories with more right than wrong answers, and at least two. There is no list of the worst ones, on purpose. More answers count for
  more, so 5 of 5 is ahead of 2 of 2. The same category name in two games counts as one. A quiz ladder counts under its title.
- **What counts**: finished games with a player's real name, and in a multi-round game each finished round. Fixing a result
  after the game fixes the stats. Games and wins go back to the first game, but the hub only saves who answered what since this
  feature came (December 2026), so everything about answers starts there.

The iPhone, iPad and Apple TV apps don't show these yet: use the web page, and the TV page on the hub's own HDMI or in a browser.

## Are the buzzers fair?

Host page → **Diagnostics → Buzzer test → Show on the TV** (or `http://buzzard.local/diag`). Then press the
physical host button: the TV counts down 3, 2, 1, **GO!**, everyone presses, and it shows who was first and how far
behind each of the others was, to a tenth of a millisecond when it's close. The host button starts the next round.

- **Presses before GO** are too early and sit that round out.
- **After five rounds** it says whether a button keeps coming in late: at least 40 ms behind the middle of the others, in
  at least four rounds out of five. Less than that is within how much people's own reactions vary.
- **Is it the button or the person?** The test times both together. Press all the buttons at once with a flat book, or swap
  buttons, choose **Start over** and test again: a lag that stays with the button is the button's.
- **Handicaps are left out**, so a player with one is slower in a game than in this test. The Diagnostics page lists them.

It works on the title screen, on the board and after a game, and the game waits behind it. It leaves the TV when you choose
**Close**, go on with the game, or after five minutes without a press. The times are the ones a game uses: the moment the
hub's hardware saw the button go down, so a slow TV affects everyone alike. The Apple TV app shows the test too.

## How it works

`software/buzzard/access.py`. The setting is `pair_to_host`. Pairing (`POST /api/phones/pair` with the code)
gives a random key: a browser gets it as an HttpOnly, SameSite=Strict cookie, the app (`"app": true`) in the
answer, and sends it as `Authorization: Bearer` on requests and on `/ws`. The hub stores only the key's hash
(`phones.json`). With the setting on, everything under `/api/` needs a key unless `access.OPEN` lists it, so
a new address is protected by default. A browser's cookie belongs to one address: opening the hub by another
name (`buzzard.local`, its IP, its HTTPS name) needs pairing there too.

On a plain `http://` address a key can be read by someone who can listen in on the network's traffic; the
hub's HTTPS name ([deploy.md](deploy.md)) prevents that.
