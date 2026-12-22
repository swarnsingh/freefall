"""Asking which one is meant, and handing sign-in to the user: neither is a
finished task, and neither sends any input."""

import asyncio

import pytest

from freefall import instant
from freefall.brain.prompt import system_prompt
from freefall.decide.fake import FakeDecider
from test_brain import _live


def run(script, task):
    brain, provider, backend, _ = _live(script, decider=FakeDecider({"risk": 0, "step_done": 0.95}))
    return asyncio.run(brain.run(task)), provider, backend


@pytest.mark.parametrize("ending", ["", 'done "asked which result"\n'])
def test_an_unclear_target_ends_as_a_question(ending):
    task = "Open the travel result"
    assert instant.match(task) is None  # not an app called "travel result"
    result, provider, backend = run('say "Which travel result do you mean?"\n' + ending, task)
    assert result.status == "asked" and result.summary == "Which travel result do you mean?"
    assert len(provider.calls) == 1 and not backend.posted


def test_sign_in_is_handed_to_the_user_without_input():
    said = "Chrome shows a sign-in page for travel.example. Please sign in, then tell me to continue."
    result, provider, backend = run(f'say "{said}"\n', "Open my bookings on travel.example")
    assert result.status == "asked" and result.summary == said
    assert len(provider.calls) == 1 and not backend.posted


def test_a_statement_with_done_is_still_not_a_finished_action():
    result, provider, backend = run('say "Opened it."\ndone "opened"\n', "Open the travel result")
    assert result.status == "unverified" and not backend.posted
    assert len(provider.calls) == 2  # told once, not on every turn


def test_a_question_after_an_action_does_not_hide_the_checks():
    result, _, _ = run('click 5 5\nsay "Anything else?"\ndone "opened"\n', "Open the travel result")
    assert result.status != "asked"


def test_the_planner_is_told_to_leave_sign_in_to_the_user():
    text = system_prompt()
    assert "sign-in page, password, one-time code, CAPTCHA" in text and "Use say alone" in text
