"""When to offer to save a skill, and when a saved skill stops being used (T11).

Brain side only: counts and decisions, in memory, per session. Nothing here is
written to disk or sent anywhere; the app decides what to store. The user's own
words are never kept, only a short key of the request.
"""

from __future__ import annotations

import re

OFFER_AFTER = 2  # successes of the same request before it asks
DISABLE_AFTER = 2  # failures in a row before a skill is no longer used


def key(request: str) -> str:
    """A request as a comparison key: case, spacing and trailing punctuation do not matter."""
    return re.sub(r"\s+", " ", request.casefold()).strip(" .!?")[:200]


class Offers:
    """Offer to save after the second success of the same request, once, and never
    after a no. A request that came from an MCP client or a model-added task is
    never offered: only what the user did themselves."""

    def __init__(self) -> None:
        self.successes: dict[str, int] = {}
        self.declined: set[str] = set()
        self.offered: set[str] = set()

    def record_success(self, request: str, *, user: bool) -> bool:
        """Count one success; True when this is the moment to offer."""
        if not user:
            return False
        k = key(request)
        self.successes[k] = self.successes.get(k, 0) + 1
        if self.successes[k] < OFFER_AFTER or k in self.declined or k in self.offered:
            return False
        self.offered.add(k)
        return True

    def decline(self, request: str) -> None:
        self.declined.add(key(request))

    def saved(self, request: str) -> None:
        """It was saved (or the skill already exists): no more offers for it."""
        self.offered.add(key(request))


class Health:
    """Two failures in a row switch a skill off until the user turns it back on."""

    def __init__(self) -> None:
        self.fails: dict[str, int] = {}
        self.off: set[str] = set()

    def record(self, name: str, ok: bool) -> None:
        if ok:
            self.fails[name] = 0
            return
        self.fails[name] = self.fails.get(name, 0) + 1
        if self.fails[name] >= DISABLE_AFTER:
            self.off.add(name)

    def disabled(self, name: str) -> bool:
        return name in self.off

    def enable(self, name: str) -> None:
        self.off.discard(name)
        self.fails[name] = 0

    def usable(self, skills: dict) -> dict:
        return {n: r for n, r in skills.items() if n not in self.off}
