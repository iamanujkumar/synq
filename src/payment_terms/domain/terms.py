"""Finds payment term lines and resolves them to one answer. Pure rules."""

import re
from dataclasses import dataclass

# [0-9] rather than \d, because \d also accepts digits from other scripts.
TERM_LINE = re.compile(r"Payment terms: net ([1-9][0-9]*) days\.")

ANSWERED = "answered"
INSUFFICIENT = "insufficient_evidence"
CONFLICTING = "conflicting_evidence"


@dataclass(frozen=True)
class VisibleDocument:
    document_id: str
    revision: int
    excerpt: str


@dataclass(frozen=True)
class Citation:
    document_id: str
    revision: int
    line: str


@dataclass(frozen=True)
class Answer:
    status: str
    net_days: int | None
    citations: list[Citation]


def find_terms(excerpt: str) -> list[tuple[str, int]]:
    """Return (exact line, days) for every line that fully matches."""
    found = []
    for line in excerpt.split("\n"):
        line = line.removesuffix("\r")
        if match := TERM_LINE.fullmatch(line):
            found.append((line, int(match.group(1))))
    return found


def resolve(documents: list[VisibleDocument]) -> Answer:
    citations: list[Citation] = []
    values: set[int] = set()
    for document in documents:
        # dict.fromkeys drops a line repeated within the same document.
        for line, days in dict.fromkeys(find_terms(document.excerpt)):
            citations.append(Citation(document.document_id, document.revision, line))
            values.add(days)

    if not values:
        return Answer(INSUFFICIENT, None, [])
    if len(values) > 1:
        return Answer(CONFLICTING, None, citations)
    return Answer(ANSWERED, values.pop(), citations)
