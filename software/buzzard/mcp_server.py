"""MCP interface so AI assistants (Claude, Copilot, ChatGPT...) can run Buzzard.

Endpoint: http://<hub>/mcp  (Streamable HTTP)
Auth:     header  Authorization: Bearer <key>   (each assistant's own, from pairing at /connect)

RULE: every feature a person can use must also be reachable here. When you add
an action, a game type or a setting, add/extend a tool and update docs/mcp.md.
tests/test_mcp.py checks that every hub action is exposed.
"""
from __future__ import annotations

import base64
import contextvars
import functools
import hmac
import inspect
import time
from typing import Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings

import logging
from urllib.parse import parse_qs

from . import access, agents, cards, cloud, diag, feedback, game_plan, history, player_stats, storage, topics
from . import os_update as osupdate
from . import power
from .engine import COLOR_NAMES, PLAYERS
from .ladder import LADDERS, SAFE
from .hub import ACTIONS, SIM, hub, player_id

INSTRUCTIONS = """\
Buzzard is a family game-show buzzer system (Jeopardy-style) running on a box connected to the TV.
Four players have colored buttons: red, green, blue, yellow. A host button opens buzzing.
There are two kinds of game (game_type): "jeopardy", a board of clues for up to four players, and
"ladder", the Quiz Ladder: one player climbs 15 (or 10) multiple-choice questions for pretend money.
A multi-round game strings several jeopardy boards together: scores carry on, and each round has another player as host.

Typical requests and how to handle them:
- "I want to play a new Buzzard game" / "make us a game" / "make a game about X": call plan_game right
  away with what the user said, however little that is; never ask them for a list of details first. It
  guides the conversation: ask the user its one question, call it again with the answer and the asked
  list it gives you, and repeat until it's ready. One question per message, and nothing they already
  told you. When ready: get_game_format (with the brief's game_type), write the game, save_game (load=true to put it on the TV).
  Pitch clues to the players' ages; add 1-3 real sources per clue (and a short note) so the host can
  fact-check; never invent links.
- "Make a quiz ladder" / "a new ladder game" / "a multiple-choice game, one player going for the million": the same steps
  with game_type="ladder" in every plan_game call and in get_game_format: leave it out there and you get
  the format and tips of the Jeopardy-style board, which don't fit.
- "Make a multi-round game" / "four rounds, each of us hosts one": plan_game with rounds (2 to 4; 0 if they didn't say how many), write and save_game each board
  (load=false), then save_multi_round with their ids in order (load=true to play now). host_action next_round goes on.
- "Give Dad a dinosaur avatar": set_player_avatar with an SVG you draw (or a picture / https link).
- "Archive the old games": archive_game (reversible; list_games include_archived shows them). Played games
  are archived by themselves after 48 hours (starred ones stay). "Play that one again": load_game works on them too.
- "Dad is red, Emma is green...": call set_players.
- "Emma is 9 and Dad is a grown-up" / "Emma turned 10": set_player_ages (remembered for the next games).
- "What's the score?": call get_status.
- "The hub crashed" / "somebody pulled the plug" / "we lost our game": resume_game.
- Running the game yourself: host_action select -> open -> (players buzz) -> correct/wrong -> board.
  Daily Double (phase dd_wager): daily_double_wager. After the last clue: final_jeopardy wager/show_clue/start_timer/judge.
- Running a quiz ladder: host_action join (who's in the hot seat) -> start -> answer (choice) -> lock ->
  the result shows by itself -> next. use_lifeline for 50:50, ask the family or a new question;
  walk_away keeps the money. Only lock when the player says it's their final answer.
- "Tell the developer...", "this is broken", "I have an idea for Buzzard": send_feedback (show the
  user the wording first; nothing personal unless they want it in).
- "What's Emma best at?" / "who has the longest streak?" / "how many games have we played?": get_player_stats.
  "Put the leaderboard on the TV" / "show Emma's stats on the TV": show_player_stats.
- "Who's winning all-time?": get_history. "Give Dad a head start handicap": set_handicap.
- "The kids are playing with us tonight" / "make it fairer when someone runs away with it": set_catch_up.
- "Read the clues in a British voice" / "what voices are there?": update_settings voice, game_audio.
- "Emma's birthday is March 14": set_birthday (that day the TV wishes Emma a happy birthday). "Put on the Halloween look": update_settings theme.
- "A button isn't working" / "is the ring wired right?": get_diagnostics, test_ring.
- "Is Emma's buzzer slower?" / "prove the buttons are fair": buzz_test.
- "How full is the SD card?" / "clear the audio of the games we've played": get_diagnostics (storage), game_audio.
- "Is the card reader working?" / "call this card Space": nfc_cards.
- "Update the hub's system" / "did the update work?" / "undo the system update": os_update.
- "Restart Buzzard" / "turn the hub off": hub_power.
- "Add grandma's Wi-Fi" / "what network is it on?": add_wifi, wifi_status, forget_wifi.
- "Let Buzzard write the game itself" / "use my ChatGPT plan" / "use my Claude key": make_game. Normally you write games
  yourself (plan_game, save_game); make_game spends the owner's plan or money, so only when they ask for it.
- "Which AIs are connected?" / "disconnect my old laptop": list_ai_connections, remove_ai_connection.
- "Which phones can host?" / "lock out the kids' tablet" / "only our phones should host": paired_phones, update_settings pair_to_host.
Never reveal a clue's response, or a quiz ladder question's right answer, to players unless the user asks; the host sees it on their phone.
"""

mcp = MCPServer(name="Buzzard", instructions=INSTRUCTIONS)
_EXPECTED = (ValueError, FileNotFoundError, IndexError, KeyError, TypeError)

# Who is calling, set per request by mcp_asgi: {"kind": "local"|"cloud", "name": ..., "link": ...}
CALLER: contextvars.ContextVar[dict] = contextvars.ContextVar("caller", default={"kind": "local", "name": ""})

# What cloud assistants (through the relay, docs/cloud.md) may use. The hub decides, not the relay.
CLOUD_TOOLS = {"get_status", "plan_game", "set_players", "set_player_ages", "send_feedback", "get_game_format", "list_games", "get_game", "save_game", "save_multi_round", "star_game",
               "archive_game", "list_actions", "get_history", "get_player_stats", "set_player_avatar"}
# Running a game from the cloud: only when the host allows it on the settings page (cloud_can_host).
CLOUD_HOST_TOOLS = {"host_action", "adjust_score", "fix_result", "daily_double_wager",
                    "final_jeopardy", "load_game", "end_game", "resume_game", "set_handicap",
                    "set_catch_up", "use_lifeline", "show_player_stats"}


def cloud_allowed() -> set[str]:
    return CLOUD_TOOLS | (CLOUD_HOST_TOOLS if hub.settings.get("cloud_can_host") else set())


def _gate(name: str) -> None:
    if CALLER.get()["kind"] == "cloud" and name not in cloud_allowed():
        why = ("the host can allow running games from the cloud on the hub's settings page (Cloud AI)"
               if name in CLOUD_HOST_TOOLS else "it only works from the home network")
        raise ToolError(f"{name} isn't available to cloud assistants: {why}.")


# Tools that only read. Marked readOnlyHint so apps like ChatGPT don't ask the user to confirm
# each call (they treat any tool without the hint as a write action).
READ_ONLY = {"get_status", "plan_game", "get_game_format", "list_games", "get_game", "list_actions",
             "get_diagnostics", "list_ai_connections", "wifi_status", "get_history", "get_player_stats"}


def tool(fn):
    """Register an MCP tool whose expected errors reach the AI as readable messages."""
    if inspect.iscoroutinefunction(fn):
        @functools.wraps(fn)
        async def wrapper(*a, **kw):
            _gate(fn.__name__)
            try:
                return await fn(*a, **kw)
            except _EXPECTED as e:
                raise ToolError(str(e)) from e
    else:
        @functools.wraps(fn)
        def wrapper(*a, **kw):
            _gate(fn.__name__)
            try:
                return fn(*a, **kw)
            except _EXPECTED as e:
                raise ToolError(str(e)) from e
    from mcp.types import ToolAnnotations
    ann = ToolAnnotations(readOnlyHint=True) if fn.__name__ in READ_ONLY else None
    return mcp.tool(annotations=ann)(wrapper)


_list_all_tools = mcp.list_tools


async def _list_tools_for_caller():
    """Cloud assistants only see the tools they may use."""
    tools = await _list_all_tools()
    if CALLER.get()["kind"] == "cloud":
        allowed = cloud_allowed()
        tools = [t for t in tools if t.name in allowed]
    return tools


mcp.list_tools = _list_tools_for_caller

