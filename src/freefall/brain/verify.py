"""Did the last step do what it was meant to? A check that needs no model.

`diff(before, after, acted)` describes what a step changed as one *expectation*
from a closed set; `check(expect, before, after, slots)` later tells whether a
fresh table shows it. A pure function of two element tables: no I/O, no clock.

Expectations (one key each):
  {"appears": {"role": "AXTextArea", "label": "Body"}}   something new showed up
  {"disappears": {"role": "AXButton", "label": "Save"}}  something went away
  {"focused_value_contains": "slot:body"}                typed text reached the field
  {"window_count_delta": 1}                              windows opened or closed
  {"none": True}                                         nothing safe to assert

Answers are "ok", "mismatch" or "unknown". "unknown" is never "ok": a table
that was cut short cannot prove something is missing, and a step that was
already satisfied before it ran proves nothing. Callers treat "unknown" as
"attempted, result unknown" and read the screen before retrying.

Slot text (what the user typed) is only compared, never stored or logged here.
"""

from __future__ import annotations

import re
from collections import Counter

from ..commands import element_name
from ..elements import LAYERS, ElementTable

OK, MISMATCH, UNKNOWN = "ok", "mismatch", "unknown"
NONE = {"none": True}
FIELD_ROLES = ("AXTextArea", "AXTextField", "AXSearchField", "AXComboBox")
SECURE_ROLES = ("AXSecureTextField",)
CUT_VALUE = 100  # the client sends at most 120 characters of a value, spaces then collapse
WINDOW_ROLE = "AXWindow"


def _norm(s: str) -> str:
    return " ".join(s.split()).casefold()


def _key(el: dict) -> tuple[str, str] | None:
    """(role, name) for an element worth tracking; None for AX noise (no role,
    or nothing to call it by)."""
    role = el.get("role")
    name = element_name(el)
    if not role or not name:
        return None
    return str(role), _norm(name)


def _count(table: ElementTable) -> Counter:
    c: Counter = Counter()
    for el in table.elements.values():
        k = _key(el)
        if k:
            c[k] += 1
    return c


def _incomplete(table: ElementTable) -> bool:
    """True when the table may be missing elements: capped, or the read failed."""
    return table.truncated or bool(table.scan)


def _windows(table: ElementTable) -> int:
    return sum(1 for el in table.elements.values() if el.get("role") == WINDOW_ROLE)


def _spec(role: str, label: str) -> dict:
    return {"role": role, "label": label} if label else {"role": role}


def diff(before: ElementTable, after: ElementTable, acted: dict | None = None) -> dict:
    """What this step changed, as one expectation. `acted` is the element the
    step pressed or typed into (its row from the table), when known."""
    b, a = _count(before), _count(after)
    new = [k for k in a if a[k] > b[k]]
    gone = [k for k in b if b[k] > a[k]]
    complete = not (_incomplete(before) or _incomplete(after))
    # A new text field is the most useful thing to assert: it is what a
    # "new note" or "new document" step is for.
    for role, name in new:
        if role in FIELD_ROLES:
            return {"appears": _spec(role, name)}
    # Anything new inside an open menu, sheet, dialog or popover.
    layered = {_key(el) for el in after.elements.values() if el.get("layer") in LAYERS}
    for k in new:
        if k in layered:
            return {"appears": _spec(*k)}
    if complete and acted and (ak := _key(acted)) and ak in gone:
        return {"disappears": _spec(*ak)}
    if complete and _windows(after) != _windows(before):
        return {"window_count_delta": _windows(after) - _windows(before)}
    if len(new) == 1:
        return {"appears": _spec(*new[0])}
    return dict(NONE)


def _find(table: ElementTable, spec: dict) -> int:
    """How many elements match {"role", "label"?}; label compares ignoring case
    and spacing."""
    role, label = spec.get("role"), spec.get("label")
    if not isinstance(role, str):
        return -1
    want = _norm(label) if isinstance(label, str) and label else ""
    n = 0
    for el in table.elements.values():
        if el.get("role") != role:
            continue
        if want and _norm(element_name(el)) != want:
            continue
        n += 1
    return n


def _focused_value(table: ElementTable) -> tuple[str | None, str | None]:
    """(role, value) of the focused element, or (None, None) when the table
    does not say which element has focus."""
    for el in table.elements.values():
        if el.get("focused") is True:
            v = el.get("value")
            return str(el.get("role")), v if isinstance(v, str) else ""
    return None, None


