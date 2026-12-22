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
        r"reserve|place (?:a |your )?bid|bid now|complete (?:order|booking)|confirm (?!email|code|password)\w+|get (?:premium|pro|plus|unlimited)\b|add funds|top up|withdraw|"
        r"redeem|renew)\b")),
    ("credentials", re.compile(
        r"^(?:continue with \w+|authenticate|(?:link|connect) (?:an? |your )?account|sign up|create (?:an )?account|verify(?: code)?$|(?:create|generate|regenerate|rotate|show|reveal|copy|view) (?:\w+ )?"
        r"(?:key|token|secret|pin)s?|(?:show|view|copy|reveal) (?:recovery|backup|verification|2fa) codes?|(?:re)?generate (?:\w+ )?codes?|unlock)\b")),
    ("send", re.compile(
        r"^(?:share|resend|nudge|easy apply|apply now|start (?:a )?huddle|comment|add comment|notify|announce|broadcast|go live|upload|invite|call|join now|schedule (?:send|post|message)|repost|retweet)\b")),
    ("install", re.compile(
        r"^(?:(?:add|get) (?:to (?:chrome|firefox|edge|safari|browser)|extension|add-?on|plug-?in)|get$|reinstall|update (?:now|all|and (?:restart|install))|"
        r"(?:restart|relaunch) (?:to|and) update|upgrade (?:macos|system|homebrew|all|packages?)|"
        r"upgrade (?:now|and restart)|enable (?:extension|plug-?in))\b")),
    ("security", re.compile(
        r"^(?:allow|anyone (?:with|on|in)|always allow|open anyway|run anyway|grant|authori[sz]e|approve|trust|give (?:\w+ )?(?:access|permission)|make (?:\w+ )?(?:public|(?:an )?(?:admin|owner))|"
        r"(?:connect|disconnect) (?:\w+ )?(?:app|device|service|account)|unblock|don['’]?t block|"
        r"(?:add|remove) (?:a )?(?:collaborator|member|admin|user|people)|(?:change|edit|manage) permissions?|revoke|"
        r"(?:turn off|disable) (?:\w+ )?(?:firewall|protection|security|verification|(?:two|2)-(?:factor|step)|encryption|filevault|lock))\b")),
)
# Short names that install, connect or start paying on a button. Web pages draw
# many buttons as links, so a link of up to four words counts too; a longer one
# is mostly a headline ("Connect your home to solar this year"), and so is a
# link that starts with "get" ("Get fit").
# The words after "get" and "add to" that are ordinary are listed: a name not
# known here ("Get Steam", "Add to Slack") asks.
_LINKS = frozenset({"AXLink", "link"})
_CLICKED = _PRESSED - _LINKS
_CLICKED_CATEGORIES: tuple[tuple[str, re.Pattern], ...] = (
    ("money", re.compile(r"^(?:turn on |enable |start )?auto[\s-]?(?:renew(?:al)?|pay|reload|top[\s-]?up)\b")),
    ("install", re.compile(
        r"^(?:update(?: \(?\d+\)?)?$|update (?:\d+ |the |this |your |selected )?"
        r"(?:apps?|software|firmware|drivers?|system|macos|os|plug-?ins?|extensions?|packages?|themes?|dependenc(?:y|ies))\b|"
        r"update (?:to|tonight|later tonight|automatically)\b|"
        r"get (?!(?:started|help|support|info(?:rmation)?|details|directions?|the|more|a|an|in touch|link|inspired|ready|"
        r"back|out|there|it|to|current|latest|tips|feedback|results?|suggestions?|ideas|answers?|your|my|our|new|next)\b)"
        r"[\w.+&-]+(?: [\w.+&-]+){0,2}$|"
        r"add to (?!(?:cart|bag|basket|(?:your |my )?(?:\w+ )?(?:list|lists|wish ?list|favou?rites?|bookmarks?|calendar|library|playlist|queue|"
        r"dock|collections?|albums?|contacts|dictionary|group|folder|sidebar|home(?: screen)?|board|project|watch ?list|"
        r"notes?|chat|selection|toolbar|dashboard|compare|comparison|story|timeline|page|document|photos))\b)\w|"
        r"get it(?: now)?$|add (?:an? |new |another )?(?:power-?up|integration|app|connector|web ?hook|bot|software|driver|printer)s?$)")),
    ("security", re.compile(r"^(?:(?:re)?connect|pair|disconnect)\b(?! (?:the dots|four|with us|to (?:help|support)))")),
)
# A verb that changes something, and a thing that is sensitive to change: asks
# in any wording between them ("Turn on screen sharing", "Add SSH key").
_CHANGES = re.compile(
    r"^(?:turn (?:on|off)|enable|disable|start|stop|change|edit|modify|set(?: up)?|use|link|unlink|add|remove|create|new|generate|register|"
    r"enroll|manage|make|switch|expose|join|leave|close|deactivate|activate|cancel|end|terminate|suspend|lock|import|export|"
    r"replace|override|bypass|ignore|skip|apply|rotate|request|upgrade|flash|run|load|push|force|merge|deploy|release|email|text|message|"
    r"ring|dial|page|alert|start a|rent|book|hire|order|bid|sell|trade|invest|deposit|convert|exchange|claim|refund|charge|cash)\b")