GAME_FORMAT = {
    "format_for": "jeopardy: the board of clues",
    "multi_round": "For a multi-round game, save one board per round like this, then call save_multi_round.",
    "other_format": "This is NOT the format for a Quiz Ladder (multiple choice, one player). For one, call "
                    "get_game_format again with game_type=\"ladder\": its format, tips and examples are different.",
    "schema": {
        "game_type": "optional: 'jeopardy' (the default)",
        "title": "string, shown on the TV",
        "audience": "optional string, e.g. 'ages 8-12' or 'middle school'",
        "difficulty": "optional: easy, medium, hard or mixed (shown on the host page)",
        "categories": [{
            "name": "string, short (it's shown in caps on a small tile)",
            "clues": [{
                "value": "positive integer; standard rows are 200, 400, 600, 800, 1000",
                "clue": "the prompt shown on the TV (Jeopardy style: a statement)",
                "response": "the answer, ideally phrased as a question ('What is Mars?')",
                "daily_double": "optional true. If no clue is flagged, the hub hides daily_doubles at random",
                "sources": "optional, recommended: up to 6 links that confirm the answer, each {url, title} "
                           "(or just a URL). Shown to the host only, to fact-check during the game",
                "image": "optional URL of a picture that helps the host check the answer (host only)",
                "note": "optional short explainer for the host (under 600 chars): why the answer is right, "
                        "common wrong answers to accept or reject",
                "say": "optional: what the TV's voice reads instead of the clue, when a name, symbol or "
                       "number would be misread (e.g. clue 'π starts 3.14…', say 'Pi starts three point "
                       "one four'). Leave it out otherwise; never put the answer in it",
            }],
        }],
        "daily_doubles": "optional 0-3, how many random Daily Doubles when none are flagged (default 1)",
        "final": "optional {category, clue, response, sources?, image?, note?, say?}: Final Jeopardy after the board",
    },
    "topics": topics.GUIDE,
    "limits": "1-6 categories, 1-10 clues each. A standard board is 6 categories x 5 clues plus a final.",
    "tips": [
        "Clues get harder as value goes up within a category.",
        "Keep clue text under ~120 characters so it is readable from the couch.",
        "Each clue must have one clear, checkable answer.",
        "No two clues on a board about the same thing: not the same answer, and not the same subject "
        "reworded or in another category (save_game warns about near-repeats).",
        "NEVER use the answer's words in the clue or category name, not even one of them: describe the "
        "thing so the player has to name it. save_game refuses clues that contain their whole answer.",
        "Write a clear, true sentence a host can read aloud once. No contradictions or word salad "
        "('this 1993 sequel's actual first film'). If a clue needs re-reading to make sense, rewrite it.",
        "One response only. Put other answers to accept in the note ('Accept JNCOs, wide-leg jeans').",
        "Before saving, check every clue: (1) none of the answer's words appear in it, (2) it reads as "
        "one clear sentence, (3) exactly one answer fits, (4) it's true, (5) no other clue on the "
        "board is about the same thing.",
        "Clues are heard, not seen: the host or the TV reads them out loud. No wordplay that needs the "
        "spelling (homophones, 'sounds like', anagrams, silent letters, 'starts with the letter'): read "
        "aloud, 'a word that sounds like knight' just says the answer. save_game refuses clues that "
        "name a sound-alike of their answer.",
        "Kids who can't read yet play too, so every clue has to work by ear alone, heard once. That also "
        "rules out sums with several steps and anything that needs a keyboard, a map or a picture.",
        "Don't ask for a date or year. A year in the clue is a fine hint; the answer should be the event, "
        "person or place.",
        "The answer is a name or a few words, not a sentence or an explanation the host has to judge.",
        "High values are harder, not more obscure: a good $1000 can be worked out or remembered. No trivia "
        "counts ('how many staircases') and no opinions ('the greatest player').",
        "An easy $200 is good, even for older kids: everyone should get to answer something.",
        "Clues may be read aloud by the TV. Add 'say' only where a name, symbol, formula or number would "
        "be misread; plain clues need nothing.",
        "Add 1-3 sources per clue (an encyclopedia page, an official or reputable site) so the host can "
        "fact-check on their phone. Only use URLs you are confident exist; never invent links.",
    ],
    "bad_examples": [
        {"clue": "These baggy jeans worn low on the hips were a major fashion statement of the decade",
         "response": "What are baggy jeans (or JNCO jeans)?",
         "why_bad": "The answer is in the clue, and the response lists alternatives.",
         "better": {"clue": "Skater kids wore these extra-wide pants, often from JNCO, so long they dragged on the ground",
                    "response": "What are baggy jeans?", "note": "Accept JNCOs or wide-leg jeans."}},
        {"clue": "This temporary tattoo-like body art used sticky designs popular at malls and fairs",
         "response": "What are stick-on tattoos (or temporary tattoos)?",
         "why_bad": "'temporary tattoo' is in the clue; the response lists alternatives.",
         "better": {"clue": "Kids pressed these on with a wet paper towel, and they washed off in a few days",
                    "response": "What are temporary tattoos?", "note": "Accept stick-on or lick-and-stick tattoos."}},
        {"clue": "This 1993 Jurassic Park sequel's actual first film introduced audiences to living dinosaurs",
         "response": "What is Jurassic Park?",
         "why_bad": "The answer is in the clue, and the sentence contradicts itself (a sequel that is the first film).",
         "better": {"clue": "Dinosaurs cloned from DNA in amber-trapped mosquitoes run loose in this 1993 Steven Spielberg film",
                    "response": "What is Jurassic Park?"}},
        {"clue": "A word that sounds like \"knight\" but means after dark",
         "response": "What is night?",
         "why_bad": "Read aloud, 'knight' and 'night' sound the same, so the clue says the answer and makes no sense heard.",
         "better": {"clue": "The dark hours between sunset and sunrise", "response": "What is night?"}},
        {"clue": "The Berlin Wall fell in this year", "response": "What is 1989?",
         "why_bad": "The answer is a year: you know it or you don't, and near misses feel unfair.",
         "better": {"clue": "In 1989 this barrier came down, reuniting a divided German city",
                    "response": "What is the Berlin Wall?"}},
        {"clue": "The capital city of a country in South America", "response": "What is Brasília?",
         "why_bad": "A dozen answers fit.",
         "better": {"clue": "Lima is the capital of this South American country", "response": "What is Peru?"}},
        {"clue": "47 times 23, minus 186, divided by 5", "response": "What is 179?",
         "why_bad": "Nobody can hold that in their head after hearing it once.",
         "better": {"clue": "The bottom number of a fraction", "response": "What is the denominator?"}},
        {"clue": "Born into slavery in Maryland around 1822, this woman escaped in 1849, then went back about 13 "
                 "times and led some 70 people, including members of her own family, north to freedom along a "
                 "secret network of routes and safe houses",
         "response": "Who is Harriet Tubman?",
         "why_bad": "Good facts, but far too long to take in by ear.",
         "better": {"clue": "After escaping slavery, she went back again and again to lead others north on the "
                            "Underground Railroad", "response": "Who is Harriet Tubman?"}},
        {"clue": "He is the greatest basketball player of all time", "response": "Who is Michael Jordan?",
         "why_bad": "That's an opinion, and it starts an argument.",
         "better": {"clue": "This Chicago Bulls star won six NBA championships and starred with Bugs Bunny in "
                            "'Space Jam'", "response": "Who is Michael Jordan?"}},
        {"clue": "The number of staircases at Hogwarts", "response": "What is 142?",
         "why_bad": "It's true to the book, but hard only because it's obscure.",
         "better": {"clue": "Hogwarts students catch their train from this oddly numbered spot at King's Cross",
                    "response": "What is Platform Nine and Three-Quarters?"}},
        {"clue": "The reason you see lightning before you hear its thunder",
         "response": "What is light travels faster than sound?",
         "why_bad": "The answer is a whole sentence, so the host has to judge every wording.",
         "better": {"clue": "You see this flash before you hear its thunder, because light travels faster than sound",
                    "response": "What is lightning?"}},
    ],
    "good_examples": [
        {"clue": "This planet is called the Red Planet", "response": "What is Mars?", "for": "ages 8-12, $200",
         "why_good": "One idea and one answer, and most players get to answer it."},
        {"clue": "Florida is in this country", "response": "What is the United States?", "for": "ages 10-11, $200",
         "why_good": "A $200 can be this easy, even for older kids."},
        {"clue": "A nervous clownfish crosses the ocean to bring his son home in this Pixar film",
         "response": "What is Finding Nemo?", "for": "kids and parents, $400",
         "why_good": "It paints a picture, and kids and parents have the same chance."},
        {"clue": "This 1803 land deal with France roughly doubled the size of the United States",
         "response": "What is the Louisiana Purchase?", "for": "ages 10-11, $800",
         "why_good": "The year, the country and the size all point to one answer, so you can work it out."},
    ],
    "example": {
        "title": "Family Starter",
        "audience": "ages 6 and up",
        "categories": [{"name": "Space", "clues": [
            {"value": 200, "clue": "The planet we live on", "response": "What is Earth?",
             "sources": [{"url": "https://en.wikipedia.org/wiki/Earth", "title": "Earth (Wikipedia)"}],
             "note": "Third planet from the Sun."},
            {"value": 400, "clue": "The closest star to Earth", "response": "What is the Sun?"},
        ]}],
        "final": {"category": "Holidays", "clue": "This reindeer has a very shiny nose",
                  "response": "Who is Rudolph?"},
    },
}

