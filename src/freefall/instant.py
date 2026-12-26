"""Instant commands: a small English grammar matched before any model call.

    open <app or folder>       -> open "<name>"
    scroll up|down [N]         -> scroll X Y 0 DY   (N notches of 3 lines, default 3)
    scroll down a [full] page | page down | scroll up 2 pages | half a page
                               -> scroll X Y 0 DY   (a page is 85% of the frame height)
    next tab | previous tab    -> press control+tab | press control+shift+tab
    zoom in | zoom out         -> press cmd+= | press cmd+-   (ctrl on Windows and Linux)
    find | open the find bar | go back | go forward | reload | new tab | undo
    (and Spanish: buscar en esta página, atrás, adelante, recargar, nueva pestaña, deshacer)
                               -> press cmd+f | cmd+[ | cmd+] | cmd+r | cmd+t | cmd+z
                                  (ctrl+f, alt+left, alt+right, ctrl+r, ctrl+t, ctrl+z off macOS)
                                  all but undo only in a known browser (is_browser)
    press <key chord>          -> press <chord>
    click | double click | right click   -> at the pointer
    type <text>                -> type "<text>"
    again | a little more      -> within 15 s of a scroll: the same scroll
                                  (a little more: half of it)
    another page | one more page -> the same scroll again within 15 s, else one page down

A match becomes ordinary command lines. The session runs them through the
safety gate and its mode (dry-run, background, drive) exactly like lines a
model wrote. Anything else, including a phrase that only looks like one of
these ("open the settings and turn on dark mode", "type a reply to Anna"),
returns None and goes to the model as before. No model, network or key is
needed for a match.
"""

from __future__ import annotations

import math
import re
import unicodedata
from dataclasses import dataclass

from .act.keys import parse_combo
from .elements import ElementTable
from .platforms import resolve_platform
from .commands import MAX_TYPE_CHARS, quote
from .commands import MAX_OPEN_CHARS as MAX_LINK_CHARS
from .open_links import instant_link, link_error

REPEAT_WINDOW_S = 15.0
NOTCH_PX = 120  # one scroll notch: 3 lines of 40 px in screenshot space
DEFAULT_NOTCHES = 3
MAX_NOTCHES = 30
MAX_OPEN_CHARS = 60
PAGE_FRACTION = 0.85  # a page: this much of the frame height, so a little context stays
MAX_PAGES = 10

# Words that make a phrase a task for the model rather than an instant command.
_TASKY = re.compile(
    r"\b(and|then|in|into|on|onto|to|with|for|from|at|about|after|before|until|so|that|which|if)\b|[,;:!?]", re.I
)
_ARTICLE = re.compile(r"^(a|an|the|my|some|this|that|new)\b", re.I)
_OPEN_NAME = re.compile(r"^[\w .'&+~/-]+$")

# Well-known websites people name like apps ("open YouTube"). Used only when
# no installed app has the name, so a YouTube or WhatsApp app still wins.
_SITES = {
    "youtube": "https://www.youtube.com",
    "gmail": "https://mail.google.com",
    "google": "https://www.google.com",
    "google drive": "https://drive.google.com",
    "google docs": "https://docs.google.com",
    "google sheets": "https://sheets.google.com",
    "google maps": "https://maps.google.com",
    "github": "https://github.com",
    "linkedin": "https://www.linkedin.com",
    "facebook": "https://www.facebook.com",
    "instagram": "https://www.instagram.com",
    "twitter": "https://x.com",
    "reddit": "https://www.reddit.com",
    "wikipedia": "https://www.wikipedia.org",
    "netflix": "https://www.netflix.com",
    "amazon": "https://www.amazon.com",
    "chatgpt": "https://chatgpt.com",
    "whatsapp": "https://web.whatsapp.com",
    "outlook": "https://outlook.live.com",
    "icloud": "https://www.icloud.com",
}
_SEARCH_URLS = {
    "google": "https://www.google.com/search?q=",
    "youtube": "https://www.youtube.com/results?search_query=",
    "amazon": "https://www.amazon.com/s?k=",
    "wikipedia": "https://en.wikipedia.org/w/index.php?search=",
}
# "search google for X", "search for X on youtube", "google X", "youtube X".
# A plain "search for X" stays with the model: it may mean the app in front.
_SEARCH = re.compile(
    r"^(?:(?:search|look\s+up|find)\s+(?:on\s+)?(?P<site>google|youtube|amazon|wikipedia)\s+(?:for\s+)?(?P<q>.+)"
    r"|(?:search|look\s+up|find)\s+(?:for\s+)?(?P<q2>.+?)\s+(?:on|in)\s+(?P<site2>google|youtube|amazon|wikipedia)"
    r"|(?P<site3>google|youtube)\s+(?P<q3>.+))$",
    re.I,
)
# A second step after the query ("..., then open another tab", "... and tell me
# the price") is the planner's. Unsure is planner too: slower, never wrong.
_VERBS = (
    r"(?:open|close|click|press|select|pick|choose|tell|give|show|read|say|summari[sz]e|compare|find|look|search|google|go|"
    r"play|watch|book|buy|order|add|copy|save|write|type|send|download|share|scroll|check|make|create|put|list)\b"
)
_SECOND_STEP = re.compile(
    rf"\bthen\b|(?:[,;:.!?]\s*(?:and\s+|also\s+)?|\band\s+(?:also\s+)?)(?:please\s+)?{_VERBS}", re.I
)
# Window keys every Mac app shares. Only on macOS; the model handles the rest.
_MAC_WINDOW_KEYS = {
    "minimize": ("cmd", "m"), "minimise": ("cmd", "m"),
    "full screen": ("ctrl", "cmd", "f"), "fullscreen": ("ctrl", "cmd", "f"),
    "new window": ("cmd", "n"), "new document": ("cmd", "n"), "new file": ("cmd", "n"),
    "copy": ("cmd", "c"), "paste": ("cmd", "v"), "select all": ("cmd", "a"),
}
_WINDOW_PHRASE = re.compile(
    r"^(?:(?:open|make|enter|go)\s+(?:a\s+)?)?(?P<what>minimi[sz]e|full\s?screen|new\s+(?:window|document|file)|copy|paste|select\s+all)"
    r"(?:\s+(?:this|the|current|that|it))?(?:\s+(?:window|app|text|page))?(?:\s+mode)?$",
    re.I,
)


