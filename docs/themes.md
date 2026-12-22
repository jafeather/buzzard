# Themes

A theme changes how Buzzard looks and sounds: TV, host page and lid ring. Three ship today:

| Theme | When | What changes |
|---|---|---|
| `classic` | Any day no other theme claims (the fallback) | The original purple stage |
| `christmas` | Dec 1–26 | Christmas stage with ornaments, Santa-hat Buzzard (logo and mascot), "Christmas Edition" banner, string lights, falling snow, gift-box board with snow-capped categories, candy-cane timer and score cards, sleigh-bell sounds ("Jingle Bells" when someone wins), red/green/white/gold twinkle on the ring |
| `newyear` | Dec 31 – Jan 1 | Purple and gold stage with teal ribbons and fireworks, top-hat Buzzard with a gold bow tie (logo and mascot), "New Year's Edition" banner, falling confetti, fireworks bursts (often on the title screen, now and then during play), gold-framed purple board with gold category banners, gold streamer timer and score cards, party-horn and firework sounds ("Auld Lang Syne" when someone wins), a countdown on the ring: gold LEDs go out one by one over 10 s, then a burst of colour |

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
  "css": "theme.css",
  "js": "effects.js",
  "assets": { "stage": "stage.jpg", "mascot": "mascot.webp", "logo": "logo.webp" },
  "ring": { "idle": "twinkle", "colors": ["#ff7a00", "#7a00ff", "#00ff60"] }
}
```

- **`dates`:** month-day windows, inclusive. A window may wrap the new year (`"12-28"` to `"01-02"`).
  Several windows are fine. If two themes' windows overlap, the higher `priority` wins.
- **`css`:** loaded after each page's own styles. Start with the palette variables (`--night`,
  `--plum`, `--gold`, `--zap`, `--cream`, `--ink`…; see `static/theme.css`). Then style what you
  like per page: `body[data-page="tv"]`, `"host"` (the host page and its settings page), `"diag"`, `"connect"`. Useful TV hooks: `.cell.cat`
  (categories), `.cell.val` and `.used` (board), `.overlay` (clue screens), `.score` (scores),
  `.bar` (buzz timer), `.ov-screen.title` (title screen).
- **`js`:** an ES module. `export function start({ page })` runs once per page (add decorations,
  canvases). `export const sounds = { correct: () => …, done: … }` replaces sound effects by event
  name (`start`, `joined`, `open`, `buzz`, `correct`, `wrong`, `timeout`, `early`, `daily_double`,
  `final`, `done`). The helpers `tone`, `bell` and `PITCH` come from `/static/sounds.js`. Keep it
  light for the Pi 4: animate only `opacity`/`transform`, and draw canvases at 30 fps or less.
  Respect `prefers-reduced-motion`.
- **`assets`:** replacement pictures, with the same shapes as the classic ones (`static/img`).
  Anything left out keeps the classic picture.
- **`ring`:** what the lid ring does on the title screen. `idle` is `rainbow` (classic), `twinkle`
  with your `colors` (Christmas), or `countdown` (New Year's: the first colour drains clockwise LED by
  LED over 10 s, then a 2 s burst of all the `colors`). During the game the ring keeps the players' colours, so buzz-ins stay clear.

Pictures: keep the classic shapes and sizes (logo about 3:1, mascot about 1.1:1, stage 16:9) with
transparent backgrounds for the logo and mascot. `tests/test_themes.py` checks every theme folder
loads and that the files it names exist.
