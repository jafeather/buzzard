# Making a game with your own AI account

Buzzard can write a new game itself, with no AI assistant connected. Connect an account once on the
settings page, then open **Make a new game** from *Choose a game* on the host page (or go to
`http://buzzard.local/make`). One account is connected at a time:

| Account | How | What a game costs |
|---|---|---|
| ChatGPT Plus or Pro | Sign in | Counts toward the plan's usage |
| Claude | API key | Billed to the key's owner, roughly $0.26 with Claude Opus 5.6 |
| OpenAI | API key | Billed to the key's owner, roughly $0.13 with GPT-6.2 Sol |

The costs are estimates from list prices in December 2026; fixes and thinking add to them. A Claude
subscription can't be used: Anthropic
[doesn't let other apps](https://code.claude.com/docs/en/legal-and-compliance) sign in to it. Max and
Ultra plans do include [monthly API credits](https://platform.claude.com/docs/en/about-claude/api-credits-for-subscribers)
that a key can draw on.

Only models that write good questions are offered: the small, cheap kinds (Haiku, Luna, Terra, mini)
are left out. *Automatic* takes the newest Claude Opus or GPT Sol.

## Using an API key

Settings, **AI**: create a key at [Claude](https://platform.claude.com/settings/keys) or
[OpenAI](https://platform.openai.com/api-keys), paste it and tap **Connect**. Buzzard sees which of the
two it is and checks it right away, which is free. A restricted OpenAI key needs permission to list
models and to use the Responses API. Setting a spending limit with the provider is a good idea.

On `http://buzzard.local` the key crosses your home Wi-Fi unencrypted when you paste it, like
everything on the host pages. Use the hub's https address if it has one.

## Signing in with ChatGPT

In the iPhone and iPad app: Games, **Make a new game**, **Continue with ChatGPT**, and sign in. The app
catches the address below by itself.

On the web page: Settings, **AI**, **Continue with ChatGPT**:

1. ChatGPT opens in a new tab. Sign in and allow Buzzard to use the plan.
2. The browser then goes to a page that **can't load**. That is expected: OpenAI only sends apps like
   this back to `127.0.0.1`, which is the phone in your hand and not the hub.
3. Copy that page's whole address, go back to the settings page, paste it and tap **Connect**.

The address works once, for 15 minutes, and only on the hub that started the sign-in. Treat it like a
password anyway. The same card shows the connected account and lets you pick the model, set the most
games a day (10 to start with), open the provider's usage page and disconnect.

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

- Sent to the AI company (OpenAI or Anthropic): the ages, the topics, the notes, and the game being fixed. **Never names**, unless
  someone types one into the topics or notes. Requests ask OpenAI not to store them (`store: false`);
  Anthropic normally deletes API requests after 30 days.
- Kept on the hub: the sign-in or key, in `chatgpt.json` or `ai_key.json` in the data folder, readable only by the hub's own
  user. It isn't in the nightly backups, so connect again after a restore. No page, API answer, log or
  AI assistant ever gets it.
- Anyone on the home network can open the page, like the rest of the host pages, so the daily limit is
  what protects the plan or the bill.
- AI assistants on the home network can do the same with `make_game` and `ai_account`
<<<<<<< HEAD
  ([mcp.md](mcp.md)); assistants in the cloud can't. Signing in is only possible on the settings page and in the iOS app.
=======
  ([mcp.md](mcp.md)); assistants in the cloud can't. Connecting is only possible on the settings page.
>>>>>>> origin/main

## In the code

`chatgpt.py` is the ChatGPT account (sign-in, tokens, questions to the model), `ai_accounts.py` the
Claude and OpenAI keys and which account is in use, `maker.py` the job (lineup,
writing, checks, daily limit), `static/make.html` the screen. Tests run against a stand-in OpenAI:
`tests/test_make_game.py` and `tests/test_ai_keys.py`.

OpenAI documents the sign-in at <https://developers.openai.com/siwc>. Pasting the address isn't in those
docs; it was tried with a real account on 2026-12-24.
