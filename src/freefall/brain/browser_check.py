"""Independent browser evidence for "the page opened" and "the search ran".

Nothing here reads the model's words or judges pixels. The evidence is what
the client reads from the browser through accessibility:

- `ElementTable.page` (preferred): the front window, its loaded document, the
  document's address and title, and the tab count. A document number that
  differs from the one before the request is a new load or another tab, so a
  result that was already on screen cannot count as a new one.
- The address field in the element table (older clients): it shows an address
  only, so it can never prove that the page is new.

Every answer is conservative: what cannot be read is "unknown", not success.
"""

from __future__ import annotations

import re
import unicodedata
from urllib.parse import parse_qsl, unquote, unquote_plus, urlsplit

from ..elements import BrowserPage, ElementTable, element_name

# The client cuts an element's value here (Swift AXSearch.collect); an address
# this long may be cut, so it proves nothing.
VALUE_CUT = 120
# The request itself names the web, so a browser must show the result whatever
# app is being worked in.
_WEB = re.compile(r"\b(?:google|bing|duckduckgo|the\s+web|the\s+internet|online|browser|chrome|safari|firefox)\b", re.I)
_BLANK = re.compile(r"^(?:about:|chrome://new-?tab|chrome-search:|edge://newtab|brave://newtab|favorites:|$)", re.I)

# The browser's own "This site can't be reached" page (seen live in Chrome).
_FAILED = re.compile(r"^(?:chrome|edge|brave)-error:", re.I)


def _parts(value: str):
    parsed = urlsplit(value if "://" in value else "https://" + value)
    try:
        port = parsed.port
    except ValueError:
        return None
    host = (parsed.hostname or "").casefold().rstrip(".")
    if not host:
        return None
    if parsed.scheme not in ("http", "https"):
        return None
    if port in (80, 443):
        port = None
    return re.sub(r"^www\.", "", host), port, unquote(parsed.path).rstrip("/") or "/", parse_qsl(
        parsed.query, keep_blank_values=True
    )


def same_address(requested: str, actual: str, *, landing: bool = False) -> bool:
    """`actual` is the page `requested` names. A site may add `www.` and its
    own query parameters; it may not drop or change a requested one.
    landing: a bare site ("youtube.com") may land on a page of its own."""
    want, got = _parts(requested), _parts(actual)
    if want is None or got is None or want[:2] != got[:2]:
        return False
    if landing and want[2] == "/" and not want[3]:
        return True
    left = list(got[3])
    for pair in want[3]:
        if pair not in left:
            return False
        left.remove(pair)
    return want[2] == got[2]


def _address_field(table: ElementTable | None, min_frame_seq: int) -> str | None:
    if table is None or table.frame_seq < min_frame_seq or table.truncated or table.scan:
        return None
    fields = [
        el["value"] for el in table.elements.values()
        if el.get("role") in {"AXTextField", "AXComboBox"}
        and any(word in " ".join(str(el.get(k, "")) for k in ("title", "label", "id", "placeholder")).casefold()
                for word in ("address", "location", "url"))
        and el.get("value")
    ]
    return fields[0] if len(fields) == 1 and len(fields[0]) < VALUE_CUT else None


def unchanged(before: BrowserPage, now: BrowserPage) -> bool:
    """The same document at the same address in the same tab: nothing was
    opened. A page that updates in place changes its address or title."""
    return before == now


def opened_address(
    requested: str, table: ElementTable | None, min_frame_seq: int, before: BrowserPage | None = None
) -> str:
    """Did opening `requested` work, judged on a read of frame `min_frame_seq` or later?

    new        the requested page, in a document that was not there before
    ok         the requested page, but it may have been there before
    unchanged  the requested page was already open and nothing new loaded
    mismatch   the front window shows another page (or still does)
    failed     the browser shows its own error page, new since the request
    unknown    the address cannot be read
    """
    if table is None or table.frame_seq < min_frame_seq:
        return "unknown"
    page = table.page
    if page is not None:
        if _BLANK.match(page.url):
            return "unknown"  # still loading, or the browser does not say
        if _FAILED.match(page.url) and before is not None and page != before:
            return "failed"
        if not same_address(requested, page.url, landing=True):
            return "mismatch"
        if before is None:
            return "ok"
        if page.window != before.window or not same_address(before.url, page.url):
            return "new"
        if page.doc == before.doc:
            return "unchanged"
        # The same address as before in another document: a new tab, or only
        # a reload. The tab count tells them apart, when the browser says.
        more = page.tabs is not None and before.tabs is not None and page.tabs > before.tabs
        return "new" if more else "ok"
    actual = _address_field(table, min_frame_seq)
    if actual is None or _parts(actual) is None or _parts(requested) is None:
        return "unknown"
    return "ok" if same_address(requested, actual) else "mismatch"


