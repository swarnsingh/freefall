"""With confirmations off, a risky line (send, delete, pay) is still asked
about: there is no countdown that lets it run. With nobody to answer it is
refused, and a stop while the question is open means it never runs."""

import asyncio

import pytest

from freefall.commands import parse_line
from freefall.config import Config
from freefall.safety.gate import SafetyGate, Verdict
from freefall.server.session import Session
from test_safety_tasks_capture import FakeDecider


def run(coro):
    return asyncio.run(coro)


def test_confirmations_off_still_asks_about_risky_lines():
    off = SafetyGate(FakeDecider({"risk": 4}), live=True, confirmations=False, platform="macos")
    off.confirm = None  # nobody answers: "no"
    v = run(off.check(parse_line("press cmd+delete")))
    assert v.action == "deny"
    on = SafetyGate(FakeDecider({"risk": 4}), live=True, confirmations=True, platform="macos")
    on.confirm = None
    v = run(on.check(parse_line("press cmd+delete")))
    assert v.action == "deny"


def test_a_safe_line_is_not_asked_about():
    off = SafetyGate(FakeDecider({"risk": 0}), live=True, confirmations=False, platform="macos")
    v = run(off.check(parse_line("click 10 10")))
    assert v.action == "allow"


def _gate(monkeypatch, mode="drive"):
    s = Session(Config(provider="fake", decider="fake"))
    s.mode = mode
    s.cmd_id = "c1"
    s.platform = "macos"
    said = []

    async def emit(kind, **data):
        said.append((kind, data))

    monkeypatch.setattr(s, "emit", emit)
    gate = s.brain().gate
    gate.confirmations = False
    return gate, said


def test_the_risky_line_waits_for_an_answer_and_a_no_stops_it(monkeypatch):
    gate, said = _gate(monkeypatch)
    asked = []

    async def no(cmd, verdict):
        asked.append(cmd.raw)
        return False

    gate.confirm = no
    v = run(gate.finalize(parse_line("press cmd+return"), Verdict("confirm", "sends: cmd+return")))
    assert v.action == "deny" and asked == ["press cmd+return"]


def test_a_stop_while_the_question_is_open_means_it_never_runs(monkeypatch):
    gate, said = _gate(monkeypatch)
    waiting = []

    async def silent(cmd, verdict):
        waiting.append(cmd.raw)
        await asyncio.Event().wait()

    gate.confirm = silent

    async def go():
        task = asyncio.create_task(gate.finalize(parse_line("press cmd+return"), Verdict("confirm", "sends")))
        await asyncio.sleep(0.05)
        assert not task.done()  # no time limit of the gate's own lets it through
        task.cancel()  # what a stop does to the running task
        with pytest.raises(asyncio.CancelledError):
            await task

    run(go())
    assert waiting == ["press cmd+return"]


def test_dry_run_neither_asks_nor_waits(monkeypatch):
    gate, said = _gate(monkeypatch, mode="dry-run")

    async def go():
        async with asyncio.timeout(1):
            return await gate.finalize(parse_line("press cmd+return"), Verdict("confirm", "sends"))

    run(go())
    assert not [kind for kind, _ in said if kind in ("say", "confirm.request")]