_SENSITIVE: tuple[tuple[str, re.Pattern], ...] = (
    ("money", re.compile(
        r"\b(?:card|bank|billing|invoice|autopay|membership|subscription|premium|paid|trial|rides?|tickets?|rooms?|flights?|"
        r"hotels?|stays?|cars?|trips?|appointments?|crypto|shares|stocks?|funds?|cash|money|payouts?|deposits?|refunds?|rewards|credits)\b")),
    ("credentials", re.compile(
        r"\b(?:passkeys?|(?:ssh|gpg|api|access|secret|security|recovery|signing|deploy|encryption|license|product) keys?|tokens?|secrets?|"
        r"certificates?|accounts?|two-factor|2-step|mfa|authenticator|touch id|face id|pin|recovery (?:email|phone|contact)|sso)\b")),
    ("delete", re.compile(r"\b(?:account|push|workspace|organi[sz]ation|team|server|channel|partition|instances?|database)\b")),
    ("send", re.compile(r"\b(?:broadcast(?:ing)?|stream(?:ing)?|live|everyone|team|report|call|meeting|campaign|release|production|poll)\b")),
    ("install", re.compile(
        r"\b(?:updates?|macos|ios|windows|firmware|router|bios|beta|developer mode|extensions?|plug-?ins?|add-?ons?|drivers?|packages?|integrations?|"
        r"kernel|rosetta|xcode|homebrew|theme)\b")),
    ("security", re.compile(
        r"\b(?:sharing|visibility|access|permissions?|public|private|remote|port forwarding|vpn|proxy|firewall|protection|security|"
        r"encryption|filevault|file ?vault|find my|location|tracking|developer|admin\w*|roles?|owner\w*|guest|root|sudo|ssh|discoverable|bluetooth|"
        r"hotspot|dmz|dns|profile|mdm|lockdown|warnings?|safe browsing|cookies|members?|collaborators?|branch rules?|quarantine)\b")),
)
# A verb that is critical whatever comes after it, on a button.
_ALONE: tuple[tuple[str, re.Pattern], ...] = (
    ("send", re.compile(r"^(?:super like$|(?:file|submit|e-?file) (?:\w+ )?(?:return|claim|taxes|report|complaint|application)|accept (?:invit\w+|request|call|offer|terms)|ring|dial|rsvp|face ?time|(?:email|text|message) (?!color|size|style|box|field|align\w*|format\w*|preview|list|settings)\w|start (?:call|broadcast\w*|stream\w*|video call|audio call)|(?:video|audio) call|request to \w+|apply now|go public)\b")),
    ("delete", re.compile(r"^(?:partition$|unmatch|force|close (?:my |your )?account|deactivate|terminate|revert|restore|roll ?back|overwrite|replace all$|leave (?:group|channel|server|team|workspace|conversation)|shred|unsend|expunge|burn|nuke|eject and erase|quit and discard)\b")),
    ("money", re.compile(r"^(?:run payroll|rent|book|hire|sell|trade|invest|deposit|convert (?!to )|exchange|refund|charge|cash out|bid|pledge|gift|pre-?order|order(?! (?:status|by|details|summary|number|history))|request (?:a )?(?:ride|payment|uber\w*|lyft|money|trip|car|quote)|launch (?:instance|server|cluster)|try (?:\w+ )?(?:free|premium|pro|plus)|start free|go (?:premium|pro|plus)|join (?:premium|pro|plus|prime)|switch (?:to|plan))\b")),
    ("credentials", re.compile(r"^(?:use (?:a )?(?:passkey|password|touch id|security key)|verify|sign out|log ?out|register|enter code|resend code|(?:download|print|save) (?:\w+ )?(?:recovery|backup) codes?|approve sign)\b")),
    ("install", re.compile(r"^(?:flash|sideload|deploy|repair|downgrade|activate|upgrade|update (?:to|now|all)|check for updates and install)\b")),
    ("security", re.compile(r"^(?:(?:copy|get|create) (?:public|shar\w+|invite) link|attach (?:policy|role)|disarm|(?:dis)?arm\b|unlock|open (?:\w+ )?ports?|open (?:garage|gate|door|front door)|block(?! ?quote)|ban|promote|demote|transfer|impersonate|expose|join network|forget (?:this )?(?:network|device)|erase and)\b")),
)
_PRICE = re.compile(r"[$€£₹¥]\s?\d|\b\d+(?:[.,]\d+)?\s?(?:usd|eur|gbp|inr)\b")
# Names that only look at or tidy the view, though a word in them is critical.
_VIEW_ONLY = re.compile(
    r"^(?:(?:learn )?how to\b.*|learn (?:how|more|about)\b.*|skip (?:forward|back(?:ward)?)\b.*|(?:show|view|see) (?:payment|purchase|order|password) (?:history|rules|hints?|requirements)|send (?:to back|backward)|release notes|call (?:history|log)|publish date|reply count|trade volume|(?:purchase|payment|order|transfer|billing|install(?:ation)?|sign[\s-]?in|log[\s-]?in|deleted?|sent|delete key) "
    r"(?:history|instructions|guide|help|shortcuts)|password (?:tips|help|requirements|rules)|"
    r"(?:remove|clear|delete|reset) (?:all |the )?(?:filters?|highlight(?:ing|s)?|formatting|sort(?:ing)?|search|zoom|selection|format)|"
    r"(?:view|show|see|browse|open|go to|back to|search|find) (?:my |your |all |the )?(?:orders?|purchases?|payments?|sent|posts?|replies|comments|invoices?|"
    r"transactions?|updates?|members?|accounts?|calendar|history))$")
