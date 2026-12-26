"""Portable steps from an acknowledged task. Never serialize a raw command or AX value."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from ..commands import MUTATING, Command, command_element, element_dialog, element_name, parse_line, quote
from ..brain.verify import slot_name, valid_expect
from ..decide.local import readings
from ..elements import ACTIONABLE, ElementTable
from ..redact import redact
from ..safety.gate import SENSITIVE_FIELD, SafetyGate, fast_name_ok

MAX_STEPS = 40
SLOT_ROLES = ("AXTextArea", "AXTextField")
MAX_SLOT_CHARS = 2000
# The text a request supplies: "make a note saying buy milk", or a quoted string.
_QUOTED = re.compile(r"[\"“]([^\"”]{1,2000})[\"”]")
_SAYING = re.compile(r"\b(?:saying|that says|which says|with the text|reading|that reads)\s+(.{1,2000})$", re.I | re.S)


class RoutineError(ValueError):
    """A routine this build cannot replay, naming the entry and the reason.

    A ValueError, as before, so a caller that already refuses one still does;
    the message says which routine and which part of it.
    """


def _public_line(value: Any, limit: int) -> bool:
    return (
        isinstance(value, str)
        and 0 < len(value) <= limit
        and bool(value.strip())
        and value.isprintable()
        and redact(value) == value
    )


def _search_field(el: dict) -> bool:
    # Unknown focus, a dialog, or a credential-like alias rules out recording
    # the whole task, including its request. Check again against the live field.
    return SafetyGate.fast_field(el) and (el["role"] == "AXSearchField" or "search" in element_name(el).casefold())


def _word(request: str, index: int | None) -> str:
    words = request.split()
    if type(index) is not int or not 1 <= index <= len(words):
        raise ValueError("invalid routine word")
    word = words[index - 1]
    if len(word) > 40 or not word.isalpha() or not fast_name_ok(word):
        raise ValueError("not a plain search term")
    return word


def _valid_goal(request: str, target: str) -> bool:
    return (
        _public_line(request, 512)
        and _public_line(target, 256)
        and not any(SENSITIVE_FIELD.search(r) for r in readings(request))
    )


def supplied_text(request: str) -> str | None:
    """The text the request itself supplies for a typed step: a quoted string,
    or what follows "saying", "that says" or "with the text"."""
    m = _QUOTED.search(request) or _SAYING.search(request)
    text = m.group(1).strip() if m else ""
    return text if text and len(text) <= MAX_SLOT_CHARS else None


def template(request: str, text: str, slot: str) -> str:
    """The request with the supplied text replaced by `[slot]`, so a saved
    routine never holds what the user typed."""
    i = request.casefold().find(text.casefold())
    return request if i < 0 else f"{request[:i]}[{slot}]{request[i + len(text):]}"


@dataclass(frozen=True)
class Step:
    action: str
    role: str = ""
    label: str = ""
    word: int | None = None
    slot: str | None = None  # a typed step whose text comes from the request at replay
    expect: dict | None = None  # one result check from brain/verify.py

    def payload(self) -> dict:
        if self.action == "plan" and not self.role:
            return {"action": "plan"}
        result: dict[str, Any] = dict(action=self.action, role=self.role, label=self.label)
        if self.word is not None:
            result["word"] = self.word
        if self.slot is not None:
            result["slot"] = self.slot
        if self.expect is not None:
            result["expect"] = self.expect
        return result

    @classmethod
    def read(cls, data: dict, request: str, where: str = "routine step") -> Step:
        if data == {"action": "plan"}:
            return cls("plan")
        if not isinstance(data, dict):
            raise RoutineError(f"{where}: expected an object, not {type(data).__name__}")
        action, role, label = data.get("action"), data.get("role"), data.get("label")
        if action not in ("press", "focus", "type", "plan"):
            raise RoutineError(f"{where}: unknown action {action!r}; a step is press, focus, type or plan")
        if not isinstance(role, str) or role not in ACTIONABLE:
            raise RoutineError(f"{where}: role {role!r} is not one a routine can replay")
        if not _public_line(label, 200):
            raise RoutineError(f"{where}: the label must be 1-200 printable characters with nothing secret in it")
        slot, expect = data.get("slot"), data.get("expect")
        if slot is not None:
            if action != "type" or role not in SLOT_ROLES or not slot_name(slot):
                raise RoutineError(f"{where}: a slot belongs to a type step in a text area or text field")
            if "word" in data:
                raise RoutineError(f"{where}: a step has a slot or a word, not both")
        if expect is not None and not valid_expect(expect, slot):
            raise RoutineError(f"{where}: the expectation is not one a routine can check")
        step = cls(action, role, label, data.get("word"), slot, expect)
        if action == "type" and slot is not None:
            pass  # the text is filled in from the request at replay and gated then
        elif action == "type":
            if not _search_field({"role": role, "title": label}):
                raise RoutineError(f"{where}: {label!r} is not a search field, so a typed word cannot be replayed")
            try:
                _word(request, step.word)
            except ValueError as exc:
                raise RoutineError(f"{where}: {exc}") from None
        elif "word" in data:
            raise RoutineError(f"{where}: only a type step carries a word")
        if data != step.payload():
            extra = sorted(set(data) - set(step.payload()))
            detail = (
                f"unexpected field {', '.join(map(repr, extra))}" if extra else "the step does not say what it does"
            )
            raise RoutineError(f"{where}: {detail}")
        return step

    def resolve(self, table: ElementTable, request: str, slots: dict[str, str] | None = None) -> Command | None:
        """Rebuild an element command for exactly one enabled target in this frame.
        `slots`: the text for a slot step, taken from the current request."""
        if self.action == "plan" or table.truncated:
            return None
        if self.slot is not None and not (slots or {}).get(self.slot):
            return None  # no text for the slot: the planner takes over
        matches = [
            (n, el) for n, el in table.elements.items() if el["role"] == self.role and element_name(el) == self.label
        ]
        if len(matches) != 1:
            return None
        n, el = matches[0]
        if el.get("enabled") is False or element_dialog(el):
            return None
        line = f"{self.action} #{n}"
        if self.action == "type" and self.slot is not None:
            if el["role"] not in SLOT_ROLES or "secure" in str(el["role"]).lower():
                return None
            line += " " + quote(slots[self.slot])
        elif self.action == "type":
            if not _search_field(el):
                return None
            line += " " + quote(_word(request, self.word))
        cmd = parse_line(line, width=table.width, height=table.height, elements=table)
        return cmd if isinstance(cmd, Command) else None


@dataclass(frozen=True)
class Routine:
    request: str
    target: str
    steps: tuple[Step, ...]
    version: int = 1  # 2 when a step carries a slot or an expectation

    def payload(self) -> dict:
        out = dict(request=self.request, target=self.target, steps=[step.payload() for step in self.steps])
        if self.version != 1:
            out["version"] = self.version
        return out

    @classmethod
    def read(cls, data: dict, where: str = "routine") -> Routine:
        if not isinstance(data, dict) or not {"request", "target", "steps"} <= set(data) <= {"request", "target", "steps", "version"}:
            raise RoutineError(f"{where}: a plan holds exactly request, target and steps (and an optional version)")
        request, target, steps = data["request"], data["target"], data["steps"]
        version = data.get("version", 1)
        if version not in (1, 2) or type(version) is not int:
            raise RoutineError(f"{where}: version {version!r} is not one this build reads (1 or 2)")
        if not _public_line(request, 512):
            raise RoutineError(f"{where}: the request must be 1-512 printable characters with nothing secret in it")
        if any(SENSITIVE_FIELD.search(r) for r in readings(request)):
            raise RoutineError(f"{where}: the request reads like it holds a secret, so it is never saved")
        if not _public_line(target, 256):
            raise RoutineError(f"{where}: the target must be 1-256 printable characters with nothing secret in it")
        if not isinstance(steps, list) or not 1 <= len(steps) <= MAX_STEPS:
            raise RoutineError(f"{where}: a plan needs 1-{MAX_STEPS} steps")
        read = tuple(Step.read(step, request, where=f"{where} step {k}") for k, step in enumerate(steps, 1))
        for step in read:
            if step.slot is not None and f"[{step.slot}]" not in request:
                raise RoutineError(f"{where}: the request does not name its slot [{step.slot}]")
        return cls(request, target, read, version)


@dataclass
class Recording:
    request: str
    target: str
    steps: list[Step] = field(default_factory=list)
    eligible: bool = True
    # slot name -> the text the request supplied. Memory only: never serialised.
    slots: dict[str, str] = field(default_factory=dict, repr=False)

    def _slot_step(self, cmd: Command, el: dict | None, expect: dict | None) -> bool:
        """Record typing into a text area as a slot step, when the typed text is
        exactly what the request supplied. False: not recordable (the task is
        then not saved)."""
        text = cmd.args.get("text")
        supplied = supplied_text(self.request)
        if (
            not el or el.get("role") not in SLOT_ROLES or not element_name(el) or element_dialog(el)
            or not isinstance(text, str) or supplied is None or text.strip().casefold() != supplied.casefold()
            or redact(text) != text or any(SENSITIVE_FIELD.search(r) for r in readings(text))
            or "body" in self.slots
        ):
            return False
        self.slots["body"] = supplied
        self.steps.append(Step("type", el["role"], element_name(el), None, "body", expect if valid_expect(expect, "body") else None))
        return True

    def acknowledge(self, cmd: Command, hit: dict | None = None, expect: dict | None = None) -> None:
        if not self.eligible or cmd.verb not in MUTATING:
            return
        if cmd.asks:
            self.eligible = False  # a replay has no model to say "ask first" again
            return
        el0 = (hit or command_element(cmd)) if cmd.verb == "el_type" else None
        if el0 and el0.get("role") in SLOT_ROLES and not _search_field(el0):
            # Typing into a text area or an ordinary field: only text the
            # request itself supplied can be a slot.
            if not self._slot_step(cmd, el0, expect):
                self.eligible = False
            return
        if len(self.steps) >= MAX_STEPS or cmd.verb == "type" or "dictation_id" in cmd.args:
            self.eligible = False  # do not save a partial task or typing into unknown focus
            return
        el = command_element(cmd)
        action = cmd.verb.removeprefix("el_") if el else "plan"
        if hit is not None:
            el = hit
        if cmd.verb == "click" and cmd.args["button"] == "left" and cmd.args["count"] == 1:
            el, action = hit, "press"
        word = None
        if cmd.verb == "el_type":
            # Refer to a word the user supplied. Never copy the model's typed text.
            try:
                if not el or not _search_field(el):
                    self.eligible = False
                    return
                word = self.request.split().index(cmd.args["text"]) + 1
                _word(self.request, word)
            except ValueError:
                self.eligible = False
                return
        if not el or el["role"] not in ACTIONABLE or not element_name(el) or element_dialog(el):
            self.steps.append(Step("plan"))  # never reuse bare coordinates or key sequences
        else:
            keep = expect if valid_expect(expect) else None
            self.steps.append(Step(action, el["role"], element_name(el), word, None, keep))

    def candidate(self, status: str) -> Routine | None:
        if status != "done" or not self.eligible or not self.steps or not _valid_goal(self.request, self.target):
            return None
        if not all(_public_line(s.label, 200) for s in self.steps if s.role):
            return None
        request = self.request
        for name, text in self.slots.items():
            request = template(request, text, name)
        if any(text and text.casefold() in request.casefold() for text in self.slots.values()):
            return None  # the supplied text is still in the request: never save it
        version = 2 if any(s.slot or s.expect for s in self.steps) else 1
        if not _valid_goal(request, self.target):
            return None
        return Routine(request, self.target, tuple(self.steps), version)
