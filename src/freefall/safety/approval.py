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
import json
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


# What the user's yes covers, and the last check before it is used.

PASSWORD = "approval_password"  # the same, because a password field is there
UNBOUND = "approval_unbound"  # the client cannot tie a yes to what is on screen
CHANGED = "approval_changed"  # it is no longer what the user said yes to
BIND_CAPABILITY = "confirm.bind"  # session.create: the client re-reads the target itself


def action_fingerprint(cmd, *, mode: str, target_app: str | None) -> str:
    """The exact action a yes covers: the whole line with its text, the
    element it lands on (role, names, dialog, table and number), the input
    mode and the app the session is limited to. Any difference is another
    action, which was not approved."""
    el = cmd.args.get("element")
    named = None
    if isinstance(el, dict):
        named = [str(el.get("role") or ""), element_name(el), element_dialog(el)]
    args = {k: v for k, v in cmd.args.items() if k not in ("element", "ax_only")}
    raw = json.dumps(
        [cmd.verb, cmd.raw, args, named, mode, target_app or ""], sort_keys=True, ensure_ascii=True, default=str
    )
    return hashlib.sha256(raw.encode()).hexdigest()


class Review:
    """One command's question to the user. It starts closed: only a yes opens
    it, for one fingerprint, until TTL_S, and `take` uses it up."""

    def __init__(self, cmd_id: str, clock=time.monotonic):
        self.cmd_id = cmd_id
        self.confirm_id: str | None = None
        self._clock = clock
        self._fingerprint: str | None = None
        self._until = 0.0

    def approve(self, fingerprint: str, confirm_id: str | None = None) -> None:
        self._fingerprint, self.confirm_id = fingerprint, confirm_id
        self._until = self._clock() + TTL_S

    def take(self, cmd_id: str, fingerprint: str) -> bool:
        approved, self._fingerprint = self._fingerprint, None
        return (
            approved is not None
            and cmd_id == self.cmd_id
            and approved == fingerprint
            and self._clock() <= self._until
        )