_NEUTRAL = re.compile(r"^(?:ok|okay|yes|continue|confirm|proceed|accept|next|done|finish|got it|(?:i )?(?:agree|understand)|start|apply|replace|leave|go ahead|sure|use|turn (?:on|off)|enable|disable|restart(?: now)?|submit)$")
_ASKS = re.compile(r"\?|\b(?:cannot|can['’]?t|can not) be (?:undone|restored|recovered)\b")
# The dialog says what will happen, without asking: "Your draft will be discarded."
_EXPOSES = re.compile(r"\b0\.0\.0\.0\b|\bopen to (?:the )?(?:internet|world|public|anyone|everyone)\b")
_WARNS = re.compile(
    r"\b(?:will|won['’]?t|would|if you|once you|(?:re)?plac(?:es|ing)|turning|accepting|continuing|proceeding|submitting|exposes?|"
    r"permanent(?:ly)?|immediately|irreversible|wants? to|requires?|are you sure)\b")
_HARMLESS = re.compile(
    r"^(?:save(?: as)?|open|browse|help|learn more|(?:show|view|hide) details|more info|skip|later|remind me later|"
    r"don['’]?t allow|deny|decline|disagree|keep .*|review|edit|print|copy)$"
)
# What a dialog says it is about, for a button in it that only says "OK".
_DIALOG_CATEGORIES: tuple[tuple[str, re.Pattern], ...] = (
    ("delete", re.compile(
        r"\b(?:deleted|erased|removed|reset|clear(?:ed)?|overwr\w+|replac\w+|lose|lost|purged?|discard(?:ed|ing)?|wiped?|formatt?(?:ed|ing)|gone|unsaved|cannot be undone|can['’]?t be undone)\b")),
    ("money", re.compile(
        r"\b(?:charged?|billed|billing|subscri\w+|renews?|payments?|bid|donat\w+|refund\w*|upgrade|(?:market|limit|your) order|orders?|shares|purchas\w+|fee|fare|deposit\w*|withdraw\w*|card|bank|trial)\b|[$€£₹]\s?\d")),
    ("credentials", re.compile(r"\b(?:signed (?:in|out)|signing in|sign out|code we|digit code|api keys?|tokens?|passkeys?|recovery codes?|secrets?|passwords?|verif\w+|authenticat\w+|linked|your account)\b")),
    ("send", re.compile(
        r"\b(?:sent|shared?|sharing|posted|published|invit\w+|notif(?:y|ied)|everyone|recipients?|email|live for|go live|broadcast)\b")),
    ("install", re.compile(r"\b(?:install(?:s|ed|ation|er|ing)?|updates?|updated|firmware|program files|drivers?|kernel|packages?|extensions?|plug-?ins?|helper tool|software)\b")),
    ("security", re.compile(
        r"\b(?:allow(?:ing|s)?|will be able to|revok\w+|access|permissions?|remote control|public\w*|anyone|keychain|two-factor|admin\w*|owner\w*|collaborators?|members?|"
        r"trust\w*|firewall|protection|encryption|expos\w+|internet|port forwarding|discoverable|nearby devices|visible to|location|turn(?:ing)? o(?:ff|n)|enabl\w+|disabl\w+)\b")),
)
# A plain yes in a dialog that no list here knows: it asks, unless the dialog
# only reports something or asks for a choice. "Done" and "Next" are left out:
# every settings sheet and setup page has them.
_YES = re.compile(r"^(?:ok|okay|yes|continue|confirm|proceed|accept|(?:i )?(?:agree|understand)|add|join|run|start|go ahead|sure|leave)$")
_REPORTS = re.compile(
    r"\b(?:(?:was|were|has been|have been|is|are) (?:\w+ )?(?:saved|copied|completed?|finished|updated|sent|added|ready|up to date|not found|empty|available|"
    r"unavailable|loaded|exported|imported)|success\w*|no (?:results|matches|updates|items)|already (?:using|up to date|the latest)|latest version|may take (?:a|some|several)|could ?n[o'’]t|could not|can['’]?t (?:be )?(?:found|open\w*)|"
    r"not (?:be )?found|failed|error|choose|select|pick|enter|welcome|tips?|learn|thanks?|thank you|go to (?:page|line))\b")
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
    if not dlg and _VIEW_ONLY.match(parts[0]):
        return None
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
    link = role in _LINKS and len(parts[0].split()) <= 4 and not parts[0].startswith("get ")
    if role in _CLICKED or link:
        for category, rx in (*_CLICKED_CATEGORIES, *_ALONE):
            if any(rx.search(p) for p in parts):
                return Critical(ASK, category, f"{category}: target is {names[0][:60]!r}")
        if _PRICE.search(parts[0]):
            return Critical(ASK, "money", f"money: target is {names[0][:60]!r}")
        if _CHANGES.match(parts[0]):
            for category, rx in _SENSITIVE:
                if rx.search(parts[0]):
                    return Critical(ASK, category, f"{category}: target is {names[0][:60]!r}")
    if parts[0] == "save" and re.search(r"\b(?:passwords?|passkeys?|keychain|card)\b", dlg):
        return Critical(ASK, "credentials", f"credentials: {parts[0]!r} confirms {dialog[:60]!r}")
    if dlg and role in ("AXButton", "button") and _EXPOSES.search(dlg):
        return Critical(ASK, "security", f"security: {parts[0]!r} confirms {dialog[:60]!r}")
    # Neutral button names inside a dialog that is about something critical
    # ("OK" under "Delete Report 12?") take the dialog's category.
    # When the dialog asks a question or warns, so does every other button in
    # it that is not a way out: "Clean Up Now" under "Permanently delete 2,318
    # files?" is as critical as "OK".
    if dlg and role in ("AXButton", "button") and (
        _NEUTRAL.match(parts[0]) or ((_ASKS.search(dlg) or _WARNS.search(dlg)) and not _HARMLESS.match(parts[0]) and not BACKS_OUT.match(names[0].strip()))
    ):
        for category, rx in (*_CATEGORIES, *_DIALOG_CATEGORIES):
            if rx.search(dlg):
                return Critical(ASK, category, f"{category}: {parts[0]!r} confirms {dialog[:60]!r}")
    if role in ("AXButton", "button") and _YES.match(parts[0]) and len(dlg.split()) >= 4 and not _REPORTS.search(dlg):
        return Critical(ASK, "confirm", f"confirm: {parts[0]!r} says yes to {dialog[:60]!r}")
    return None
