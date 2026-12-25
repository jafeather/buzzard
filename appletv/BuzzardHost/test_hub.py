"""A hub in simulator mode for the UI tests, with a stand-in for ChatGPT: signing in sends the browser
straight back to the app, and the "AI" makes up games in a second or two. Never talks to OpenAI."""
import asyncio
import os
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "software"))

os.environ.setdefault("BUZZARD_PIN", "123456")      # the code on the TV, for the pairing test

from buzzard import access, chatgpt, storage  # noqa: E402
from buzzard.__main__ import main  # noqa: E402
from buzzard.hub import hub  # noqa: E402
from buzzard.server import app  # noqa: E402

WORDS = ("anchor basket candle dragon engine feather garden hammer island jacket kettle ladder magnet needle "
         "orchard pepper quilt rocket saddle teapot umbrella velvet window yogurt zipper").split()


def words(n: int) -> str:
    """Made-up words, so that no two questions look alike to the hub's checks."""
    return " ".join("".join(random.choice("bdfgklmnprstvz") + random.choice("aeiou") for _ in range(4)) for _ in range(n))


def question(ladder: bool, level: int = 1) -> dict:
    more = {"note": "Made up for a test.", "say": "", "sources": []}
    if ladder:
        a = random.sample(WORDS, 4)
        return {"level": level, "question": f"Which word fits {words(5)}?", "correct": a[0], "wrong": a[1:], **more}
    return {"clue": f"This goes with {words(5)}", "response": f"What is a {words(2)}?", **more}


class StandIn(type(chatgpt.account)):
    signed_in = False

    @property
    def connected(self) -> bool:
        return self.signed_in

    def view(self) -> dict:
        return {"connected": self.signed_in, "provider": "chatgpt", "name": "ChatGPT",
                "account": "t…@example.com" if self.signed_in else "", "usage_url": chatgpt.USAGE_URL}

    def start(self) -> str:
        return chatgpt.REDIRECT + "?code=test&state=test"

    async def finish(self, address: str) -> dict:
        if address != self.start():
            raise chatgpt.AccountError(f"unexpected address: {address}")
        self.signed_in = True
        return self.view()

    async def disconnect(self) -> dict:
        self.signed_in = False
        return {**self.view(), "confirmed": True}

    async def models(self) -> list[dict]:
        return [{"id": "test-sol", "name": "Test"}]

    async def ask(self, model: str, instructions: str, prompt: str, schema: dict) -> dict:
        await asyncio.sleep(2)
        want = schema["properties"]
        if "spares" in want:
            names = [f"{w.title()} Facts" for w in random.sample(WORDS, 9)]
            cats = [{"name": n, "about": f"all about {n.split()[0].lower()}s"} for n in names]
            return {"categories": cats[:3 if "exactly 3 cat" in prompt else 6], "spares": cats[6:]}
        if "questions" in want:
            return {"title": "Test Ladder", "questions": [question(True, 1 + i // 2) for i in range(30)]}
        if "categories" in want:
            n = 3 if "exactly 3 cat" in prompt else 6
            out = {"title": "Test Night", "categories": [{"name": f"Category {c}", "clues": [question(False) for _ in range(5)]}
                                                         for c in range(n)]}
            return {**out, "final": {"category": "Last One", **question(False)}} if "final" in want else out
        if "fixes" in want:
            return {"fixes": []}
        return question("wrong" in want)


async def save_over(body: dict) -> dict:
    """Saves a game over the one with its id, which the host page's import never does."""
    storage.save(body["game"], body["game"]["id"], overwrite=True)
    await hub.broadcast()
    return {"ok": True}


app.post("/api/test/game")(save_over)
app.router.routes.insert(0, app.router.routes.pop())        # before the one that takes everything
chatgpt.account.__class__ = StandIn
access.is_local = lambda conn: False                # on a simulator the app is on the same computer, like the hub's TV
storage.mark_played("family-quiz-ladder", time.time())
main()