LADDER_FORMAT = {
    "format_for": "ladder: the Quiz Ladder",
    "other_format": "For a Jeopardy-style board of clues, call get_game_format with game_type=\"jeopardy\".",
    "schema": {
        "game_type": "'ladder' (without it, the hub reads the game as a Jeopardy-style board)",
        "title": "string, shown on the TV",
        "audience": "optional string, e.g. 'ages 8-12' or 'middle school'",
        "difficulty": "optional: easy, medium, hard or mixed (shown on the host page)",
        "levels": "15 (default) or 10 for a shorter game",
        "questions": [{
            "level": "1 (easiest) up to levels (hardest). Every level needs a question; write two for each, "
                     "so 'New question' works and the next player gets different ones",
            "question": "the question, at most 140 characters",
            "correct": "the right answer, at most 40 characters",
            "wrong": "exactly three wrong answers, at most 40 characters each",
            "sources": "optional, recommended: up to 6 links that confirm the answer, each {url, title} "
                       "(or just a URL). Shown to the host only",
            "image": "optional URL of a picture that helps the host check the answer (host only)",
            "note": "optional short fact about the answer (under 600 chars). The TV shows it after the "
                    "answer, so make it fun to read",
            "say": "optional: what the TV's voice reads instead of the question, when a name, symbol or "
                   "number would be misread. Never put the answer in it",
        }],
    },
    "topics": topics.GUIDE,
    "limits": "10 or 15 levels, at most 150 questions. Two per level is a good size: 30 (or 20) questions.",
    "prizes": {"15": [f"${p:,}" for p in LADDERS[15]], "10": [f"${p:,}" for p in LADDERS[10]],
               "safe_levels": {"15": list(SAFE[15]), "10": list(SAFE[10])}},
    "tips": [
        "The hub mixes up the four answers every time and knows which is right. Never write A, B, C or D, "
        "'all of the above' or 'both of these' (save_game refuses those).",
        "Difficulty climbs with the level: level 1 is one the youngest player gets at once, the middle "
        "makes the grown-ups think, the top level is hard for everyone. Pitch it to the audience.",
        "Exactly one answer is right, with no argument. Check that none of the wrong answers could be "
        "defended, and avoid facts that change (records, 'the most', office holders) unless you add a year.",
        "Wrong answers must be believable: the same kind of thing as the right one, similar in length and "
        "detail. If the right answer is usually the longest, players notice (save_game warns).",
        "Don't ask for a year or date: ask for the event, person or place instead. No opinions, no obscure "
        "counts, and no sums with several steps.",
        "One plain, true question a host can read aloud once. Don't use the answer's words in it.",
        "Mix the topics from level to level, and don't ask two questions about the same thing.",
        "Add 1-3 sources per question for the host to check. Only use URLs you are confident exist; "
        "never invent links.",
    ],
    "bad_examples": [
        {"question": "Which of these is a planet?", "correct": "Mars", "wrong": ["Venus", "The Moon", "The Sun"],
         "why_bad": "Two answers are right: Venus is a planet too.",
         "better": {"question": "Which of these is a planet?", "correct": "Mars",
                    "wrong": ["The Moon", "The Sun", "Halley's Comet"]}},
        {"question": "Why do cats purr?",
         "correct": "For several reasons, such as being happy or hurt", "wrong": ["Hungry", "Cold", "Asleep"],
         "why_bad": "The right answer is too long for the TV and stands out from the others.",
         "better": {"question": "What is a cat's purr made with?", "correct": "Its voice box",
                    "wrong": ["Its stomach", "Its whiskers", "Its nose"]}},
        {"question": "Which gas do plants take in to make their food?", "correct": "Carbon dioxide",
         "wrong": ["Pizza", "Homework", "A bicycle"],
         "why_bad": "Too easy: the other choices are silly, so only one answer is possible.",
         "better": {"question": "Which gas do plants take in to make their food?", "correct": "Carbon dioxide",
                    "wrong": ["Hydrogen", "Helium", "Carbon monoxide"]}},
    ],
    "good_examples": [
        {"question": "What is the capital of Australia?", "correct": "Canberra",
         "wrong": ["Sydney", "Melbourne", "Perth"], "for": "ages 12 and up, level 7",
         "why_good": "The wrong answers are ones people really believe."},
    ],
    "example": {
        "game_type": "ladder", "title": "Quick Climb", "audience": "ages 6 and up", "levels": 10,
        "questions": [
            {"level": 1, "question": "What do bees make?", "correct": "Honey",
             "wrong": ["Milk", "Bread", "Butter"], "note": "Bees store honey to eat in the winter.",
             "sources": [{"url": "https://en.wikipedia.org/wiki/Honey", "title": "Honey (Wikipedia)"}]},
            {"level": 1, "question": "How many legs does a spider have?", "correct": "Eight",
             "wrong": ["Four", "Six", "Ten"]},
            {"level": 2, "question": "and so on, up to level 10", "correct": "…", "wrong": ["…", "…", "…"]},
        ],
    },
}


# --- read ------------------------------------------------------------------
@tool
def get_status() -> dict:
    """Current game on the TV: phase, clue in play (with response), players, names and scores.

    Phases: board (pick a clue), reading (clue shown, buzzing closed), open (players may buzz),
    answering (a player buzzed in), reveal (answer shown), done (all clues used).
    Quiz ladder (game_type "ladder"): question (the answers are appearing), choosing (waiting for the
    player), locked (final answer given), result, done. Its "ladder" part has the question, the four
    choices, which is chosen, the right one (don't tell the player), the money, the lifelines left
    and menu (the lifeline menu is up).

    During a clue each player's buzz is null or {first, behind_ms (behind the winning press, handicaps
    included), early (pressed before buzzing opened), locked_out (pressed again before the 250 ms
    penalty for that was over)}: "how close was it?" is answered from there.
    """
    return hub.snapshot()


@mcp.prompt(name="new_game", title="Start a new Buzzard game",
            description="Get walked through a new game, one question at a time")
def new_game_prompt() -> str:
    """The guided setup as a ready-made command: nothing to fill in."""
    return """I want to play a new Buzzard game. Walk me through it.

Call plan_game now with that request. It gives you one question at a time (the kind of game, who's
playing and how old, pictures, what we're into, the categories): ask me only that one, in a short,
friendly message, then call plan_game again with my answer and the asked list it gave you. Once it's
ready, call get_game_format, write the game and save it with save_game (load=true unless I say it's
for later). Don't show me the answers unless I ask (players may be watching)."""


@mcp.prompt(name="write_game", title="Write a Buzzard game",
            description="Write a Jeopardy-style board for your family and save it to the hub")
def write_game_prompt(topics: str = "", players: str = "", difficulty: str = "", kind: str = "") -> str:
    """The game-writing guide as a ready-made prompt (docs/game-writing.md)."""
    if "ladder" in kind.lower() or "choice" in kind.lower():
        return _write_ladder_prompt(topics, players)
    return f"""Write a Buzzard game and save it to the hub.
Topics: {topics or "ask me, or suggest some"}
Players / ages: {players or "ask me"}
Difficulty: {difficulty or "ask me (easy, medium, hard or mixed)"}

Steps: first call plan_game with what I've told you. While it isn't ready, ask me its question (one
at a time, in a short message; suggest categories related to what I asked for that I can pick from),
then call plan_game again with my answer and the asked list it gave you. Once it's ready, call get_game_format, write the board, then save_game
(load=true if I want to play now). If save_game returns warnings about repeated clues, replace
those clues and save again with overwrite=true.

Rules: values climb by difficulty (200 -> 1000, same topic, harder detail); pitch every clue to the
ages (mixed ages: 200-400 for the youngest, 800-1000 for adults); clues are statements under 25
words read aloud by the host, responses are questions ("What is Mars?"); exactly one right answer,
never given away in the clue or category (none of the answer's words may appear in the clue: save_game
refuses those; see bad_examples in get_game_format); one clear, true sentence per clue (no
contradictions) that makes sense heard once (no spelling or sound-alike wordplay); one response, other accepted answers in the note; no two clues about the same thing (same answer or same
subject, even reworded); for every clue add 1-3 real sources
(only URLs you are certain exist, never invented) and a one-line note for the host with answers to
accept; a Final round with one harder clue. Don't show me the answers unless I ask (players may be
watching)."""


def _write_ladder_prompt(topics: str, players: str) -> str:
    return f"""Write a Buzzard Quiz Ladder (one player, multiple choice, 15 levels) and save it to the hub.
Topics: {topics or "ask me, or suggest some"}
Players / ages: {players or "ask me"}

Steps: first call plan_game with game_type="ladder" and what I've told you. While it isn't ready, ask
me its question (one at a time), then call it again with my answer and the asked list it gave you. Once it's ready, call
get_game_format with game_type="ladder", write two questions for every level, then save_game
(load=true if I want to play now). Fix anything it refuses or warns about and save again.

Rules: level 1 is easy for the youngest player, the top level hard for everyone; one clearly right
answer and three believable wrong ones of the same kind and length; never "all of the above" or
answers that name a letter (the hub mixes up the order); no two questions about the same thing; for
every question add 1-3 real sources (only URLs you are certain exist, never invented) and a short,
fun fact as the note (the TV shows it after the answer). Don't show me the answers unless I ask
(players may be watching)."""


