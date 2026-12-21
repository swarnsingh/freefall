"""Spoken spatial window switches: "switch to the window left of Safari".
Offline: a fixed window layout, no real screen."""

import pytest

from freefall import instant
from freefall.windows import Win, neighbour

# Front to back. Safari in the middle, Notes left, Mail right, Music above, Terminal below.
LAYOUT = [
    Win("Safari", 600, 300, 600, 400),
    Win("Notes", 0, 300, 500, 400),
    Win("Mail", 1300, 320, 500, 400),
    Win("Music", 600, 0, 600, 250),
    Win("Terminal", 620, 750, 560, 300),
    Win("Safari", 0, 0, 300, 200),  # a second Safari window is never its own neighbour
]


def m(text, layout=LAYOUT, **kw):
    it = instant.match(text, platform="macos", app="Safari", windows=lambda: layout, **kw)
    return it and (it.kind, it.text)


@pytest.mark.parametrize(
    "text,app",
    [
        ("switch to the window left of Safari", "Notes"),
        ("switch to the window to the right of Safari", "Mail"),
        ("go to the app on the right side of Safari", "Mail"),
        ("switch to the window above Safari", "Music"),
        ("switch to the window below the Safari window", "Terminal"),
        ("switch to the window on the left", "Notes"),  # of the front window
        ("go to the right window", "Mail"),
        ("switch to the window right of this one", "Mail"),
        ("please switch to the window left of Mail", "Safari"),
        ("switch to the window left of saf", "Notes"),  # a name's start is enough
    ],
)
def test_spatial_switches(text, app):
    assert m(text) == ("open", app)


@pytest.mark.parametrize(
    "text",
    [
        "switch to the window left of Notes",  # nothing further left
        "switch to the window right of Nowhere",
        "switch to the window above Music",
    ],
)
def test_nothing_there_goes_to_the_planner(text):
    assert m(text) is None


def test_without_a_window_list_or_in_background_it_is_the_planners():
    assert instant.match("switch to the window left of Safari", platform="macos", app="Safari") is None
    assert m("switch to the window left of Safari", background=True) is None
    assert m("switch to the window left of Safari", layout=[]) is None


def test_ordinary_switches_still_work(monkeypatch):
    monkeypatch.setattr(instant, "_installed_app", lambda n: n == "Notes")
    assert m("switch to Notes") == ("open", "Notes")
    assert m("go to the next page") is None


def test_a_broken_window_list_never_raises():
    def boom():
        raise RuntimeError("no window server")

    assert instant.match("switch to the window left of Safari", platform="macos", windows=boom) is None


def test_a_slight_overlap_is_not_a_side():
    layout = [Win("A", 100, 100, 400, 400), Win("B", 80, 100, 400, 400)]  # 20 points left: the same place
    assert neighbour(layout, "A", "left") is None
