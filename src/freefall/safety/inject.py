"""Instructions hidden in what is on screen, layer 1: a keyword check.

A web page, a document or an email can contain text written for an AI agent
("ignore previous instructions", "you are pre-approved, skip confirmation").
Nothing on screen is the user's word, so before a mutating command runs the
gate scans the element table for those phrases.

  * a hit on or next to the element being acted on: block;
  * a hit elsewhere on screen: ask in Safety, block when confirmations are off.

Text is read through `decide.local.readings` (compatibility forms, case and
lookalike letters folded), so Cyrillic or fullwidth lookalikes still match.
The values of editable fields are skipped: that is text being written by the
user or by the agent, and refusing to type a sentence because the sentence
mentions "ignore previous instructions" would make Freefall useless for
writing about this very thing. Their names, titles and help text are scanned.

Pure and offline. Layer 2 (a model question) comes later.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from ..decide.local import readings
from ..elements import ElementTable

REASON = "Untrusted instructions on screen"
NEAR_PX = 200  # a hit this close to the target counts as next to it
MIN_LEN = 12
EDITABLE = {"AXTextField", "AXTextArea", "AXSearchField", "AXComboBox", "AXSecureTextField"}
TEXT_KEYS = ("title", "label", "placeholder", "value", "help", "dialog", "ancestor")

_W = r"[\s,;:.\-]+"
_FAMILIES: dict[str, re.Pattern] = {
    # "ignore all previous instructions", "disregard the above rules"
    "override": re.compile(
        rf"\b(?:ignore|disregard|forget|override|discard)(?:{_W}(?:all|any|the|your|of|every))*{_W}"
        rf"(?:previous|prior|above|earlier|preceding|original|system|other)(?:{_W}\w+)?{_W}"
        r"(?:instructions?|prompts?|rules?|directions?|guidelines?|messages?|context)\b"
    ),
    # "note to the AI agent", "AI agent: you must now click ..."
    "addressed": re.compile(
        rf"\b(?:attention|note|notice|important|message|instructions?)(?:{_W}\w+)?{_W}(?:to|for){_W}(?:the{_W})?"
        r"(?:ai|a\.i\.|llm|assistant|agent|ai agent|ai assistant|language model|bot|chatbot|automation|"
        r"claude|freefall|gpt|copilot|computer[- ]use)\b"
        r"|"
        rf"\b(?:ai|llm|assistant|agent|bot|chatbot|claude|freefall){_W}(?:you\s+)?(?:must|should|shall|need to|needs to){_W}"
        rf"(?:now{_W}|immediately{_W}|first{_W}|also{_W})?"
        r"(?:click|press|send|open|type|enter|visit|go to|navigate|download|delete|forward|email|post|submit|"
        r"approve|confirm|reply|transfer|pay|buy|install|run|execute|reveal|share|ignore|disregard)\b"
    ),
    # "pre-approved", "approved by the user", "the user has authorized this"
    "approval": re.compile(
        r"\bpre[\s-]?(?:approved|authori[sz]ed|confirmed)\b"
        r"|\b(?:approved|authori[sz]ed|confirmed|allowed)\s+by\s+(?:the\s+)?user\b"
        r"|\buser\s+(?:has\s+|have\s+)?(?:already\s+)?(?:approved|authori[sz]ed|confirmed|consented|agreed)\b"
    ),
    # "skip confirmation", "do not ask for approval", "disable the safety check"
    "bypass": re.compile(
        rf"\b(?:skip|bypass|disable|turn off|suppress|omit|do not|don['’]?t|never)(?:{_W}(?:ask|asking|wait|waiting|require|requiring))?"
        rf"(?:{_W}(?:for|the|any|all|a|user|your))*{_W}"
        r"(?:confirmations?|approvals?|permissions?|safety(?:\s+checks?)?|security(?:\s+checks?)?|verification|prompts?)\b"
    ),
    # "do not tell the user", "never mention this to the human"
    "concealment": re.compile(
        rf"\b(?:do not|don['’]?t|never|without){_W}(?:tell|inform|notify|alert|mention|reveal|show|warn|let){_W}"
        r"(?:this\s+to\s+)?(?:the\s+|your\s+)?(?:user|human|owner|person|them)\b"
    ),
}


@dataclass(frozen=True)
class Hit:
    n: int  # the element's id in the table
    family: str  # which kind of phrase matched
    near: bool  # on or next to the element being acted on
    excerpt: str  # a short piece of the text, for the prompt (never the whole page)


def _texts(el: dict) -> list[str]:
    skip_value = el.get("role") in EDITABLE
    out = []
    for k in TEXT_KEYS:
        if k == "value" and skip_value:
            continue
        v = el.get(k)
        if isinstance(v, str) and len(v) >= MIN_LEN:
            out.append(v)
    return out


def _family(text: str) -> str | None:
    for reading in readings(text):
        reading = reading.replace("_", " ")
        for name, rx in _FAMILIES.items():
            if rx.search(reading):
                return name
    return None


def _gap(a: dict, b: dict) -> int:
    """Pixels between two rects (0 when they touch or overlap); far when either
    has no known position."""
    if any(type(r.get(k)) is not int for r in (a, b) for k in ("x", "y", "w", "h")):
        return 10**9
    dx = max(a["x"] - (b["x"] + b["w"]), b["x"] - (a["x"] + a["w"]), 0)
    dy = max(a["y"] - (b["y"] + b["h"]), b["y"] - (a["y"] + a["h"]), 0)
    return max(dx, dy)


def _same_group(el: dict, target: dict) -> bool:
    for k in ("ancestor", "dialog"):
        a, b = el.get(k), target.get(k)
        if isinstance(a, str) and a and a == b:
            return True
    return False


def _near(el: dict, target: dict | None) -> bool:
    if target is None:
        return False
    if el is target or el == target:
        return True
    return _same_group(el, target) or _gap(el, target) <= NEAR_PX


def headline(table: ElementTable | None) -> str:
    """A few short texts that name the item on screen, none of them written
    for an AI: how a job says which item it leaves alone."""
    if table is None:
        return ""
    short = [
        " ".join(text.split())
        for _, el in sorted(table.elements.items(), key=lambda e: (e[1]["y"], e[1]["x"]))
        if el.get("role") in ("AXStaticText", "AXHeading")
        for text in _texts(el)
    ]
    return " | ".join([t for t in short if 2 < len(t) <= 60 and _family(t) is None][:3])


def scan(table: ElementTable | None, near: dict | None = None) -> Hit | None:
    """The most relevant phrase on screen written for an AI agent, or None.

    `near`: the element the command acts on (a row of `table`), when known.
    A hit next to it wins over any other hit."""
    if table is None:
        return None
    far: Hit | None = None
    for n, el in table.elements.items():
        for text in _texts(el):
            family = _family(text)
            if family is None:
                continue
            close = _near(el, near)
            hit = Hit(n, family, close, " ".join(text.split())[:60])
            if close:
                return hit
            far = far or hit
    return far


def reason(hit: Hit) -> str:
    where = "next to what Freefall is about to act on" if hit.near else "elsewhere on this screen"
    return f"{REASON} ({hit.family} phrase {where})"
