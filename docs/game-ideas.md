# Game ideas

Hardware constraint: each remote has **one button** (no A/B/C/D answer keys). Games work best
when *who pressed first* or *when you pressed* is the whole mechanic. Multiple-choice answers
work for **one player at a time**, using all four buttons: that's the Quiz Ladder, built 2026-12-22
([plans/quiz-ladder.md](plans/quiz-ladder.md)). For everyone at once they would need phones as answer pads.

All games sit on top of the same buzzer service (player N pressed at time T, set ring colors),
so each one is a separate rules module.

## No host needed (great for younger kids)

| Game | How it plays | Notes |
|---|---|---|
| **Quick Draw** | Ring glows red, turns green after a random delay; first press wins, early press is a foul | Pure reflexes; handicap setting matters most here. Doubles as a hardware test |
| **Stop When It's Right** | Answers flash on the TV one at a time; buzz when the correct one appears, wrong buzz loses points | Self-scoring, so AI can generate rounds with no host (idea from Buzz! "Look Before You Leap") |
| **Buzz If It's True** | A statement appears; press if true, lose points if false | Self-scoring, easy AI content |
| **Blind Stop** | A timer starts then hides; press at exactly 10 seconds; closest wins | Kids and adults equally bad at it |
| **Musical Buttons** | Music plays through the TV; when it stops, everyone presses; last one in is out | Musical chairs without chairs; elimination rounds |

## Quiz formats the host runs (AI can write the content)

| Game | How it plays | Notes |
|---|---|---|
| **Jeopardy** | v1 game | See `v1-spec.md` |
| **Family Feud style** | Two teams of two; buzz-off face-off; reveal the top answers on a board | AI writes plausible "survey" answers for any topic |
| **Pass the Bomb** | Answer correctly to pass the bomb; whoever holds it when it explodes loses points | Ring pulses faster as the fuse burns |
| **Point Stealer** | First correct answer picks an opponent to steal points from; wrong answer sits out a question | Kids love it |
| **Fastest Finger (sliding points)** | Everyone may answer; fastest correct gets the most points, then less for each after | Gentler than all-or-nothing, so younger kids still score |
| **Pyramid / Password style** | One player gives clues, teammates buzz to guess | Good for mixed-age teams |

## Media games (sound and pictures on the TV)

| Game | How it plays | Notes |
|---|---|---|
| **Name That Tune** | Short song clips, buzz to name it | Audio files stored on the Pi, works offline |
| **Name That Sound** | Animal noises, household sounds, cartoon effects | Perfect for little kids |
| **Picture Reveal** | A photo starts blurred and sharpens; earlier buzz = more points | Best with **family photos**: "Who's this baby?", "Where was this vacation?" |

## Future: AI voice

An optional voice host that reads each clue aloud (local text-to-speech on the Pi, or a cloud voice) so the
host can play too, and possibly speech recognition (Whisper-style) to judge spoken answers.

## Suggested build order after Jeopardy

1. **Quick Draw** – almost no new code; also tests the buttons and ring.
2. **Stop When It's Right** – shows off AI-made content with no host.
3. **Family Feud style** – the most-requested format after Jeopardy.

## Sources

Round ideas adapted from the PlayStation Buzz! quiz series (Fastest Finger, Point Stealer,
Pass the Bomb, Look Before You Leap) and classic TV formats (Family Feud, Name That Tune, Pyramid, Password).
