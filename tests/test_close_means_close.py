"""An explicit close request still crosses the independent close safety gate.

The user's instruction selects the target; it is not the gate's approval.
These tests use fake decisions and post no desktop input.
"""

import asyncio

import pytest

from brain_host import as_brain_host
from freefall import instant
from freefall.commands import Command, parse_line
from freefall.decide.fake import FakeDecider
from freefall.safety.gate import SafetyGate


@pytest.mark.parametrize(
    "utterance,app,expected",
    [
        ("close this tab", "Safari", "press cmd+w"),
        ("close this window", "Safari", "press cmd+shift+w"),
        ("quit Safari", "Safari", "press cmd+q"),
    ],
)
def test_explicit_close_still_requires_confirmation_with_switch_off(monkeypatch, utterance, app, expected):
    as_brain_host(monkeypatch, "macos")
    intent = instant.match(utterance, platform="macos", app=app)
    assert intent is not None and intent.user_close
    assert instant.plan(intent, 1280, 800) == [expected]
    gate = SafetyGate(FakeDecider({"risk": 0}), platform="macos", confirmations=False)
    verdict = asyncio.run(gate.check(parse_line(expected)))
    assert verdict.action == "confirm" and verdict.reason.startswith("quits or closes:")


def test_unrelated_text_never_disables_close_confirmation(monkeypatch):
    as_brain_host(monkeypatch, "macos")
    gate = SafetyGate(FakeDecider({"risk": 0}), platform="macos", confirmations=False)
    for request in ("open Notes", "don't close it", "never quit Safari"):
        assert instant.match(request, platform="macos", app="Safari") != instant.match(
            "close this tab", platform="macos", app="Safari"
        )
        assert asyncio.run(gate.check(parse_line("press cmd+w"))).action == "confirm"


@pytest.mark.parametrize(
    "el,what",
    [
        ({"role": "AXButton", "title": "Close", "closes": "tab"}, "a tab"),  # Chrome's tab strip
        ({"role": "AXButton", "title": "Schließen", "closes": "tab"}, "a tab"),
        ({"role": "AXButton", "closes": "window"}, "a window"),
        ({"role": "AXButton", "label": "Close tab"}, "a tab"),
        ({"role": "AXMenuItem", "title": "Close Window"}, "a window"),
        ({"role": "AXMenuItem", "title": "Close All Tabs"}, "a tab"),
        ({"role": "AXMenuItem", "title": "Quit Safari"}, "the app"),
    ],
)
@pytest.mark.parametrize("confirmations", [True, False])
def test_a_close_button_asks_like_the_shortcut(monkeypatch, el, what, confirmations):
    as_brain_host(monkeypatch, "macos")
    el = {"x": 1, "y": 1, "w": 9, "h": 9, **el}
    gate = SafetyGate(FakeDecider({"risk": 0}), platform="macos", confirmations=confirmations)
    for cmd in (Command("el_press", {"element": el}, "press #1", 0), parse_line("click 5 5")):
        verdict = asyncio.run(gate.assess(cmd, None, "", targets=[el]))
        assert (verdict.action, verdict.reason) == ("confirm", f"quits or closes: {what}")


@pytest.mark.parametrize("role,title", [("AXButton", "Close"), ("AXButton", "Close menu"), ("AXMenuItem", "New Tab"), ("AXLink", "Quit smoking")])
def test_other_buttons_still_do_not_ask(monkeypatch, role, title):
    as_brain_host(monkeypatch, "macos")
    el = {"x": 1, "y": 1, "w": 9, "h": 9, "role": role, "title": title}
    gate = SafetyGate(FakeDecider({"risk": 0}), platform="macos")
    cmd = Command("el_press", {"element": el}, "press #1", 0)
    assert asyncio.run(gate.assess(cmd, None, "", targets=[el])).action == "allow"


def test_the_mark_survives_the_wire():
    from freefall.elements import parse_table

    e = {"n": 1, "role": "AXButton", "title": "Close", "x": 1, "y": 1, "w": 9, "h": 9, "closes": "tab"}
    t = parse_table({"table": "t1", "frame_seq": 1, "frame": [100, 100], "elements": [e, {**e, "n": 2, "closes": "x"}]})
    assert t.elements[1]["closes"] == "tab" and "closes" not in t.elements[2]
