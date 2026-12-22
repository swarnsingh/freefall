"""What each line sent to the client really did, as far as anyone can tell.

A line goes out, and then one of three things is true:

- finished: the client reported that it ran;
- cancelled: the client reported that nothing of it was posted;
- unknown: it went out and no answer settles it (a stop, a lost connection, a
  timeout, or an action that failed after part of it was posted).

A stop never turns "unknown" into "cancelled", and nothing here is ever called
undone. A report that arrives after the stop settles the entry. Entries name
the verb and the command id only: no typed text, names or addresses.
"""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass

FINISHED, CANCELLED, UNKNOWN = "finished", "cancelled", "unknown"
SETTLED = frozenset({FINISHED, CANCELLED, UNKNOWN})
SENT = "sent"
KEEP = 200

# The error of a line whose outcome nobody can tell. Never retried.
OUTCOME_UNKNOWN = "outcome_unknown"
CANNOT_TELL = "I can't tell if the last step went through, so I did not try it again. Please check it."


@dataclass
class Effect:
    cmd_id: str
    verb: str
    state: str = SENT
    how: str = ""


class EffectLog:
    def __init__(self, record=None):
        self._entries: OrderedDict[str, Effect] = OrderedDict()
        self._record = record  # called with each settled Effect (telemetry)

    def sent(self, cmd_id: str, verb: str) -> None:
        self._entries[cmd_id] = Effect(cmd_id, verb)
        while len(self._entries) > KEEP:
            self._entries.popitem(last=False)

    def settle(self, cmd_id, state, how="") -> bool:
        """Record an outcome. Only a pending or unknown entry can change, so a
        late or repeated report never rewrites what is already known."""
        e = self._entries.get(cmd_id) if isinstance(cmd_id, str) else None
        if e is None or state not in SETTLED or e.state in (FINISHED, CANCELLED) or e.state == state:
            return False
        e.state = state
        e.how = how[:40] if isinstance(how, str) and how.isprintable() else ""
        if self._record is not None:
            self._record(e)
        return True

    def report(self, result) -> None:
        """Settle from one `computer.command.results` entry or one entry of a
        nack's `effects`."""
        if not isinstance(result, dict):
            return
        observed = result.get("observed")
        observed = observed if isinstance(observed, dict) else {}
        state = result.get("effect") or observed.get("effect")
        if state not in SETTLED:
            if "ok" not in result:
                return
            # A client from before effects were reported: an error means it
            # refused or failed, and it does not say which.
            state = FINISHED if result["ok"] is True else UNKNOWN
        self.settle(result.get("cmd_id"), state, observed.get("via") or result.get("via") or "")

    def stop(self) -> list[Effect]:
        """The user stopped: what is still pending is unknown from here on,
        until the client says otherwise. Returns those entries."""
        pending = [e for e in self._entries.values() if e.state == SENT]
        for e in pending:
            self.settle(e.cmd_id, UNKNOWN, "stopped before an answer")
        return pending

    def state(self, cmd_id: str) -> str | None:
        e = self._entries.get(cmd_id)
        return e.state if e else None

    def recent(self, n: int = 20) -> list[dict]:
        return [dict(cmd_id=e.cmd_id, verb=e.verb, effect=e.state, how=e.how) for e in list(self._entries.values())[-n:]]


def unknown_reply(reply) -> bool:
    """No answer at all, or a failure after something was already posted."""
    if not reply:
        return True
    observed = reply.get("observed")
    return reply.get("ok") is not True and isinstance(observed, dict) and observed.get("effect") == UNKNOWN
