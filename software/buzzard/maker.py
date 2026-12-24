"""Buzzard writes a new game itself, with the owner's own AI account (docs/make-a-game.md).

The host fills in a form (/make), the AI proposes the categories, the host approves them, and the AI
writes the questions. The hub then checks them with the same rules save_game uses, sends problems back
to be fixed, tests the source links and saves the game.

One job at a time, in the background: view() is part of the state every screen gets, so it never holds
a question, an answer or a name. Players' names are never sent to the AI either, only their ages.
"""
from __future__ import annotations

import asyncio
import datetime as dt
import json
import logging
import re
from urllib.parse import urljoin, urlsplit

import httpx

from . import ai_accounts, game_plan, storage, topics
from .chatgpt import AccountError

log = logging.getLogger("buzzard.maker")

FIX_ROUNDS = 2
PER_DAY = 10                    # games; the default of the games_per_day setting
SMALL_ASKS = 5                  # lineups and single questions allowed for each game allowed
LINK_TIMEOUT = 8
_link_transport = None          # tests


def _obj(**props) -> dict:
    return {"type": "object", "additionalProperties": False, "required": list(props), "properties": props}


def _list(item: dict) -> dict:
    return {"type": "array", "items": item}


STR = {"type": "string"}
CLUE = _obj(clue=STR, response=STR, note=STR, say=STR, sources=_list(STR))
QUESTION = _obj(level={"type": "integer"}, question=STR, correct=STR, wrong=_list(STR), note=STR, say=STR,
                sources=_list(STR))
LINEUP = _obj(categories=_list(_obj(name=STR, about=STR)), spares=_list(_obj(name=STR, about=STR)))


def audience(ages: list) -> str:
    """"ages 6 and 9 plus 2 adults": who's playing, without names."""
    kids = sorted(int(a) for a in ages if a != "adult")
    adults = sum(a == "adult" for a in ages)
    grown = "" if not adults else "an adult" if adults == 1 else f"{adults} adults"
    if not kids:
        return grown and ("adults" if adults > 1 else "an adult") or "family, mixed ages"
    text = ("age " if len(kids) == 1 else "ages ") + \
        (", ".join(map(str, kids[:-1])) + f" and {kids[-1]}" if len(kids) > 1 else str(kids[0]))
    return f"{text} plus {grown}" if grown else text


def check_brief(b: dict) -> dict:
    """The form, tidied, or ValueError."""
    ladder = b.get("game_type") == "ladder"
    if b.get("game_type") not in (None, "jeopardy", "ladder"):
        raise ValueError("game_type must be jeopardy or ladder")
    ages = []
    for a in b.get("ages") or []:
        a = str(a).strip().lower()
        if a != "adult" and not (a.isdigit() and 1 <= int(a) <= 120):
            raise ValueError("each age must be a number from 1 to 120, or adult")
        ages.append(a if a == "adult" else int(a))
    if len(ages) > 12:
        raise ValueError("12 players at most")
    names = [" ".join(str(t).split())[:80] for t in b.get("topics") or []]
    difficulty = b.get("difficulty") or "mixed"
    if difficulty not in storage.DIFFICULTIES:
        raise ValueError(f"difficulty must be one of {', '.join(storage.DIFFICULTIES)}")
    return {"game_type": "ladder" if ladder else "jeopardy", "size": "quick" if b.get("size") == "quick" else "standard",
            "ages": ages, "audience": audience(ages), "topics": [t for t in names if t][:12],
            "difficulty": difficulty, "final": b.get("final") is not False and not ladder,
            "notes": str(b.get("notes") or "").strip()[:500]}


# --- what the AI is told ------------------------------------------------------------------------
def _rules(ladder: bool) -> str:
    """The same guidance connected assistants get from get_game_format: one set to maintain."""
    from .mcp_server import GAME_FORMAT, LADDER_FORMAT
    f = LADDER_FORMAT if ladder else GAME_FORMAT
    return ("You write quiz games for a family game show in the living room. A host reads the questions aloud.\n\n"
            "Rules:\n" + "\n".join(f"- {t}" for t in f["tips"])
            + "\n- note: one short line for the host on why the answer is right and what else to accept. "
              "Don't repeat the value in it."
            + "\n- say: almost always empty. The voice reads it INSTEAD of the clue, so when a word needs help, "
              "write the whole clue out again with that word respelled, never just the word."
            + "\n- sources: only full https page addresses.\n\n"
            + "How wide a topic should be:\n" + json.dumps(topics.GUIDE, ensure_ascii=False)
            + "\n\nBad examples:\n" + json.dumps(f["bad_examples"], ensure_ascii=False)
            + "\n\nGood examples:\n" + json.dumps(f["good_examples"], ensure_ascii=False))


