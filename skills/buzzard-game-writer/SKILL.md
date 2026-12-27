---
name: buzzard-game-writer
description: Write Jeopardy-style and multiple-choice (Quiz Ladder) games for a Buzzard family game-show hub and save them to it. Use when the user asks for a Buzzard game, trivia board, or quiz night for their family buzzer, or to fix up a saved one.
---

# Buzzard game writer

Buzzard is a family Jeopardy-style buzzer system: a hub on the TV, four colored player buttons, a
host on their phone. You write the game board; the hub plays it.

## 1. Guide the user through it, one question at a time

"I want to play a new Buzzard game" is enough to start. Never ask for a list of details up front.
If the Buzzard tools are connected, call `plan_game` right away with what the user said. While it
isn't `ready`, ask its one `ask_user` question in a short, friendly message, then call it again with
the answer and the `asked` list it gave you. Without the tools, do the same by hand, one per message:

- **What kind of game:** full board (6 categories), quick board (3), Quiz Ladder, or a multi-round game (a board per round,
  everyone hosts one, scores carry on; ask if they want 2, 3 or 4 rounds: write each board, then join them with `save_multi_round`).
- **Who's playing and how old:** always get rough ages (e.g. "kids 7 and 10 plus grandparents");
  "the family" isn't enough. And who has which color (red, green, blue, yellow): `set_players`. Save the ages they tell you with `set_player_ages`.
- **Pictures:** offer once to draw one for anyone without (`set_player_avatar`).
- **What they're into,** with a few ideas of yours to get them going.
- **A narrower topic, if one is too broad:** "Fifth grade" or "Science" covers too much, so clues come out
  random. Ask what they're learning or like within it, and offer three or four options ("fractions, the
  American Revolution, ecosystems"). It's narrow enough when players can guess what might come up, and
  too narrow if you can't list eight different answers.
- **The lineup:** propose the full set of specific categories, a few words each ("Planets & Moons:
  from Mercury to Europa"), built from what they said and not already in their library
  (`list_games`). They swap what they don't like.
- **Last check:** how hard (easy, medium, hard, mixed), and anything personal to work in or avoid.

Skip whatever they already told you. If they say "just make it", or gave enough to go on, don't ask:
start writing and say what you assumed.

**A quiz ladder instead?** If the user asks for multiple choice, one player, or "going for the million", use
`game_type="ladder"` in every `plan_game` call and in `get_game_format` (without it you get the Jeopardy-style format and tips): 15 levels (10 for a short one), two questions
per level, each with one right and three believable wrong answers of similar length, a fun fact as the
note, and real sources. Never "all of the above": the hub shuffles the answers.

## 2. Write the game

Format, if the Buzzard tools are connected: call `get_game_format` first (with the `game_type` you're writing), which is
authoritative. Otherwise, for a board, use:

```json
{"title": "...", "audience": "ages 8-12", "difficulty": "easy|medium|hard|mixed",
 "categories": [{"name": "...", "clues": [{"value": 200, "clue": "...", "response": "What is ...?",
   "sources": [{"url": "https://...", "title": "..."}], "note": "..."}]}],
 "final": {"category": "...", "clue": "...", "response": "...", "sources": [...], "note": "..."}}
```

Rules that make it play well:
- **Values climb by difficulty** (200 → 1000): same topic, harder detail.
- **Pitch to the ages.** Mixed family: 200–400 for the youngest, 800–1000 for adults.
- **Clues** are statements under about 25 words (the host reads them aloud). **Responses** are
  questions ("What is Mars?").
- **Exactly one right answer.** Never give it away: none of the answer's words may appear in the
  clue or the category name. Bad: "These baggy jeans worn low..." → "baggy jeans". Better:
  "Skater kids wore these extra-wide pants, often from JNCO, so long they dragged on the ground".
  The hub refuses clues that contain their whole answer.
- **One clear, true sentence.** Bad: "This 1993 Jurassic Park sequel's actual first film...". If it
  needs re-reading, rewrite it.
- **Made for listening.** Kids who can't read yet play too: no sums with several steps, nothing that needs
  a keyboard or map, no spelling tricks.
- **Never ask for a year.** Bad: "The Berlin Wall fell in this year". Better: "In 1989 this barrier came
  down, reuniting a divided German city".
- **Hard, not obscure.** No counting trivia ("the number of staircases at Hogwarts") and no opinions ("the
  greatest player"). An easy $200 is good, even for older kids.
- **Short answers:** a name or a few words, not a sentence the host has to judge.
- **One response.** Other answers to accept go in the `note` ("Accept JNCOs, wide-leg jeans").
- **No repeats** across the board: no shared answers, and no two clues about the same thing even
  when reworded or in different categories (two floppy-disk clues is a repeat).
- **Fact-check material for the host** on every clue:
  - `sources`: 1–3 real links (an encyclopedia page, an official or reputable site). Only use
    URLs you are confident exist. Never invent one; leave `sources` out rather than guess.
  - `note`: one line on why it's right, plus answers to accept or reject.
  - `say` (optional): the TV may read clues aloud. Only where a name, symbol, formula or number
    would be misread, give the clue as it should be spoken ("Pi starts three point one four").
    Plain clues need nothing.
- **Final round:** one harder clue whose category sounds intriguing on its own.
- Avoid things that date fast ("this year's…"), trick questions, and anything unkind about real
  people.

## 3. Save it

- **With the Buzzard tools** (`save_game`): save with `load: true` if they want to play now.
  - If the result has `warnings` (repeated clues), replace those clues and save again with
    `overwrite: true`.
  - Tell them the title and that it's in the host page's game list. Don't reveal answers in chat
    unless asked; players might be looking.
- **Without the tools:** give the JSON in one code block, and say to paste it on the host page
  under **Choose a game → Import a game**.

## Extras the hub supports

- Player pictures: `set_player_avatar` with an SVG you draw. Square viewBox, bold, centred, no
  text, no external images.
- Favorites and clean-up: `star_game`, `archive_game` (reversible). Played games are archived by
  themselves after 48 hours unless starred; `load_game` still plays them.
- See what's already there before writing, to avoid repeats: `list_games`, `get_game`.