def search_link(text: str) -> str | None:
    """The search URL a "search <site> for <query>" request names, or None."""
    from urllib.parse import quote_plus

    m = _SEARCH.match(text.strip())
    if not m:
        return None
    site = (m["site"] or m["site2"] or m["site3"]).lower()
    q = (m["q"] or m["q2"] or m["q3"]).strip()
    if not q or len(q) > 200 or not q.isprintable() or _SECOND_STEP.search(text):
        return None
    return _SEARCH_URLS[site] + quote_plus(q)


_APP_DIRS = ("/Applications", "/System/Applications", "/System/Applications/Utilities", "~/Applications")


def _installed_app(name: str) -> bool:
    """An app bundle with this name (any case) in the usual folders."""
    import os

    want = name.lower() + ".app"
    for d in _APP_DIRS:
        try:
            if any(f.lower() == want for f in os.listdir(os.path.expanduser(d))):
                return True
        except OSError:
            continue
    return False
_POLITE = re.compile(
    r"^(?:(?:please|kindly|just|uh|um|okay|ok)[,\s]+|(?:hey|hi)?\s*free[\s-]?fall[,\s]+"
    r"|(?:can|could|would|will)\s+(?:you|u)\s+(?:please\s+)?)+",
    re.I,
)
# Apps a voice command never quits (the desktop itself, Freefall).
NEVER_QUIT = frozenset({"finder", "freefall", "dock", "loginwindow", "systemuiserver", "windowserver"})

# A site name or a specific tab title needs the screen planner.
_CLOSE_TAB = re.compile(
    r"^(?:the\s+|this\s+|that\s+|current\s+|the\s+current\s+|my\s+)?(?:browser\s+)?tab"
    r"(?:\s+(?:in|of|on)\s+(?:the\s+)?(?P<browser>chrome|google\s+chrome|safari|arc|firefox|edge|brave|browser))?$",
    re.I,
)

# "close it", "close this window": the front window (or tab), never Quit.
_CLOSE_WINDOW = re.compile(r"^(?:(?:the|this|that|current|the\s+current)\s+)?(?:window|it|this|that)$", re.I)
# "quit this app", "close the app": the front app.
_THIS_APP = re.compile(r"^(?:(?:the|this|that|current|the\s+current)\s+)?(?:app|application|program)$|^it$", re.I)
# Hinglish / Hindi: "Notes band karo", "Notes बंद करो", "band karo Notes".
_HINDI_CLOSE = re.compile(
    r"^(?:(?P<a>.+?)\s+(?:ko\s+)?(?:bandh?|बंद)\s+(?:karo|kar\s+do|kardo|करो|कर\s+दो)"
    r"|(?:bandh?|बंद)\s+(?:karo|kar\s+do|kardo|करो|कर\s+दो)\s+(?P<b>.+))$",
    re.I,
)

# What people say for an app whose real name differs.
_APP_ALIASES = {
    "settings": "System Settings",
    "system preferences": "System Settings",
    "chrome": "Google Chrome",
    "edge": "Microsoft Edge",
    "brave": "Brave Browser",
}


def app_name(name: str) -> str:
    name = " ".join(name.casefold().split()).removesuffix(".app")
    return _APP_ALIASES.get(name, name).casefold()


_FILLER_WORDS = ("for me", "now", "quickly", "please")


def _drop_filler(request: str) -> str:
    """Trailing filler and question marks, with string ops (no regex backtracking)."""
    out = request.rstrip(" \t.!?")
    while True:
        low = out.lower()
        for w in _FILLER_WORDS:
            head = low[: -len(w)]
            if low.endswith(w) and head[-1:] in (" ", ","):
                out = out[: len(head)].rstrip(" \t,")
                break
        else:
            return out if out != request.rstrip(" \t.!") else request


