# Quiz Ladder: one player, four answers, a million (built 2026-12-22)

A second kind of game next to the Jeopardy-style board. One player climbs 15 (or 10) multiple-choice
questions, answering with the four colored buttons. Asked for by Jason on 2026-12-21; plan agreed
2026-12-22. The rules are in `software/buzzard/ladder.py`, with tests in `tests/test_ladder.py` and
`tests/test_ladder_hub.py`.

## How it plays

- **Hot seat.** On the title screen a player presses their color to take the seat. Another press takes it
  over; the same color again leaves it. The host button starts. With nobody seated the game plays the same
  but isn't saved.
- **Answers.** A is red, B blue, C green, D yellow (the same as the planned controller). The question
  appears first, then the answers one at a time; presses count once all four show.
- **Choosing and locking.** The first press chooses, another color changes it, and the same color again
  (at least 0.5 s after) locks it in. The result comes 2 s later, 4 s in the top third. Nobody judges:
  the hub knows the answer. Presses in the first 1.5 s after a result are ignored.
- **Host button.** During a question it opens and closes the lifeline menu: red 50:50, blue Ask the family,
  green New question, yellow Walk away (press twice). After a result it goes on, like any other button.
- **Final screen.** Pressing a color starts the same game over with that player in the seat.

## Money

| Levels | Prizes (**safe** levels in bold) |
|---|---|
| 15 | 100, 200, 300, 500, **1,000**, 2,000, 4,000, 8,000, 16,000, **32,000**, 64,000, 125,000, 250,000, 500,000, 1,000,000 |
| 10 | 100, 500, **1,000**, 5,000, 10,000, **25,000**, 50,000, 100,000, 500,000, 1,000,000 |

- Wrong answer: back to the last safe amount passed, or $0.
- Walk away, or run out of time: keep the last amount won.
- The top question right: $1,000,000, and it counts as a win.
- All-time table: its own, by best climb. Ending the game early saves nothing.

## Lifelines (each once)

- **50:50** takes away two wrong answers.
- **Ask the family** gives 45 seconds to talk, shown on the TV and the light ring.
- **New question** swaps in another at the same level. It needs a spare in the game file.

The question timer (settings page, off by default, up to 120 s) stops while the menu is up and
while the family talks.

## When something goes wrong

- **Skip** (host page, `host_action skip`): throws out a bad question, no lifeline used.
- **Count it as right** (host page, `fix_result`): after a wrong answer or a time-out, also on the final
  screen. The climb goes on, and a saved result is replaced when the climb ends again.

## Questions

The game file has `game_type: "ladder"` ([mcp.md](../mcp.md#quiz-ladder-format)). The hub mixes up the four
answers each time. With several questions at a level it picks one nobody has seen, else the one seen
longest ago (`ladder_seen.json` in the data folder, per game).

## Not built

- The four-button controller as input ([host-controller.md](host-controller.md)). Its A shares GPIO26 with today's
  host button, so the hub needs a setting for which one is plugged in, and another way to open the menu
  (such as holding a button).
- Several players racing, an audience vote, open answers judged by an AI.
