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
        ("close window", "Safari"),
        ("close Finder", "Finder"),
        ("quit Freefall", "Freefall"),
    ],
)
def test_wrong_target_or_scope_never_gets_a_close_shortcut(text, app):
    assert instant.match(text, platform="macos", app=app) is None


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
