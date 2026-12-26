"""Match a spoken or typed request to a saved skill, without a model.

A saved skill (tasks/routines.py) holds the request it was recorded from, as a
template (`make a new note saying [body]`). A new request matches it only when
ALL of these hold, so a near miss runs the planner instead of the wrong skill:

  * the same first action word (after filler such as "please" or "can you");
  * the same negation and constraint words (not, except, only, instead, without);
  * at least 3 shared content words, and the shared words are at least 2/3 of
    each side;
  * a Dice score above the runner-up by at least MARGIN;
  * the same target app.

Two skills that cannot be told apart is a Tie: nothing runs on its own. The text
a request supplies for a slot (`saying buy milk`) is taken out before matching,
so it never counts as shared words.

Written fresh for Freefall: no code or word lists from other projects.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from ..tasks.routines import Routine, supplied_text

MARGIN = 0.08
MIN_SHARED = 3
SHARE = 2 / 3

FILLER = {"please", "can", "could", "would", "you", "just", "hey", "kindly", "now", "will", "to", "me", "i", "want", "need", "like", "go", "ahead"}
STOP = FILLER | {"a", "an", "the", "of", "in", "on", "at", "for", "and", "then", "with", "it", "this", "that", "my", "is", "up", "new"}
CONSTRAINT = {"not", "except", "only", "instead", "without", "dont", "never", "no", "cannot", "cant"}
_WORD = re.compile(r"[a-z0-9]+")
_SLOT = re.compile(r"\[[a-z0-9_]+\]")


def _stem(word: str) -> str:
    for suffix in ("ing", "ed", "es", "s"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            return word[: -len(suffix)]
    return word


def _words(text: str) -> list[str]:
    return [_stem(w) for w in _WORD.findall(text.casefold().replace("'", "").replace("’", ""))]


@dataclass(frozen=True)
class Reading:
    verb: str
    terms: frozenset[str]
    constraints: frozenset[str]


def read(text: str) -> Reading:
    """The first action word, the content words and the constraint words of a
    request, with any slot placeholder or supplied text taken out."""
    supplied = supplied_text(text)
    if supplied:
        text = text.replace(supplied, " ")
    text = _SLOT.sub(" ", text)
    words = _words(text)
    constraints = frozenset(w for w in words if w in {_stem(c) for c in CONSTRAINT} or w in CONSTRAINT)
    core = [w for w in words if w not in {_stem(f) for f in FILLER} and w not in FILLER]
    verb = core[0] if core else ""
    terms = frozenset(w for w in core if w not in {_stem(s) for s in STOP} and w not in STOP and w not in constraints)
    return Reading(verb, terms, constraints)


def dice(a: frozenset[str], b: frozenset[str]) -> float:
    return 2 * len(a & b) / (len(a) + len(b)) if a and b else 0.0


@dataclass(frozen=True)
class Match:
    name: str
    routine: Routine
    score: float


@dataclass(frozen=True)
class Tie:
    names: tuple[str, ...]


def match(skills: dict[str, Routine], request: str, app: str | None) -> Match | Tie | None:
    """The one skill this request clearly means, a Tie when two are as good, or
    None."""
    if not app:
        return None
    asked = read(request)
    if not asked.verb or len(asked.terms) < MIN_SHARED:
        return None
    scored: list[tuple[float, str, Routine]] = []
    for name, routine in skills.items():
        if routine.target.casefold() != app.casefold():
            continue
        saved = read(routine.request)
        if saved.verb != asked.verb or saved.constraints != asked.constraints:
            continue
        shared = asked.terms & saved.terms
        if len(shared) < MIN_SHARED or len(shared) / len(asked.terms) < SHARE or len(shared) / len(saved.terms) < SHARE:
            continue
        scored.append((dice(asked.terms, saved.terms), name, routine))
    if not scored:
        return None
    scored.sort(key=lambda s: (-s[0], s[1]))
    best = scored[0]
    if len(scored) > 1 and best[0] - scored[1][0] < MARGIN:
        close = tuple(n for s, n, _ in scored if best[0] - s < MARGIN)
        return Tie(close)
    return Match(best[1], best[2], best[0])
