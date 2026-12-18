"""Moving the mouse pauses a task; once the pointer is still the app asks to resume it.

`stop` is the real one; only `start` is replaced (it would need a planner),
and it records what a resumed task would be told."""

import asyncio
import json
from types import SimpleNamespace

from freefall.server import session as session_mod
from test_routines import App

PAUSE = dict(scope="user-input", cmd_ids=[], released=[], pause=True)


def run(tmp_path, monkeypatch, script, *, ran=(), in_flight=None):
    async def go():
        client = App(tmp_path)
        s = client.session
        await s.create(dict(mode="background", modes=["background"], target_app="FixtureApp"))
        started, now = [], [100.0]

        def begin(title):
            task = s.tasks.add(title, activate=True)
            s.current = task.id
            s.user_tasks.add(task.id)
            # The running task's planner: what ran and what was in flight.
            s.planning = SimpleNamespace(confirmed=[f"{line} (ok)" for line in ran], in_flight=in_flight)
            return task.id

        real_start = s.start

        async def start(text, mode=None, provider=None, decider=None, key=None, user=False):
            s.paused_by_move = None  # what the real start does first
            started.append((text, key, user, list(s.draw_notes)))
            s.draw_notes = []
            s.current = key

        monkeypatch.setattr(s, "start", start)
        monkeypatch.setattr(s.clock, "now", lambda: now[0])

        async def say(kind, **data):
            await s.receive(json.dumps(dict(type=kind, data=data)))

        try:
            await script(say, now, begin, s)
        finally:
            await s.close()
        assert real_start is not None
        return started

    return asyncio.run(go())


def test_still_pointer_resumes_the_paused_task_with_what_already_ran(tmp_path, monkeypatch):
    keys = []

    async def script(say, now, begin, s):
        keys.append(begin("search for Jev"))
        await say("computer.input.nack", **PAUSE)
        assert s.current is None  # really stopped
        now[0] += 1.2
        await say("task.resume")

    started = run(tmp_path, monkeypatch, script, ran=['type #1 "Jev"'], in_flight="press #2")
    assert len(started) == 1
    text, key, user, notes = started[0]
    assert (text, key, user) == ("search for Jev", keys[0], True)
    note = notes[-1]
    assert session_mod.RESUMED_NOTE in note
    assert 'do not repeat these): type #1 "Jev"' in note
    assert "Unknown whether this last action took effect: press #2" in note


def test_a_click_or_key_takeover_is_not_resumed(tmp_path, monkeypatch):
    async def script(say, now, begin, s):
        begin("search for Jev")
        await say("computer.input.nack", scope="user-input", cmd_ids=[], released=[])
        await say("task.resume")

    assert run(tmp_path, monkeypatch, script) == []


def test_a_new_task_after_the_pause_makes_a_late_resume_do_nothing(tmp_path, monkeypatch):
    async def script(say, now, begin, s):
        begin("search for Jev")
        await say("computer.input.nack", **PAUSE)
        await s.start("open Notes", user=True)  # a new request starts ...
        s.current = None  # ... and finishes
        await say("task.resume")  # the old pause's resume arrives late

    started = run(tmp_path, monkeypatch, script)
    assert [t for t, *_ in started] == ["open Notes"]


def test_two_resumes_inside_the_window_resume_once(tmp_path, monkeypatch):
    async def script(say, now, begin, s):
        begin("search for Jev")
        await say("computer.input.nack", **PAUSE)
        await say("task.resume")
        s.current = None
        await say("task.resume")

    assert len(run(tmp_path, monkeypatch, script)) == 1


def test_a_resume_after_the_window_does_nothing(tmp_path, monkeypatch):
    async def script(say, now, begin, s):
        begin("search for Jev")
        await say("computer.input.nack", **PAUSE)
        now[0] += session_mod.RESUME_WINDOW_S + 1
        await say("task.resume")

    assert run(tmp_path, monkeypatch, script) == []


def test_esc_twice_cancels_a_pending_resume(tmp_path, monkeypatch):
    async def script(say, now, begin, s):
        begin("search for Jev")
        await say("computer.input.nack", **PAUSE)
        await say("computer.input.nack", scope="escape", cmd_ids=[], released=[])
        await say("task.resume")

    assert run(tmp_path, monkeypatch, script) == []
