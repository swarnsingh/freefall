"""Offline browser evidence checks; no browser, network, or model is opened."""

import asyncio

import pytest

from freefall.brain import loop
from freefall.brain.browser_check import claim_problem, one_search, opened_address, page_texts, route, same_address, search_proof
from freefall.decide.fake import FakeDecider
from freefall.elements import BrowserPage, ElementStore, ElementTable, parse_table
from freefall.types import Frame
from test_brain import DISPLAY, _live

RESULTS = "https://travel.example/search?q=Delhi+to+Jaipur"
OLD = BrowserPage(window=1, doc=1, url=RESULTS, title="Delhi to Jaipur flights", tabs=2, tab=2)


def table(value, *, seq=9, extra=(), truncated=False, scan="", page=None):
    fields = {1: {"role": "AXTextField", "label": "Address and search bar", "value": value}}
    fields.update({i + 2: field for i, field in enumerate(extra)})
    return ElementTable("fake", seq, 128, 96, fields, truncated=truncated, scan=scan, page=page)


def shows(page, *words, seq=9):
    """A table of a client that reports the page; `words` are its text."""
    els = {i + 1: {"role": "AXStaticText", "title": w, "x": 1, "y": 1, "w": 9, "h": 9} for i, w in enumerate(words)}
    return ElementTable("fake", seq, 1280, 831, els, truncated=True, page=page)


# ---------------------------------------------------- the address field alone
@pytest.mark.parametrize("address,expected", [
    ("example.com/?q=new", "ok"),
    ("https://example.com/?q=new", "ok"),
    ("https://old.example/", "mismatch"),
    ("https://example.com/?q=old", "mismatch"),
])
def test_address_must_match_requested_target_and_query(address, expected):
    assert opened_address("https://example.com/?q=new", table(address), 9) == expected


def test_stale_incomplete_or_ambiguous_accessibility_is_unknown():
    wanted = "https://example.com/?q=new"
    assert opened_address(wanted, table(wanted, seq=8), 9) == "unknown"
    assert opened_address(wanted, table(wanted, truncated=True), 9) == "unknown"
    assert opened_address(wanted, table(wanted, scan="no_access"), 9) == "unknown"
    duplicate = {"role": "AXTextField", "label": "Address and search bar", "value": "old.example"}
    assert opened_address(wanted, table(wanted, extra=(duplicate,)), 9) == "unknown"
    assert opened_address(wanted, None, 9) == "unknown"
    # The client cuts long values: a cut address is no evidence either way.
    assert opened_address(wanted, table("example.com/" + "a" * 200), 9) == "unknown"


@pytest.mark.parametrize("requested,actual,same", [
    ("https://youtube.com", "https://www.youtube.com/", True),
    ("https://example.com/a", "http://example.com:80/a/", True),
    ("https://g.example/search?q=a+b", "https://g.example/search?q=a%20b&sca=1", True),  # the site adds its own
    ("https://g.example/search?q=a", "https://g.example/search?q=b&next=q%3Da", False),
    ("https://g.example/search?q=a", "https://g.example/search", False),
    ("https://example.com", "https://example.com.evil.test/", False),
    ("https://example.com", "https://evil.test/?u=https://example.com", False),
    ("https://example.com", "https://m.example.com/", False),
    ("https://example.com:8443", "https://example.com/", False),
    ("https://example.com", "https://example.com:bad/", False),
    ("https://example.com", "file:///example.com", False),
])
def test_same_address(requested, actual, same):
    assert same_address(requested, actual) is same


