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
from urllib.parse import parse_qsl, unquote, unquote_plus, urlsplit

from ..elements import BrowserPage, ElementTable, element_name

# The client cuts an element's value here (Swift AXSearch.collect); an address
# this long may be cut, so it proves nothing.
VALUE_CUT = 120
_BLANK = re.compile(r"^(?:about:|chrome://new-?tab|chrome-search:|edge://newtab|brave://newtab|favorites:|$)", re.I)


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
    unknown    the address cannot be read
    """
    if table is None or table.frame_seq < min_frame_seq:
        return "unknown"
    page = table.page
    if page is not None:
        if _BLANK.match(page.url):
            return "unknown"  # still loading, or the browser does not say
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


def claim_problem(request: str, before: BrowserPage | None, table: ElementTable | None, earlier: str = "") -> str | None:
    """Why the browser contradicts a claim that `request` is done, or None.
    None also means "cannot tell": the other checks still apply.
    earlier: the request this one corrected ("Delhi to Jaipur")."""
    now = table.page if table is not None else None
    if now is None:
        return None
    wants_tab = bool(_NEW_TAB.search(request))
    wants_search = bool(_SEARCH.search(request)) and not _IN_PLACE.search(request)
    if not (wants_tab or wants_search):
        return None
    if before is not None:
        if unchanged(before, now):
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
