"""An update said or typed while a task runs steers it instead of replacing it."""

import asyncio
import json
from types import SimpleNamespace

import pytest

from freefall.server.session import is_steer
from test_routines import App


@pytest.mark.parametrize(
    "text",
    ["keep the chart, but move the legend right", "actually use the blue one", "no, the second result",
     "also add a title", "make it bigger", "the other one please", "not that one"],
)
def test_updates_steer(text):
    assert is_steer(text)


@pytest.mark.parametrize("text", ["open Notes", "search for Jev", "close the tab", "no", "wait", "notify me"])
def test_new_requests_and_one_word_answers_do_not(text):
    assert not is_steer(text)


def run(tmp_path, monkeypatch, script):
    async def go():
        client = App(tmp_path)
        s = client.session
        await s.create(dict(mode="background", modes=["background"], target_app="FixtureApp"))
        started = []

        async def start(text, mode=None, provider=None, decider=None, key=None, user=False):
            started.append(dict(text=text, key=key, user=user, notes=list(s.draw_notes)))
            s.draw_notes = []
            if key is None:
                key = s.tasks.add(text, activate=True).id
                if user:
                    s.user_tasks.add(key)
            s.current = key
            s.planning = SimpleNamespace(confirmed=['click #4 (ok)'], in_flight="press #7")
            s.job = asyncio.create_task(asyncio.sleep(30))  # the task keeps running

        monkeypatch.setattr(s, "start", start)

        async def say(kind, **data):
            await s.receive(json.dumps(dict(type=kind, data=data)))

        try:
            await script(say, s)
        finally:
            if s.job and not s.job.done():
                s.job.cancel()
            await s.close()
        return started, client

    return asyncio.run(go())


def test_typed_update_replans_the_same_task_with_the_update_and_progress(tmp_path, monkeypatch):
    async def script(say, s):
        await say("input.text.append", text="make a chart of sales")
        first = s.job
        await say("input.text.append", text="keep the chart, but move the legend right")
        assert first.cancelled() or first.done()  # queued work of the old plan is dropped

    started, client = run(tmp_path, monkeypatch, script)
    assert len(started) == 2
    assert started[1]["key"] is not None  # the same task, re-planned (first start made it)
    assert started[1]["text"] == "make a chart of sales" and started[1]["user"] is True
    note = started[1]["notes"][-1]
    assert "'keep the chart, but move the legend right'" in note and "the update wins" in note
    assert "Already done (do not repeat these): click #4" in note
    assert "Unknown whether this last action took effect: press #7" in note


def test_route_correction_cancels_old_plan_and_carries_new_destination(tmp_path, monkeypatch):
    async def script(say, s):
        await say("input.text.append", text="Research Delhi to Jaipur travel in Chrome")
        old = s.job
        await say("input.text.append", text="Actually, research Jaipur to Bangalore instead")
        assert old.cancelled() or old.done()

    started, _ = run(tmp_path, monkeypatch, script)
    assert len(started) == 2
    assert started[1]["key"] is not None
    note = started[1]["notes"][-1]
    assert "Jaipur to Bangalore" in note and "the update wins" in note
    assert "Already done (do not repeat these)" in note


def test_a_new_request_while_running_is_not_treated_as_an_update(tmp_path, monkeypatch):
    async def script(say, s):
        await say("input.text.append", text="make a chart of sales")
        running = s.job
        assert not await s.steer("open Notes")  # left to the usual path
        assert not running.done()  # the running task was not touched

    started, _ = run(tmp_path, monkeypatch, script)
    assert [x["text"] for x in started] == ["make a chart of sales"]


def test_an_update_with_nothing_running_starts_normally(tmp_path, monkeypatch):
    async def script(say, s):
        await say("input.text.append", text="make it bigger")

    started, _ = run(tmp_path, monkeypatch, script)
    assert [x["text"] for x in started] == ["make it bigger"] and started[0]["notes"] == []
