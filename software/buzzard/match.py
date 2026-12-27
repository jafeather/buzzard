"""A multi-round game: several boards in a row, a different player hosting each one, and the scores
carry on from round to round. Pure logic, no I/O (hub.py loads the boards and saves the progress).

The library keeps it as a small file that points at boards saved like any other game:
    {"game_type": "match", "title": "Family night", "finals": "each",
     "rounds": [{"game_id": "space-night", "host": "Dad"}, {"game_id": "food-fight"}]}

host: a player's name or button color. Someone without a buzzer can host too (any other name), and
"none" is a host nobody has to name. Left out: the players take turns, whoever has hosted least first.
Whoever hosts a round doesn't buzz in it (they see the answers) and keeps the score they had.
"""
from __future__ import annotations

from .engine import COLOR_NAMES, PLAYERS
from .jeopardy import Game

MAX_ROUNDS = 4
FINALS = ("each", "last", "none")       # which rounds play their board's final
_COLORS = {**{p.lower(): p for p in PLAYERS}, **{n.lower(): p for p, n in COLOR_NAMES.items()}}


class Match:
    """One evening's play of a multi-round game, at one round of it. `state` is what earlier rounds
    left behind (Match.after); it's plain JSON, so the hub can save it and go on after a restart."""

    def __init__(self, data: dict, match_id: str, state: dict | None = None):
        s = state or {}
        self.data, self.id = data, match_id
        self.round: int = s.get("round", 0)                     # 0-based
        self.scores: dict[str, int] = {p: int(s.get("scores", {}).get(p, 0)) for p in PLAYERS}
        self.hosts: dict[int, dict] = {int(i): h for i, h in s.get("hosts", {}).items()}   # settled ones
        self.people: list[str] = list(s.get("people", []))      # everyone who has played or hosted
        self.catch_up: dict | None = s.get("catch_up")
        self.catch_up_used: bool = s.get("catch_up_used", False)

    @property
    def rounds(self) -> int:
        return len(self.data["rounds"])

    @property
    def last(self) -> bool:
        return self.round == self.rounds - 1

    @property
    def has_final(self) -> bool:
        rule = self.data.get("finals", "each")
        return rule == "each" or rule == "last" and self.last

    def plan(self, names: dict[str, str]) -> list[dict]:
        """Who hosts each round: [{"player": color id or None, "name": …}]."""
        def host(player: str | None, name: str = "") -> dict:
            return {"player": player, "name": names[player] if player else name}

        by_name = {n.lower(): p for p, n in names.items()}
        out: list[dict | None] = []
        for i, r in enumerate(self.data["rounds"]):
            want = " ".join(str(r.get("host") or "").split())
            if i in self.hosts:
                out.append(host(**self.hosts[i]))
            elif not want:
                out.append(None)
            elif want.lower() == "none":
                out.append(host(None))
            else:
                p = by_name.get(want.lower()) or _COLORS.get(want.lower())
                out.append(host(p, want))
        named = [p for p in PLAYERS if names[p] != COLOR_NAMES[p]]
        people = self.people or (named if len(named) > 1 else list(PLAYERS))
        times = {p: sum(1 for h in out if h and h["player"] == p) for p in people}
        for i, h in enumerate(out):
            if h is None:
                p = min(people, key=lambda x: (times[x], PLAYERS.index(x)))
                times[p] += 1
                out[i] = host(p)
        return out

    def set_host(self, player: str | None, names: dict[str, str]) -> None:
        """Someone else hosts this round. If they had a later round, the two swap."""
        plan = self.plan(names)
        old = {k: plan[self.round][k] for k in ("player", "name")}
        if old["player"] == player:
            return
        later = next((i for i in range(self.round + 1, self.rounds)
                      if player and plan[i]["player"] == player), None)
        if later is not None:
            self.hosts[later] = old
        self.hosts[self.round] = {"player": player, "name": ""}

    def started(self, active: tuple[str, ...], names: dict[str, str]) -> None:
        """The round has begun: its host is settled, and so is who's taking part."""
        h = self.plan(names)[self.round]
        self.hosts[self.round] = h
        here = {*self.people, *active, *([h["player"]] if h["player"] else [])}
        named = {p for p in here if names[p] != COLOR_NAMES[p]}
        # Nobody pressed to join: all four play, but only people with a name get a turn to host.
        self.people = [p for p in PLAYERS if p in (named if len(named) > 1 else here)]

    def state(self) -> dict:
        return {"round": self.round, "scores": dict(self.scores), "people": list(self.people),
                "hosts": {str(i): {"player": h["player"], "name": h["name"]} for i, h in self.hosts.items()},
                "catch_up": self.catch_up, "catch_up_used": self.catch_up_used}

    def after(self, game: RoundGame) -> dict:
        """The state for the next round, once this one is over."""
        return {**self.state(), "round": self.round + 1, "scores": dict(game.scores),
                "catch_up": game.catch_up, "catch_up_used": self.catch_up_used or game.catch_up_used}


