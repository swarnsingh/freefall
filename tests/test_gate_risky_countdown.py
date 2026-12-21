"""With confirmations off, a risky line (send, delete, pay) is not asked
about but waits a short countdown the user can cancel; with confirmations on
nothing changes: the user is asked."""

import asyncio
import time

import pytest

from freefall.commands import parse_line
from freefall.config import Config
from freefall.safety.gate import SafetyGate, Verdict
from freefall.server import dispatch
from freefall.server.session import Session
from test_safety_tasks_capture import FakeDecider


def run(coro):
    return asyncio.run(coro)


def test_confirmations_off_marks_risky_lines_for_a_countdown():
    off = SafetyGate(FakeDecider({"risk": 4}), live=True, confirmations=False, platform="macos")
    v = run(off.check(parse_line("press cmd+delete")))
    assert v.action == "allow" and v.countdown
    on = SafetyGate(FakeDecider({"risk": 4}), live=True, confirmations=True, platform="macos")
    on.confirm = None  # nobody answers: "no"
    v = run(on.check(parse_line("press cmd+delete")))
    assert v.action == "deny" and not v.countdown


def test_a_safe_line_has_no_countdown():
    off = SafetyGate(FakeDecider({"risk": 0}), live=True, confirmations=False, platform="macos")
    v = run(off.check(parse_line("click 10 10")))
    assert v.action == "allow" and not v.countdown


def _gate(monkeypatch, mode="drive"):
    s = Session(Config(provider="fake", decider="fake"))
    s.mode = mode
    s.cmd_id = "c1"
    s.platform = "macos"
    said = []

    async def emit(kind, **data):
        if kind == "say":
            said.append(data["text"])

    monkeypatch.setattr(s, "emit", emit)
    gate = s.brain().gate
    gate.confirmations = False
    return gate, said


def test_the_risky_line_runs_after_the_countdown(monkeypatch):
    monkeypatch.setattr(dispatch, "RISKY_COUNTDOWN_S", 0.2)
    gate, said = _gate(monkeypatch)

    async def go():
        t0 = time.monotonic()
        v = await gate.finalize(parse_line("press cmd+return"), Verdict("confirm", "sends: cmd+return"))
        return v, time.monotonic() - t0

    v, waited = run(go())
    assert v.action == "allow" and waited >= 0.2
    assert said and "Say stop" in said[0]


def test_a_stop_during_the_countdown_means_it_never_runs(monkeypatch):
    monkeypatch.setattr(dispatch, "RISKY_COUNTDOWN_S", 5)
    gate, said = _gate(monkeypatch)

    async def go():
        task = asyncio.create_task(gate.finalize(parse_line("press cmd+return"), Verdict("confirm", "sends")))
        await asyncio.sleep(0.05)
        task.cancel()  # what a stop does to the running task
        with pytest.raises(asyncio.CancelledError):
            await task

    run(go())
    assert said  # the user was told what was about to happen


def test_dry_run_has_no_countdown(monkeypatch):
    monkeypatch.setattr(dispatch, "RISKY_COUNTDOWN_S", 5)
    gate, said = _gate(monkeypatch, mode="dry-run")

    async def go():
        async with asyncio.timeout(1):
            return await gate.finalize(parse_line("press cmd+return"), Verdict("confirm", "sends"))

    run(go())
    assert said == []
