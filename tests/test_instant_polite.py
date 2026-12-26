"""Spoken politeness ("can you ... for me?") still runs as an instant command."""

import pytest

from freefall import instant


@pytest.mark.parametrize(
    "text, kind, value",
    [
        ("can you open notes for me?", "open", "notes"),
        ("Could you please open Safari", "open", "Safari"),
        ("uh scroll down", "scroll", 360),
        ("can you scroll down for me?", "scroll", 360),
        ("open the notes app for me", "open", "notes"),
    ],
)
def test_polite_requests_are_instant(text, kind, value):
    i = instant.match(text, platform="macos")
    assert i is not None and i.kind == kind
    assert (i.text or i.dy) == value


@pytest.mark.parametrize("text", ["can you open notes and write hello", "can you email Anna for me?"])
def test_real_tasks_still_go_to_the_model(text):
    assert instant.match(text, platform="macos") is None


def test_quoted_text_keeps_its_words():
    assert instant.match('type "for me?"', platform="macos").text == "for me?"


@pytest.mark.parametrize(
    "text, name",
    [("can you close the notes?", "notes"), ("quit Safari", "Safari"), ("close the Notes app for me", "Notes")],
)
def test_close_an_app_is_instant(text, name):
    i = instant.match(text, platform="macos", app=name)
    assert i.keys == ("cmd", "q") and i.expected_app == name
    assert instant.match(text, platform="macos", app="Mail") is None
    assert instant.match(text, platform="macos") is None


@pytest.mark.parametrize(
    "text", ["close Finder", "quit freefall", "close the window", "close it", "close all and shut down"]
)
def test_close_never_matches_windows_tabs_or_the_desktop(text):
    assert instant.match(text, platform="macos") is None


def test_close_is_mac_only():
    assert instant.match("close Notes", platform="windows") is None


@pytest.mark.parametrize(
    "text, app",
    [
        ("close the tab", "Safari"),
        ("can you close the current tab of Chrome?", "Google Chrome"),
        ("close this tab in Safari", "Safari"),
        ("close tab in Edge", "Microsoft Edge"),
    ],
)
def test_spoken_close_tab_targets_only_the_matching_browser(text, app):
    i = instant.match(text, platform="macos", app=app)
    assert i.keys == ("cmd", "w") and i.expected_app == app


@pytest.mark.parametrize(
    "text, app",
    [
        ("close the tab", "Notes"),
        ("close the tab", None),
        ("close tab in Safari", "Google Chrome"),
        ("close Notes window", "Notes"),
        ("close all Safari windows", "Safari"),
        ("close Finder", "Finder"),
        ("quit Freefall", "Freefall"),
    ],
)
def test_wrong_target_or_scope_never_gets_a_close_shortcut(text, app):
    assert instant.match(text, platform="macos", app=app) is None


def test_close_window_in_a_browser_closes_the_window_not_the_tab():
    i = instant.match("close window", platform="macos", app="Safari")
    assert i.keys == ("cmd", "shift", "w") and i.user_close
    assert instant.match("close it", platform="macos", app="Safari").keys == ("cmd", "w")


def test_close_a_named_site_tab_goes_to_the_model():
    assert instant.match("close the tab of iCloud.com in Chrome", platform="macos", app="Google Chrome") is None


def test_open_known_site_without_an_app_opens_the_website(monkeypatch):
    monkeypatch.setattr(instant, "_installed_app", lambda name: False)
    assert instant.match("open YouTube").text == "https://www.youtube.com"
    assert instant.match("please open gmail").text == "https://mail.google.com"


def test_an_installed_app_wins_over_the_website(monkeypatch):
    monkeypatch.setattr(instant, "_installed_app", lambda name: True)
    assert instant.match("open WhatsApp").text == "WhatsApp"
    assert instant.match("open Notes").text == "Notes"


MAC = {"platform": "macos", "app": "Google Chrome"}


@pytest.mark.parametrize(
    "said, link",
    [
        ("search google for weather in delhi", "https://www.google.com/search?q=weather+in+delhi"),
        ("google weather in delhi", "https://www.google.com/search?q=weather+in+delhi"),
        ("search youtube for lofi music", "https://www.youtube.com/results?search_query=lofi+music"),
        ("search for lofi music on youtube", "https://www.youtube.com/results?search_query=lofi+music"),
    ],
)
def test_web_searches_open_the_results_page_without_the_model(said, link):
    assert instant.match(said, **MAC).text == link


@pytest.mark.parametrize("said", ["search for the file", "search for Jev", "go to the next page", "switch to the other tab"])
def test_unclear_searches_and_destinations_stay_with_the_model(said, monkeypatch):
    monkeypatch.setattr(instant, "_installed_app", lambda name: False)
    assert instant.match(said, **MAC) is None


def test_switch_to_an_installed_app_opens_it(monkeypatch):
    monkeypatch.setattr(instant, "_installed_app", lambda name: name in ("Notes", "Google Chrome"))
    assert instant.match("switch to Notes", **MAC).text == "Notes"
    assert instant.match("go to chrome", **MAC).text == "Google Chrome"


@pytest.mark.parametrize(
    "said, keys",
    [
        ("minimize this window", ("cmd", "m")),
        ("enter full screen", ("ctrl", "cmd", "f")),
        ("open a new window", ("cmd", "n")),
        # PR #1: "new document" reused the open blank document when the planner chose.
        ("new document", ("cmd", "n")),
        ("open a new document", ("cmd", "n")),
        ("new file", ("cmd", "n")),
        ("select all", ("cmd", "a")),
    ],
)
def test_mac_window_keys_run_without_the_model(said, keys):
    assert instant.match(said, **MAC).keys == keys


def test_window_keys_and_searches_are_mac_only():
    assert instant.match("minimize this window", platform="windows", app="Google Chrome") is None
    assert instant.match("search google for cats", platform="windows", app="Google Chrome") is None


def test_switch_to_is_left_to_the_planner_in_background_mode(monkeypatch):
    monkeypatch.setattr(instant, "_installed_app", lambda name: True)
    assert instant.match("switch to Safari", background=True, **MAC) is None


@pytest.mark.parametrize("text", [
    # Live: all three steps went into Google as one query.
    "Search Google for trains to Agra, then open another tab and search for hotels in Agra",
    "search google for trains to Agra and tell me the cheapest", "google blue shoes and open the first result",
    "search youtube for lofi music and play the first one", "search google for cats. Open the first one",
    "search for lofi music then play it on youtube",
])
def test_a_search_with_a_second_step_goes_to_the_planner(text):
    assert instant.search_link(text) is None


@pytest.mark.parametrize("text", ["search google for rock and roll", "search google for trains to Agra, India", "google salt and pepper"])
def test_a_plain_and_or_comma_stays_one_search(text):
    assert instant.search_link(text)