# For trailing words (also app, folder and key below), match only the last
# separator and strip the rest. On a miss, \s+ retries at every space in a run.
_PLEASE_SUFFIX = re.compile(r"\splease[.!]*$", re.I)
_SCROLL = re.compile(
    r"^scroll\s+(up|down)(?:\s+(?:by\s+)?(\d{1,3})(?:\s+(?:times|notches|steps|lines))?|\s+(a\s+(?:little\s+)?bit|a\s+little|a\s+lot|more))?$",
    re.I,
)
_NUM = {"a": 1, "one": 1, "1": 1, "two": 2, "three": 3, "four": 4, "five": 5}
_PAGE_SCROLL = re.compile(
    r"^(?:scroll|go|move)\s+(up|down)\s+(?:by\s+)?"
    r"(?:(half)\s+(?:a\s+|of\s+a\s+)?|(a|one|two|three|four|five|\d{1,2})\s+(?:full\s+|whole\s+|entire\s+)?)"
    r"(?:page|screen)s?$",
    re.I,
)
_PAGE_KEY = re.compile(r"^page\s+(up|down)$", re.I)
_ANOTHER_PAGE = re.compile(r"^(?:another|one\s+more|next)\s+(?:full\s+)?(?:page|screen)$|^another(?:\s+one)?$", re.I)
_TAB = re.compile(r"^(?:(?:go|switch)\s+to\s+)?(?:the\s+)?(next|previous|prev)\s+tab$", re.I)
_ZOOM = re.compile(r"^zoom\s+(in|out)$", re.I)
_CLICK = re.compile(r"^(?:(double|right)[\s-]+)?click(?:\s+(?:here|there|it|that))?$", re.I)
# Common app shortcuts, English and Spanish, by exact phrasing only: anything
# longer ("find Jev on this page", "go back to the inbox") goes to the model.
# Each is one key chord, so nothing is typed and no text field is involved.
_SHORTCUT_PHRASES = {
    "find": (
        r"find|find\s+(?:on|in)\s+(?:this\s+|the\s+)?page|(?:open|show)\s+(?:the\s+)?find(?:\s+bar)?"
        r"|search\s+(?:on\s+)?(?:this|the)\s+page"
        r"|abr[ea]\s+(?:la\s+)?barra\s+de\s+b[uú]squeda|buscar\s+en\s+(?:la|esta)\s+p[aá]gina"
    ),
    "back": r"(?:go\s+)?back|go\s+back\s+a\s+page|(?:ir\s+)?atr[aá]s|vuelve\s+atr[aá]s|volver(?:\s+atr[aá]s)?|regresar",
    "forward": r"go\s+forward|(?:ir\s+)?adelante|avanzar",  # a bare "forward" could mean an email
    "reload": (
        r"(?:reload|refresh)(?:\s+(?:the|this)\s+page)?"
        r"|(?:recarga|recargar|actualiza|actualizar)(?:\s+(?:la|esta)\s+p[aá]gina)?"
    ),
    "new_tab": r"(?:open\s+)?(?:a\s+)?new\s+tab|(?:abr[ea]\s+)?(?:una\s+)?nueva\s+pesta[nñ]a",
    "undo": r"undo(?:\s+(?:that|it|this))?|deshac(?:er|e)(?:\s+eso)?",
}
_SHORTCUT = re.compile("^(?:" + "|".join(f"(?P<{name}>{rx})" for name, rx in _SHORTCUT_PHRASES.items()) + ")$", re.I)
# These keys mean something else outside a browser: cmd+r is Run in Xcode and
# Reply in Mail, cmd+[ outdents in code editors, cmd+t opens the Fonts panel
# in Mail, cmd+f finds in the source, not on a page. They run locally only
# when the app input goes to is a known browser; anywhere else (or when the
# brain does not know the app) the phrase goes to the model. Undo is global.
BROWSER_ONLY = frozenset({"find", "back", "forward", "reload", "new_tab"})
# Browser app names as the clients report them (macOS localizedName, the
# Windows and Linux target's name), lowercased, without ".exe".
_BROWSER_NAMES = frozenset(
    {
        "chrome",
        "msedge",
        "edge",
        "arc",
        "orion",
        "zen",
        "zen browser",
        "duckduckgo",
        "librewolf",
        "tor browser",
        "mullvad browser",
        "waterfox",
        "floorp",
        "vivaldi",
        "sigmaos",
        "dia",
        "comet",
        "thorium",
        "yandex",
        "whale",
        "naver whale",
        "epiphany",
        "gnome web",
        "konqueror",
    }
)
# Families with channels and editions: "Google Chrome Canary", "Firefox
# Developer Edition", "Safari Technology Preview", "Microsoft Edge Beta".
_BROWSER_FAMILY = re.compile(
    r"^(?:google\s+chrome|chromium|microsoft\s+edge|mozilla\s+firefox|firefox|safari|brave(?:\s+browser)?|opera)"
    r"(?:\s.*)?$"
)


def is_browser(app: str | None) -> bool:
    """True when `app` (a reported or target app name) is a known web browser."""
    if not isinstance(app, str):
        return False
    name = re.sub(r"\.exe$", "", app.strip().lower()).strip()
    return name in _BROWSER_NAMES or bool(_BROWSER_FAMILY.match(name))


def _shortcut_keys(name: str, platform: str | None) -> tuple[str, ...]:
    mac = resolve_platform(platform) == "macos"
    if name == "back":
        return ("cmd", "[") if mac else ("alt", "left")
    if name == "forward":
        return ("cmd", "]") if mac else ("alt", "right")
    key = {"find": "f", "reload": "r", "new_tab": "t", "undo": "z"}[name]
    return ("cmd" if mac else "control", key)


_REPEAT = re.compile(
    r"^(?:(again|once\s+more|one\s+more\s+time|keep\s+going|keep\s+scrolling|scroll\s+more|more)"
    r"|((?:a\s+)?(?:little|tiny|bit|wee)(?:\s+bit)?\s+more))$",
    re.I,
)


class InstantError(ValueError):
    """A matched command that cannot run here; the message is for the user."""


@dataclass(frozen=True)
class Intent:
    kind: str  # open | links | scroll | press | click | type | repeat
    text: str = ""  # open: the name; type: the text
    keys: tuple[str, ...] = ()
    dx: int = 0
    dy: int = 0
    button: str = "left"
    count: int = 1
    scale: float = 1.0  # repeat: 1 = again, 0.5 = a little more
    pages: float = 0.0  # scroll: signed pages (down > 0); plan() turns it into pixels of the frame
    element: tuple[str, int] | None = None  # table id and element number, never a bare ordinal
    expected_app: str = ""  # recheck this shortcut target after the gate, before sending
    # Used to verify that an explicitly requested close changed the screen.
    # The safety gate still asks before the shortcut, even with ordinary
    # confirmations off; the request text is not a gate approval.
    user_close: bool = False
    links: tuple[str, ...] = ()  # links: web addresses to open one after another, each checked