def _reach(audience: str) -> str:
    """How hard the hardest question may be: "hard" on its own drifts to grown-up trivia."""
    if not re.fullmatch(r"ages? \d[\d, and]*", audience):     # audience() for children only
        return ""
    oldest = max(map(int, re.findall(r"\d+", audience)))
    return (f"There is no grown-up playing: even the hardest question must be one a typical {oldest}-year-old "
            "can answer from everyday life, books or shows. Harder means a trickier clue, not a rarer word.\n")


def _about(b: dict) -> str:
    return (f"Players: {b['audience']}.\n{_reach(b['audience'])}Difficulty: {b['difficulty']}.\n"
            f"What they're into: {'; '.join(b['topics']) or 'not said, surprise them'}.\n"
            + (f"The host also asked: {b['notes']}\n" if b["notes"] else ""))


def _tidy(q: dict) -> dict:
    """Without the empty optional fields, so the game file looks like any other."""
    out = {k: v.strip() if isinstance(v, str) else v for k, v in q.items() if v not in ("", [], None)}
    if "sources" in out:
        out["sources"] = [{"url": u.strip()} for u in out["sources"][:3] if isinstance(u, str)]
    if "note" in out:
        out["note"] = re.sub(r"^\$[\d,]+\s*[-–—:]\s*", "", out["note"])[:590]
    # The voice reads `say` instead of the clue: a bare "Pokémon: POH-kay-mon" would replace the question.
    if len(out.get("say", "").split()) < 0.7 * len(str(q.get("clue") or q.get("question") or "").split()):
        out.pop("say", None)
    return out


def _items(game: dict) -> dict[str, tuple[list | dict, int | str]]:
    """Every question by a short id the AI can point at: {"c1q3": (list, index)}, "final", "q12"."""
    if storage.game_type(game) == "ladder":
        return {f"q{i + 1}": (game["questions"], i) for i in range(len(game["questions"]))}
    out = {f"c{c + 1}q{i + 1}": (cat["clues"], i) for c, cat in enumerate(game["categories"])
           for i in range(len(cat["clues"]))}
    if game.get("final"):
        out["final"] = (game, "final")
    return out


def _put(game: dict, key: str, new: dict) -> bool:
    """Replace one question, keeping what the AI doesn't decide (value, level, final category)."""
    spot = _items(game).get(key)
    if not spot:
        return False
    box, i = spot
    keep = {k: box[i][k] for k in ("value", "level", "category", "daily_double") if k in box[i]}
    box[i] = {**{k: v for k, v in _tidy(new).items() if k != "level"}, **keep}
    return True


def _misfits(game: dict) -> dict[str, str]:
    """Quiz ladder questions the TV can't show, by id. validate() stops at the first; this finds all."""
    if storage.game_type(game) != "ladder":
        return {}
    out, seen = {}, set()
    for key, (box, i) in _items(game).items():
        q = box[i]
        choices = [str(q.get("correct", "")), *map(str, q.get("wrong", []))]
        text = " ".join(str(q.get("question", "")).lower().split())
        if len(q.get("question", "")) > storage.MAX_QUESTION:
            out[key] = f"the question is over {storage.MAX_QUESTION} characters"
        elif any(len(a) > storage.MAX_CHOICE for a in choices):
            out[key] = f"an answer is over {storage.MAX_CHOICE} characters"
        elif len({a.lower().strip() for a in choices}) != 4:
            out[key] = "it needs one right and three wrong answers, all different"
        elif any(storage._ORDER_BOUND.search(a.strip()) for a in choices):
            out[key] = "an answer depends on the order of the answers"
        elif text in seen:
            out[key] = "the same question is in the game twice"
        seen.add(text)
    return out


def problems(game: dict, game_id: str | None = None) -> list[str]:
    misfits = [f"{k}: {why}" for k, why in _misfits(game).items()]
    if misfits:
        return misfits
    storage.validate(game)
    bad, hints = storage.giveaways(game)
    return bad + hints + storage.duplicates(game, game_id)


