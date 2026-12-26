"""T7: replay fills slots from the request and checks each step's expectation."""

import asyncio

import pytest

from freefall.server import routines
from freefall.tasks.routines import Routine
from test_routines import app
from test_routine_steps import table

NEW = dict(n=1, role="AXButton", title="New Note", x=4, y=10, w=60, h=16)
BODY = dict(n=2, role="AXTextArea", title="Body", x=4, y=40, w=200, h=80)
SHEET = dict(n=5, role="AXStaticText", title="Saved", x=4, y=130, w=60, h=16)


def note_plan(expect_first=None):
    first = {"action": "press", "role": "AXButton", "label": "New Note"}
    if expect_first:
        first["expect"] = expect_first
    return {
        "request": "make a new note saying [body]", "target": "FixtureApp", "version": 2,
        "steps": [first, {"action": "type", "role": "AXTextArea", "label": "Body", "slot": "body"}],
    }


def test_replay_fills_slot_from_request(tmp_path, monkeypatch):
    async def run():
        async with app(tmp_path, monkeypatch) as client:
            client.frame(NEW, BODY)
            await client.register(note_plan(), name="new note")
            client.after = lambda c: c.frame(NEW, BODY)
            done = await client.ask("run new note saying buy milk tomorrow")
            assert done["state"] == "done"
            assert client.lines == ["press #1", 'type #2 "buy milk tomorrow"']

    asyncio.run(run())


def test_replay_without_text_for_the_slot_hands_off_before_acting():
    routine = Routine.read(note_plan())
    assert routines.slots_for(routine, "run new note") is None
    assert routines.slots_for(routine, "run new note saying hi") == {"body": "hi"}
    assert routines.slots_for(Routine.read({"request": "x", "target": "T", "steps": [{"action": "press", "role": "AXButton", "label": "Go"}]}), None) == {}


def test_match_finds_a_slot_routine_by_its_name_prefix_only():
    rs = routines.catalog({"routines": [{"name": "new note", "plan": note_plan()}]})
    assert routines.match(rs, "run new note saying buy milk") is rs["new note"]
    assert routines.match(rs, "run new note") is rs["new note"]  # exact still works
    assert routines.match(rs, "run newer note saying hi") is None
    plain = routines.catalog({"routines": [{"name": "go", "plan": {"request": "x", "target": "T", "steps": [{"action": "press", "role": "AXButton", "label": "Go"}]}}]})
    assert routines.match(plain, "run go now please") is None  # only slot routines take trailing words


class Brain:
    """What _confirm_step and handoff read."""

    def __init__(self, frames, tables, dry_run=False):
        self.cfg = type("C", (), {"dry_run": dry_run, "app_response_timeout_s": 0.05})()
        self.ring = type("R", (), {})()
        self._frames = frames
        self.attempted_step = None
        self.timings = []
        self.elements = type("E", (), {})()
        self.elements.wait_for = lambda seq, w, h, timeout=None: _result(tables.pop(0) if tables else None)
        self.ring.newest = lambda: frames[-1]
        self.ring.wait_for = lambda pred, timeout: _result(frames[-1] if pred(frames[-1]) else None)


async def _result(value):
    return value


class F:
    def __init__(self, seq):
        self.seq, self.width, self.height = seq, 320, 240


def test_a_mismatch_is_not_ok_and_a_missing_screen_is_unknown():
    step = Routine.read(note_plan({"appears": {"role": "AXTextArea"}})).steps[0]
    before = table(NEW)
    ok = asyncio.run(routines._confirm_step(Brain([F(2)], [table(NEW, BODY)]), step, before, F(1), {}))
    assert ok == "ok"
    miss = asyncio.run(routines._confirm_step(Brain([F(2)], [table(NEW)]), step, before, F(1), {}))
    assert miss == "mismatch"
    stale = asyncio.run(routines._confirm_step(Brain([F(1)], []), step, before, F(1), {}))
    assert stale == "unknown"  # no newer frame arrived


def test_a_dry_run_cannot_change_the_screen_so_it_is_not_checked():
    step = Routine.read(note_plan({"appears": {"role": "AXTextArea"}})).steps[0]
    assert asyncio.run(routines._confirm_step(Brain([F(1)], [], dry_run=True), step, table(NEW), F(1), {})) == "ok"


