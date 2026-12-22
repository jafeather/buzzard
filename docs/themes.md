# Themes

A theme changes how Buzzard looks and sounds: TV, host page and lid ring. These ship today:

| Theme | When | What changes |
|---|---|---|
| `classic` | Any day no other theme claims (the fallback) | The original purple stage |
| `christmas` | Dec 1–26 | Christmas stage with ornaments, Santa-hat Buzzard (logo and mascot), "Christmas Edition" banner, string lights, falling snow, gift-box board with snow-capped categories, candy-cane timer and score cards, sleigh-bell sounds ("Jingle Bells" when someone wins), red/green/white/gold twinkle on the ring |
| `newyear` | Dec 31 – Jan 1 | Purple and gold stage with teal ribbons and fireworks, top-hat Buzzard with a gold bow tie (logo and mascot), "New Year's Edition" banner, falling confetti, fireworks bursts (often on the title screen, now and then during play), gold-framed purple board with gold category banners, gold streamer timer and score cards, party-horn and firework sounds ("Auld Lang Syne" when someone wins), a countdown on the ring: gold LEDs go out one by one over 10 s, then a burst of colour |
| `winter` | Jan 2–31 | Icicles and frost, a knitted hat and scarf, snowflakes, bells ("Twinkle, Twinkle, Little Star") |
| `valentines` | Feb 10–14 | Roses and ribbons, heart glasses, floating hearts and petals, plucked strings ("Ode to Joy"), a soft heartbeat on the ring |
| `stpatricks` | Mar 14–17 | Emerald and gold, a buckled hat, shamrocks and coins, a flute ("The Irish Washerwoman") |
| `easter` | The 7 days before Easter and Easter Sunday | Eggs and blossom, bunny ears, eggs and butterflies, a flute (Vivaldi's "Spring") |
| `july4` | Jul 1–5 | Bunting, a star-spangled top hat, stars, streamers and fireworks, brass and snare ("Yankee Doodle"), red, white and blue marching round the ring |
| `summer` | Jul 6 – Aug 31 | Hibiscus and a sunset, sunglasses and a lei, flowers and bubbles, marimba ("Take Me Out to the Ball Game") |
| `halloween` | Oct 20–31 | Branches and bats, a witch hat and a jack-o'-lantern buzzer, bats and ghosts, spooky sounds ("In the Hall of the Mountain King") |
| `thanksgiving` | Monday to Sunday of the 4th Thursday of November | Leaves, wheat and gourds, a buckled hat and plaid scarf, leaves and acorns, plucked strings ("Simple Gifts") |
| `birthday` | The birthdays you save | Balloons and gifts, a party hat, balloons and sprinkles, toy piano ("Happy Birthday to You"), "Happy Birthday, *name*!" on the title screen |

The nine themes from `winter` down also throw a burst of their little pictures on the Daily Double screen.

**Birthdays:** host page → **Settings** → **Look** → **Birthdays** (AI assistants: `set_birthday`). A
name with a month and day, no year; they stay on the hub (`birthdays.json`), and the shared cloud tools
never return them. On the day, the birthday theme wins over every other date, also at Christmas.
Several people on one day share it. February 29 shows on February 28 in other years.

**Choosing:** host page → **Settings** → **Look** → **Theme**: *Automatic (by date)* (the default) or a specific
theme. AI assistants use `update_settings(theme=...)`. Changes reach the TV and phones at once (they
reload themselves), and at midnight on a theme's first day the TV switches on its own within about
15 seconds.

## Adding a theme

Add a folder `software/buzzard/static/themes/<id>/` with a `theme.json`. That's all the hub needs.
Every file is optional except `theme.json`.

```json
{
  "id": "halloween",
  "label": "Halloween",
  "description": "One line for the host page",
  "dates": [{ "from": "10-20", "to": "10-31" }],
  "priority": 10,
  "banner": "Halloween Edition",
  "css": "theme.css",
  "js": "effects.js",
  "assets": { "stage": "stage.jpg", "mascot": "mascot.webp", "logo": "logo.webp" },
  "bits": ["bit-1.webp", "bit-2.webp"],
  "ring": { "idle": "twinkle", "colors": ["#ff7a00", "#7a00ff", "#00ff60"] }
}
```

- **`dates`:** month-day windows, inclusive. A window may wrap the new year (`"12-28"` to `"01-02"`).
  Several windows are fine. If two themes' windows overlap, the higher `priority` wins.
  A holiday that moves is `{ "rule": "easter", "before": 7, "after": 0 }` (or `"thanksgiving"`): the
  days before and after it. More rules go in `RULES` in `themes.py`.
- **`banner`:** the line under the title screen's logo, as the CSS variable `--banner`.
- **`bits`:** little pictures (128 px) for `effects.js`, as `theme.bits`.
- **`css`:** loaded after each page's own styles. Start with the palette variables (`--night`,
  `--plum`, `--gold`, `--zap`, `--cream`, `--ink`…; see `static/theme.css`). Then style what you
  like per page: `body[data-page="tv"]`, `"host"` (the host page and its settings page), `"diag"`, `"connect"`. Useful TV hooks: `.cell.cat`
  (categories), `.cell.val` and `.used` (board), `.overlay` (clue screens), `.score` (scores),
  `.bar` (buzz timer), `.ov-screen.title` (title screen).
- **`js`:** an ES module. `export function start({ page, theme })` runs once per page (add decorations,
  canvases). `export const sounds = { correct: () => …, done: … }` replaces sound effects by event
  name (`start`, `joined`, `open`, `buzz`, `correct`, `wrong`, `timeout`, `early`, `daily_double`,
  `final`, `done`). The helpers `tone`, `bell` and `PITCH` come from `/static/sounds.js`. Keep it
  light for the Pi 4: animate only `opacity`/`transform`, and draw canvases at 30 fps or less.
  Respect `prefers-reduced-motion`.
- **`assets`:** replacement pictures, with the same shapes as the classic ones (`static/img`).
  Anything left out keeps the classic picture.
- **`ring`:** what the lid ring does on the title screen. `idle` is `rainbow` (classic), `twinkle`
  with your `colors` (Christmas), or `countdown` (New Year's: the first colour drains clockwise LED by
  LED over 10 s, then a 2 s burst of all the `colors`), `heartbeat` (two soft beats, then a rest, in one
  colour after another) or `march` (blocks of the colours walking round). During the game the ring keeps the players' colours, so buzz-ins stay clear.

**The shared kit.** The nine themes from `winter` down are short because they share `static/season.css`
(framed tiles, light header plaques, stripes: `theme.css` imports it and sets the colours it lists) and
`static/season.js` (`sky()` drifts the `bits`; `seasonSounds()` makes every sound from an instrument, a
chord, an accent and a tune). Start a new season by copying one of them. The tunes are all in the public
domain; the sounds are made on the spot, with no recordings.

Pictures: keep the classic shapes and sizes (logo about 3:1, mascot about 1.1:1, stage 16:9) with
transparent backgrounds for the logo and mascot. `tests/test_themes.py` checks every theme folder
loads and that the files it names exist.
