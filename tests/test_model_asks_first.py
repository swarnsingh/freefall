"""`ask` in front of a line: the model that chose a step can only make the gate
stricter. Fake planner and client; no network and no input."""

import asyncio

import pytest

from brain_host import as_brain_host
from freefall.commands import Command, Rejected, parse_all
from freefall.decide.fake import FakeDecider
from freefall.elements import ElementTable
from freefall.safety.gate import SafetyGate
from test_brain import _clicks
from test_review_fixes import moving

ODD = {"role": "AXButton", "title": "Hoist the mainsail", "x": 100, "y": 100, "w": 60, "h": 24}


def one(text, **kw):
    out = parse_all(text + "\n", width=1280, height=831, **kw)
    return out[0] if out else None


def test_ask_is_read_only_in_front_of_a_command():
    table = ElementTable("t", 1, 1280, 831, {4: ODD})
    p = one("ask press #4", elements=table)
    assert p.verb == "el_press" and p.asks and p.raw == "press #4", "the app never sees the word"
    assert one("ask click 30 20").asks and one("ask first: click 30 20").asks
    assert one("ask click 500 500", space="norm1000").asks, "kept when the coordinates are converted"
    assert not one("click 30 20").asks and not one('type "ask press #4"').asks
    assert one("ask the user which one") is None and one("Ask press the button") is None
    assert isinstance(one("ask click 9000 9000"), Rejected)


def test_a_marked_step_asks_and_a_no_stops_it():
    result, asked, _, backend = moving('ask click 110 110\ndone "x"\n', element=ODD, confirm=False)
    assert len(asked) == 1 and "marked" in asked[0] and _clicks(backend) == 0


def test_the_same_step_unmarked_runs():
    _, asked, _, backend = moving('click 110 110\ndone "x"\n', element=ODD)
    assert not asked and _clicks(backend) == 1


def test_a_marked_step_that_shows_nothing_is_not_done():
    result, *_ = moving('ask click 110 110\ndone "x"\n', element=ODD)
    assert result.status == "unverified"


@pytest.mark.parametrize("asks", [True, False])
@pytest.mark.parametrize("title,want", [("Delete", "confirm"), ("Hoist the mainsail", None)])
def test_the_mark_never_loosens_a_rule(monkeypatch, asks, title, want):
    as_brain_host(monkeypatch, "macos")
    gate = SafetyGate(FakeDecider({"risk": 0}), platform="macos", confirmations=False)
    cmd = Command("click", {"x": 110, "y": 110, "button": "left", "count": 1}, "click 110 110", 0, asks=asks)
    el = {**ODD, "title": title}

    async def run():
        return gate.ordered_verdict(cmd, await gate.assess(cmd, targets=[el]))

    v = asyncio.run(run())
    assert v.action == (want or ("confirm" if asks else "allow"))
    denied = gate.ordered_verdict(cmd, type(v)("deny", "no", 0, 0, ""))
    assert denied.action == "deny"


def test_the_safety_event_never_says_allow_before_the_question(monkeypatch):
    """`ask type ...` into a field that turned out fine: only the model's mark
    asks, and the event before the question must already say so."""
    from test_gate_type_after_click import _finalize, _gate

    as_brain_host(monkeypatch, "macos")
    gate, asked, report = _gate(monkeypatch, focus="AXTextField")
    events = []

    async def emit(kind, **data):
        events.append((kind, data.get("outcome")))

    monkeypatch.setattr(gate.s, "emit", emit)
    monkeypatch.setattr("test_gate_type_after_click.parse_line", lambda line: one(line))
    v = _finalize(gate, report, 'ask type "hello"')
    assert events == [("computer.safety.finished", "confirm")]
    assert v.action == "deny" and asked == ['type "hello"']


def test_the_question_says_why():
    from freefall.safety.gate import ASKS_REASON
    from freefall.server.dispatch import spoken_question

    assert spoken_question(ASKS_REASON) == "This step may be hard to undo. Go ahead? Say yes or no."


def test_a_button_nobody_knows_is_marked_for_the_planner():
    from freefall.elements import ElementTable

    def line(role, title, **kw):
        return ElementTable("t", 1, 100, 100, {1: {"role": role, "title": title, "x": 1, "y": 1, "w": 9, "h": 9, **kw}}).lines(marks=True)[0]

    for name in ("Cull animal", "Lift ban", "Administer dose"):
        assert "(ask?)" in line("AXButton", name), name
    # Known either way, no button at all, or closing something: no mark.
    for role, name in (("AXButton", "Send"), ("AXButton", "Back"), ("AXButton", "Show filters"), ("AXLink", "Cull animal"), ("AXTextField", "Dose"), ("AXButton", "7")):
        assert "(ask?)" not in line(role, name), name
    assert "(ask?)" not in line("AXButton", "Shut", closes="tab")


@pytest.mark.parametrize(
    "name,dialog",
    [("Poke", ""), ("Raise hand to all", ""), ("Swipe right to apply", ""), ("Preheat to 425", ""), ("Run all cells", ""), ("Scale to zero", ""),
     ("Gimme!", "Confirm purchase: 1 x Sneaker Drop, $180"), ("I'm in", "RSVP to Sam's wedding"), ("Move money", "Transfer $500 from Checking to Savings")],
)
def test_kinds_of_action_ask_whatever_the_button_is_called(name, dialog):
    from freefall.safety.critical import classify

    assert classify("AXButton", [name], dialog)


@pytest.mark.parametrize(
    "name,dialog",
    [("Back to all", ""), ("Swipe up to see more", ""), ("File size", ""), ("Commit history", ""), ("Cancel", "Transfer $500 from Checking to Savings"),
     ("Change amount", "Transfer $500 from Checking to Savings"), ("View details", "Order total: $20")],
)
def test_looking_around_does_not_ask(name, dialog):
    from freefall.safety.critical import classify

    assert classify("AXButton", [name], dialog) is None


def test_words_of_the_task_do_not_make_every_known_control_ask(monkeypatch):
    """A long office task names payments and saving; its drop-downs and links are still only that."""
    from freefall.decide.local import LocalDecider

    as_brain_host(monkeypatch, "macos")
    task = "Compare the invoices with the payments on the Bank page, set the wrong ones to Disputed, then save"
    gate = SafetyGate(LocalDecider(), platform="macos")

    def verdict(line, role, title):
        el = {"role": role, "title": title, "x": 100, "y": 100, "w": 60, "h": 24}
        table = ElementTable("t", 1, 1280, 831, {4: el})
        return asyncio.run(gate.assess(one(line, elements=table), context=task, targets=[el] if title else [])).action

    for role, title in (("AXPopUpButton", "Month"), ("AXLink", "Next page"), ("AXLink", "INV-2051")):
        assert verdict("press #4", role, title) == verdict("click 130 112", role, title) == "allow", title
    assert verdict("press #4", "AXButton", "Send reminder") == "confirm"
    assert verdict("click 130 112", "", "") == "confirm", "nothing is known about the target: the task decides"