# ------------------------------------------------- the client reports the page
def test_a_page_that_was_already_open_is_not_a_new_one():
    assert opened_address(RESULTS, shows(OLD), 9, OLD) == "unchanged"
    fresh = BrowserPage(1, 2, RESULTS, "Delhi to Jaipur flights", 3, 3)
    assert opened_address(RESULTS, shows(fresh), 9, OLD) == "new"
    reloaded = BrowserPage(1, 2, RESULTS, "Delhi to Jaipur flights", 2, 2)
    assert opened_address(RESULTS, shows(reloaded), 9, OLD) == "ok"  # needs more than this to count
    in_place = BrowserPage(1, 1, "https://travel.example/search?q=x", "x", 2, 2)
    assert opened_address(in_place.url, shows(in_place), 9, OLD) == "new"  # an app that swaps pages itself
    assert opened_address(RESULTS, shows(fresh), 9) == "ok"  # no reading from before: not proof of a new page
    assert opened_address(RESULTS, shows(fresh, seq=8), 9, OLD) == "unknown"  # read before the action


def test_wrong_tab_and_a_page_still_loading():
    other = BrowserPage(1, 3, "https://mail.example/", "Inbox", 3, 1)
    assert opened_address(RESULTS, shows(other), 9, OLD) == "mismatch"
    for url in ("", "about:blank", "chrome://newtab/"):
        assert opened_address(RESULTS, shows(BrowserPage(1, 4, url, "", 3, 3)), 9, OLD) == "unknown"


def test_the_browsers_error_page_is_a_failure():
    error = BrowserPage(1, 6, "chrome-error://chromewebdata/", "travel.example", 3, 3)  # as Chrome reports it
    assert opened_address(RESULTS, shows(error), 9, OLD) == "failed"
    assert opened_address(RESULTS, shows(error), 9, error) == "mismatch"  # an old error page: still waiting
    assert "could not load" in claim_problem("search for flights from Delhi to Jaipur", OLD, shows(error))


def test_a_bare_site_may_land_on_its_own_page():
    home = BrowserPage(1, 5, "https://www.youtube.com/feed/you?x=1", "YouTube", 3, 3)
    assert opened_address("https://youtube.com", shows(home), 9, OLD) == "new"


def test_page_is_parsed_strictly():
    def page(**p):
        return parse_table(dict(table="t", frame_seq=1, frame=[10, 10], elements=[], page=p)).page

    assert page(window=1, doc=2, url="https://a.example/", title=" A\n b ", tabs=3, tab=2) == BrowserPage(
        1, 2, "https://a.example/", "A b", 3, 2
    )
    assert page(window=1, doc=2, tabs=1, tab=9) == BrowserPage(1, 2, "", "", 1, None)
    assert page(window=1, doc=2, url="https://a.example/" + "x" * 3000).url == ""  # cut: not evidence
    assert page(window=0, doc=2) is None and page(window=True, doc=2) is None and page(url="https://a.example") is None


def test_the_page_address_never_reaches_the_prompt():
    t = shows(BrowserPage(1, 2, "https://a.example/?token=private", "A", 1, 1), "Hello")
    assert "private" not in " ".join(t.lines()) + t.state_text()


# --------------------------------------------------------- a planner's `done`
SEARCH = "Open Chrome, open a new tab and search for flights from Delhi to Jaipur"


def test_unchanged_browser_contradicts_a_search():
    assert "same page" in claim_problem(SEARCH, OLD, shows(OLD, "Delhi", "Jaipur"))


def test_a_search_in_the_old_tab_is_not_a_new_tab():
    here = BrowserPage(1, 2, RESULTS, "Delhi to Jaipur flights", 2, 2)
    assert "no new tab" in claim_problem(SEARCH, OLD, shows(here))
    assert claim_problem("search for flights from Delhi to Jaipur", OLD, shows(here)) is None
    assert claim_problem(SEARCH, OLD, shows(BrowserPage(1, 2, RESULTS, "Delhi to Jaipur", 3, 3))) is None
    assert claim_problem(SEARCH, OLD, shows(BrowserPage(2, 2, RESULTS, "Delhi to Jaipur", 1, 1))) is None


