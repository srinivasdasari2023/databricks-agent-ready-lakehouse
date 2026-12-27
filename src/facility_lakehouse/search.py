"""A small keyword search, used to measure how index design affects results.

It stands in for Databricks AI Search on a laptop. It says nothing about the relevance of the
real service. It only shows what filtering after the search does to the number of results.
"""

from __future__ import annotations

import math
import re
from collections import Counter

QUERIES = [
    "chiller high head pressure alarm",
    "lift doors reopening",
    "generator failed start test batteries",
    "fire panel earth fault cable",
    "supply air too warm chilled water valve",
]


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


class KeywordIndex:
    """BM25 over a list of notes."""

    def __init__(self, notes: list[dict]) -> None:
        self.notes = notes
        self.counts = [Counter(_words(n["content"])) for n in notes]
        self.lengths = [sum(c.values()) for c in self.counts]
        self.mean = sum(self.lengths) / max(1, len(notes))
        self.found_in = Counter(word for c in self.counts for word in c)

    def search(self, query: str, limit: int = 10) -> list[dict]:
        scores = []
        for number, count in enumerate(self.counts):
            score = 0.0
            for word in _words(query):
                if not count[word]:
                    continue
                rarity = math.log(1 + (len(self.notes) - self.found_in[word] + 0.5)
                                  / (self.found_in[word] + 0.5))  # fmt: skip
                length = 0.25 + 0.75 * self.lengths[number] / self.mean
                score += rarity * count[word] * 2.2 / (count[word] + 1.2 * length)
            if score:
                scores.append((-score, self.notes[number]["note_id"], number))
        return [self.notes[number] for *_, number in sorted(scores)[:limit]]


def compare_designs(notes: list[dict], limit: int = 10) -> list[dict]:
    """For each client: average results of a shared index filtered afterwards, and of its own."""
    shared = KeywordIndex(notes)
    rows = []
    for client in sorted({n["client_id"] for n in notes}):
        own = KeywordIndex([n for n in notes if n["client_id"] == client])
        filtered = [
            sum(n["client_id"] == client for n in shared.search(query, limit)) for query in QUERIES
        ]
        separate = [len(own.search(query, limit)) for query in QUERIES]
        rows.append(
            {
                "client": client,
                "shared_then_filtered": sum(filtered) / len(QUERIES),
                "fewest": min(filtered),
                "own_index": sum(separate) / len(QUERIES),
            }
        )
    return rows