# --- source links ---------------------------------------------------------------------------------
async def _opens(client: httpx.AsyncClient, url: str) -> bool:
    """Whether a page is really there. An AI can invent links, so also never one in the home network."""
    from .avatars import _public_host
    try:
        for _ in range(4):
            u = urlsplit(url)
            if u.scheme != "https" or not u.hostname or u.port not in (None, 443) or u.username:
                return False
            await asyncio.to_thread(_public_host, u.hostname)
            async with client.stream("GET", url) as r:
                if r.status_code in (301, 302, 303, 307, 308) and r.headers.get("location"):
                    url = urljoin(url, r.headers["location"])
                    continue
                return r.status_code == 200
    except (httpx.HTTPError, httpx.InvalidURL, ValueError, OSError):
        pass
    return False


async def drop_dead_links(questions: list[dict]) -> int:
    """Remove source links that don't open. Returns how many went."""
    urls = {s["url"] for q in questions for s in q.get("sources", [])}
    gate = asyncio.Semaphore(6)

    async def one(c, url):
        async with gate:
            try:
                return url, await asyncio.wait_for(_opens(c, url), LINK_TIMEOUT * 2)
            except asyncio.TimeoutError:
                return url, False
    async with httpx.AsyncClient(timeout=LINK_TIMEOUT, transport=_link_transport,
                                 headers={"User-Agent": "Buzzard-hub/1 (link check)"}) as c:
        good = {u for u, ok in await asyncio.gather(*(one(c, u) for u in urls)) if ok}
    for q in questions:
        if "sources" in q:
            q["sources"] = [s for s in q["sources"] if s["url"] in good]
            if not q["sources"]:
                del q["sources"]
    return len(urls - good)