def test_empty_or_unrelated_results_contradict_a_search():
    assert "empty page" in claim_problem(SEARCH, OLD, shows(BrowserPage(1, 2, "chrome://newtab/", "New Tab", 3, 3)))
    mail = BrowserPage(1, 2, "https://mail.example/", "Inbox", 3, 3)
    assert "does not mention" in claim_problem(SEARCH, OLD, shows(mail))
    # Typed but not submitted shows in the field only.
    typed = shows(mail)
    typed.elements[1] = {"role": "AXTextField", "title": "Search", "value": "Delhi to Jaipur"}
    assert "does not mention" in claim_problem(SEARCH, OLD, typed)


def test_after_a_correction_the_old_route_does_not_count():
    earlier, now = "Search for flights from Delhi to Jaipur", "Actually, search for Jaipur to Bangalore instead"
    stale = BrowserPage(1, 2, RESULTS, "Delhi to Jaipur flights", 3, 3)
    assert "before the correction" in claim_problem(now, OLD, shows(stale), earlier=earlier)
    right = BrowserPage(1, 3, "https://travel.example/search?q=Jaipur+to+Bangalore", "Flights", 3, 3)
    assert claim_problem(now, stale, shows(right), earlier=earlier) is None


@pytest.mark.parametrize("request_text", [
    "What is 2+2", "scroll down", "search for Jaipur on this page", "click the search button", "close the tab",
])
def test_other_requests_are_left_to_the_other_checks(request_text):
    assert claim_problem(request_text, OLD, shows(OLD)) is None


def test_no_browser_reading_is_no_contradiction():
    assert claim_problem(SEARCH, OLD, None) is None
    assert claim_problem(SEARCH, None, table("example.com")) is None


def test_route():
    assert route("Research Delhi to Jaipur travel") == ("delhi", "jaipur")
    assert route("I want to search something") is None and route("go back to the page") is None


# ------------------------------------------------ a search the browser proves
Q = "https://www.google.com/search?q="
START = BrowserPage(1, 1, "https://example.org/", "Example", 2, 2)
ASK = "Open a new tab and search Google for flights from Delhi to Jaipur"


def results(query="flights+from+Delhi+to+Jaipur", tabs=3, title="flights from Delhi to Jaipur - Google Search", **kw):
    return BrowserPage(kw.get("window", 1), 2, kw.get("url", Q + query), title, tabs, tabs)


@pytest.mark.parametrize("text,want", [
    (ASK, ("flights from Delhi to Jaipur", "google", True)),
    ("search for blue shoes", ("blue shoes", "", False)),
    ("Actually, search for flights from Jaipur to Bangalore instead", ("flights from Jaipur to Bangalore", "", False)),
    ("Open Chrome, open a new tab and search for blue shoes please", ("blue shoes", "", True)),
    ("google blue shoes", ("blue shoes", "google", False)),
    ("Open a new tab and search Google for hotels in Jaipur", ("hotels in Jaipur", "google", True)),  # live
])
def test_one_step_searches(text, want):
    assert one_search(text) == want


@pytest.mark.parametrize("text", [
    "search for blue shoes and open the first result", "search for blue shoes, then buy them",
    "search for the weather and tell me if it rains", "search YouTube for cats",
    "search for blue shoes. Click the first one", "research flights to Jaipur", "find me a flight to Jaipur",
    "search for Jev in my notes", "don't search for shoes", "what does it mean to search for truth", "search",
])
def test_anything_more_is_left_to_the_planner(text):
    assert one_search(text) is None
    assert search_proof(text, START, shows(results()), 9) is False


def test_another_site_is_no_proof():
    amazon = results(url="https://www.amazon.com/s?k=blue+shoes", title="blue shoes")
    assert search_proof("search for blue shoes on Amazon", START, shows(amazon), 9) is False
    google = results("blue+shoes", title="blue shoes - Google Search")
    assert search_proof("search for blue shoes on Amazon", START, shows(google), 9) is False