_NAMED_CLICK = re.compile(r"(?:click|tap)\s+(?:on\s+)?(?:the\s+)?(.{1,80}?)(?:\s+button)?", re.I)
_BUTTONS = {"AXButton", "AXMenuButton", "AXPopUpButton"}


def click_label(text: str) -> str | None:
    """A short literal request only. Never drop a second step or a qualifier."""
    if len(text) > 128 or not text.isprintable():
        return None
    request = _drop_filler(_POLITE.sub("", text.strip())).rstrip(" .!?")
    m = _NAMED_CLICK.fullmatch(request)
    if not m:
        return None
    label = (_quoted(m[1]) or m[1]).strip().casefold()
    if not label or _TASKY.search(label) or label in {"here", "there", "it", "that", "this", "button"}:
        return None
    return label


def exact_button(label: str, table: ElementTable) -> int | None:
    """Ambiguity, a hidden layer or a partial table needs visual reasoning."""
    if table.truncated:
        return None
    layered = any(e.get("layer") for e in table.elements.values())
    matches = [
        n
        for n, e in table.elements.items()
        if e["role"] in _BUTTONS
        and (not layered or e.get("layer"))
        and any(e.get(k, "").strip().casefold() == label for k in ("title", "label", "help"))
    ]
    if len(matches) != 1 or table.elements[matches[0]].get("enabled") is False:
        return None
    return matches[0]


def _quoted(s: str) -> str | None:
    s = s.strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in "\"'“":
        return s[1:-1]
    if len(s) >= 2 and s[0] == "“" and s[-1] == "”":
        return s[1:-1]
    return None


_SIDE = {"left": "left", "right": "right", "above": "above", "over": "above", "top": "above", "upper": "above",
         "below": "below", "under": "below", "bottom": "below", "lower": "below", "beneath": "below"}
# "switch to the window left of Safari", "go to the app to the right of Claude",
# "switch to the window above Notes", "switch to the window on the left",
# "go to the left window".
_SPATIAL = re.compile(
    r"^(?:switch|go|jump|move|change)\s+(?:back\s+)?(?:to|over to)\s+(?:the\s+)?"
    r"(?:"
    r"(?:window|app|application)\s+(?:(?:on|to)\s+the\s+)?(?P<side>left|right)(?:\s+(?:side\s+)?of\s+(?P<ref>.{1,40}))?"
    r"|(?:window|app|application)\s+(?P<side2>above|over|below|under|beneath)\s+(?P<ref2>.{1,40})"
    r"|(?P<side3>left|right|top|bottom|upper|lower)\s+(?:window|app|application)"
    r")\s*$",
    re.I,
)