# --- the job --------------------------------------------------------------------------------------
class Maker:
    """phase: idle, lineup (choosing categories), choose (the host's turn), writing, replacing, done, error."""

    def __init__(self, settings, on_change) -> None:
        self.settings = settings                # () -> the hub's settings
        self.on_change = on_change              # async: tell the screens
        self.task: asyncio.Task | None = None
        self.brief: dict | None = None
        self._set("idle")

    def _set(self, phase: str, step: str = "", **kw) -> None:
        self.now = {"phase": phase, "step": step, **kw}

    @property
    def busy(self) -> bool:
        return bool(self.task and not self.task.done())

    def view(self) -> dict:
        ai = ai_accounts.current()
        return {**self.now, "connected": ai.connected, "ai": ai.name if ai.connected else "", "left_today": self.left()}

    # --- the daily limit ---
    @staticmethod
    def _count_file():
        return storage.data_dir() / "maker.json"

    def _used(self) -> dict:
        today = dt.date.today().isoformat()
        try:
            c = json.loads(self._count_file().read_text())
        except (OSError, ValueError):
            c = {}
        return c if c.get("day") == today else {"day": today, "games": 0, "asks": 0}

    def _limit(self) -> int:
        n = self.settings().get("games_per_day")
        return PER_DAY if n is None else int(n)

    def left(self) -> int:
        return max(0, self._limit() - self._used()["games"])

    def _spend(self, what: str) -> None:
        used, limit = self._used(), self._limit() * (1 if what == "games" else SMALL_ASKS)
        if used[what] >= limit:
            raise ValueError("That's today's limit for making games. It can be raised on the settings page.")
        used[what] += 1
        self._count_file().write_text(json.dumps(used))

    # --- steps ---
    def _begin(self, spend: str) -> None:
        if self.busy:
            raise ValueError("Buzzard is already working on a game. Wait for it, or cancel it.")
        if not ai_accounts.current().connected:
            raise ValueError("Connect an AI account on the settings page first.")
        self._spend(spend)

    async def _run(self, work) -> None:
        try:
            await work
        except asyncio.CancelledError:
            self._set("idle")
            raise
        except (AccountError, ValueError) as e:
            self._set("error", error=str(e) if isinstance(e, AccountError)
                      else "The AI's game didn't fit Buzzard's format. Try again.")
            log.warning("making a game failed: %s", e)
        except Exception:
            log.exception("making a game failed")
            self._set("error", error="Something went wrong while making the game. Try again.")
        await self.on_change()

    async def _go(self, work) -> dict:
        self.task = asyncio.create_task(self._run(work))
        await self.on_change()
        return self.view()

    async def lineup(self, brief: dict) -> dict:
        """Propose the categories. A quiz ladder mixes topics, so it goes straight to writing."""
        b = check_brief(brief)
        if b["game_type"] == "ladder":
            return await self.write(brief)
        self._begin("asks")
        self.brief = b
        self._set("lineup", "Picking categories…")
        return await self._go(self._lineup(b))

    async def _lineup(self, b: dict) -> None:
        n = game_plan.QUICK["categories"] if b["size"] == "quick" else game_plan.STANDARD["categories"]
        recent = game_plan._recent_categories()
        out = await self._ask(b, _about(b) + f"\nPropose a lineup of exactly {n} categories and 3 spares, each with a "
                              "short, fun, clear name and a few words on what it covers. Build it from what they're "
                              "into; use each topic they named at least once, and give a broad one several narrower "
                              "categories." + (f" Already played, so avoid: {', '.join(recent)}." if recent else ""),
                              LINEUP)
        cats = [{"name": c["name"].strip()[:40], "about": c["about"].strip()[:120]}
                for c in out["categories"] + out["spares"] if c["name"].strip()]
        if len(cats) < n:
            raise ValueError(f"{len(cats)} categories instead of {n}")
        self._set("choose", categories=cats[:n], spares=cats[n:])

    async def write(self, brief: dict | None = None, categories: list[str] | None = None) -> dict:
        """Write, check and save the game. categories: what the host settled on."""
        b = check_brief(brief) if brief is not None else self.brief
        if not b:
            raise ValueError("start with the players and topics")
        n = game_plan.QUICK["categories"] if b["size"] == "quick" else game_plan.STANDARD["categories"]
        names = [" ".join(str(c).split())[:40] for c in categories or []]
        names = list(dict.fromkeys(c for c in names if c))
        if len(names) > n:
            raise ValueError(f"this game has {n} categories")
        self._begin("games")
        self.brief = b
        self._set("writing", "Writing the questions…")
        return await self._go(self._write(b, names, n))

    async def _write(self, b: dict, names: list[str], n: int) -> None:
        ladder = b["game_type"] == "ladder"
        if ladder:
            levels = 10 if b["size"] == "quick" else 15
            out = await self._ask(b, _about(b) + f"\nWrite a quiz ladder with a short title: exactly two questions for "
                                  f"every level from 1 to {levels} ({levels * 2} in all).",
                                  _obj(title=STR, questions=_list(QUESTION)))
            game = {"game_type": "ladder", "levels": levels,
                    "questions": sorted((_tidy(q) for q in out["questions"]), key=lambda q: q["level"])}
        else:
            values = [200 * (i + 1) for i in range(game_plan.STANDARD["clues"])]
            use = f"Use exactly these categories, in this order: {'; '.join(names)}." if names else ""
            if len(names) < n:
                use += f" Choose {n - len(names)} {'more ' if names else ''}yourself, from what they're into."
            shape = {"title": STR, "categories": _list(_obj(name=STR, clues=_list(CLUE)))}
            if b["final"]:
                shape["final"] = _obj(category=STR, clue=STR, response=STR, note=STR, say=STR, sources=_list(STR))
            out = await self._ask(b, _about(b) + f"\nWrite a board with a short title and exactly {n} categories. {use} "
                                  f"Exactly {len(values)} clues in each, easiest first, worth "
                                  f"{', '.join(map(str, values))}."
                                  + (" Then a final: one hard but gettable clue." if b["final"] else ""), _obj(**shape))
            cats = out["categories"]
            if len(cats) != n or any(len(c["clues"]) != len(values) for c in cats):
                raise ValueError("the board has the wrong number of categories or clues")
            game = {"categories": [{"name": names[i] if i < len(names) else c["name"].strip()[:40],
                                    "clues": [{"value": v, **_tidy(q)} for v, q in zip(values, c["clues"])]}
                                   for i, c in enumerate(cats)]}
            if b["final"]:
                game["final"] = _tidy(out["final"])
        game = {"title": out["title"].strip()[:60] or "New game", "audience": b["audience"],
                "difficulty": b["difficulty"], "made_by": f"Buzzard with {ai_accounts.current().name}", **game}

        found = problems(game)
        for _ in range(FIX_ROUNDS):
            if not found:
                break
            self._set("writing", f"Fixing {len(found)} question{'s' if len(found) > 1 else ''}…")
            await self.on_change()
            await self._fix(b, game, found)
            found = problems(game)
        if ladder:                                  # drop what still can't be shown, if its level has another
            for key in reversed(list(_misfits(game))):
                box, i = _items(game)[key]
                if sum(q["level"] == box[i]["level"] for q in box) > 1:
                    del box[i]
            found = problems(game)
        self._set("writing", "Checking the source links…")
        await self.on_change()
        await drop_dead_links([box[i] for box, i in _items(game).values()])
        gid = storage.save(game)
        from .metrics import metrics
        metrics.bump("ai_games_saved")
        log.info("made a game: %s (%d problems left)", gid, len(found))
        self._set("done", game_id=gid, title=game["title"], problems=len(found))

    async def _fix(self, b: dict, game: dict, found: list[str]) -> None:
        ladder = b["game_type"] == "ladder"
        numbered = {k: box[i] for k, (box, i) in _items(game).items()}
        out = await self._ask(b, _about(b) + "\nThis game has problems. For each one, rewrite the question that causes "
                              "it (keep its category, value or level; a different fact is fine). Return only the "
                              "rewritten questions, with their id.\n\nProblems:\n" + "\n".join(f"- {p}" for p in found)
                              + (("\n\nCategories: " + "; ".join(f"c{i + 1} {c['name']}" for i, c in
                                                               enumerate(game["categories"]))) if not ladder else "")
                              + "\n\nThe game:\n" + json.dumps(numbered, ensure_ascii=False),
                              _obj(fixes=_list(_obj(id=STR, new=QUESTION if ladder else CLUE))))
        for f in out["fixes"]:
            _put(game, f["id"], f["new"])

    async def replace(self, game_id: str, question: str) -> dict:
        """Write another question in place of one: its id is c1q3 (category 1, clue 3), final or q12 (ladder)."""
        path, builtin = storage.find(game_id)
        if builtin:
            raise ValueError("built-in games can't be changed")
        game = storage.load(game_id)
        if question not in _items(game):
            raise ValueError("no such question: use c1q3 (category 1, clue 3), final, or q12 in a quiz ladder")
        self._begin("asks")
        self._set("replacing", "Writing another question…", game_id=game_id, title=game["title"])
        return await self._go(self._replace(game_id, game, question))

    async def _replace(self, game_id: str, game: dict, key: str) -> None:
        ladder = storage.game_type(game) == "ladder"
        box, i = _items(game)[key]
        old = box[i]
        where = (f"level {old['level']} of {game.get('levels', 15)}" if ladder else "the final round, category "
                 + old["category"] if key == "final" else
                 f"the category {game['categories'][int(key[1:].split('q')[0]) - 1]['name']}, worth {old['value']}")
        b = {"game_type": storage.game_type(game), "audience": game.get("audience") or "family, mixed ages",
             "difficulty": game.get("difficulty") or "mixed", "topics": [], "notes": ""}
        asked = [q["question" if ladder else "clue"] for q in
                 (bx[n] for bx, n in _items(game).values())]
        trouble = ""
        for _ in range(FIX_ROUNDS + 1):
            out = await self._ask(b, f"Players: {b['audience']}.\n{_reach(b['audience'])}Write one new question for {where}. It must be about "
                                  "something else than every one of these:\n" + "\n".join(f"- {a}" for a in asked)
                                  + trouble, QUESTION if ladder else CLUE)
            trial = json.loads(json.dumps(game))
            _put(trial, key, out)
            before = set(problems(game, game_id))
            fresh = [p for p in problems(trial, game_id) if p not in before]
            if not fresh:
                break
            trouble = "\n\nYour last try had a problem, so write a different one: " + "; ".join(fresh[:3])
        else:
            raise AccountError("Couldn't come up with a better question. The old one is still there.")
        tbox, ti = _items(trial)[key]
        await drop_dead_links([tbox[ti]])
        storage.save(trial, game_id, overwrite=True)
        self._set("done", game_id=game_id, title=game["title"], problems=len(problems(trial, game_id)), replaced=key)

    async def _ask(self, b: dict, prompt: str, schema: dict) -> dict:
        account = ai_accounts.current()
        model = await account.pick_model(self.settings().get("game_model") or "")
        return await account.ask(model, _rules(b["game_type"] == "ladder"), prompt, schema)

    async def cancel(self) -> dict:
        """Stop, or clear a finished job, back to an empty form."""
        if self.busy:
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
        self._set("idle")
        await self.on_change()
        return self.view()
