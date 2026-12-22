"""An explicit close request still crosses the independent close safety gate.

The user's instruction selects the target; it is not the gate's approval.
These tests use fake decisions and post no desktop input.
"""

import asyncio

import pytest

from brain_host import as_brain_host
from freefall import instant
from freefall.commands import parse_line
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