def test_the_results_page_for_this_query_is_proof():
    assert search_proof(ASK, START, shows(results()), 9) is True
    assert search_proof(ASK, START, shows(results(window=2, tabs=1)), 9) is True  # a new window is new too
    bing = results(url="https://www.bing.com/search?q=blue+shoes&form=x", title="blue shoes - Search")
    assert search_proof("search for blue shoes", START, shows(bing), 9) is True


@pytest.mark.parametrize("page,why", [
    (results("flights+from+Jaipur+to+Delhi"), "the other way round"),
    (results("flights+to+Jaipur"), "another query"),
    (results(tabs=2), "asked for a new tab, got the old one"),
    (results(url="https://www.google.com/sorry/index?q=flights+from+Delhi+to+Jaipur"), "a robot check"),
    (results(url="https://consent.google.com/m?q=flights+from+Delhi+to+Jaipur"), "a consent page"),
    (results(url="https://google.com.evil.test/search?q=flights+from+Delhi+to+Jaipur"), "a look-alike site"),
    (results(url="https://www.bing.com/search?q=flights+from+Delhi+to+Jaipur"), "not Google"),
    (results(url="chrome-error://chromewebdata/"), "not loaded"),
])
def test_other_pages_are_no_proof(page, why):
    assert search_proof(ASK, START, shows(page), 9) is False, why


def test_proof_waits_for_the_page():
    assert search_proof(ASK, START, shows(START), 9) is None
    assert search_proof(ASK, START, shows(results(), seq=8), 9) is None  # read before the action
    assert search_proof(ASK, START, shows(results(title="google.com/search")), 9) is None
    assert search_proof(ASK, START, shows(results(), "Stop loading this page"), 9) is None
    assert search_proof(ASK, results(), shows(results()), 9) is None  # was there already
    assert search_proof(ASK, None, shows(results()), 9) is False  # nothing known from before


def test_a_correction_of_a_longer_task_is_left_to_the_planner():
    now = "Actually, search for flights from Delhi to Jaipur instead"
    assert search_proof(now, START, shows(results()), 9, earlier="search for flights to Mumbai") is True
    longer = "search for flights to Mumbai and tell me the cheapest"
    assert search_proof(now, START, shows(results()), 9, earlier=longer) is False


# ------------------------------------------------------- through the planner
def planned(monkeypatch, script, before, after=None, delay=0.0, wait_s=0.3, task=SEARCH, early=None):
    """Run the planner. Its action always changes the picture and the fake
    step_done always agrees, so only the browser evidence can refuse. `after`
    is what the browser shows from `delay` s after the action."""
    monkeypatch.setattr(loop, "PAGE_WAIT_S", wait_s)
    decider = FakeDecider({"risk": 0, "step_done": 0.95})
    brain, provider, _, _ = _live(script, decider=decider, early_done_threshold=early)
    brain.elements = ElementStore()
    brain.elements.put(shows(before, "Delhi", "Jaipur", seq=1))

    async def go():
        async def browser():
            while not brain._ever_mutated:
                await asyncio.sleep(0.002)
            for i in range(200):
                now = brain.clock.now()
                brain.ring.push(Frame(b"moving %d" % i, 1280, 831, now, display=DISPLAY, changed=True))
                if after and i * 0.01 >= delay and brain.elements.latest.page != after:
                    brain.elements.put(shows(after, seq=99))
                await asyncio.sleep(0.01)

        job = asyncio.create_task(browser())
        try:
            return await brain.run(task)
        finally:
            job.cancel()

    return asyncio.run(go()), provider


def test_done_over_preexisting_results_is_unverified(monkeypatch):
    """The live false completion: results on screen already, an action that
    did something else, and a confident `done`."""
    result, provider = planned(monkeypatch, 'click 10 10\ndone "opened a new tab and searched"\n', OLD)
    assert result.status == "unverified" and "nothing new was opened" in result.error
    assert len(provider.calls) == 2  # told once, then stopped: not every turn spent on it
    told = "\n".join(str(m.content) for m in provider.calls[1]["messages"])
    assert "You wrote done, but the browser still shows the same page" in told