def match(
    text: str,
    *,
    last_scroll: tuple[float, int, int] | None = None,
    now: float | None = None,
    platform: str | None = None,
    app: str | None = None,
    background: bool = False,
    windows=None,
) -> Intent | None:
    """The instant command `text` asks for, or None (send it to the model).

    `windows`: a callable giving the on-screen windows (freefall.windows),
    for "switch to the window left of Safari"; None: those go to the model.

    `last_scroll` is (time, dx, dy) of the last scroll that ran in this
    session; "again" and "a little more" match only within 15 s of it.
    `platform` (session.create; None: the brain's own OS): zoom uses ctrl off macOS.
    `app` is the app input goes to (the target app, else the frontmost app
    the client reports; None: unknown). Find, back, forward, reload and new
    tab match only when it is a known browser (BROWSER_ONLY).
    """
    if not isinstance(text, str) or "\n" in text.strip() or len(text) > MAX_TYPE_CHARS + 16:
        return None
    # Do this before stripping sentence punctuation: a final dot or ! may
    # belong to the address. Keep multi-part requests on the planner path.
    request = _POLITE.sub("", text.strip())
    if please := _PLEASE_SUFFIX.search(request):
        request = request[: please.start()].rstrip().removesuffix(",")
    if not re.match(r"^type\s", request, re.I) and not any(q in request for q in "\"'“”‘«»"):
        request = _drop_filler(request)
    if match_open := re.fullmatch(r"open\s+(.+)", request, re.I):
        rest = match_open[1]
        quoted = _quoted(rest)
        if quoted is not None or not any(c.isspace() for c in rest):
            link = instant_link(quoted or rest)
            # A dictated sentence ends in a full stop: "Open Amazon.com."
            # Retry an unquoted bare name without one trailing period, and
            # keep the result only when it is an https link to a host with a
            # real TLD. Quoted addresses and anything with a path, query or
            # fragment keep the period, which may belong to the address.
            # App names win: "Notes." and "Safari.app." are no host, so they
            # stay app names below. The retry runs before accepting a
            # scheme-like reading ("example.org:8443." reads as a scheme).
            if (
                quoted is None
                and rest.endswith(".")
                and not any(c in rest for c in "/#?")
                and (link is None or not link.startswith("https://"))
            ):
                retry = instant_link(rest[:-1])
                if retry is not None and retry.startswith("https://"):
                    link = retry
            if link:
                return Intent("open", text=link)
    s = request.replace("’", "'").rstrip(" .!").strip()
    if not s:
        return None
    low = s.lower()
    # Split the verb on any whitespace run, not just a literal space: pasted
    # or dictated text may carry a tab or nonbreaking space after the verb
    # ("press\tcmd+t"), which must not send the command to the model (#422).
    verb_match = re.match(r"^(\S+)(?:\s+(.*))?$", s, re.S)
    if verb_match is None:
        return None
    verb = verb_match.group(1).lower()
    rest = (verb_match.group(2) or "").strip()

    # Quoted words are text to act on, never a shortcut ("search 'undo'").
    if not any(q in s for q in "\"'“”‘«»"):
        # Dictation and some keyboards send decomposed accents ("atra" plus a
        # combining acute), which the phrases below never match. Normalise
        # only this copy: the text that gets typed must stay as it was sent.
        m = _SHORTCUT.match(unicodedata.normalize("NFC", low).lstrip("¡¿").strip())
        if m and m.lastgroup:
            if m.lastgroup in BROWSER_ONLY and not is_browser(app):
                # Not here, and not as anything else either: "open the find
                # bar" must not become `open "find bar"`.
                return None
            return Intent("press", keys=_shortcut_keys(m.lastgroup, platform))

    if resolve_platform(platform) == "macos" and not any(q in s for q in "\"'“”‘«»"):
        if (link := search_link(s)) is not None:
            return Intent("open", text=link)
        if w := _WINDOW_PHRASE.match(s):
            key = re.sub(r"\s+", " ", w["what"].lower()).replace("fullscreen", "full screen")
            return Intent("press", keys=_MAC_WINDOW_KEYS[key])
        # "switch to the window left of Safari", "go to the window on the right".
        if not background and windows is not None and (sp := _SPATIAL.match(s)):
            side = _SIDE[(sp["side"] or sp["side2"] or sp["side3"]).lower()]
            ref = sp["ref"] or sp["ref2"]
            if ref is not None:
                ref = re.sub(r"^(?:the|my)\s+", "", ref.strip(), flags=re.I)
                ref = re.sub(r"\s+(?:window|app|application)$", "", ref, flags=re.I).strip()
                if ref.lower() in ("this", "this one", "it", "current", "the current one", "this window", ""):
                    ref = None
            try:
                from . import windows as _w

                found = _w.neighbour(windows(), ref, side)
            except Exception:
                found = None
            return Intent("open", text=found) if found and _OPEN_NAME.match(found) else None
        # "switch to Notes", "go to YouTube": an installed app or a known site
        # only, so "go to the next page" still goes to the model.
        # Background mode never brings an app forward: there a switch is the planner's.
        if not background and (sw := re.match(r"^(?:switch|go|jump)\s+(?:back\s+)?to\s+(.+)$", s, re.I)):
            target = re.sub(r"^(the|my)\s+", "", sw[1], flags=re.I).strip()
            target = re.sub(r"\s(app|application)$", "", target, flags=re.I).strip()
            low_t = target.lower()
            if (link := instant_link(target)) and link.startswith("https://"):
                return Intent("open", text=link)
            full = next((v for k, v in _APP_ALIASES.items() if k.casefold() == low_t), target)
            if _installed_app(full) and _OPEN_NAME.match(full):
                return Intent("open", text=full)
            if site := _SITES.get(low_t):
                return Intent("open", text=site)
            # Anything else ("go to the previous tab") is left to the rules below.

    if verb == "type" and rest:
        q = _quoted(rest)
        if q is not None:
            body = q
        else:
            # Unquoted: literal text only when it does not read like a task
            # ("type a reply to Anna" goes to the model; quote it to type it).
            body = rest
            if _ARTICLE.match(body) or _TASKY.search(body):
                return None
        if not body or len(body) > MAX_TYPE_CHARS or "\n" in body or not body.isprintable():
            return None
        return Intent("type", text=body)

    if ("band" in low or "बंद" in s) and len(s) <= 80 and (hi := _HINDI_CLOSE.fullmatch(s)) and resolve_platform(platform) == "macos":
        verb, rest = "close", (hi["a"] or hi["b"] or "").strip()
        if re.fullmatch(r"(?:ise|isko|yeh|ye|ye\s+wala|यह|इसे|इसको)", rest, re.I):
            rest = "it"

    if verb in ("close", "quit", "exit") and rest and resolve_platform(platform) == "macos":
        if not app or app_name(app) in {"freefall", "loginwindow", "systemuiserver", "windowserver", "dock"}:
            return None
        front = app_name(app)
        if verb == "close" and (tab := _CLOSE_TAB.fullmatch(rest)):
            browser = tab["browser"]
            if not is_browser(app) or (browser and browser.lower() != "browser" and app_name(browser) != front):
                return None
            return Intent("press", keys=("cmd", "w"), expected_app=app, user_close=True)
        # "close it", "close this window": Cmd+W on the front window (a tab in
        # a browser). Never turn a window request into Quit.
        if verb == "close" and (w := _CLOSE_WINDOW.fullmatch(rest)):
            # In a browser Cmd+W closes the tab; the window is Cmd+Shift+W.
            window = is_browser(app) and "window" in w[0].lower()
            keys = ("cmd", "shift", "w") if window else ("cmd", "w")
            return Intent("press", keys=keys, expected_app=app, user_close=True)
        if front in NEVER_QUIT:
            return None
        # "quit it", "close this app": the front app.
        if _THIS_APP.fullmatch(rest):
            return Intent("press", keys=("cmd", "q"), expected_app=app, user_close=True)
        name = re.sub(r"^(the|my)\s+", "", rest, flags=re.I).strip()
        # Anything else about tabs or windows ("close all tabs", "close the
        # Notes window") needs the planner to see the window controls.
        if re.search(r"\b(?:tabs?|windows?|all|everything|it|this|that)\b", name, re.I):
            return None
        name = re.sub(r"\s(app|application)$", "", name, flags=re.I).strip()
        if name and app_name(name) == front and not _TASKY.search(name):
            return Intent("press", keys=("cmd", "q"), expected_app=app, user_close=True)
        return None

    if verb == "open" and rest:
        name = re.sub(r"^(the|my)\s+", "", rest, flags=re.I).strip()
        name = re.sub(r"\s(app|application)$", "", name, flags=re.I).strip()
        name = re.sub(r"\sfolder$", "", name, flags=re.I).strip()
        if (
            not name
            or len(name) > MAX_OPEN_CHARS
            or len(name.split()) > 4
            or not _OPEN_NAME.match(name)
            or _ARTICLE.match(name)
            or _TASKY.search(name)
            or (rest.lower().startswith("the ") and name.lower().endswith(" tab"))
            or name.lower() in {"tab", "window", "it", "this", "that", "up", "a new tab", "new tab"}
            # These refer to an item on the current screen. Treating them as
            # app names turns ambiguity into an instant open_not_found error.
            or (re.search(r"\b(?:result|link|page|item)\b", name, re.I) and not _installed_app(name))
        ):
            return None
        # "open YouTube" means the website when no app has that name.
        if (site := _SITES.get(name.lower())) and not _installed_app(name):
            return Intent("open", text=site)
        return Intent("open", text=name)

    m = _SCROLL.match(low)
    if m:
        sign = 1 if m.group(1) == "down" else -1
        notches = DEFAULT_NOTCHES
        if m.group(2):
            notches = int(m.group(2))
            if not 1 <= notches <= MAX_NOTCHES:
                return None
        elif m.group(3):
            word = m.group(3)
            notches = 8 if "lot" in word else DEFAULT_NOTCHES if word == "more" else 1
        return Intent("scroll", dy=sign * notches * NOTCH_PX)

    m = _PAGE_SCROLL.match(low)
    if m:
        sign = 1 if m.group(1) == "down" else -1
        if m.group(2):
            return Intent("scroll", pages=sign * 0.5)
        n = _NUM.get(m.group(3)) or int(m.group(3))
        if not 1 <= n <= MAX_PAGES:
            return None
        return Intent("scroll", pages=float(sign * n))

    m = _PAGE_KEY.match(low)
    if m:
        return Intent("scroll", pages=1.0 if m.group(1) == "down" else -1.0)

    if _ANOTHER_PAGE.match(low):
        if last_scroll is not None and now is not None:
            t, dx, dy = last_scroll
            if 0 <= now - t <= REPEAT_WINDOW_S and (dx or dy):
                return Intent("repeat", dx=dx, dy=dy)
        if low.startswith("another") and "page" not in low and "screen" not in low:
            return None  # a bare "another" means nothing without a scroll just before
        return Intent("scroll", pages=1.0)

    m = _TAB.match(low)
    if m:
        keys = ("control", "tab") if m.group(1) == "next" else ("control", "shift", "tab")
        return Intent("press", keys=keys)

    m = _ZOOM.match(low)
    if m:
        shortcut = "cmd" if resolve_platform(platform) == "macos" else "control"  # ctrl on Windows and Linux
        return Intent("press", keys=(shortcut, "=") if m.group(1) == "in" else (shortcut, "-"))

    if verb == "press" and rest:
        chord = re.sub(r"^(the\s+)", "", rest, flags=re.I)
        chord = re.sub(r"\s(key|keys)$", "", chord, flags=re.I).strip()
        words = chord.replace("+", " ").split()
        if not words or len(words) > 5:
            return None
        keys = parse_combo("+".join(words))
        if keys is None:
            return None
        return Intent("press", keys=tuple(keys))

    m = _CLICK.match(low)
    if m:
        modifier = m.group(1)
        if modifier == "double":
            return Intent("click", count=2)
        if modifier == "right":
            return Intent("click", button="right")
        return Intent("click")

    m = _REPEAT.match(low)
    if m and last_scroll is not None and now is not None:
        t, dx, dy = last_scroll
        if 0 <= now - t <= REPEAT_WINDOW_S and (dx or dy):
            return Intent("repeat", dx=dx, dy=dy, scale=0.5 if m.group(2) else 1.0)
    return None