def test_replay_mismatch_hands_off(tmp_path, monkeypatch):
    # The first step's expectation (a text field named Never appears) is not
    # met, so the replay stops there: the second step is not run, the planner
    # is told the first was attempted with an unknown result, and the typed
    # text from the request reaches only the planner's own task line.
    from freefall.providers.fake import FakeProvider

    async def run():
        async with app(tmp_path, monkeypatch, mode="background") as client:
            planner = FakeProvider(script=['done "checked"\n'])
            monkeypatch.setattr("freefall.server.session.get_provider", lambda *_: planner)
            client.frame(NEW, BODY)
            await client.register(note_plan({"appears": {"role": "AXTextField", "label": "Never"}}), name="new note")
            client.after = lambda c: c.frame(NEW, BODY)
            done = await client.ask("run new note saying buy milk tomorrow")
            assert done["state"] == "done"
            assert client.lines[0] == "press #1" and not any(line.startswith("type") for line in client.lines)
            assert len(planner.calls) == 1
            prompt = planner.calls[0]["messages"][1].content
            assert "attempted, result unknown" in prompt and "0 of 2 actions already completed" in prompt
            assert "buy milk tomorrow" in prompt  # the real request, as the task

    asyncio.run(run())


def test_handoff_names_the_attempted_step_and_does_not_count_it_done():
    routine = Routine.read(note_plan({"appears": {"role": "AXTextArea"}}))
    brain = Brain([F(1)], [])
    brain.timings = [type("T", (), {"extra": {}})()]
    brain.attempted_step = 1
    text = routines.handoff(brain, routine)
    assert "0 of 2 actions already completed" in text and "attempted, result unknown" in text
    assert "Do not repeat it unless the screen shows it did not happen" in text
    # A last step with an unknown result is handed off the same way.
    brain.attempted_step = 2
    brain.timings = [type("T", (), {"extra": {}})()] * 2
    assert "1 of 2 actions already completed" in routines.handoff(brain, routine)


def test_the_hint_never_carries_the_typed_text():
    routine = Routine.read(note_plan())
    brain = Brain([F(1)], [])
    brain.timings = [type("T", (), {"extra": {}})()]
    assert "milk" not in routines.handoff(brain, routine)


def test_skill_cannot_carry_confirmed(monkeypatch):
    from contextlib import contextmanager

    from freefall.safety.approval import Approvals

    dont = {"role": "AXButton", "title": "Don't Save", "dialog": "Save changes?"}
    seen = {}

    async def fake_replay(brain, routine, request=None):
        seen["still_approved"] = brain.gate.approvals.take(dont)
        return None

    monkeypatch.setattr(routines, "_replay", fake_replay)

    class Gate:
        approvals = Approvals()

    class Brain2:
        gate = Gate()
        killswitch = type("K", (), {"stopped": False})()
        executor = type("X", (), {"s": type("S", (), {"guard_tripped": lambda self: False, "stopping": False})()})()

        @contextmanager
        def acting(self):
            yield

    Gate.approvals.grant(dont)
    assert asyncio.run(routines.replay(Brain2(), Routine.read(note_plan()), "run new note saying hi")) is None
    assert seen["still_approved"] is False  # an approval granted before a replay is gone


def test_gate_still_runs_each_step_of_a_v2_skill(tmp_path, monkeypatch):
    plan = {
        "request": "send [body]", "target": "FixtureApp", "version": 2,
        "steps": [{"action": "press", "role": "AXButton", "label": "Send"},
                  {"action": "type", "role": "AXTextArea", "label": "Body", "slot": "body"}],
    }

    async def run():
        async with app(tmp_path, monkeypatch, mode="background") as client:
            client.frame(dict(NEW, title="Send"), BODY)
            await client.register(plan, name="send note")
            client.approve = False
            done = await client.ask("run send note saying hello")
            assert len(client.data("confirm.request")) == 1  # the Send press asked
            assert done["state"] == "stopped" and client.lines == []

    asyncio.run(run())
