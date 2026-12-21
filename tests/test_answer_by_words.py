"""PR #1 follow-up: a prompt with Yes and No takes the answer by words (typed or
spoken), not only by a click, and never starts a task of its own."""

import asyncio
from types import SimpleNamespace

from freefall.server.session import Session


def _stub(key=None, names=None):
    resolved, answered, said = [], [], []

    async def emit(kind, **data):
        said.append((kind, data))

    async def answer_choice(pick):
        answered.append(pick)

    st = SimpleNamespace(
        voice_confirm=key,
        resolve=lambda k, v: resolved.append((k, v)),
        open_choice=lambda: names or [],
        answer_choice=answer_choice,
        emit=emit,
    )
    return st, resolved, answered


def run(st, text):
    return asyncio.run(Session.answer_by_words(st, text))


def test_yes_answers_the_waiting_confirmation():
    st, resolved, _ = _stub(key="k1")
    assert run(st, "yes") is True and resolved == [("k1", True)]


def test_no_answers_it_too():
    st, resolved, _ = _stub(key="k1")
    assert run(st, "no") is True and resolved == [("k1", False)]


def test_a_yes_with_nothing_waiting_is_not_an_answer():
    st, resolved, _ = _stub(key=None)
    assert run(st, "yes") is False and resolved == []


def test_a_long_new_request_is_not_an_answer():
    st, resolved, _ = _stub(key="k1")
    assert run(st, "open Safari and search for kites") is False and resolved == []


def test_an_unclear_short_reply_asks_again_and_keeps_waiting():
    st, resolved, _ = _stub(key="k1")
    spoken = []

    async def emit(kind, **data):
        spoken.append((kind, data))

    st.emit = emit
    assert run(st, "hmm maybe") is True and resolved == []
    assert spoken and spoken[0][0] == "say" and "Yes or no" in spoken[0][1]["text"]


def test_a_named_button_answers_the_apps_question():
    st, resolved, answered = _stub(names=["Delete", "Cancel", "Save"])
    assert run(st, "cancel") is True and answered == ["Cancel"] and resolved == []


def test_an_unclear_button_answer_presses_nothing():
    st, _, answered = _stub(names=["Delete", "Cancel", "Save"])
    assert run(st, "don't click save") is False and answered == []