def _scaled(v: int, k: float) -> int:
    """`v` times `k`, at least one 40 px line, same direction."""
    if not v:
        return 0
    return int(math.copysign(max(40, round(abs(v) * k)), v))


# "open Safari and search flights to Goa": the first part runs at once as an
# instant command, the rest goes to the planner (session.start_chain).
_SPLIT = re.compile(
    r"^(?P<first>[^,;]{2,60}?)(?:\s*,\s*(?:and\s+)?then\s+|\s*,\s*and\s+|\s+and\s+then\s+|\s+then\s+|\s+and\s+|\s*;\s*)"
    r"(?P<rest>\S.{2,})$",
    re.I | re.S,
)


def split_first(text: str, **kw) -> tuple[Intent, str, str] | None:
    """(intent, first part, rest) when `text` starts with an instant "open
    <app or site>" or keyboard shortcut followed by more to do, else None.
    Only an app that is installed or a real web address: "open the notes
    and reminders app" stays one request."""
    if not isinstance(text, str) or len(text) > 400 or "\n" in text.strip():
        return None
    m = _SPLIT.match(text.strip())
    if not m:
        return None
    first, rest = m["first"].strip(), m["rest"].strip()
    it = match(first, **kw)
    if it is None or it.user_close:
        return None
    if it.kind == "open":
        if not (it.text.startswith("https://") or _installed_app(it.text)):
            return None
    elif it.kind != "press":
        return None
    return it, first, rest