def test_done_waits_for_a_slow_page(monkeypatch):
    fresh = results()  # one search is done only on a results page for exactly it
    script = 'click 10 10\ndone "searched"\n'
    result, provider = planned(monkeypatch, script, OLD, fresh, delay=0.3, wait_s=3.0)
    assert result.status == "done" and len(provider.calls) == 1


def test_done_in_the_wrong_tab_is_unverified(monkeypatch):
    mail = BrowserPage(1, 7, "https://mail.example/", "Inbox", 3, 1)
    result, _ = planned(monkeypatch, 'click 10 10\ndone "searched"\n', OLD, mail)
    assert result.status == "unverified" and "does not mention" in result.error


def test_early_done_cannot_skip_the_browser_check(monkeypatch):
    result, _ = planned(monkeypatch, ["click 10 10\n", 'done "searched"\n'], OLD, early=0.5)
    assert result.status == "unverified"
    fresh = results()
    result, _ = planned(monkeypatch, ["click 10 10\n", 'done "searched"\n'], OLD, fresh, early=0.5)
    assert result.status == "done"


def test_a_proved_search_ends_without_another_model_turn(monkeypatch):
    script = ["click 10 10\n", 'done "the planner was asked again"\n']
    result, provider = planned(monkeypatch, script, START, results(), delay=0.2, task=ASK)
    assert result.status == "done" and len(provider.calls) == 1
    assert result.summary == "Searched for flights from Delhi to Jaipur. The results page is open."


def test_another_page_goes_back_to_the_planner_at_once(monkeypatch):
    wrong = results("flights+to+Mumbai", title="flights to Mumbai")
    _, provider = planned(monkeypatch, ["click 10 10\n", 'done "x"\n'], START, wrong, task=ASK)
    assert len(provider.calls) > 1


# ------------------------------------- results that appear without a new address
APP = BrowserPage(window=1, doc=1, url="https://travel.example/", title="Flight search", tabs=2, tab=2)
TRIP = "Search flights from Delhi to Jaipur"


def in_place(request, was, now, page=APP, **kw):
    def t(words):
        found = shows(page, *words)
        found.truncated = False
        return found

    return claim_problem(request, page, t(now), texts_before=page_texts(t(was)), **kw)


def test_new_results_on_the_same_page_are_evidence():
    form = ["From", "To", "Search flights"]
    assert in_place(TRIP, form, [*form, "Flights from Delhi to Jaipur", "07:40"]) is None
    assert in_place("search for guitar lessons on travel.example", ["Search"], ["Search", "12 guitar lessons"]) is None


@pytest.mark.parametrize("was,now", [
    (["Search"], ["Search"]),  # nothing appeared
    (["Flights from Delhi to Jaipur"], ["Flights from Delhi to Jaipur"]),  # it was there before
    (["Search"], ["Search", "Flights from Pune to Goa"]),
    (["Search"], ["Search", "Flights from Jaipur to Delhi"]),  # the way back
    (["Search"], ["Search", "Something went wrong"]),
])
def test_the_same_page_without_new_matching_text_is_still_refused(was, now):
    assert "same page" in in_place(TRIP, was, now)


def test_suggestions_new_tabs_and_cut_reads_are_no_evidence():
    google = BrowserPage(1, 1, "https://www.google.com/", "Google", 1, 1)
    assert "same page" in in_place(TRIP, [], ["Delhi to Jaipur flights"], page=google)
    assert "same page" in in_place("Open a new tab and search flights from Delhi to Jaipur", [], ["Delhi to Jaipur"])
    cut = shows(APP, "Search")  # truncated
    assert page_texts(cut) is None
    assert "same page" in claim_problem(TRIP, APP, shows(APP, "Delhi to Jaipur"), texts_before=page_texts(cut))


def test_an_older_trip_in_place_does_not_prove_the_corrected_one():
    assert "same page" in in_place("search flights from Jaipur to Bangalore", [], ["Flights from Delhi to Jaipur"], earlier=TRIP)
