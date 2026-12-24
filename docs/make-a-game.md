# Making a game with your ChatGPT plan

Buzzard can write a new game itself, with no AI assistant connected. Sign in once with ChatGPT on the
settings page, then open **Make a new game** from *Choose a game* on the host page (or go to
`http://buzzard.local/make`). It needs a ChatGPT plan that other apps may use (Plus or Pro), and the
games count toward that plan's usage.

## Signing in

In the iPhone and iPad app: Games, **Make a new game**, **Continue with ChatGPT**, and sign in. The app
catches the address below by itself.

On the web page: Settings, **AI**, **Continue with ChatGPT**:

1. ChatGPT opens in a new tab. Sign in and allow Buzzard to use the plan.
2. The browser then goes to a page that **can't load**. That is expected: OpenAI only sends apps like
   this back to `127.0.0.1`, which is the phone in your hand and not the hub.
3. Copy that page's whole address, go back to the settings page, paste it and tap **Connect**.

The address works once, for 15 minutes, and only on the hub that started the sign-in. Treat it like a
password anyway. The same card shows the connected account and lets you pick the model, set the most
games a day (10 to start with), open ChatGPT's usage page and sign out.

## Making a game

1. **Fill in the form:** full board, quick board or Quiz Ladder; who's playing; topics; how hard; Final
   round; anything to include or avoid. Ages the hub remembers are filled in.
2. **Look at the categories.** Swap one for a spare, or type your own. (A Quiz Ladder has no categories,
   so it skips this.)
3. **Wait a few minutes.** The page can be closed; the game shows up in the list.
4. **Read it through**, replace single questions, then **Play now** or leave it for later.

The hub gives the AI the same rules connected assistants get ([game-writing.md](game-writing.md)), then
checks the result as it does any other game: answers given away in the clue, look-alikes of questions
in other games, answers that don't fit the TV. Problems go back to the AI up to twice; what's left
is listed above the game. Source links that don't open are removed.

## What is sent, what is kept

- Sent to OpenAI: the ages, the topics, the notes, and the game being fixed. **Never names**, unless
  someone types one into the topics or notes. Requests ask OpenAI not to store them (`store: false`).
- Kept on the hub: the sign-in, in `chatgpt.json` in the data folder, readable only by the hub's own
  user. It isn't in the nightly backups, so sign in again after a restore. No page, API answer, log or
  AI assistant ever gets it.
- Anyone on the home network can open the page, like the rest of the host pages, so the daily limit is
  what protects the plan.
- AI assistants on the home network can do the same with `make_game` and `ai_account`
  ([mcp.md](mcp.md)); assistants in the cloud can't. Signing in is only possible on the settings page and in the iOS app.

## In the code

`chatgpt.py` is the account (sign-in, tokens, questions to the model), `maker.py` the job (lineup,
writing, checks, daily limit), `static/make.html` the screen. Tests run against a stand-in OpenAI:
`tests/test_make_game.py`.

OpenAI documents the sign-in at <https://developers.openai.com/siwc>. Pasting the address isn't in those
docs; it was tried with a real account on 2026-12-24.
