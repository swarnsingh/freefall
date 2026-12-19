"""Typing right after a click, before the turn's table named what the click
focused: the client's focus report, once it postdates the click, decides.
A text input there types without asking; anything else still asks."""

import asyncio
import time

import pytest

from freefall.commands import parse_line
from freefall.config import Config
from freefall.safety.gate import Verdict
from freefall.server import dispatch
from freefall.server.session import Session

UNKNOWN = "the focused element is unknown"


def _gate(monkeypatch, focus=None, report_after=0.0, title=""):
    s = Session(Config(provider="fake", decider="fake"))
    s.mode, s.cmd_id, s.platform = "drive", "c_000000000002", "macos"
    s.serial = 2
    s.focus_moved_t, s.focus_moved_serial = time.monotonic(), 1  # the click ran just now

    async def emit(kind, **data):
        pass

    monkeypatch.setattr(s, "emit", emit)
    gate = s.brain().gate
    asked = []

    async def ask(cmd, v):
        asked.append(cmd.raw)
        return False

    gate.confirm = ask

    async def report():
        await asyncio.sleep(report_after)
        if focus:
            s.state["ax_focus"] = dict(role=focus, title=title, after_cmd="c_000000000001")
            s.state_t = time.monotonic() + dispatch.FOCUS_LAG_S  # arrived after the settling time

    return gate, asked, report


def _finalize(gate, report, line, risk=0.1):
    async def go():
        r = asyncio.create_task(report())
        v = await gate.finalize(parse_line(line), Verdict("confirm", UNKNOWN, risk))
        await r
        return v

    return asyncio.run(go())


@pytest.mark.parametrize("role", ["AXTextArea", "AXTextField", "AXSearchField"])
def test_typing_into_a_reported_text_input_does_not_ask(monkeypatch, role):
    gate, asked, report = _gate(monkeypatch, focus=role, report_after=0.2)
    v = _finalize(gate, report, 'type "Freefall test 123"')
    assert v.action == "allow" and asked == []


def test_a_reported_button_still_asks(monkeypatch):
    gate, asked, report = _gate(monkeypatch, focus="AXButton")
    v = _finalize(gate, report, 'type "Freefall test 123"')
    assert v.action == "deny" and asked == ['type "Freefall test 123"']


def test_no_report_still_asks(monkeypatch):
    gate, asked, report = _gate(monkeypatch)
    gate_wait = gate.reported_focus_wait

    async def short(want):
        return await gate_wait(want, wait_s=0.2)

    gate.reported_focus_wait = short
    v = _finalize(gate, report, 'type "Freefall test 123"')
    assert v.action == "deny" and asked


@pytest.mark.parametrize("line", ['type "hello\\n"', "press return", "press cmd+return"])
def test_a_line_break_or_return_into_a_text_area_still_asks(monkeypatch, line):
    gate, asked, report = _gate(monkeypatch, focus="AXTextArea")
    v = _finalize(gate, report, line)
    assert v.action == "deny" and asked


def test_a_risky_score_still_asks(monkeypatch):
    gate, asked, report = _gate(monkeypatch, focus="AXTextArea")
    v = _finalize(gate, report, 'type "Freefall test 123"', risk=0.9)
    assert v.action == "deny" and asked


def test_return_in_safaris_address_bar_does_not_ask(monkeypatch):
    gate, asked, report = _gate(monkeypatch, focus="AXTextField", title="smart search field")
    v = _finalize(gate, report, "press return")
    assert v.action == "allow" and asked == []


@pytest.mark.parametrize("title", ["Message", "Email address", ""])
def test_return_in_another_text_field_still_asks(monkeypatch, title):
    gate, asked, report = _gate(monkeypatch, focus="AXTextField", title=title)
    v = _finalize(gate, report, "press return")
    assert v.action == "deny" and asked


def test_a_report_read_before_the_click_does_not_count(monkeypatch):
    gate, asked, report = _gate(monkeypatch)
    s = gate.s
    s.state["ax_focus"] = dict(role="AXTextArea", title="", after_cmd="c_000000000000")  # before the click
    s.state_t = time.monotonic() + 5
    gate_wait = gate.reported_focus_wait

    async def short(want):
        return await gate_wait(want, wait_s=0.2)

    gate.reported_focus_wait = short
    v = _finalize(gate, report, 'type "Freefall test 123"')
    assert v.action == "deny" and asked
