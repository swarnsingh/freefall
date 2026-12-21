"""A single-use approval for one exact target.

When the user answers an app's own question by name ("Don't Save"), that
answer approves that one button, once. It is not a switch the gate keeps on:
a second step, a retry, a replayed skill or a different button asks again.

An approval is bound to the target's role, name and dialog (and the app when
known), expires after TTL_S, is consumed by the first matching check, and is
dropped when the task changes.
"""

from __future__ import annotations

import hashlib
import time

from ..commands import element_dialog, element_name

TTL_S = 60.0


def fingerprint(el: dict | None, app: str = "") -> str | None:
    """A stable id for what the action lands on, or None when there is no
    named target to bind to."""
    if not isinstance(el, dict):
        return None
    name = element_name(el)
    if not name:
        return None
    raw = "\x1f".join([str(el.get("role") or ""), name.casefold(), element_dialog(el).casefold(), app.casefold()])
    return hashlib.sha256(raw.encode()).hexdigest()


class Approvals:
    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._grants: dict[str, tuple[float, int | None]] = {}

    def grant(self, el: dict | None, app: str = "", task_id: int | None = None) -> bool:
        fp = fingerprint(el, app)
        if fp is None:
            return False
        self._grants[fp] = (self._clock() + TTL_S, task_id)
        return True

    def take(self, el: dict | None, app: str = "", task_id: int | None = None) -> bool:
        """True once for a granted target; the approval is spent either way
        it matches. A different target, an expired grant or another task
        never matches."""
        fp = fingerprint(el, app)
        if fp is None or fp not in self._grants:
            return False
        until, owner = self._grants.pop(fp)
        return self._clock() <= until and (owner is None or task_id is None or owner == task_id)

    def clear(self) -> None:
        self._grants.clear()