# The steps after the first, one at a time, each only once the one before it is
# proved on screen (session.direct_step). A condition or a limit anywhere in
# what is left ("but do not book anything") needs a reader: the planner's.
_LIMITED = re.compile(
    r"\b(?:if|unless|only|except|without|instead|until|when|while|before|after|once|but|don'?t|do\s+not|never|not)\b", re.I
)
_QUOTED_TYPE = re.compile(
    r"^(?P<first>type\s+(?:\"[^\"]+\"|“[^”]+”))(?:\s*[,;]\s*(?:and\s+)?(?:then\s+)?|\s+and\s+(?:then\s+)?|\s+then\s+)(?P<rest>\S.+)$",
    re.I,
)
# Keys whose result shows on screen. Copy shows nothing, paste and undo depend
# on what came before, and Return, Delete or a chord the user spelled out can
# send or remove something: those stay with the planner, which looks first.
_SHOWN_KEYS = frozenset(
    {("cmd", "n"), ("cmd", "t"), ("cmd", "["), ("cmd", "]"), ("cmd", "r"), ("cmd", "f"), ("cmd", "="), ("cmd", "-"),
     ("control", "tab"), ("control", "shift", "tab")}
)
# After these the app puts the keyboard in a new, empty place to type.
FRESH_FIELD_KEYS = frozenset({("cmd", "n"), ("cmd", "t"), ("cmd", "f")})


def next_step(rest: str, *, can_type: bool = False, **kw) -> tuple[Intent, str, str] | None:
    """(intent, step, what is left) for the next step of a request whose
    earlier steps ran and were seen to work, or None (the planner's).
    can_type: the step before made a new, empty place to type."""
    if not isinstance(rest, str) or not rest.strip() or len(rest) > 400 or "\n" in rest.strip():
        return None
    rest = rest.strip()
    m = _QUOTED_TYPE.match(rest)
    # Limits are looked for outside quoted text, which is only typed.
    if _LIMITED.search(re.sub(r"\"[^\"]*\"|“[^”]*”", " ", rest).replace("’", "'")) or "?" in rest:
        return None
    if m:
        step, left = m["first"], m["rest"].strip()
    elif re.match(r"type\s", rest, re.I):
        step, left = rest, ""
        if _quoted(rest[4:].strip().rstrip(".!")) is None:
            return None  # where unquoted text ends is a guess
    elif it := match(rest, **kw):
        step, left = rest, ""
    elif split := _SPLIT.match(rest):
        step, left = split["first"].strip(), split["rest"].strip()
    else:
        return None
    it = match(step, **kw)
    if it is None or it.user_close:
        return None
    if it.kind == "open":
        ok = it.text.startswith("https://") or _installed_app(it.text)
    elif it.kind == "press":
        ok = tuple(it.keys) in _SHOWN_KEYS
    elif it.kind == "type":
        ok = can_type
    else:
        ok = it.kind == "scroll"
    return (it, step, left) if ok else None


# ------------------------------------------------- several pages in one request
# "search Google for A, then open another tab and search for B": every step
# only opens a web address, so no model has to plan or check it. Anything that
# is not plainly such a step is the planner's, as the rest of the request.
MAX_LINK_STEPS = 6
_NEXT = rf"(?=(?:please\s+)?(?:{_VERBS}|visit\b|in\s+(?:a|another)(?:\s+new)?\s+tab\b))"
_STEP_BREAK = re.compile(
    r"\s*(?:[,;.]\s*)?(?:\band\s+)?\b(?:after\s+that|then)\b,?\s*(?:also\s+)?"
    rf"|\s*[,;.]\s+(?:and\s+)?(?:also\s+)?{_NEXT}"
    rf"|\s+and\s+(?:also\s+)?{_NEXT}",
    re.I,
)
# "life back then", "every now and then": without a comma before it and a step
# after it, "then" may be part of what is searched for. The planner reads it.
_LOOSE_THEN = re.compile(
    rf"(?<![,;.])\s(?:and\s+)?(?:after\s+that|then)\b(?!,?\s*(?:also\s+)?{_NEXT})|\b(?:after\s+that|then)\W*$", re.I
)
_TAB_ONLY = re.compile(r"^(?:open|start|create|use|in)?\s*(?:up\s+)?(?:a|an|another|one\s+more)\s*(?:new\s+|other\s+)?tab$", re.I)
_TAB_PREFIX = re.compile(r"^in\s+(?:a|another)(?:\s+new)?\s+tab[\s,]+", re.I)
_TAB_SUFFIX = re.compile(r"\s+in\s+(?:a|another)(?:\s+new)?\s+tab$", re.I)
_WEB_SEARCH = re.compile(r"^(?:search(?:\s+(?:the\s+web|the\s+internet|online))?\s+for|look\s+up)\s+(?P<q>.+)$", re.I)
_VISIT = re.compile(r"^(?:open|go\s+to|visit)\s+(?P<name>.+)$", re.I)
# Words that point at something on screen, name a browser, or need a reader.
_NOT_A_QUERY = re.compile(
    r"\b(?:it|this|that|these|those|them|here|there|same|above|below|safari|chrome|firefox|edge|brave|browser|tab|tabs|"
    r"window|page|results?|cheapest\s+one|first\s+one)\b",
    re.I,
)