class RoundGame(Game):
    """One round: a normal board that starts with the scores so far, and a player who hosts."""

    def __init__(self, data: dict, game_id: str, settings: dict | None, match: Match,
                 names: dict[str, str], catch_up: dict | None = None, **kw):
        if not match.has_final:
            data = {k: v for k, v in data.items() if k != "final"}
        super().__init__(data, game_id, settings, catch_up=match.catch_up or catch_up, **kw)
        self.match = match
        self.names = names
        self.scores = dict(match.scores)
        self.host: str | None = None
        self.seat_host()

    def seat_host(self) -> None:
        """Before the round starts: whoever hosts it can't buzz."""
        if self.started:
            return
        self.host = self.match.plan(self.names)[self.match.round]["player"]
        self.joined.discard(self.host)
        self.active = tuple(p for p in PLAYERS if p != self.host)
        self.buzzer.sitting_out = {self.host} - {None}

    def standing(self) -> tuple[str, ...]:
        """Everyone with a score in this match: this round's players, its host and earlier players."""
        here = {*self.active, *self.match.people, self.host}
        return tuple(p for p in PLAYERS if p in here)

    # --- rules that differ from a single board ---------------------------------
    def join(self, player: str, on: bool = True) -> bool:
        return False if player == self.host else super().join(player, on)

    def start(self) -> None:
        if self.started:
            return
        self.joined = self.joined or set(PLAYERS) - {self.host}
        super().start()
        low = min(self.scores[p] for p in self.active)
        last = [p for p in self.active if self.scores[p] == low]
        if self.match.round and len(last) == 1:     # as on the show: last place picks first
            self.picker = last[0]

    def select(self, ci: int, qi: int) -> None:
        self.data["categories"][ci]["clues"][qi]    # IndexError if bad, before anything starts
        self.start()
        super().select(ci, qi)

    def daily_double_wager(self, player: str, amount: int) -> None:
        if player == self.host:
            raise ValueError(f"{self.names[player]} hosts this round and can't play the Daily Double")
        super().daily_double_wager(player, amount)

    def adjust(self, player: str, delta: int) -> None:
        super().adjust(player, delta)
        if self.phase == "done":                    # the next round starts from these
            self.revision += 1
            self._finish(event=False)

    @property
    def under_way(self) -> bool:
        """The scores of earlier rounds are saved already: only what happened in this one counts."""
        return self.started and self.phase != "done" and bool(
            self.used or self.current or self.scores != self.match.scores)

    def leaders(self) -> list[str]:
        who = self.standing()
        top = max(self.scores[p] for p in who)
        return [p for p in who if self.scores[p] == top]

    def _finish(self, event: bool = True) -> None:
        super()._finish(event)
        if not self.match.last:
            lead = self.leaders()
            self.message = (f"Round {self.match.round + 1} is over. " + " & ".join(self.names[p] for p in lead)
                            + (" leads!" if len(lead) == 1 else " lead!"))

    def results(self) -> list[tuple[str, int, bool]]:
        lead = self.leaders()
        return [(p, self.scores[p], p in lead) for p in self.standing()]

    # --- views -------------------------------------------------------------------
    def snapshot(self) -> dict:
        m, standing = self.match, self.standing()
        snap = super().snapshot()
        for p in snap["players"]:
            p["hosting"] = p["id"] == self.host
            p["standing"] = p["id"] in standing     # has a score here, playing this round or not
        plan = m.plan(self.names)
        snap["match"] = {
            "id": m.id, "title": m.data["title"], "round": m.round + 1, "rounds": m.rounds,
            "last": m.last, "finals": m.data.get("finals", "each"), "host": plan[m.round],
            "next_host": None if m.last else plan[m.round + 1],
            "plan": [{"round": i + 1, "game_id": r["game_id"], "host": h}
                     for i, (r, h) in enumerate(zip(m.data["rounds"], plan))]}
        return snap
