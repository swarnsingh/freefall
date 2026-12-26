"""After something opens (Cmd+N, Cmd+T, open "App"), find out where the keys
go before typing; and "open Safari and search ..." runs the open part at
once and plans the rest. Offline: fake planner, no real app, no API key."""

import asyncio

import pytest

from freefall import instant
from freefall.commands import parse_line
from freefall.config import Config
from freefall.server.dispatch import opens_something
from freefall.server.session import Session

from test_planner_chat_return import el
from test_planner_chat_return import run as _run


def run(monkeypatch, *a, **kw):
    ran, asked = _run(monkeypatch, *a, **kw)
    return [line for line in ran if not line.startswith("done")], asked

FIELD = el(3, "AXTextArea", "Body", 4, 70)
# Cmd+N, then type straight away; the next turn clicks the text box first.
SCRIPT = ['press cmd+n\ntype "hello"\ndone "typed"\n', 'click 20 78\ntype "hello"\ndone "typed"\n']


def after_cmd_n(role):
    return {"press cmd+n": dict(held=[], frontmost_app="FixtureApp", pointer={"x": 10, "y": 10},
                                ax_focus={"role": role, "title": "Untitled"})}


def test_typing_into_a_new_window_without_a_text_box_waits_for_a_click(monkeypatch):
    ran, asked = run(monkeypatch, [FIELD], SCRIPT, task="New note saying hello", decider="fake", risk=0.1,
                     after=after_cmd_n("AXWindow"))
    # Not typed into the window itself: the planner clicked the box, then typed.
    assert ran == ["press cmd+n", "click 20 78", 'type "hello"'] and not asked


def test_typing_goes_ahead_when_the_new_window_focused_a_text_box(monkeypatch):
    ran, asked = run(monkeypatch, [FIELD], SCRIPT, task="New note saying hello", decider="fake", risk=0.1,
                     after=after_cmd_n("AXTextArea"))
    assert ran == ["press cmd+n", 'type "hello"'] and not asked


def test_an_unknown_or_web_focus_never_blocks_typing(monkeypatch):
    for role in ("AXWebArea", "AXGroup"):
        ran, _ = run(monkeypatch, [FIELD], SCRIPT, task="New note saying hello", decider="fake", risk=0.1,
                     after=after_cmd_n(role))
        assert ran == ["press cmd+n", 'type "hello"']


@pytest.mark.parametrize(
    "line,want",
    [("press cmd+n", True), ("press cmd+t", True), ("press cmd+shift+n", True), ('open "Notes"', True),
     ("press cmd+w", False), ("press n", False), ("press cmd+option+shift+t", True), ("click 10 10", False)],
)
def test_what_counts_as_opening_something(line, want):
    assert opens_something(parse_line(line, width=100, height=100)) is want


@pytest.mark.parametrize(
    "text,first,rest",
    [
        ("open Safari and search flights to Goa", "open Safari", "search flights to Goa"),
        ("open Safari then go to youtube.com", "open Safari", "go to youtube.com"),
        ("open TextEdit, then type a poem", "open TextEdit", "type a poem"),
        ("open youtube.com and play lofi music", "open youtube.com", "play lofi music"),
        ("open YouTube and play the first video", "open YouTube", "play the first video"),
        ("new tab and search cats", "new tab", "search cats"),
    ],
)
def test_a_leading_instant_part_is_split_off(monkeypatch, text, first, rest):
    monkeypatch.setattr(instant, "_installed_app", lambda n: n in ("Safari", "TextEdit"))
    got = instant.split_first(text, platform="macos", app="Safari")
    assert got is not None and got[1:] == (first, rest)


@pytest.mark.parametrize(
    "text",
    ["open Safari", "open Xyzzyapp and do stuff", "close Notes and open Safari", "scroll down and click the first link",
     "search flights and book the cheapest"],
)
def test_one_request_stays_one(monkeypatch, text):
    monkeypatch.setattr(instant, "_installed_app", lambda n: n in ("Safari", "TextEdit", "Notes"))
    assert instant.split_first(text, platform="macos", app="Safari") is None


def _chain(outcome="done", newer=False):
    """Run start_chain with a fake instant part; return what the planner got."""

    async def go():
        s = Session(Config(provider="fake", decider="fake"))
        started = []
        gate = asyncio.Event()

        def start_instant(text, intent, mode=None, decider=None, user=False):
            async def part():
                await gate.wait()
                if outcome == "failed":
                    s.stopped.add(7)

            s.current = 7
            s.job = asyncio.create_task(part())
            return {"title": text}

        async def start(text, mode=None, provider=None, decider=None, key=None, user=False, split=True):
            started.append((text, split, user, list(s.draw_notes)))

        s.start_instant, s.start = start_instant, start
        intent = instant.Intent("open", text="Safari")
        s.start_chain("open Safari and search flights", (intent, "open Safari", "search flights"), None, None, True)
        if newer:
            s._chain_token += 1  # what start() does for any newer request
        gate.set()
        await s.chain
        return started

    return asyncio.run(go())


def test_the_rest_is_planned_once_the_first_part_ran():
    [(text, split, user, notes)] = _chain()
    assert text == "open Safari and search flights" and split is False and user is True
    assert "Already done just before this plan: 'open Safari'" in notes[-1]


def test_a_failed_first_part_or_a_newer_request_drops_the_rest():
    assert _chain("failed") == []
    assert _chain(newer=True) == []