def _step_link(step: str, web: bool) -> str | None:
    """The address one step opens, or None. web: the steps before it already
    went to the browser, so a plain "search for X" means the web."""
    from urllib.parse import quote_plus

    if any(q in step for q in "\"'“”‘’«»"):
        return None
    if link := search_link(step):
        return None if _NOT_A_QUERY.search(step) else link
    if web and (m := _WEB_SEARCH.match(step)):
        q = m["q"].strip()
        if not q or len(q) > 200 or not q.isprintable() or _NOT_A_QUERY.search(q) or _SECOND_STEP.search(q):
            return None
        return _SEARCH_URLS["google"] + quote_plus(q)
    if m := _VISIT.match(step):
        name = m["name"].strip()
        link = _SITES.get(name.lower()) or (None if " " in name else instant_link(name))
        return link if link and link.startswith("https://") and link_error(link) is None else None
    return None


def link_steps(text: str) -> tuple[Intent, str, str] | None:
    """(intent, the part it covers, the rest) when `text` starts with steps
    that only open web pages. The rest is "" when that is all of it. None
    when the first step is anything else, or it is one plain step that
    `match` already knows."""
    if not isinstance(text, str) or len(text) > 600 or "\n" in text.strip():
        return None
    request = _POLITE.sub("", text.strip()).rstrip(" .!")
    if "?" in request or _LOOSE_THEN.search(request):
        return None
    links: list[str] = []
    end, start, web, tabs = 0, 0, False, 0
    breaks = [(m.start(), m.end()) for m in _STEP_BREAK.finditer(request)] + [(len(request), len(request))]
    for stop, following in breaks:
        step = _drop_filler(re.sub(r"^please\s+", "", request[start:stop].strip(), flags=re.I))
        start = following
        if _TAB_ONLY.match(step):
            web, tabs = True, tabs + 1
            if stop == len(request):
                break  # it ends with an empty tab: the planner's
            continue
        inner = _TAB_SUFFIX.sub("", _TAB_PREFIX.sub("", step))
        tabs += inner != step
        link = _step_link(inner, web or inner != step)
        if link is None or len(links) == MAX_LINK_STEPS:
            break
        links.append(link)
        web, end = True, stop
    if not links or (len(links) == 1 and not tabs and end == len(request)):
        return None
    rest = _STEP_BREAK.sub("", request[end:], count=1).strip() if end < len(request) else ""
    return Intent("links", links=tuple(links)), request[:end].strip(), rest


def plan(intent: Intent, width: int, height: int, pointer: tuple[int, int] | None = None) -> list[str]:
    """Command lines for `intent` on a frame of `width` x `height` pixels.

    `pointer` is the user's pointer in that frame's pixels, or None when it
    is unknown or outside the frame. Scrolls land at the pointer when known
    (the pointer then does not jump), else at the frame centre. A click
    needs the pointer.
    """
    if width <= 0 or height <= 0:
        raise InstantError("no screen frame yet")
    if pointer is not None and not (0 <= pointer[0] < width and 0 <= pointer[1] < height):
        pointer = None
    x, y = pointer if pointer is not None else (width // 2, height // 2)
    k = intent.kind
    if k == "scroll":
        dy = intent.dy
        if intent.pages:
            dy = int(math.copysign(max(NOTCH_PX, round(abs(intent.pages) * height * PAGE_FRACTION)), intent.pages))
        return [f"scroll {x} {y} {intent.dx} {dy}"]
    if k == "repeat":
        return [f"scroll {x} {y} {_scaled(intent.dx, intent.scale)} {_scaled(intent.dy, intent.scale)}"]
    if k == "element" and intent.element:
        return [f"press #{intent.element[1]}"]
    if k == "press":
        return ["press " + "+".join(intent.keys)]
    if k == "type":
        return ["type " + quote(intent.text)]
    if k == "open":
        if error := link_error(intent.text):
            raise InstantError(error)
        if len(intent.text) > MAX_LINK_CHARS:
            raise InstantError(f"open address exceeds {MAX_LINK_CHARS} characters")
        return ["open " + quote(intent.text)]
    if k == "click":
        if pointer is None:
            raise InstantError(
                "Point at what to click, then hold the talk keys and say “click”: "
                "the pointer is not over the screen Freefall sees."
            )
        if intent.count == 2:
            return [f"double {x} {y}"]
        return [f"click {x} {y}" + (" right" if intent.button == "right" else "")]
    if k == "links":
        return [line for link in intent.links for line in plan(Intent("open", text=link), width, height)]
    raise InstantError(f"unknown instant command {k!r}")


def pointer_in_frame(gx: float, gy: float, frame, displays: dict) -> tuple[int, int] | None:
    """Global Quartz point -> pixels of `frame`, or None when outside it.

    A cropped frame (target-app capture) carries `region` [x, y, w, h] in
    global points; a whole-display frame maps through its display's origin
    and size from `session.create`.
    """
    if not (isinstance(gx, (int, float)) and isinstance(gy, (int, float)) and math.isfinite(gx) and math.isfinite(gy)):
        return None
    region = frame.meta.get("region")
    if isinstance(region, list) and len(region) == 4 and all(isinstance(v, (int, float)) for v in region):
        ox, oy, w_pt, h_pt = region
    else:
        d = displays.get(frame.meta.get("display"))
        if not d:
            return None
        try:
            ox, oy = float(d["origin"][0]), float(d["origin"][1])
            w_pt, h_pt = float(d["width_pt"]), float(d["height_pt"])
        except (KeyError, IndexError, TypeError, ValueError):
            return None
    if not (w_pt > 0 and h_pt > 0):
        return None
    lx, ly = gx - ox, gy - oy
    if not (0 <= lx < w_pt and 0 <= ly < h_pt):
        return None
    return int(lx * frame.width / w_pt), int(ly * frame.height / h_pt)
