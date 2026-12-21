"""Resolve a deferred search result by visible row position."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from freefall.brain.loop import Brain, planner_task
from freefall.elements import ElementTable


@pytest.mark.parametrize("labels,opened_value", [
    (("1", "2", "3"), "Opened Jev result 2"),
    (("2", "3", "1"), "Opened Jev result 3"),
    (("2", "2", "3"), "Opened row 2: Jev result 2"),
    (("1", "2", "2"), "Opened row 2: Jev result 2"),
    (("1",), None),
])
@pytest.mark.parametrize("delayed", [False, True])
@pytest.mark.parametrize("task", [
    "Search for Jev, J E V. Then open the second result.",
    "search for Jev and open the second results.",
])
def test_search_handoff_requires_unambiguous_second_row(labels, opened_value, delayed, task):
    table = ElementTable("search", 1, 400, 300, {
        1: {"role": "AXStaticText", "value": "Results for Jev"},
        2: {"role": "AXStaticText", "value": "Nothing opened"},
        **{
            i + 3: {"role": "AXLink", "title": f"Jev result {label}", "y": 30 + 20 * i}
            for i, label in enumerate(labels)
        },
    })
    opened = ElementTable("opened", 1, 400, 300, {
        1: {"role": "AXStaticText", "value": opened_value or ""},
    })
    brain = SimpleNamespace(
        table=table, elements=SimpleNamespace(latest=table),
        cfg=SimpleNamespace(background=True, dry_run=False, app_response_timeout_s=1),
        task_from_partial=False, _ever_mutated=True, _hold=None,
        task=task,
        _frames_held_now=lambda: False, _stopping=lambda: False, clock=SimpleNamespace(now=lambda: 2.0),
        _dispatch=AsyncMock(), _log=lambda *args, **kwargs: None, feedback=[],
        said=[], _turn_verbs=set(),
    )

    intermediate = ElementTable("intermediate", 1, 400, 300, table.elements)

    async def dispatch(cmd, *args):
        brain._last_mutating_cmd = cmd

    brain._dispatch.side_effect = dispatch
    brain.elements.next_table = (
        AsyncMock(return_value=opened) if opened_value else AsyncMock(side_effect=TimeoutError)
    )

    async def settle():
        brain.elements.latest = intermediate if delayed else opened

    brain._settle = settle
    frame = SimpleNamespace(t=1.0, width=400, height=300)
    result = asyncio.run(Brain._search_handoff(brain, 2, frame))

    if opened_value:
        assert result == (1, False)
        assert brain._dispatch.await_args.args[0].as_written == "press #4"
        assert brain._done_summary == "Opened the second search result."
        if delayed:
            brain.elements.next_table.assert_awaited_once_with(intermediate)
        else:
            brain.elements.next_table.assert_not_awaited()
    else:
        assert result == (0, False)
        brain._dispatch.assert_not_awaited()
        assert brain.said == ["I don't see a second result in the current list."]



@pytest.mark.parametrize(("task", "expected"), [
    ("Search for Jev, J E V. Then open the second result.",
     "Search for Jev. Then open the second result."),
    ('Search for "Jev, J E V".', 'Search for "Jev, J E V".'),
    ("Search for Jev, J E X.", "Search for Jev, J E X."),
])
def test_planner_search_spelling(task, expected):
    assert planner_task(task) == expected