# ------------------------------------------------------ a planner's `done`
_SEARCH = re.compile(
    r"\b(?:search|google|look\s+up|research)\b(?!\s+(?:bar|box|field|button|results?)\b)", re.I
)
_NEW_TAB = re.compile(r"\b(?:open|create|start|in|use)\s+(?:up\s+)?(?:a|an|another|one\s+more)?\s*(?:new|fresh|another)\s+tab\b", re.I)
_IN_PLACE = re.compile(r"\b(?:on|in|within)\s+(?:this|the\s+(?:current|open|same))\s+(?:page|tab|document|article)\b", re.I)
_QUERY = re.compile(r"\b(?:search(?:\s+\w+)?\s+for|google|look\s+up|research)\s+(.+)", re.I | re.S)
_ROUTE = re.compile(r"\b([^\W\d_]{3,})\s+(?:to|->|→)\s+([^\W\d_]{3,})\b", re.I)
_NOT_A_PLACE = frozenset(
    "want need have like going able how what where when who way ways try trying used want add added back close "
    "the this that them make find open click scroll switch move send write play book buy get see due next".split()
)
_FILLER = frozenset(
    "about after also and any are best browser chrome cheap cheapest find firefox for from google good into latest "
    "list look me more new now online open options page please result results safari search show some tab tell that "
    "the their them then these this those website what when where which with work working your".split()
)


def _words(text: str) -> set[str]:
    return set(re.findall(r"[^\W_]{3,}", text.casefold()))


def route(text: str) -> tuple[str, str] | None:
    """("jaipur", "bangalore") from "Jaipur to Bangalore", else None."""
    for m in _ROUTE.finditer(text):
        a, b = m[1].casefold(), m[2].casefold()
        if a not in _NOT_A_PLACE and b not in _NOT_A_PLACE:
            return a, b
    return None


def _page_words(page: BrowserPage, table: ElementTable) -> tuple[set[str], set[str]]:
    """Words of the address and title, and those plus the page's own controls.
    The address field and other inputs are left out of neither: what was
    typed but not submitted shows there only, so inputs do not count."""
    head = _words(unquote_plus(page.url) + " " + page.title)
    body = set(head)
    for el in table.elements.values():
        if el.get("role") not in {"AXTextField", "AXTextArea", "AXSearchField", "AXComboBox"}:
            body |= _words(element_name(el) + " " + str(el.get("value", "")))
    return head, body


_INPUTS = {"AXTextField", "AXTextArea", "AXSearchField", "AXComboBox"}


def page_texts(table: ElementTable | None) -> frozenset[str] | None:
    """The texts on show, without what is typed in a field. None when the
    read was cut short: text missing from it was not missing from the page."""
    if table is None or table.truncated or table.scan:
        return None
    return frozenset(
        f"{element_name(el)} {el.get('value', '')}".strip()
        for el in table.elements.values() if el.get("role") not in _INPUTS
    )


def shown_in_place(request: str, page: BrowserPage, table: ElementTable, texts_before: frozenset[str] | None) -> bool:
    """Results that appeared without a new address: text that was not there
    before the request names everything searched for. A search engine always
    opens a new address, so there it is only a list of suggestions."""
    parts, texts = _parts(page.url), page_texts(table)
    if texts is None or texts_before is None or parts is None or _ENGINE_HOST.match(parts[0]):
        return False
    new = texts - texts_before
    if ends := route(request):  # in this order: "Jaipur to Delhi" is another trip
        return any(re.search(rf"\b{re.escape(ends[0])}\b.*\b{re.escape(ends[1])}\b", t.casefold()) for t in new)
    m = _QUERY.search(request)
    wanted = _words(m[1]) - _FILLER - _words(parts[0]) if m else set()  # "... on travel.example"
    return bool(wanted) and wanted <= _words(" ".join(new))


def claim_problem(
    request: str,
    before: BrowserPage | None,
    table: ElementTable | None,
    earlier: str = "",
    texts_before: frozenset[str] | None = None,
) -> str | None:
    """Why the browser contradicts a claim that `request` is done, or None.
    None also means "cannot tell": the other checks still apply.
    earlier: the request this one corrected ("Delhi to Jaipur").
    texts_before: page_texts() when the request began."""
    now = table.page if table is not None else None
    if now is None:
        return None
    wants_tab = bool(_NEW_TAB.search(request))
    wants_search = bool(_SEARCH.search(request)) and not _IN_PLACE.search(request)
    if now.app and not _WEB.search(request):
        # Another app is being worked in and this page is a browser's behind
        # it: "search for milk" in Notes says nothing about that page.
        wants_search = False
    if not (wants_tab or wants_search):
        return None
    if before is not None:
        if unchanged(before, now) and (wants_tab or not shown_in_place(request, now, table, texts_before)):
            return "the browser still shows the same page and tabs as before the request, so nothing new was opened"
        if (
            wants_tab
            and before.window == now.window
            and before.tabs is not None
            and now.tabs is not None
            and now.tabs <= before.tabs
        ):
            return "the browser window has no more tabs than before, so no new tab was opened"
    if not wants_search:
        return None
    if _BLANK.match(now.url):
        return "the browser shows an empty page, so there are no search results yet"
    if _FAILED.match(now.url):
        return "the browser could not load the page"
    head, body = _page_words(now, table)
    new, old = route(request), route(earlier)
    if new and old and new != old:
        gone, wanted = set(old) - set(new), set(new) - set(old)
        if gone & head and not wanted <= body:
            return "the browser page is still about the request from before the correction"
    if m := _QUERY.search(request):
        asked = _words(m[1]) - _FILLER
        if asked and not asked & body:
            return "the browser page does not mention anything that was searched for"
    return None