@tool
def plan_game(request: str, audience: str | None = None, categories: list[str] | None = None,
              difficulty: Literal["easy", "medium", "hard", "mixed"] | None = None,
              size: Literal["standard", "quick"] | None = None, final: bool | None = None,
              notes: str | None = None, you_choose: bool = False,
              asked: list[Literal["game", "rounds", "players", "ages", "seats", "pictures", "topics", "angle",
                                  "lineup", "finish"]] | None = None,
              game_type: Literal["jeopardy", "ladder"] | None = None, rounds: int | None = None) -> dict:
    """Guide the user through setting up a new game, one question at a time. Call this first, right
    away, when someone wants a new game, even if all they said is "I want to play a new Buzzard game".

    Pass what you know so far: request (the user's words), audience (who's playing and their ages,
    e.g. "kindergarten and 1st grade" or "kids 7 and 10 plus parents"; it asks for ages if missing),
    categories (ones the user chose or agreed to, not your own unconfirmed ideas), difficulty,
    size (standard 6x5, quick 3x5), final (Final round; default yes), notes (angles, inside jokes,
    things to avoid). you_choose: the user wants no more questions ("just make it", "surprise us" as
    the whole request); if they only leave one question to you, keep going instead. asked: the steps
    already asked; send back the list the last answer's next gave you, so nothing is asked twice.
    game_type: "jeopardy" (a board of clues, up to four players) or "ladder" (Quiz Ladder: one player,
    multiple choice; categories are then its topics, and size quick means 10 levels instead of 15).
    If the user says ladder, multiple choice or "going for the million", pass "ladder", on every call.
    Leave it out if the user hasn't said.
    rounds: 2, 3 or 4 for a multi-round game (a board per round, scores carry on, another player hosts
    each round), as the user says; 0 if they want one but didn't say how many (it then asks). Pass it
    on every call; leave it out for a single board.

    Returns ready, and seats: who's on which buzzer color now, their saved age and who has a picture. If not ready:
    ask_user (the one question to ask now: ask, how to ask it, options to pick from), still_to_come
    (steps likely to follow) and next (what to do with the answer). If ready: the brief, any
    assumptions, avoid_categories (already in the library) and next steps. Nothing is saved.
    """
    from . import avatars
    seats = [{"color": COLOR_NAMES[p].lower(), "name": n, "named": n != COLOR_NAMES[p],
              "avatar": n != COLOR_NAMES[p] and bool(avatars.url_for(n))} for p, n in hub.game.names.items()]
    can_name = CALLER.get()["kind"] != "cloud" or "set_players" in cloud_allowed()
    return game_plan.plan(request=request, audience=audience, categories=categories,
                          difficulty=difficulty, size=size, final=final, notes=notes,
                          you_choose=you_choose, asked=asked, seats=seats,
                          can_set_players=can_name, game_type=game_type, rounds=rounds,
                          regulars=[p["name"] for p in history.list_players()][:8],
                          ages=history.ages())


@tool
def send_feedback(kind: Literal["bug", "idea", "question", "praise"], message: str,
                  game_id: str | None = None) -> dict:
    """Send feedback about Buzzard to whoever runs it: a bug, a feature idea, a question or praise.

    Use when the user asks to report a problem or suggest something. Write the message in the
    user's words (what happened, what they expected, or what they'd like), show it to them and send
    it once they agree. game_id: the game it's about, if any. Don't add names or anything personal
    the user didn't ask to include. Returns whether it was delivered (it's always kept on the hub).
    """
    who = CALLER.get()
    sender = f"{who.get('name') or 'AI assistant'} ({'cloud' if who['kind'] == 'cloud' else 'local'})"
    return feedback.submit(kind, message, sender, game=game_id, hub_name=hub.settings.get("hub_name", ""))


@tool
def get_game_format(game_type: Literal["jeopardy", "ladder"] = "jeopardy") -> dict:
    """The JSON format for games, limits, writing tips and an example. Read before save_game.
    game_type: "jeopardy" (a board of clues) or "ladder" (Quiz Ladder, multiple choice). Each has its own
    format and tips: always pass the one you're writing (without it you get the jeopardy board)."""
    return LADDER_FORMAT if game_type == "ladder" else GAME_FORMAT


@tool
def list_games(include_archived: bool = False) -> list[dict]:
    """Saved games: id, title, game_type (jeopardy, ladder, or match = a multi-round game, with its rounds and, if it was left half-way, next_round), categories, audience, starred, builtin, made_by, number of clues,
    whether they have fact-check sources. Starred first. Archived games are hidden unless
    include_archived (then marked archived: true). played_at (unix time, null = never) is when a game was
    last played to the end; archives_at is when it will be archived by itself, 48 hours later (null for
    starred, restored and already archived games). Archived games can still be loaded and replayed."""
    return storage.list_all(include_archived=include_archived)


@tool
def get_game(game_id: str) -> dict:
    """Full content of a saved game (all clues and responses). warnings lists clues in it that give
    their answer away, hint at it, or repeat another clue (fix with save_game overwrite=true)."""
    g = storage.load(game_id)
    w = storage.problems(g, game_id)
    return {**g, "warnings": w} if w else g


@tool
def list_actions() -> dict[str, str]:
    """Host actions available through host_action, with what each one does."""
    return ACTIONS


# --- library ---------------------------------------------------------------
@tool
async def save_game(game: dict[str, Any], game_id: str | None = None,
                    overwrite: bool = False, load: bool = False) -> dict:
    """Validate and save a game to the hub's library (works offline afterwards).

    game: see get_game_format, with game_type="ladder" for a Quiz Ladder. game_id: optional lowercase-dashed id (default: from title).
    overwrite: replace an existing user game with the same id. load: also put it on the TV now
    (from the cloud only when the host allows running games; otherwise it's saved, not loaded).
    Returns the saved id. Validation errors explain exactly what to fix.
    """
    game = dict(game)
    who = CALLER.get()
    # Mark AI-made games (shown on the host page). Set here, never taken from the AI.
    game["made_by"] = (f"{who['name']} (cloud)" if who["kind"] == "cloud"
                       else who.get("name") or "AI assistant")
    storage.validate(game)
    bad, hints = storage.giveaways(game)
    if bad:
        raise ValueError("Not saved: these clues give their answer away (in writing, or out loud). Rewrite "
                         "each so it describes the answer without using the answer's words or a word "
                         "that sounds like it (see bad_examples in "
                         f"get_game_format with game_type=\"{storage.game_type(game)}\"), then call save_game again.\n- " + "\n- ".join(bad))
    gid = storage.save(game, game_id, overwrite)
    from .metrics import metrics
    metrics.bump("ai_games_saved")
    # Saved either way: the relay may have kept this game while the hub was off.
    held = load and CALLER.get()["kind"] == "cloud" and "load_game" not in cloud_allowed()
    load = load and not held
    if load:
        await hub.do("load", game_id=gid)
    else:
        await hub.broadcast()
    warnings = hints + storage.duplicates(storage.load(gid), gid)
    out = {"game_id": gid, "loaded": load}
    if held:
        out["not_loaded"] = ("Saved, but not put on the TV: the host hasn't allowed cloud assistants to run games "
                             "(hub's settings page, Cloud AI). The host can choose it on the host page.")
    if warnings:
        out["warnings"] = warnings[:20]
        out["about_warnings"] = ("Saved anyway. Fix these (clues that repeat or ask about the same "
                                 "thing, clues that hint at their answer, alternatives that belong in "
                                 "the note) and save again with overwrite=true.")
    return out


@tool
async def save_multi_round(title: str, game_ids: list[str], hosts: list[str] | None = None,
                           finals: Literal["each", "last", "none"] = "each", game_id: str | None = None,
                           overwrite: bool = False, load: bool = False) -> dict:
    """Make a multi-round game from boards that are already saved: 2 to 4 rounds, one board each, with
    the scores carried from round to round and a different player hosting each round. Whoever hosts a
    round sees its answers, so they don't buzz in it and keep the score they had.

    game_ids: the rounds' boards in order (save each with save_game first, load=false; jeopardy boards
    only, no repeats). One round per player is fair: everyone hosts once and plays the rest.
    hosts: who hosts each round, in order: a player's name, their button color, or anyone else's name
    if they have no buzzer. Leave it out to let the players take turns. finals: which rounds play their
    board's final (each: everyone misses one, the round they host; last: only the last round).
    game_id, overwrite, load: as in save_game. It's saved in the library like a game: load_game plays it
    (and goes on where it was left between two rounds), archive_game, star_game and delete_game work too.
    Returns the saved id and rounds: each board and who would host it with the names on the buzzers now
    (player null = somebody without a buzzer; check the spelling against set_players).
    """
    from .match import Match
    if hosts and len(hosts) > len(game_ids):
        raise ValueError(f"{len(hosts)} hosts for {len(game_ids)} rounds")
    rounds = [{"game_id": g, **({"host": h} if h else {})}
              for g, h in zip(game_ids, [*(hosts or []), *[""] * len(game_ids)])]
    data = {"game_type": "match", "title": title, "finals": finals, "rounds": rounds}
    out = await save_game(data, game_id=game_id, overwrite=overwrite, load=load)
    plan = Match(data, out["game_id"]).plan(hub.game.names)
    return {**out, "rounds": [{"round": i + 1, "game_id": r["game_id"], "host": h}
                              for i, (r, h) in enumerate(zip(rounds, plan))]}


@tool
async def archive_game(game_id: str, archived: bool = True) -> dict:
    """Archive a game (hidden from the game lists, not deleted) or restore it (archived=false).
    Works for built-in games too. Use list_games(include_archived=true) to see archived ones.
    The hub does this by itself 48 hours after a game was played to the end, except for starred games;
    a restored game stays in the lists until it's played again. Archived games can be replayed as they are."""
    storage.set_archived(game_id, archived)
    await hub.broadcast()
    return {"game_id": game_id, "archived": archived}


@tool
async def star_game(game_id: str, starred: bool = True) -> dict:
    """Star (favorite) or unstar a game. Starred games are listed first on the TV and host page."""
    storage.set_star(game_id, starred)
    await hub.broadcast()
    return {"game_id": game_id, "starred": starred}


@tool
async def delete_game(game_id: str) -> dict:
    """Delete a saved user game (built-in games can't be deleted). Ask the user before calling."""
    storage.delete(game_id)
    await hub.broadcast()
    return {"deleted": game_id}


