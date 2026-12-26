"""A question gets its answer as text, also with no picture of the screen
(live: permissions were off, "are you listening to me?" got only an error)."""

import asyncio

import pytest
from test_brain import make

from freefall.brain import loop
from freefall.brain.loop import NO_SCREEN, is_question
from freefall.capture.ring import FrameRing


def blind(script, monkeypatch):
    brain, provider, backend, _ = make(script)
    brain.ring = FrameRing()

    async def none(timeout=None):
        return None

    monkeypatch.setattr(brain.ring, "wait_first", none)
    return brain, provider, backend


@pytest.mark.parametrize("text", [
    "Can you respond? Are you listening to me or not?", "What is the capital of France", "hey, who wrote Hamlet",
    "tell me the capital of Japan", "is it Tuesday",
])
def test_questions(text):
    assert is_question(text)


@pytest.mark.parametrize("text", ["open Safari", "search for flights to Goa", "close this tab", "write a note"])
def test_actions_are_no_questions(text):
    assert not is_question(text)


def test_a_question_is_answered_without_the_screen(monkeypatch):
    brain, provider, backend = blind("Yes, I can hear you.\n", monkeypatch)
    result = asyncio.run(brain.run("Are you listening to me?"))
    assert result.status == "done" and result.summary == "Yes, I can hear you."
    assert not provider.calls[0]["images"] and not backend.posted


def test_command_lines_in_that_answer_never_run(monkeypatch):
    brain, _, backend = blind("click 10 10\n", monkeypatch)
    asyncio.run(brain.run("What is this?"))
    assert not backend.posted and not brain.confirmed


def test_an_action_says_what_to_turn_on(monkeypatch):
    brain, provider, _ = blind("click 10 10\n", monkeypatch)
    result = asyncio.run(brain.run("open Safari"))
    assert result.status == "error" and result.error == NO_SCREEN and not provider.calls


def test_a_failed_model_still_says_what_to_turn_on(monkeypatch):
    brain, provider, _ = blind("x", monkeypatch)

    async def broken(*a, **k):
        raise RuntimeError("down")
        yield ""

    monkeypatch.setattr(provider, "stream", broken)
    assert asyncio.run(brain.run("Are you there?")).error == NO_SCREEN
    assert loop.UNSEEN_TIMEOUT_S <= 30
