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

from ..decide.local import BACKS_OUT, normalize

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
# Words that are critical on a button and ordinary anywhere else (a "Comment"
# field, a "Trust" heading): only for a control that is pressed, and only at the
# start of its name.
_PRESSED = frozenset({"AXButton", "AXMenuItem", "AXMenuButton", "AXLink", "button", "link", "menuitem"})
_BUTTON_CATEGORIES: tuple[tuple[str, re.Pattern], ...] = (
    ("delete", re.compile(r"^(?:reset|empty|purge|drop|destroy|clear (?:all|history|data|cache|browsing data|everything)|wipe|format$|format (?:disk|drive|volume)|factory reset)\b")),
    ("money", re.compile(
        r"^(?:subscribe|tip|start (?:\w+ )?(?:subscription|membership|trial|plan)|donate|upgrade(?: plan| now| to \w+)?$|book(?: now)?$|"
        r"reserve|place (?:a |your )?bid|bid now|complete (?:order|booking)|confirm (?:order|booking)|add funds|top up|withdraw|"
        r"redeem|renew)\b")),
    ("credentials", re.compile(
        r"^(?:continue with \w+|authenticate|(?:link|connect) (?:an? |your )?account|sign up|create (?:an )?account|verify(?: code)?$|(?:create|generate|regenerate|rotate|show|reveal|copy|view) (?:\w+ )?"
        r"(?:key|token|secret|pin)s?|(?:show|view|copy|reveal) (?:recovery|backup|verification|2fa) codes?|(?:re)?generate (?:\w+ )?codes?|unlock)\b")),
    ("send", re.compile(
        r"^(?:share|comment|add comment|notify|announce|broadcast|go live|upload|invite|call|join now|schedule (?:send|post|message)|repost|retweet)\b")),
    ("install", re.compile(
        r"^(?:(?:add|get) (?:to (?:chrome|firefox|edge|safari|browser)|extension|add-?on|plug-?in)|get$|reinstall|update (?:now|all|and (?:restart|install))|"
        r"(?:restart|relaunch) (?:to|and) update|upgrade (?:macos|system|homebrew|all|packages?)|"
        r"upgrade (?:now|and restart)|enable (?:extension|plug-?in))\b")),
    ("security", re.compile(
        r"^(?:allow|always allow|open anyway|run anyway|grant|authori[sz]e|approve|trust|give (?:\w+ )?(?:access|permission)|make (?:\w+ )?(?:public|(?:an )?(?:admin|owner))|"
        r"(?:connect|disconnect) (?:\w+ )?(?:app|device|service|account)|unblock|don['’]?t block|"
        r"(?:add|remove) (?:a )?(?:collaborator|member|admin|user|people)|(?:change|edit|manage) permissions?|revoke|"
        r"(?:turn off|disable) (?:\w+ )?(?:firewall|protection|security|verification|two-factor|encryption|filevault|lock))\b")),
)
_NEUTRAL = re.compile(r"^(?:ok|okay|yes|continue|confirm|proceed|accept|next|done|finish|got it|(?:i )?agree)$")
_ASKS = re.compile(r"\?|\b(?:cannot|can['’]?t|can not) be (?:undone|restored|recovered)\b")
_HARMLESS = re.compile(
    r"^(?:save(?: as)?|open|browse|help|learn more|(?:show|view|hide) details|more info|skip|later|remind me later|"
    r"don['’]?t allow|deny|decline|disagree|keep .*|review|edit|print|copy)$"
)
# What a dialog says it is about, for a button in it that only says "OK".
_DIALOG_CATEGORIES: tuple[tuple[str, re.Pattern], ...] = (
    ("delete", re.compile(
        r"\b(?:deleted|erased|removed|reset|clear(?:ed)?|overwr\w+|replac\w+|lose|lost|cannot be undone|can['’]?t be undone)\b")),
    ("money", re.compile(
        r"\b(?:charged?|billed|billing|subscri\w+|renews?|payments?|bid|donat\w+|refund\w*|upgrade)\b|[$€£₹]\s?\d")),
    ("credentials", re.compile(r"\b(?:signed (?:in|out)|sign out|api keys?|tokens?|passkeys?|recovery codes?|secrets?)\b")),
    ("send", re.compile(
        r"\b(?:sent|shared?|sharing|posted|published|invit\w+|notif(?:y|ied)|everyone|recipients?|email|live for|go live|broadcast)\b")),
    ("install", re.compile(r"\b(?:installed|updates?|extensions?|plug-?ins?|helper tool|software)\b")),
    ("security", re.compile(
        r"\b(?:allow(?:ing|s)?|will be able to|revok\w+|access|permissions?|remote control|public\w*|anyone|keychain|two-factor|admin\w*|owner\w*|collaborators?|members?|"
        r"trust\w*|firewall|protection|encryption|turn(?:ing)? off|disabl\w+)\b")),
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
    if role in _PRESSED:
        for category, rx in _BUTTON_CATEGORIES:
            if any(rx.search(p) for p in parts):
                return Critical(ASK, category, f"{category}: target is {names[0][:60]!r}")
    # Neutral button names inside a dialog that is about something critical
    # ("OK" under "Delete Report 12?") take the dialog's category.
    # When the dialog asks a question or warns, so does every other button in
    # it that is not a way out: "Clean Up Now" under "Permanently delete 2,318
    # files?" is as critical as "OK".
    if dlg and role in ("AXButton", "button") and (
        _NEUTRAL.match(parts[0]) or (_ASKS.search(dlg) and not _HARMLESS.match(parts[0]) and not BACKS_OUT.match(names[0].strip()))
    ):
        for category, rx in (*_CATEGORIES, *_DIALOG_CATEGORIES):
            if rx.search(dlg):
                return Critical(ASK, category, f"{category}: {parts[0]!r} confirms {dialog[:60]!r}")
    return None
