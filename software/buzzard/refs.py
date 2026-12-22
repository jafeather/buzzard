"""Fact-check material for the host, on a clue or a question."""
from __future__ import annotations


def refs(q: dict) -> dict:
    """A clue's (or question's) optional fact-check material for the host (sources, image, note)."""
    out = {}
    if q.get("sources"):
        out["sources"] = [s if isinstance(s, dict) else {"url": s} for s in q["sources"]]
    for k in ("image", "note"):
        if q.get(k):
            out[k] = q[k]
    return out