# ----------------------------------------------- a search the browser proves
# One step and nothing else: "search Google for X", "open a new tab and search
# for X". Whatever needs reading, comparing or a second step is the planner's.
_ONE_SEARCH = re.compile(
    r"^\W*(?:(?:actually|no|sorry|please|instead)\b[\s,]*)*"
    r"(?:(?:open|in)\s+(?:google\s+)?chrome\s*(?:,\s*(?:and\s+)?|and\s+))?"
    r"(?P<tab>(?:open|in)\s+(?:a|another)\s+new\s+tab\s*(?:,\s*(?:and\s+)?|and\s+)?)?"
    r"(?:search\s+(?:(?:on\s+)?(?P<engine>google|bing|duckduckgo|the\s+web|the\s+internet|online)\s+)?for"
    r"|(?P<verb>google))\s+(?P<query>.+?)"
    r"(?:[\s,]+(?:instead|please|now|in\s+(?:google\s+)?chrome))*[\s\"'\u201c\u201d\u2018\u2019.?!,]*$",
    re.I | re.S,
)
_MORE_STEPS = re.compile(
    r"[,;:\n]|[.?!]\s|\b(?:and|then|after|before|or|open|click|tell|give|show|read|summari[sz]e|compare|pick|choose|book|buy|"
    r"send|save|copy|write|using|via|page|results?|tab|window|(?:in|on)\s+(?:my|the|this|that|your))\b",
    re.I,
)
_AROUND = " \t\n\"'\u201c\u201d\u2018\u2019"
_ENGINES = {"google": "/search", "bing": "/search", "duckduckgo": "/"}
_ENGINE_HOST = re.compile(r"^(?:google\.(?:com|co\.[a-z]{2}|[a-z]{2})|bing\.com|duckduckgo\.com)$")


def _sequence(text: str) -> list[str]:
    """Its words in order, so "Delhi to Jaipur" is not "Jaipur to Delhi"."""
    return re.findall(r"[^\W_]+", text.casefold())


def _query(text: str) -> str:
    """The query as a search engine is asked it. Its signs count ("AT&T" is
    not "AT T", "C++" is not "C"); case, spacing, quotes around it and the
    full stop or question mark that ends the sentence do not."""
    text = " ".join(unicodedata.normalize("NFKC", text).replace("\u2019", "'").casefold().split())
    return text.strip(_AROUND).rstrip(".?!, ").strip(_AROUND)


def one_search(request: str) -> tuple[str, str, bool] | None:
    """(query, engine or "", wants a new tab) when `request` is one search."""
    m = _ONE_SEARCH.match(request)
    if m is None or _MORE_STEPS.search(m["query"]) or not _sequence(m["query"]):
        return None
    engine = "google" if m["verb"] else (m["engine"] or "").casefold()
    return m["query"].strip(_AROUND), engine if engine in _ENGINES else "", bool(m["tab"])


def search_proof(
    request: str, before: BrowserPage | None, table: ElementTable | None, min_frame_seq: int, earlier: str = ""
) -> bool | None:
    """Does the browser itself show that this one search ran?

    True   the results page for exactly this query is open and was not before
    None   not yet: the page may still be loading
    False  never by this check: not a one-step search, or another page loaded
    """
    want = one_search(request)
    # A corrected task may have had more steps than the correction names.
    if want is None or before is None or (earlier and one_search(earlier) is None):
        return False
    query, engine, wants_tab = want
    if table is None or table.page is None or table.frame_seq < min_frame_seq:
        return None
    page = table.page
    if page == before or _BLANK.match(page.url):
        return None
    got = _parts(page.url)
    if got is None or not _ENGINE_HOST.match(got[0]) or got[1] is not None:
        return False
    name = got[0].split(".")[0]
    asked = [v for k, v in got[3] if k == "q"]
    if (engine and name != engine) or got[2] != _ENGINES[name] or len(asked) != 1:
        return False
    if _query(asked[0]) != _query(query):
        return False
    if wants_tab and page.window == before.window and not (
        page.tabs is not None and before.tabs is not None and page.tabs > before.tabs
    ):
        return False
    if opened_address(page.url, table, min_frame_seq, before) != "new":
        return False
    # The title carries the query once the results are there.
    if not set(_sequence(query)) <= set(_sequence(page.title)):
        return None
    loading = any(element_name(el).strip().casefold().startswith("stop loading") for el in table.elements.values())
    return None if loading else True
