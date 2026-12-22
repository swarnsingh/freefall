"""Stage 1: "Done" needs something on screen that shows it. Fake planner, fake
browser, fake client; no network and no input."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from freefall.brain import RunResult
from freefall.config import Config
from freefall.server.session import Session
from test_brain import make
from test_browser_check import ASK, START, planned, results
from test_instant import NoNetwork, ack, client, page_moved, send, until


def test_results_that_were_already_open_do_not_prove_a_new_search(monkeypatch):
    """The live false Done: the page for the same words was on screen before."""
    result, _ = planned(monkeypatch, 'click 10 10\ndone "searched"\n', results(), task=ASK)
    assert result.status != "done"


def test_a_confident_checker_cannot_pass_a_search_that_did_not_happen(monkeypatch):
    result, _ = planned(monkeypatch, 'click 10 10\ndone "searched"\n', START, task=ASK, early=0.5)
    assert result.status != "done"


def test_a_new_results_page_is_done(monkeypatch):
    result, _ = planned(monkeypatch, 'click 10 10\ndone "searched"\n', START, results(), task=ASK)
    assert result.status == "done"


@pytest.mark.parametrize("then", ["gray", None])
def test_a_click_is_done_only_when_the_screen_changes(monkeypatch, then):
    NoNetwork(monkeypatch)

    async def run():
        async with client("drive") as (ws, s):
            s.cfg.app_response_timeout_s = 0.3
            await send(ws, "input.text.append", text="click", pointer=dict(x=110, y=60))
            await ack(ws, (await until(ws, "computer.commands"))["cmds"][0])
            if then:
                await page_moved(ws, s, then)
                await until(ws, "task.updated", title="click", state="done")
            else:
                await until(ws, "error", code="instant")
                await asyncio.wait_for(s.job, 2)
                assert s.stopped

    asyncio.run(run())


@pytest.mark.parametrize("status", ["asked", "unverified", "failed"])
def test_the_app_never_hears_done_for_a_run_that_did_not_finish(status):
    async def run():
        s = Session(Config())
        s.ws = object()  # a connected app: without one nothing is published
        s.emit = AsyncMock()
        try:
            task = s.tasks.add("Prepare a draft", activate=True)
            s.current = task.id

            async def ends(_):
                s.tasks.done(task.id)  # the planner's own early `task done`
                await s.publish_tasks()
                return RunResult(status, summary="Which folder?", turns=1)

            await s.plan(SimpleNamespace(run=ends, cfg=SimpleNamespace(guide=False), said=[]), task)
            states = [c.kwargs["state"] for c in s.emit.await_args_list if c.args == ("task.updated",)]
            assert states and "done" not in states
        finally:
            await s.close()

    asyncio.run(run())


@pytest.mark.parametrize(
    "task,app,page,needed",
    [
        ("search for blue shoes", "Notes", None, False),  # inside an app: there is no results page
        ("search for blue shoes", "Google Chrome", None, True),
        ("search for blue shoes", None, None, True),  # unknown app: the strict check
        ("search for blue shoes", "Some New Browser", START, True),  # it showed a web page
        ("search Google for blue shoes", "Notes", None, True),
        ("open the plan", "Google Chrome", None, False),
    ],
)
def test_only_a_web_search_needs_a_results_page(task, app, page, needed):
    brain, *_ = make('done "x"\n')
    brain.task, brain._page_before = task, page
    brain.notes_app = lambda front=None: app
    assert brain._needs_results_page() is needed


@pytest.mark.parametrize("second", ['press #2\ndone "x"\n', 'done "x"\n'])
def test_a_sure_checker_cannot_pass_a_step_that_changed_nothing(second):
    """Found by the trials: "done" was refused because nothing changed, and
    then taken on the next turn, on the checker's word alone."""
    from freefall.decide.fake import FakeDecider
    from test_brain import _live

    brain, _, _, _ = _live(
        ['click 10 10\ndone "x"\n', second.replace("press #2", "click 20 20")],
        decider=FakeDecider({"risk": 0, "step_done": 0.99}),
    )
    result = asyncio.run(brain.run("make it bold"))
    assert result.status != "done", result