@tool
async def load_game(game_id: str) -> dict:
    """Put a saved game on the TV. Resets scores; keeps player names. A multi-round game that was left
    between two rounds goes on with the next one (host_action start_over begins again)."""
    await hub.do("load", game_id=game_id)
    return hub.game.snapshot()


@tool
async def end_game() -> dict:
    """End the game in progress before it's finished: the TV goes back to the title screen with
    the same game, ready to start again. Scores and progress are lost and nothing is added to
    the leaderboard. Confirm with the user first. Names and handicaps are kept. In a multi-round game
    only this round starts again, with the scores it began with."""
    await hub.do("end")
    return hub.game.snapshot()


@tool
async def resume_game(step: Literal["list", "resume", "forget"] = "resume", play_id: str | None = None) -> dict:
    """Go on with a game that was cut off: the hub crashed, restarted or lost power, or another game
    was put on the TV halfway. The hub saves the game being played after every change, so scores,
    names and used clues come back, at the clue it was at (if buzzing was open, the host opens it again).

    step: list (the unfinished games, latest first: play_id, title, at, played, players and scores),
    resume (put one back on the TV; without play_id the latest) or forget (needs play_id: throw its
    progress away; ask the user first). A game being played now is kept as unfinished. end_game throws
    a game's progress away; a finished game has none. The last 3 are kept, for 7 days."""
    if step != "list":
        await hub.do("resume" if step == "resume" else "forget_unfinished", play_id=play_id)
    if step == "resume":
        return hub.game.snapshot()
    return {"unfinished": hub.unfinished()}


# --- players ----------------------------------------------------------------
@tool
async def set_players(names: dict[str, str]) -> list[dict]:
    """Set who has which colored button, e.g. {"red": "Dad", "green": "Emma"}.

    Keys: red, green, blue, yellow (or R, G, B, Y). Unlisted colors keep their current name.
    """
    for color, name in names.items():
        await hub.do("name", player=color, name=name)
    return hub.game.snapshot()["players"]


@tool
async def set_player_ages(ages: dict[str, int | str]) -> dict:
    """Remember roughly how old players are, so plan_game doesn't have to ask next time.

    ages: by player name (not color), e.g. {"Emma": 9, "Dad": "adult"}. A whole number, or "adult"
    for a grown-up who gave no number; an empty string forgets that person's age. Save only ages the
    user told you, never guesses. The hub adds a year for each year that passes.
    Returns every saved age.
    """
    checked = [history.check_age(n, a) for n, a in ages.items()]     # all or nothing
    for name, age in checked:
        await hub.do("age", name=name, age=age)
    return {"ages": history.ages()}


@tool
async def set_player_avatar(player: str, image_base64: str | None = None, svg: str | None = None,
                            image_url: str | None = None, remove: bool = False) -> dict:
    """Give a player a picture (shown on the TV next to their score, when they buzz in, and on
    the leaderboard). Saved with the player's name, so it follows them to the next game.

    player: a color (red/green/blue/yellow) for whoever plays it now, or a saved player's name.
      The player needs a real name first (set_players), not just "Red".
    Send exactly ONE of:
      svg: an SVG drawing you write (best when the user describes what they want, e.g. "a cartoon
        dog with sunglasses"): square viewBox, bold shapes and colors, no text, no external images
        or fonts, under 300 KB. It's shown small and round, so keep the subject centred and big.
      image_base64: a PNG/JPEG/WebP/GIF file, base64 encoded (max ~4 MB of picture).
      image_url: a public https link to a picture (the hub downloads it).
    remove: true deletes the player's picture.
    The hub crops to a square and resizes. Returns the picture's address on the hub.
    """
    image = None
    if image_base64 is not None:
        import binascii
        try:
            image = base64.b64decode(image_base64.split(",", 1)[-1], validate=False)
        except (binascii.Error, ValueError) as e:
            raise ValueError("image_base64 isn't valid base64") from e
    return await hub.set_avatar(player, image=image, svg=svg, url=image_url, remove=remove)


@tool
async def adjust_score(player: str, delta: int) -> list[dict]:
    """Add (or subtract, with a negative delta) points for a player: red, green, blue or yellow."""
    await hub.do("adjust", player=player, delta=delta)
    return hub.game.snapshot()["players"]


# --- hosting ----------------------------------------------------------------
@tool
async def host_action(action: Literal["join", "leave", "start", "select", "open", "correct", "wrong",
                                      "reveal", "board", "read_replay", "read_stop",
                                      "answer", "lock", "next", "walk_away", "skip",
                                      "next_round", "round_host", "start_over"],
                      category: int | None = None, clue: int | None = None,
                      player: str | None = None,
                      choice: Literal["A", "B", "C", "D"] | None = None) -> dict:
    """Run the game as the host. See list_actions for details.

    join / leave (title screen, needs player): check a player in or out, as if they pressed their
    button. If anyone has checked in, only they play; if nobody has, all four play.
    start leaves the title screen (a new game opens on it). select needs category and clue
    (0-based column and row on the board).
    Typical loop: select -> open -> (a player buzzes) -> correct or wrong -> board.
    read_replay / read_stop: read the clue on screen aloud again, or stop reading it (when
    read_aloud is on; see update_settings).

    Quiz ladder: join puts one player in the hot seat (nobody: playable, but not saved). Then
    start -> answer (needs choice, changeable) -> lock (final; only when the player says so) -> the
    result shows by itself -> next. walk_away: stop and keep the last amount won (check with the
    player first). skip: replace a bad question without using a lifeline. See also use_lifeline.

    Multi-round game ("match" in the status has the round, its host and who hosts the others): when a
    round is over (phase done), next_round puts the next board on the title screen with the scores so
    far; start begins it. round_host (needs player, or player="none"): someone else hosts this round,
    on its title screen only. start_over: back to round 1 with every score at 0 (ask the user first).
    Returns the new status.
    """
    await hub.do(action, category=category, clue=clue, player=player, choice=choice)
    return hub.game.snapshot()


@tool
async def use_lifeline(lifeline: Literal["fifty_fifty", "ask_family", "swap"]) -> dict:
    """Quiz ladder: use one of the player's three lifelines (each works once per game), while the
    question is waiting for an answer.

    fifty_fifty: two wrong answers disappear. ask_family: 45 seconds to talk it over, shown on the TV.
    swap: a different question at the same level (needs a spare one in the game; see
    ladder.can_swap in get_status). Only when the player asks for it. Returns the new status.
    """
    await hub.do("lifeline", lifeline=lifeline)
    return hub.game.snapshot()


@tool
async def press_button(button: Literal["host", "red", "green", "blue", "yellow"]) -> dict:
    """Simulator only: press a button as if a player did. For testing without hardware."""
    if not SIM:
        raise ValueError("press_button only works in simulator mode")
    code = "H" if button == "host" else player_id(button)
    await hub.handle_press(code, time.monotonic_ns(), source="ai")
    return hub.game.snapshot()


@tool
def get_diagnostics() -> dict:
    """Hardware and system health, for troubleshooting or bench-testing the hub.

    Returns: mode (simulator/hardware); buttons (driver, errors, which are held down right now);
    ring (driver, errors, the 16 LED colors being shown); presses (recent button presses, newest
    first, with what the game did: accepted/won/lost/early/ignored/host, and lag_ms from the
    physical press to the app); nfc (the optional card reader, see nfc_cards); system (hostname, IPs, CPU temperature, under-voltage/throttling
    flags, uptime, app version); storage (what fills the microSD card, in bytes: total, used, free,
    split into game, voice and system data, and each game's read-aloud audio with when it was last
    played; game_audio clears it).
    """
    return {**diag.report(hub, SIM), "storage": diag.storage_use(hub)}


@tool
def os_update(action: Literal["status", "start", "back"] = "status") -> dict:
    """Raspberry Pi OS and system package updates (Buzzard's own updates are automatic).

    status: state (never, running, ok, failed, refused = nothing was changed), message, checks (each
    part of the hub: ok, failed, or same = it wasn't working before either), last_ok (unix time),
    monthly (this hub also updates itself every month at 4 AM), overdue (no update for 45 days: it's
    probably off at night, so suggest leaving it on overnight once), can_undo, can_go_back.
    start: install updates now. Takes up to an hour. With can_undo the hub keeps working meanwhile,
    restarts once at the end, and undoes an update that doesn't work. Without it the hub can't be used
    meanwhile, and a bad update stays.
    back: return to the system from before the last update (only with can_go_back; games, scores and
    settings stay). One restart, a few minutes.
    Ask the user before start or back; never do either on your own. Refused during a game, and on hubs
    where it isn't available. Not available to cloud assistants.
    """
    return osupdate.status() if action == "status" else osupdate.start(hub, back=action == "back")


@tool
def hub_power(action: Literal["restart", "shutdown"], during_game: bool = False) -> dict:
    """Restart the hub (back in about a minute) or shut it down, right away. Only when the user asks.

    After a shutdown nobody can turn it on from here: someone has to press the hub's power button,
    or unplug its power and plug it back in, so tell the user that first. A game being played
    stops (resume_game goes on with it afterwards), so that's refused unless during_game=true: ask the user before
    you set it. Refused while an update is being installed. Your connection drops when it works. Not available to cloud assistants.
    """
    return power.run(hub, action, during_game)


