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


def test_anything_else_said_while_running_joins_the_job_instead_of_cancelling_it(tmp_path, monkeypatch):
    async def script(say, s):
        await say("input.text.append", text="make a chart of sales")
        await say("input.text.append", text="open Notes")

    started, _ = run(tmp_path, monkeypatch, script)
    assert [x["text"] for x in started] == ["make a chart of sales"] * 2
    note = started[1]["notes"][-1]
    assert "open Notes" in note and "finish the current task first" in note and "click #4" in note


def test_words_that_drop_the_job_replace_it_and_stop_only_stops(tmp_path, monkeypatch):
    async def script(say, s):
        await say("input.text.append", text="make a chart of sales")
        await say("input.text.append", text="forget that, open Notes")
        await say("input.text.append", text="stop")
        assert not s.turn_busy()

    started, _ = run(tmp_path, monkeypatch, script)
    assert [x["text"] for x in started] == ["make a chart of sales", "forget that, open Notes"]


@pytest.mark.parametrize("how", ["button", "takeover"])
@pytest.mark.parametrize("words", ["Continue", "ok, carry on please", "continue with the task", "aage badho"])
def test_continue_goes_on_with_the_job_the_user_stopped(tmp_path, monkeypatch, how, words):
    async def script(say, s):
        await say("input.text.append", text="make a chart of sales")
        if how == "button":
            await s.stop()
        else:
            await say("computer.input.nack", scope="user-input", cmd_ids=[], released=[])
        assert not s.turn_busy()
        await say("input.text.append", text=words)
        await say("input.text.append", text="continue")  # already at it: nothing restarts

    started, client = run(tmp_path, monkeypatch, script)
    assert [x["text"] for x in started] == ["make a chart of sales"] * 2
    assert started[1]["key"] is not None and started[1]["user"] is True
    assert "do not repeat these): click #4" in started[1]["notes"][-1]
    assert "press #7" in started[1]["notes"][-1]


def test_continue_with_nothing_kept_or_after_another_job_is_an_ordinary_request(tmp_path, monkeypatch):
    async def script(say, s):
        await say("input.text.append", text="continue")

    started, _ = run(tmp_path, monkeypatch, script)
    assert [(x["text"], x["key"]) for x in started] == [("continue", None)]


def test_an_update_with_nothing_running_starts_normally(tmp_path, monkeypatch):
    async def script(say, s):
        await say("input.text.append", text="make it bigger")

    started, _ = run(tmp_path, monkeypatch, script)
    assert [x["text"] for x in started] == ["make it bigger"] and started[0]["notes"] == []


def test_only_a_spoken_request_tells_the_planner_that_words_can_be_misheard(tmp_path, monkeypatch):
    from freefall.server.session import SPOKEN_NOTE

    async def script(say, s):
        await say("input.text.append", text="flights to Jaipur")
        await s.stop()
        await s.heard("flights to Jay poor")
        await s.stop()
        await say("input.text.append", text="flights to Goa")

    started, _ = run(tmp_path, monkeypatch, script)
    assert [SPOKEN_NOTE in x["notes"] for x in started] == [False, True, False]


@pytest.mark.parametrize("words", ["send it", "ok, go ahead", "yes, send it please", "looks good, send it", "bhej do"])
def test_the_last_step_without_a_yes_leaves_the_work_ready_for_go_ahead(tmp_path, monkeypatch, words):
    from freefall.server.session import READY

    said = []

    async def script(say, s):
        real = s.emit

        async def emit(kind, **data):
            said.append(data.get("text")) if kind == "say" else None
            await real(kind, **data)

        monkeypatch.setattr(s, "emit", emit)
        await say("input.text.append", text="reply to Lena that Friday works")
        await s.left_ready()  # what dispatch.ask does on a no or no answer
        await s.stop()  # and the job ends
        await say("input.text.append", text=words)

    started, _ = run(tmp_path, monkeypatch, script)
    assert said == [READY]
    assert [x["text"] for x in started] == ["reply to Lena that Friday works"] * 2
    note = started[1]["notes"][-1]
    assert "do only the last step (with ask)" in note and "click #4" in note and "Unknown whether" not in note


def test_send_it_while_the_job_runs_is_an_update_not_ignored(tmp_path, monkeypatch):
    async def script(say, s):
        await say("input.text.append", text="write to Lena that Friday works")
        await say("input.text.append", text="send it")

    started, _ = run(tmp_path, monkeypatch, script)
    assert len(started) == 2 and "send it" in started[1]["notes"][-1]