def check(
    expect: dict | None,
    before: ElementTable | None,
    after: ElementTable | None,
    slots: dict[str, str] | None = None,
) -> str:
    """"ok", "mismatch" or "unknown" for one expectation."""
    if not isinstance(expect, dict) or len(expect) != 1 or after is None:
        return UNKNOWN
    (kind, arg), = expect.items()
    if kind == "none":
        return UNKNOWN
    partial = _incomplete(after) or (before is not None and _incomplete(before))
    if kind == "appears" and isinstance(arg, dict):
        now = _find(after, arg)
        if now < 0:
            return UNKNOWN
        if before is None:
            return OK if now > 0 else (UNKNOWN if partial else MISMATCH)
        was = _find(before, arg)
        if now > was:
            # A first read that was cut short may just have missed it.
            return UNKNOWN if _incomplete(before) else OK
        if now == 0:
            return UNKNOWN if partial else MISMATCH
        return UNKNOWN  # it was already there: this step proves nothing
    if kind == "disappears" and isinstance(arg, dict):
        if before is None:
            return UNKNOWN
        was, now = _find(before, arg), _find(after, arg)
        if was <= 0 or now < 0:
            return UNKNOWN
        if now < was:
            # A read that was cut short may just not have reached it.
            return UNKNOWN if _incomplete(after) else OK
        return MISMATCH  # still there, which a cut-short table can still prove
    if kind == "focused_value_contains" and isinstance(arg, str) and arg.startswith("slot:"):
        text = (slots or {}).get(arg[5:])
        if not isinstance(text, str) or not text.strip():
            return UNKNOWN
        role, value = _focused_value(after)
        if role is None or role in SECURE_ROLES:
            return UNKNOWN
        if _norm(text) in _norm(value or ""):
            return OK
        # A long value is cut on its way here: the rest of it was not read, so
        # neither the start of the text nor its absence proves anything.
        return UNKNOWN if len(value or "") >= CUT_VALUE else MISMATCH
    if kind == "window_count_delta" and type(arg) is int:
        if before is None or partial:
            return UNKNOWN
        return OK if _windows(after) - _windows(before) == arg else MISMATCH
    return UNKNOWN


def step_result(before: ElementTable | None, after: ElementTable | None, acted: dict | None = None) -> tuple[str, dict]:
    """The planner path's check after one acknowledged action: did the screen
    show any change? Returns (status, expectation). "ok" when a change was
    found; "unknown" when none was (or a table is missing or cut short). The
    planner path has no recorded expectation, so it never reports a mismatch:
    that needs a skill's `expect` (T7)."""
    if before is None or after is None:
        return UNKNOWN, dict(NONE)
    expect = diff(before, after, acted)
    return check(expect, before, after), expect


_SLOT = re.compile(r"[a-z][a-z0-9_]{0,23}")


def slot_name(value: object) -> bool:
    """A slot is a short lowercase name; its text lives only in the request."""
    return isinstance(value, str) and _SLOT.fullmatch(value) is not None


def _spec_ok(spec: object, need_label: bool) -> bool:
    if not isinstance(spec, dict) or not set(spec) <= {"role", "label"}:
        return False
    role, label = spec.get("role"), spec.get("label")
    if not (isinstance(role, str) and role.startswith("AX") and role.isalnum() and len(role) <= 40):
        return False
    if label is None:
        return not need_label
    return isinstance(label, str) and 0 < len(label) <= 200 and label.isprintable() and bool(label.strip())


def valid_expect(expect: object, slot: str | None = None) -> bool:
    """True for one well-formed expectation from the closed set. A saved skill
    only ever carries these, never free text from the screen."""
    if not isinstance(expect, dict) or len(expect) != 1:
        return False
    (kind, arg), = expect.items()
    if kind == "none":
        return arg is True
    if kind == "appears":
        return _spec_ok(arg, need_label=False)
    if kind == "disappears":
        return _spec_ok(arg, need_label=True)
    if kind == "focused_value_contains":
        return slot is not None and arg == f"slot:{slot}"
    if kind == "window_count_delta":
        return type(arg) is int and -5 <= arg <= 5 and arg != 0
    return False