@tool
async def cloud_assistants(action: Literal["status", "list", "link_code", "remove", "stats"] = "status",
                           link_id: str | None = None) -> dict:
    """Cloud AI assistants (claude.ai, ChatGPT, phone apps) linked through the Buzzard relay.

    status: relay connection and the address to add as a custom connector. list: linked assistants
    (id, name, when linked, when last used, other hubs they're linked to). link_code: a one-time
    code (10 minutes) the user types on the relay's sign-in page when adding the connector in their
    AI app (codes from several hubs can go in one sign-in). remove: unlink one by link_id; it stops
    working on this hub at once (ask the user first). stats: health stats (docs/fleet-metrics.md):
    whether this hub sends them, and whether the relay forwards them (waiting, dropped, ingest
    problems). hub.audio: how long making read-aloud audio takes: last = the newest game's counts and
    times (*_ms: elapsed, queue, paused, remote = the owner's voice computer, local = the hub's own
    voice, encode, write), records = how many since the app started,
    last_delivery = how long until a screen had all of a game's audio after it was put on the TV
    (client web = the TV page, apple = the Apple app). Not available to cloud assistants.
    """
    if not hub.cloud or not hub.cloud.status()["configured"]:
        raise ValueError("cloud assistants aren't set up on this hub (see docs/cloud.md)")
    if action == "status":
        return hub.cloud.status()
    try:
        if action == "stats":
            return await hub.cloud.stats_status()
        if action == "list":
            return await hub.cloud.list_links()
        if action == "link_code":
            return await hub.cloud.link_code(hub.settings.get("hub_name", ""))
        if not link_id:
            raise ValueError("remove needs link_id (from list)")
        out = await hub.cloud.remove(link_id)
        await hub.broadcast()
        return out
    except RuntimeError as e:
        raise ValueError(str(e)) from e


@tool
def list_ai_connections() -> list[dict]:
    """AI assistants paired with this hub (name, id, when paired, when last used). New ones are
    paired on the hub's Connect page (http://<hub>/connect) with the code shown on the TV."""
    return agents.list_all()


@tool
def remove_ai_connection(agent_id: str) -> dict:
    """Disconnect a paired AI assistant by its id (from list_ai_connections); its key stops working
    at once. Ask the user first, and never remove the connection you are using unless asked."""
    return agents.remove(agent_id)


@tool
async def paired_phones(action: Literal["list", "remove"] = "list", phone_id: str | None = None) -> dict:
    """Phones, tablets and browsers paired to host this hub. They matter when the setting pair_to_host is
    on (update_settings); then only these can host. A new one pairs itself: it opens the host page and
    enters the code from the TV.

    action: "list" gives id, name, when paired and when last used; "remove" (phone_id from the list)
    locks that phone out at once. Ask the user first.
    """
    if action == "remove":
        out = access.phones.remove(phone_id or "")
        await hub.broadcast()
        return out
    return {"pair_to_host": bool(hub.settings.get(access.SETTING)), "phones": access.phones.list_all()}


@tool
async def wifi_status(scan: bool = False) -> dict:
    """The hub's Wi-Fi: current network and signal, Ethernet, whether its BuzzardSetup hotspot is on,
    saved networks (highest priority first) and the last join attempt. scan=true also lists
    networks in range (takes a few seconds; may be empty while the hotspot is on). setup_wifi is the
    hotspot's name, password and address: the same on every hub, fine to tell the user. The hub turns
    it on by itself when it finds no network 2 minutes after power-on, and a phone that joins it opens
    the settings page by itself."""""
    try:
        return await hub.wifi.overview(scan=scan)
    except RuntimeError as e:
        raise ValueError(f"Wi-Fi control unavailable: {e}")


@tool
async def add_wifi(ssid: str, password: str = "", connect_now: bool = True) -> dict:
    """Save a Wi-Fi network on the hub (password empty for an open network). It's tried after the
    networks set up at install. connect_now=true joins it right away in the background (check
    wifi_status for the result); if that fails the hub goes back to its previous network or hotspot.
    Only do this when the user asks, and never repeat the password back to them."""
    try:
        return await hub.wifi.add(ssid, password, connect_now)
    except RuntimeError as e:
        raise ValueError(f"couldn't save the network: {e}")


@tool
async def forget_wifi(ssid: str) -> dict:
    """Delete a saved Wi-Fi network from the hub (not the one it's using right now). Ask the user first."""
    try:
        return await hub.wifi.forget(ssid)
    except RuntimeError as e:
        raise ValueError(str(e))


@tool
def test_ring(pattern: Literal["red", "green", "blue", "yellow", "white", "rainbow", "chase", "off", "auto"],
              seconds: float = 5) -> dict:
    """Show a test pattern on the lid's LED ring for a few seconds (0.5-60), then it goes back
    to following the game. 'auto' ends a test right away. Use to check the ring's wiring and colors."""
    if not hub.ring:
        raise ValueError("the ring driver is not running")
    hub.ring.test(pattern, seconds)
    return hub.ring.status()


@tool
async def buzz_test(action: Literal["results", "open", "go", "clear", "close"] = "results") -> dict:
    """The buzzer test on the TV: is every button equally fast? Counts down 3, 2, 1, GO, everyone presses
    at GO, and the TV shows who was first and how many ms behind each of the others was.

    open: put it on the TV. go: start a countdown (opens the test too; the physical host button also
    starts one while it's open). clear: forget the rounds so far, e.g. after people swapped buttons.
    close: back to the game. results: just look. Works between clues, not during one; the game waits.

    Returns showing, and while it's on the TV: phase (ready, countdown, open, result), this round's players
    (place, behind_ms, or early_ms if they pressed before GO), each one's total over the rounds (wins,
    behind_ms = usually behind the first, late_ms = usually behind the middle of the others), handicap_ms
    (added in games, left out of the test) and verdict: more (rounds_left), even, or slow (which
    buttons). A round takes about 7 seconds; look at the results after that. It measures person and button
    together: before blaming a button, have two people swap, clear and test again. If the lag stays
    with the button it's the button; if it moves, it's the person. Not available to cloud assistants.
    """
    if action != "results":
        await hub.do("buzz_test", step=action)
    view = hub.buzz_test_view()
    return {"showing": True, **view} if view else {"showing": False}


@tool
async def nfc_cards(action: Literal["status", "name", "forget", "tap"] = "status",
                    card: str | None = None, name: str | None = None) -> dict:
    """The optional NFC card reader and the cards the hub knows.

    status: the reader (connected, error, the card on it now), the last taps (newest first) and
    the saved cards. name: save a card under a name, or rename it (card, name); to name a new card,
    have the user tap it, then take its ID from the newest tap in status. forget: remove a saved
    card (card; ask the user first). tap: simulator only, tap a card as if it were on the reader.
    card: the card's ID, e.g. "04:A2:2B:C1:5D:6E:80". Cards are only recognised for now: tapping
    one doesn't change the game yet, so don't promise the user that it will.
    """
    if action != "status":
        if not card:
            raise ValueError(f"{action} needs card (its ID)")
        if action == "name":
            return cards.set_name(card, name or "")
        if action == "tap":
            if not SIM:
                raise ValueError("tap only works in simulator mode")
            return await hub.handle_card(card, time.monotonic_ns(), source="ai")
        cards.forget(card)
    return hub.cards_status()


@tool
def calibrate_ring(colors: dict[str, str] | None = None, gamma: float | None = None,
                   balance: list[float] | None = None, reset: bool = False,
                   show: str | None = None) -> dict:
    """Tune the lid LED ring's colours so they look right in the room (e.g. red looks orange).

    colors: LED colour per player, e.g. {"red": "#ff0000", "yellow": "#ffcc00"} (hex). These are
      the ring's own colours; the TV keeps its palette. gamma: 1.0-3.5 (default 2.6; higher makes
      weak channels vanish, which purifies colours). balance: [r, g, b] multipliers 0.2-1.0 for
      the white point (e.g. [1, 0.85, 0.75] if white looks blue). reset: back to defaults.
    show: hold a colour on the ring for 20 s to judge it: a player (red/green/blue/yellow) or hex.
    Changes apply at once and are saved. Returns the calibration. Ask the user how it looks.
    """
    cal = hub.calibrate_ring(colors, gamma, balance, reset) if (colors or gamma is not None or
                                                               balance is not None or reset) else None
    if show:
        if not hub.ring:
            raise ValueError("the ring driver is not running")
        if show.startswith("#"):
            hub.ring.show_color(show)
        else:
            from . import ringcal
            hub.ring.show_color(ringcal.current(hub.settings)["colors"][player_id(show)])
    from . import ringcal
    return cal or ringcal.current(hub.settings)


@tool
async def daily_double_wager(player: str, amount: int) -> dict:
    """Daily Double (phase dd_wager): the player who picked it wagers. Usually the 'picker' in get_status.

    amount: 5 up to max(player's score, the board's top clue value). Then use host_action correct/wrong.
    """
    await hub.do("dd_wager", player=player, amount=amount)
    return hub.game.snapshot()


@tool
async def final_jeopardy(action: Literal["wager", "show_clue", "start_timer", "judge"], player: str | None = None,
                         amount: int | None = None, correct: bool | None = None) -> dict:
    """Final round, after the last board clue (phase final_wager, then final_clue).

    wager: player + amount (0 up to their score) for each finalist; keep wagers secret from players.
    show_clue: puts the final clue on the TV (missing wagers count as 0).
    start_timer: starts the time to write the answers down (update_settings final_timer_s, 30 seconds by
    default), once the clue has been read out; again starts it over. It starts by itself when the TV
    reads the clue aloud. The status has final.timer (off, ready, running, up) and the deadline.
    judge: player + correct for each finalist; the game ends and results are saved when all are judged.
    """
    mapping = {"wager": "final_wager", "show_clue": "final_clue", "start_timer": "final_timer",
               "judge": "final_judge"}
    await hub.do(mapping[action], player=player, amount=amount, correct=correct)
    return hub.game.snapshot()


