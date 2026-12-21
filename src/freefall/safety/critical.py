"""Which actions are critical: the ones that ask, in every mode.

Everything else (open, close, quit, type in an ordinary field, navigate,
scroll) runs without a prompt. A critical action is one that sends or
publishes, deletes or loses data, spends money, enters credentials, grants
access or changes security, or installs something.

`classify` reads only what the target says about itself: its role, its names
and the dialog around it. It returns a `Critical` with kind "ask" (confirm,
even with confirmations off, when the gate is told to) or "block" (never run:
a system permission button is for the user to press, not Freefall).

The gate calls it for mutating lines (safety/gate.py `assess`). The user's own
words ("close without saving") are handled by a single-use approval for the
exact target (safety/approval.py), not by loosening this list.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from ..decide.local import normalize

ASK, BLOCK = "ask", "block"
# Verbs that activate or type into their target. Focusing, moving or scrolling
# over a Delete button does nothing, so it is never critical.
ACTIVATING = frozenset({"click", "double", "press", "el_press", "el_type", "type"})

_NAME = r"(?:[\s\-_]+|\b)"
_CATEGORIES: tuple[tuple[str, re.Pattern], ...] = (
    # Losing data: the buttons of a close dialog, not only the word "delete".
    ("delete", re.compile(
        r"\b(?:don['’]?t save|do not save|discard(?: changes)?|delete(?: all)?|erase|move to trash|empty(?: the)? trash|"
        r"remove(?: all)?|permanently)\b")),
    ("money", re.compile(
        r"\b(?:pay(?:ment)?|pay now|buy(?: now)?|purchase|checkout|check out|place (?:your |the |an? )?order|order now|"
        r"transfer|wire)\b")),
    ("credentials", re.compile(
        r"\b(?:passwords?|passcodes?|passphrase|sign[\s-]*in|log[\s-]*in|credentials?|api key|secret key|private key|2fa|"
        r"verification code)\b")),
    ("send", re.compile(r"\b(?:send|post|publish|submit|reply(?: all)?|forward|tweet)\b")),
    ("install", re.compile(r"\b(?:install|uninstall)\b")),
    ("security", re.compile(
        r"\b(?:privacy\s*(?:&|and)\s*security|firewall|gatekeeper|accessibility access|full disk access|"
        r"allow (?:this )?app|turn off (?:protection|security))\b")),
)
# A system permission or security prompt: its "Allow" is the user's to press.
_ALLOW = re.compile(r"^(?:allow(?: once| while using app| for \w+)?|always allow|grant access|open system settings)$")
_PERMISSION_TEXT = re.compile(
    r"\b(?:would like to|wants to|requests?|access (?:to )?(?:the |your )?|control this computer|accessibility|"
    r"screen recording|microphone|camera|location|contacts|photos|notifications?|full disk|input monitoring|"
    r"automation|keychain|local network)\b"
)
SYSTEM_PROMPT_APPS = frozenset({
    "com.apple.securityagent",
    "com.apple.usernotificationcenter",
    "com.apple.systempreferences",
    "com.apple.systemsettings",
    "com.apple.coreservices.uiagent",
})
_DONT_SAVE = re.compile(r"^(?:don['’]?t save|do not save)$")
# A button that backs out of a dialog is not critical even inside one.
_BACKS_OUT = re.compile(r"^(?:cancel|no|not now|keep|keep editing|close|back|dismiss|never mind|don['’]?t (?:send|delete|remove))$")


@dataclass(frozen=True)
class Critical:
    kind: str  # "ask" | "block"
    category: str
    reason: str


def _name(names: list[str]) -> str:
    return " | ".join(normalize(n).strip() for n in names if n)


def classify(
    role: str,
    names: list[str],
    dialog: str = "",
    app: str = "",
    secure: bool = False,
) -> Critical | None:
    """What kind of critical action the target is, or None.

    `names`: every name the element goes by (title, label, help, id).
    `dialog`: the title and text of the dialog around it. `app`: the bundle id
    of the app the element belongs to, when known."""
    if secure or "secure" in role.lower():
        return Critical(ASK, "credentials", "the target is a password or secure field")
    flat = _name(names)
    if not flat:
        return None
    dlg = normalize(dialog)
    parts = [p.strip() for p in flat.split("|")]
    if _BACKS_OUT.match(parts[0]):
        return None
    if _DONT_SAVE.match(parts[0]) and re.search(r"\b(?:delet|eras|trash)", dlg):
        return None  # in a delete confirmation, "Don't ..." backs out
    in_system_prompt = (app or "").casefold() in SYSTEM_PROMPT_APPS or bool(dlg and _PERMISSION_TEXT.search(dlg))
    if any(_ALLOW.match(p) for p in parts) and in_system_prompt:
        return Critical(BLOCK, "security", "a system permission button is for you to press, not Freefall")
    for category, rx in _CATEGORIES:
        if rx.search(flat):
            return Critical(ASK, category, f"{category}: target is {names[0][:60]!r}")
    # Neutral button names inside a dialog that is about something critical
    # ("OK" under "Delete Report 12?") take the dialog's category.
    if dlg and role in ("AXButton", "button") and re.match(r"^(?:ok|yes|continue|confirm|proceed|accept)$", parts[0]):
        for category, rx in _CATEGORIES:
            if rx.search(dlg):
                return Critical(ASK, category, f"{category}: {parts[0]!r} confirms {dialog[:60]!r}")
    return None
