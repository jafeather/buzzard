# Writing Buzzard games (for people and AI assistants)

A Buzzard game is a Jeopardy-style board: categories across the top, clues worth more as they get
harder, optional Daily Doubles and an optional Final round. This guide covers how to write one
that plays well in a living room. An AI assistant connected to the hub gets the same guidance
three ways:

- the MCP prompts **`new_game`** (guided, nothing to fill in) and **`write_game`**, which clients that support prompts show as ready-made commands;
- the tool **`plan_game`**, which guides the user through setting up a game, one question at a time
  (see [Planning with the user](#planning-with-the-user));
- the tool **`get_game_format`**, which returns the exact format;
- the Claude skill in [`skills/buzzard-game-writer`](../skills/buzzard-game-writer/SKILL.md).

With no assistant at hand, the hub can write a game itself: see [make-a-game.md](make-a-game.md).

The hub also plays a **Quiz Ladder**: one player, 15 or 10 multiple-choice questions that get harder. See
[Writing a quiz ladder](#writing-a-quiz-ladder).

A **multi-round game** strings several boards together: the scores carry on and another player hosts each round. Write each
round as its own board (a quick one, unless you have all evening), with no category or answer twice in the whole game, then
join them with `save_multi_round` ([how](mcp.md#multi-round-games)).

## Planning with the user

Nobody should have to list everything up front. "I want to play a new Buzzard game" is enough: the
assistant then asks **one easy question per message** and skips what it already knows:

1. **What kind of game:** the full board, a quick board, a multi-round game (then: 2, 3 or 4 rounds?) or a Quiz Ladder.
2. **Who's playing, how old, and who has which color.** Ages set how hard each value is, so the
   assistant always asks for them when they're missing, even if it knows who's playing ("the kids").
   The names go on the buzzers and the TV, and the hub remembers the ages for next time.
3. **Pictures,** for anyone without one: they describe it ("a dinosaur in a party hat") and the
   assistant draws it. Skipping is fine.
4. **What everyone is into,** with a few ideas to get started.
5. **A narrower topic, if one is too broad.** For "fifth grade": what are they learning right now? For
   "Sports": a team, an era, the Olympics? See [How narrow a topic should be](#how-narrow-a-topic-should-be).
6. **The lineup.** The assistant proposes the full set of categories, built from what they said, and
   they swap what they don't like. For example, "Harry Potter, Space" might get "Magical Creatures",
   "Planets & Moons" and "Astronauts". It leaves out categories already in the library, unless the user
   wants a rematch.
7. **Last check:** how hard, and anything personal (a pet, a trip, an inside joke, topics to avoid).

Any question can be skipped, and "just make it" ends them all: the assistant picks and says what it
assumed. Someone who gives the players' ages and all the categories at once isn't asked anything.
With the hub connected, the `plan_game` tool leads this conversation ([how](mcp.md#guided-setup)).

## How narrow a topic should be

A category is the right size when players can guess what might come up, and the writer can list at least
eight different answers for it, from easy to hard, before writing any clues.

| Asked for | Size | What to do |
|---|---|---|
| Fifth grade | Too broad: a whole school year | Ask what they're learning right now. Offer a few units: fractions, the American Revolution, ecosystems |
| Science | Too broad: a whole subject | Offer parts of it: the human body, weather and the water cycle, magnets and electricity |
| The American Revolution | About right | People, places, events and dates to spread from easy to hard |
| Quidditch positions | Too narrow: there are only four | Widen it one step: Quidditch |

For a whole game on a broad theme, give each category its own slice of it. The assistant suggests and the
user picks. The same advice is in `get_game_format` under `topics`, and the hub's list of broad subjects is in
`software/buzzard/topics.py`.

## The format (short)

```json
{
  "title": "Science Night",
  "audience": "ages 8-12",
  "difficulty": "easy",
  "categories": [
    { "name": "Space",
      "clues": [
        { "value": 200, "clue": "This planet is called the Red Planet",
          "response": "What is Mars?",
          "sources": [{ "url": "https://en.wikipedia.org/wiki/Mars", "title": "Mars (Wikipedia)" }],
          "note": "Red from iron oxide (rust) dust. Accept 'Mars'." }
      ] }
  ],
  "final": { "category": "Oceans", "clue": "The deepest point in any ocean lies in this trench",
             "response": "What is the Mariana Trench?" }
}
```

- 1–6 categories and 1–10 clues each. The standard board is 6 × 5, worth 200–1000.
- `difficulty`: `easy`, `medium`, `hard` or `mixed`. `audience` is free text.
- `daily_double: true` marks a clue. If none are marked, the hub hides one at random.
- `sources`, `image` and `note` are for the **host only**, so they can fact-check answers during the game.
- `say` (optional): what the TV's voice reads instead of the clue, only when a name, symbol, formula or
  number would be misread ("π starts 3.14" → say "Pi starts three point one four"). The hub already
  handles years, `$`, `%`, `&`, `#1`, degrees, blanks and common abbreviations ([read-aloud.md](read-aloud.md)).
- Full schema: the `get_game_format` tool, or [mcp.md](mcp.md#game-format).

## What makes a good game

**Pitch it to the room.**

| Audience | Clues | Example 200 → 1000 |
|---|---|---|
| Ages 5–7 | Picture-book facts, colors, animals, sounds. One idea per clue | "This animal says moo" → "Baby frogs are called these" |
| Ages 8–12 | School-level facts, popular books and movies, sports basics | "Our planet's natural satellite" → "The gas plants take in" |
| Teens | Middle and high school topics, pop culture, wordplay | "Number of sides on a hexagon" → "Author of *The Hobbit*" |
| Adults / mixed | A range in each category: a 200 most people know, a 1000 for the buff | |

For a mixed-age family, make each category's 200 and 400 kid-friendly and its 800 and 1000 for
grown-ups. Mixed-age families do best with `mixed`, plus handicaps on the settings page.

**Climb the value ladder.** Each row is clearly harder than the one above. Same topic, harder detail
beats a different topic.

**Categories.** Make names fun but clear ("Sounds Like Breakfast", "Planet Pop Quiz"). Keep each
category to one theme. Put a variety across the board: facts, wordplay, "before & after", pictures in words.

**Clues.**
- Write the clue as a statement and the answer as a question ("What is Mars?"). That's Jeopardy
  style, though the hub accepts any phrasing.
- One correct answer. If two answers fit, add a detail that rules one out.
- Never put the answer, or any of its words, in the clue or category name. The hub refuses a clue
  that contains its whole answer, and warns when it contains the answer's main word.
- Write one clear, true sentence the host can read once. If it needs re-reading, rewrite it.
- One response. Other answers to accept go in the note ("Accept JNCOs or wide-leg jeans.").

Bad clues, and how to fix them:

| Bad clue | Response | Problem | Better clue |
| --- | --- | --- | --- |
| These baggy jeans worn low on the hips were a major fashion statement of the decade | What are baggy jeans (or JNCO jeans)? | Answer in the clue; alternatives in the response | Skater kids wore these extra-wide pants, often from JNCO, so long they dragged on the ground (note: Accept JNCOs) |
| This temporary tattoo-like body art used sticky designs popular at malls and fairs | What are stick-on tattoos (or temporary tattoos)? | "Temporary tattoo" is in the clue | Kids pressed these on with a wet paper towel, and they washed off in a few days |
| This 1993 Jurassic Park sequel's actual first film introduced audiences to living dinosaurs | What is Jurassic Park? | Answer in the clue, and it contradicts itself | Dinosaurs cloned from DNA in amber-trapped mosquitoes run loose in this 1993 Steven Spielberg film |
| A word that sounds like "knight" but means after dark | What is night? | Read aloud, "knight" and "night" sound the same: the clue just says the answer | The dark hours between sunset and sunrise |
| The Berlin Wall fell in this year | What is 1989? | The answer is a year | In 1989 this barrier came down, reuniting a divided German city |
| The capital city of a country in South America | What is Brasília? | A dozen answers fit | Lima is the capital of this South American country |
| He is the greatest basketball player of all time | Who is Michael Jordan? | An opinion | This Chicago Bulls star won six NBA championships and starred with Bugs Bunny in "Space Jam" |

More examples, good and bad, are in `get_game_format` (`good_examples`, `bad_examples`). They come from a
family's own verdicts on sample questions.

- No dates as answers. "The Berlin Wall fell in this year" is know-it-or-don't, and near misses feel unfair.
  A year in the clue is a fine hint. The hub warns when an answer is just a year.
- Answers are a name or a few words, not a sentence the host has to judge.
- Hard, not obscure: a good $1000 can be worked out or remembered. No counting trivia ("the number of
  staircases at Hogwarts"), no opinions ("the greatest player of all time").
- Kids who can't read yet play too. A clue has to work by ear alone, so no sums with several steps and
  nothing that needs a keyboard or a map.
- An easy $200 is good, even for older kids ("Florida is in this country").
- Short: the host reads it aloud. Under about 25 words; the hub warns above 30.
- Heard, not seen: no wordplay that needs the spelling (homophones, "sounds like", anagrams, silent
  letters, "starts with the letter…"). The hub refuses a clue that names a word sounding like its
  answer, and warns about other spelling-only clues.
- Keep it fair: no trick questions, and nothing that dates fast ("this year's champion…").

**Fact-check material** (strongly recommended for AI-written games):
- `sources`: 1–3 links that confirm the answer: an encyclopedia page, an official site, a
  reputable reference. **Use only links you're sure exist; never invent a URL.**
- `note`: one line on why it's right, plus answers to accept or reject ("Accept 'the Pacific'.
  Not 'Atlantic'.").
- `image`: optional, a picture that settles it (a map, an animal).

**Final round.** One hard but gettable clue, and a category that sounds intriguing before the clue is shown.

## Checklist before saving

- [ ] Every clue has exactly one right answer, and none of the answer's words are in the clue or
  category
- [ ] Every clue reads as one clear, true sentence (read it aloud once)
- [ ] One response per clue; other accepted answers are in the note
- [ ] Values climb by difficulty in every category
- [ ] Difficulty matches `audience` (read three random clues as if you were that age)
- [ ] No two clues share an answer or ask about the same thing, even reworded or in different
  categories (two floppy-disk clues on one board is a repeat). Same for games already saved. The
  hub warns you
- [ ] Sources are real and actually confirm the answer
- [ ] Spelling of names and places is checked

## A prompt for any AI assistant

Paste this into ChatGPT, Gemini, Claude or another assistant without the Buzzard connection, then
paste the result into the host page (**Choose a game → Import a game**). A custom GPT or project can
use it as its instructions.

```text
You write games for Buzzard, a family Jeopardy-style buzzer game. Ask me for the topics, the ages of
the players and how hard to make it (easy, medium, hard or mixed) if I haven't said.
Then reply with ONLY a JSON object:
{"title", "audience", "difficulty", "categories": [{"name", "clues": [{"value", "clue", "response",
"sources": [{"url", "title"}], "note"}]}], "final": {"category", "clue", "response", "sources", "note"}}
Rules: 6 categories x 5 clues worth 200, 400, 600, 800, 1000 unless I ask otherwise; each row clearly
harder than the one above; clues are statements under 25 words, responses are questions ("What is
Mars?"); exactly one right answer; never give the answer away in the clue or category, in writing or out loud; pitch every
clue to the ages I gave (for mixed ages: 200-400 for kids, 800-1000 for adults); add 1-3 real
sources per clue (only URLs you are certain exist, never invented) and a one-line note for the host
with answers to accept. No two clues with the same answer.
```

## Writing a quiz ladder

`"game_type": "ladder"` ([format](mcp.md#quiz-ladder-format), [rules](plans/quiz-ladder.md)). With the hub connected, pass
`game_type="ladder"` to `plan_game` and `get_game_format`.

- **Two questions for every level**, so "New question" works and the next player gets different ones.
- **Climb.** Level 1 is one the youngest player gets at once, the middle makes grown-ups think, and the top
  level is hard for everyone.
- **Exactly one right answer, beyond argument.** Check each wrong answer: could anyone defend it? Avoid facts
  that change (records, office holders) unless you give a year.
- **Wrong answers must be believable**: the same kind of thing as the right one, and about as long. If the right
  answer is usually the longest, players notice.
- **No silly wrong answers** past the first levels: with "Pizza" and "Homework" as choices, only one is possible.
- **No "all of the above"** and no answers that name a letter: the hub mixes up the order every time.
- **A fun fact as the `note`.** The TV shows it after the answer.
- Short: 140 characters for a question, 40 for an answer.