@tool
async def fix_result(category: int | None = None, clue: int | None = None,
                     results: dict[str, bool] | None = None, wager: int | None = None,
                     final_player: str | None = None, final_correct: bool | None = None) -> dict:
    """Fix a judgement after the fact, e.g. the host tapped Wrong instead of Correct.

    A board clue: category + clue (0-based, as in get_status) and results = who answered and
    whether they were right, e.g. {"red": false, "blue": true}. At most one true; {} = nobody
    answered. Everyone listed replaces what was recorded; scores move by the difference. Works on
    any clue already played, and on the one whose answer is showing. Daily Double: one player;
    wager corrects the amount bet. get_status shows each used clue's recorded outcome.
    Final Jeopardy (after the game): final_player + final_correct.
    Quiz ladder: call it with no arguments to count the last answer as right after it was marked
    wrong or time ran out; the climb goes on from there.
    Results are re-saved to the leaderboard if the game was already over. Confirm with the host.
    """
    if hub.game.game_type == "ladder":
        await hub.do("accept_answer")
    elif final_player is not None:
        if final_correct is None:
            raise ValueError("final_correct is needed with final_player")
        await hub.do("final_rejudge", player=final_player, correct=final_correct)
    else:
        await hub.do("rejudge", category=category, clue=clue, results=results, amount=wager)
    return hub.game.snapshot()


@tool
async def set_handicap(player: str, ms: int) -> list[dict]:
    """Slow one player's buzzer by ms (0-500) so younger players get a chance. 0 = no handicap.

    Saved with the player's name and reapplied next time they play. 100-200 ms is noticeable.
    """
    await hub.do("handicap", player=player, ms=ms)
    return hub.game.snapshot()["players"]


@tool
async def set_catch_up(on: bool | None = None, threshold: int | None = None,
                       step_ms: int | None = None, cap_ms: int | None = None) -> dict:
    """Automatic catch-up handicap, for mixed ages: a player far ahead of second place gets a short
    buzzer delay that grows with the lead and goes away as the gap closes. It adds to any manual
    handicap (set_handicap). Applies to the game on the TV and is saved with that game, so load the
    game first. Off unless turned on.

    Pass only what changes. on: true/false. threshold: points of lead where it starts (0-100000,
    default 2500). step_ms: delay per 1000 points of lead over the threshold (10-500, default 100).
    cap_ms: the most it can reach (25-500, default 400).
    Worked out between clues, never during one: a change mid-clue counts from the next clue. The TV
    shows the delay by the leader's score. Not used for the Daily Double or the final. Returns the
    settings and each player's current delays.
    """
    await hub.do("catch_up", on=on, threshold=threshold, step_ms=step_ms, cap_ms=cap_ms)
    snap = hub.game.snapshot()
    return {"game_id": snap["game_id"], "catch_up": snap["catch_up"],
            "players": [{k: p[k] for k in ("id", "name", "score", "handicap_ms", "catch_up_ms")}
                        for p in snap["players"]]}


@tool
async def update_settings(buzz_timeout_s: float | None = None, sound_on: bool | None = None,
                          volume: int | None = None, cloud_on: bool | None = None,
                          cloud_can_host: bool | None = None, hub_name: str | None = None,
                          theme: str | None = None, stats_on: bool | None = None,
                          read_aloud: bool | None = None,
                          voice: str | None = None,
                          voice_speed: Literal["normal", "slower"] | None = None,
                          open_after_reading: bool | None = None,
                          question_timer_s: int | None = None, final_timer_s: int | None = None,
                          game_model: str | None = None,
                          games_per_day: int | None = None, pair_to_host: bool | None = None) -> dict:
    """Change hub settings (saved). Pass only what changes.

    buzz_timeout_s: seconds players have to buzz in after buzzing opens (0 = no limit).
    sound_on: TV sound effects on/off. volume: TV sound volume 0-100 (the TV plays a short chime
    at the new volume so people in the room can judge it).
    cloud_on: allow cloud AI assistants linked through the relay at all (default on).
    cloud_can_host: also let them run a game (host actions, scores); default off: they can only
    write, save and list games. Only change these when the host asks.
    hub_name: this hub's name (e.g. "Grandma's"), shown to a cloud assistant linked to several hubs.
    theme: the look of the TV, host page and ring: "auto" (by date: holidays, seasons
    and the birthdays saved with set_birthday, otherwise classic) or a theme id; the result lists the themes and which one is showing.
    stats_on: send health stats (up, version, hardware OK, games played; never game content or
    names) to the owner's dashboard through the relay (default on). Only change when the host asks.
    read_aloud: read each clue aloud on the TV in a natural voice (audio is made on the hub when a
    game is saved; see game_audio). Buzzing opens by itself when the reading ends (the host can
    still open early). Turning it on starts from the next clue; off stops at once.
    voice: which voice reads, by id (e.g. "en_GB-cori-high", "en_US-norman-medium"); the result
    lists them all with names. One that isn't on the hub yet is downloaded first (60-120 MB), then
    all audio is re-made in the background; game_audio shows the progress or why it failed.
    voice_speed: "normal" or "slower" (for young kids; the audio is re-made in the background).
    open_after_reading: also open buzzing by itself for clues that aren't read aloud (read_aloud
    off, or that clue's audio not ready), after a time worked out from the clue's length.
    Nothing counts down to it: the ring is dark, then all white when buzzing opens. The host can still open early.
    question_timer_s: Quiz ladder: seconds to answer each question (0 = no limit, the default; up to
    120). Running out of time is like walking away. Counts from the next question.
    final_timer_s: Final Jeopardy: seconds to write the answer down (default 30, the length of the
    show's thinking music; 0 = no timer; up to 300). A timer that's already running isn't changed.
    game_model: which model make_game uses, by id (ai_account action=models lists them; "" = automatic).
    games_per_day: how many games a day make_game may write (0-50, default 10); only when the host asks.
    pair_to_host: only phones paired with the code on the TV can host the game and change settings
    (default off: anyone on the home network can). Turning it on here pairs no phone, so tell the user to
    open the host page and enter the code from the TV. Only when the host asks.
    """
    await hub.do("settings", buzz_timeout_s=buzz_timeout_s, sound_on=sound_on, volume=volume,
                 cloud_on=cloud_on, cloud_can_host=cloud_can_host, hub_name=hub_name, theme=theme,
                 stats_on=stats_on, read_aloud=read_aloud, voice=voice, voice_speed=voice_speed,
                 open_after_reading=open_after_reading, question_timer_s=question_timer_s, final_timer_s=final_timer_s,
                 game_model=game_model, games_per_day=games_per_day, pair_to_host=pair_to_host)
    from . import themes, voices
    return {**hub.settings, "voices": voices.public_list(), "themes": [t["id"] for t in themes.public_list()],
            "theme_showing": themes.active(hub.settings)["id"]}


@tool
async def make_game(action: Literal["status", "lineup", "write", "replace", "cancel"] = "status",
                    game_type: Literal["jeopardy", "ladder"] = "jeopardy",
                    size: Literal["standard", "quick"] = "standard", ages: list[int | str] | None = None,
                    topics: list[str] | None = None,
                    difficulty: Literal["easy", "medium", "hard", "mixed"] = "mixed", final: bool = True,
                    notes: str = "", categories: list[str] | None = None,
                    game_id: str | None = None, question: str | None = None) -> dict:
    """Have the hub write a game itself with the owner's own AI account (the /make page).

    Uses the owner's ChatGPT plan, or their Claude or OpenAI key (which costs them money), so only when they ask for it; otherwise write the game yourself with
    plan_game and save_game. It works in the background: call status to follow it. phase: lineup and
    writing (working), choose (show the user the categories and spares, then call write), done (game_id,
    problems left; get_game shows them, load_game puts it on the TV), error, idle.

    lineup: start a new game: game_type ("ladder" when they want a Quiz Ladder), ages (one per player, a number or "adult"; never names), topics,
    difficulty, size (quick: 3 categories, or 10 ladder levels), final, notes. A ladder has no categories
    to approve, so it's written right away. write: write the game with the categories the user agreed to
    (all in order). replace: another question in place of one: game_id and question ("c1q3" = category 1,
    clue 3; "final"; "q12" in a ladder). cancel: stop, or clear the last result.
    """
    m = hub.maker
    if action == "lineup":
        return await m.lineup({"game_type": game_type, "size": size, "ages": ages, "topics": topics,
                               "difficulty": difficulty, "final": final, "notes": notes})
    if action == "write":
        return await m.write(categories=categories)
    if action == "replace":
        if not game_id or not question:
            raise ValueError("replace needs game_id and question")
        return await m.replace(game_id, question)
    return await m.cancel() if action == "cancel" else m.view()


@tool
async def ai_account(action: Literal["status", "models", "disconnect"] = "status") -> dict:
    """The AI account the hub writes games with (make_game): a ChatGPT plan, or an API key for Claude or
    OpenAI. status: connected or not, and which (partly hidden). models: the ones it offers that write
    good games; choose one with update_settings game_model. disconnect: sign it out or remove the key;
    ask the user first. Connecting only works on the hub's settings page (AI), in the user's own browser:
    never ask for a key, a sign-in address or a code in a chat.
    """
    from . import ai_accounts
    account = ai_accounts.current()
    if action == "models":
        return {"models": await account.models(), "chosen": hub.settings.get("game_model") or "automatic"}
    if action == "disconnect":
        out = await account.disconnect()
        await hub.broadcast()
        return out
    return account.view()


