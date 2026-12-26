"""T6: routine schema v2 (slot, expect, version). Typed text is never stored."""

import json

import pytest

from freefall.brain.verify import valid_expect
from freefall.commands import Command, parse_line
from freefall.elements import parse_table
from freefall.tasks.routines import Recording, Routine, RoutineError, supplied_text, template

NEW = dict(n=1, role="AXButton", title="New Note", x=4, y=10, w=60, h=16)
BODY = dict(n=2, role="AXTextArea", title="Body", x=4, y=40, w=200, h=80)
PASSWORD = dict(n=3, role="AXTextField", title="Notes", x=4, y=130, w=80, h=16)
REQUEST = "make a new note saying buy milk tomorrow"


def table(*elements):
    return parse_table(dict(table="t", frame_seq=1, frame=[320, 240], elements=list(elements)))


def command(line, *elements):
    cmd = parse_line(line, width=320, height=240, elements=table(*elements))
    assert isinstance(cmd, Command), cmd
    return cmd


def note_recording(request=REQUEST, text="buy milk tomorrow"):
    rec = Recording(request, "Notes")
    rec.acknowledge(command("press #1", NEW, BODY), expect={"appears": {"role": "AXTextArea"}})
    rec.acknowledge(command(f'type #2 "{text}"', NEW, BODY), expect={"focused_value_contains": "slot:body"})
    return rec


def test_slot_step_never_stores_text():
    plan = note_recording().candidate("done")
    blob = json.dumps(plan.payload())
    assert "milk" not in blob and "tomorrow" not in blob
    assert plan.request == "make a new note saying [body]" and plan.version == 2
    assert plan.steps[1].slot == "body" and plan.steps[1].action == "type"


def test_v1_routine_still_reads():
    old = {"request": "search for Jev", "target": "FixtureApp", "steps": [{"action": "press", "role": "AXButton", "label": "Search"}]}
    plan = Routine.read(old)
    assert plan.version == 1 and "version" not in plan.payload() and plan.payload() == old


def test_secret_like_request_not_recorded():
    rec = note_recording("make a note saying my password is hunter2", "my password is hunter2")
    assert rec.candidate("done") is None


def test_text_the_request_did_not_supply_makes_the_task_unsavable():
    rec = Recording(REQUEST, "Notes")
    rec.acknowledge(command('type #2 "something the model wrote"', NEW, BODY))
    assert rec.candidate("done") is None


def test_expect_roundtrip():
    plan = note_recording().candidate("done")
    again = Routine.read(json.loads(json.dumps(plan.payload())))
    assert again == plan
    assert again.steps[0].expect == {"appears": {"role": "AXTextArea"}}
    assert again.steps[1].expect == {"focused_value_contains": "slot:body"}


@pytest.mark.parametrize(
    "expect,slot,ok",
    [
        ({"appears": {"role": "AXTextArea"}}, None, True),
        ({"appears": {"role": "AXTextArea", "label": "Body"}}, None, True),
        ({"disappears": {"role": "AXButton", "label": "Save"}}, None, True),
        ({"disappears": {"role": "AXButton"}}, None, False),  # needs a label
        ({"focused_value_contains": "slot:body"}, "body", True),
        ({"focused_value_contains": "slot:body"}, None, False),
        ({"focused_value_contains": "buy milk"}, "body", False),  # never literal text
        ({"window_count_delta": 1}, None, True),
        ({"window_count_delta": 0}, None, False),
        ({"none": True}, None, True),
        ({"appears": {"role": "AXButton"}, "none": True}, None, False),
        ({"run": "rm -rf /"}, None, False),
        (None, None, False),
    ],
)
def test_valid_expect_is_a_closed_set(expect, slot, ok):
    assert valid_expect(expect, slot) is ok


def read_with(step_extra, request="make a new note saying [body]"):
    step = {"action": "type", "role": "AXTextArea", "label": "Body", **step_extra}
    return {"request": request, "target": "Notes", "version": 2, "steps": [step]}


def test_reading_refuses_a_bad_slot_or_expect():
    Routine.read(read_with({"slot": "body"}))
    for extra in ({"slot": "Body Text"}, {"slot": "body", "word": 3}, {"slot": "body", "expect": {"x": 1}}):
        with pytest.raises(RoutineError):
            Routine.read(read_with(extra))
    with pytest.raises(RoutineError, match="names its slot|slot"):
        Routine.read(read_with({"slot": "body"}, request="make a new note saying hello"))
    with pytest.raises(RoutineError):
        Routine.read({**read_with({"slot": "body"}), "version": 3})
    # A slot only belongs on a type step in a text area or field.
    bad = {"request": "x [body]", "target": "T", "steps": [{"action": "press", "role": "AXButton", "label": "Go", "slot": "body"}]}
    with pytest.raises(RoutineError):
        Routine.read(bad)


def test_slot_text_helpers():
    assert supplied_text("make a note saying buy milk") == "buy milk"
    assert supplied_text('write "hello there" in a new note') == "hello there"
    assert supplied_text("open Notes") is None
    assert template("make a note saying Buy Milk", "buy milk", "body") == "make a note saying [body]"


def test_a_slot_step_is_not_resolved_without_the_request_text():
    plan = note_recording().candidate("done")
    assert plan.steps[1].resolve(table(NEW, BODY), plan.request) is None