@tool
async def set_birthday(name: str, date: str = "") -> dict:
    """Save a family member's birthday. On that day the TV, host page and ring show the birthday
    theme, with "Happy Birthday, <name>!" on the title screen (unless the host picked a theme).

    name: as it should appear on the TV. date: month and day only, "MM-DD" (e.g. "03-14"); leave it
    empty to forget this person's birthday. Returns everyone's saved birthdays.
    """
    await hub.do("birthday", name=name, date=date)
    return {"birthdays": storage.birthdays()}


@tool
def get_history(game_type: Literal["jeopardy", "ladder", "match"] = "jeopardy") -> dict:
    """All-time leaderboard (games, wins, best score per player) and saved players with handicaps.
    Each game_type has its own: for a ladder, games are climbs, wins are climbs to the top, and it's
    ordered by the best climb. "match" is multi-round games, counted once each. catch_up_games / catch_up: played with the automatic catch-up handicap on."""
    return {"leaderboard": history.leaderboard(game_type), "players": history.list_players(),
            "recent": history.recent(10)}


@tool
def get_player_stats(player: str | None = None) -> dict:
    """All-time stats over every kind of game: how many games were played in all (games, by_type) and, for
    each player (or just `player`, a saved name): games, wins, best score per game type, right, wrong and
    percent, streak (right answers in a row up to now) and best_streak, daily_doubles and finals (right,
    wrong), best_at (categories they get mostly right, best first; the hub keeps no list of weak ones,
    to stay encouraging).

    Games and wins go back to the first game. Everything about answers counts from answers_since, when the
    hub began saving them (null = none yet), and only from finished games. A category needs two answers
    from a player to be listed. A quiz ladder has no
    categories, so its title stands in for one.
    """
    if player is None:
        return player_stats.everyone()
    return {**player_stats.everyone(), "players": [player_stats.find(player)]}


@tool
async def show_player_stats(on: bool = True, player: str | None = None) -> dict:
    """Put the all-time player stats on the TV: everyone side by side, or one player's own page
    (`player`: a saved name). on=false goes back to the game; so does the physical host button. Works on the
    title screen, between clues and after a game, not during a clue; the game waits behind it."""
    await hub.do("show_stats", on=on, name=player)
    return {"showing": hub.stats_tv is not None, "player": hub.stats_tv and hub.stats_tv["name"]}


@tool
async def game_audio(game_id: str | None = None, action: Literal["status", "make", "clear", "clear_all"] = "status") -> dict:
    """Read-aloud audio for a game (the TV reads clues aloud when the read_aloud setting is on).

    The hub makes the audio by itself when a game is saved, so this is rarely needed.
    status: how many of the game's readings are ready, the voice service's state (service.choice =
    the voice the host picked, switching/percent = it's being downloaded or loaded, voice_error =
    why it isn't in use) and the voices to pick from (update_settings voice). service.computer is the
    owner's faster computer for making audio, `buzzard-voice` on their Tailscale network: up = it's
    used first, made = readings it made since start, note = why it isn't used. Without it the hub
    makes the audio itself, only slower; it's optional and there's nothing to set up on the hub.
    make: move the game to the front of the queue (the loaded game is always first).
    clear: delete this game's audio to free space (give game_id; not while it's being played). The
    game itself stays, and its audio is made again when it's next put on the TV, which takes a few
    minutes: until then its clues play silently. Ask the user first.
    clear_all: the same for every game, except the one on the TV unless it's over. Ask first.
    get_diagnostics (storage) shows how much space each game's audio takes.
    game_id: default the game on the TV (except for clear).
    """
    from . import voices
    if not hub.tts:
        raise ValueError("read-aloud is turned off on this hub (BUZZARD_TTS=off)")
    if action in ("clear", "clear_all"):
        await hub.do("clear_audio" if action == "clear" else "clear_all_audio", game_id=game_id)
    gid = game_id or hub.game.game_id
    storage.find(gid)
    if action == "status" and hub.tts.computer:
        await hub.tts.computer.check()
    if action == "make":
        hub.tts.restore(gid)
        hub.tts.queue(gid, front=gid == hub.game.game_id or not hub.tts.order)
    return {"game_id": gid, **hub.tts.status(gid), "service": hub.tts.view(),
            "read_aloud": bool(hub.settings.get("read_aloud")), "voices": voices.public_list()}


# Tools that cover each hub action (checked by tests/test_mcp.py).
ACTION_COVERAGE = {
    "join": "host_action", "leave": "host_action", "start": "host_action", "select": "host_action", "open": "host_action", "correct": "host_action",
    "wrong": "host_action", "reveal": "host_action", "board": "host_action",
    "adjust": "adjust_score", "name": "set_players", "load": "load_game", "end": "end_game",
    "resume": "resume_game", "forget_unfinished": "resume_game",
    "rejudge": "fix_result", "final_rejudge": "fix_result",
    "dd_wager": "daily_double_wager", "final_wager": "final_jeopardy",
    "final_clue": "final_jeopardy", "final_timer": "final_jeopardy", "final_judge": "final_jeopardy",
    "handicap": "set_handicap", "catch_up": "set_catch_up", "birthday": "set_birthday", "age": "set_player_ages", "settings": "update_settings",
    "read_replay": "host_action", "read_stop": "host_action",
    "answer": "host_action", "lock": "host_action", "next": "host_action", "walk_away": "host_action",
    "skip": "host_action", "lifeline": "use_lifeline", "accept_answer": "fix_result",
    "next_round": "host_action", "round_host": "host_action", "start_over": "host_action",
    "buzz_test": "buzz_test", "show_stats": "show_player_stats", "clear_audio": "game_audio", "clear_all_audio": "game_audio",
}

# --- HTTP app with key check -------------------------------------------------
_inner = mcp.streamable_http_app(
    streamable_http_path="/mcp", stateless_http=True, json_response=True,
    # The paired key is the protection; the hub is reached as buzzard.local, an IP, or a tailnet name.
    transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
)


log = logging.getLogger("buzzard.mcp")


def _token(scope) -> tuple[str, str]:
    """The credential: a paired assistant's key (bz_...), sent as 'Authorization: Bearer X' (any
    case), 'Authorization: X' or 'X-Buzzard-Pin: X'. Never in the address, which ends up in logs
    and histories. Returns (credential, where it came from)."""
    headers = {k.decode().lower(): v.decode() for k, v in scope.get("headers") or []}
    auth = headers.get("authorization", "").strip()
    if auth:
        parts = auth.split(None, 1)
        return (parts[1] if len(parts) == 2 and parts[0].lower() == "bearer" else auth).strip(), "authorization"
    if headers.get("x-buzzard-pin"):
        return headers["x-buzzard-pin"].strip(), "x-buzzard-pin"
    qs = parse_qs(scope.get("query_string", b"").decode())
    return "", "address" if qs.get("key") or qs.get("pin") else "none"


async def _reply(send, status: int, body: bytes) -> None:
    await send({"type": "http.response.start", "status": status,
                "headers": [(b"content-type", b"application/json")]})
    await send({"type": "http.response.body", "body": body})


async def mcp_asgi(scope, receive, send):
    if scope["type"] != "http":
        return await _inner(scope, receive, send)
    path = scope.get("path", "")
    if path.rstrip("/") != "/mcp":
        # Plain 404 (no auth challenge) so MCP clients don't start an OAuth login
        # when they probe /.well-known/... endpoints.
        return await _reply(send, 404, b'{"error":"not found"}')
    headers = {k.decode().lower(): v.decode() for k, v in scope.get("headers") or []}
    if "x-buzzard-cloud" in headers:
        # Came through the relay (cloud.py calls this app in-process with a per-start secret).
        if not hmac.compare_digest(headers["x-buzzard-cloud"], cloud.INTERNAL_SECRET):
            return await _reply(send, 401, b'{"error":"bad cloud credential"}')
        if hub.settings.get("cloud_on") is False:
            return await _reply(send, 403, b'{"error":"cloud assistants are turned off on this hub"}')
        try:
            name = base64.urlsafe_b64decode(headers.get("x-buzzard-link-name", "")).decode()
        except ValueError:
            name = ""
        CALLER.set({"kind": "cloud", "name": name or "Cloud assistant", "link": headers.get("x-buzzard-link", "")})
        if path != "/mcp":
            scope = {**scope, "path": "/mcp", "raw_path": b"/mcp"}
        return await _inner(scope, receive, send)
    token, source = _token(scope)
    agent = agents.check(token) if token else None
    if agent:
        CALLER.set({"kind": "local", "name": agent.get("name") or "AI assistant"})
    else:
        client = (scope.get("client") or ("?",))[0]
        reason = {"none": "nothing sent", "address": "a key in the address isn't accepted"}.get(source) or (
            f"unknown key via {source}" if token.startswith(agents.PREFIX) else f"not a paired key, via {source}")
        log.warning("MCP refused from %s: %s", client, reason)
        return await _reply(send, 401, b'{"error":"not connected: pair this assistant at http://<hub>/connect '
                            b'(code on the TV) and send its key as Authorization: Bearer <key>"}')
    if path != "/mcp":
        scope = {**scope, "path": "/mcp", "raw_path": b"/mcp"}
    await _inner(scope, receive, send)


__all__ = ["mcp", "mcp_asgi", "ACTION_COVERAGE", "COLOR_NAMES", "PLAYERS"]
