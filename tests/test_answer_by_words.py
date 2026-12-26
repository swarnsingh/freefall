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


# --- T12: letters, places, ties, silence ---------------------------------------------------


def test_typed_y_and_n_answer():
    for text, want in (("y", True), ("N", False)):
        st, resolved, _ = _stub(key="k1")
        assert run(st, text) is True and resolved == [("k1", want)]


def test_an_answer_before_any_prompt_is_ignored():
    for text in ("y", "yes", "no", "the first one"):
        st, resolved, answered = _stub()
        assert run(st, text) is False and resolved == [] and answered == []


def test_a_button_can_be_named_by_its_place():
    names = ["Save", "Don't Save", "Cancel"]
    for text, want in (("the first one", "Save"), ("second", "Don't Save"), ("last one", "Cancel")):
        st, _, answered = _stub(names=names)
        assert run(st, text) is True and answered == [want]
    for text in ("fourth", "the first one but not now", "first or second"):
        st, _, answered = _stub(names=names)
        assert run(st, text) is False and answered == []


def test_two_save_buttons_asks_which():
    st, _, answered = _stub(names=["Save to iCloud", "Save to Mac", "Cancel"])
    spoken = []

    async def emit(kind, **data):
        spoken.append((kind, data))

    st.emit = emit
    assert run(st, "save") is True and answered == []
    assert spoken[0][0] == "say" and "Which one: Save to iCloud or Save to Mac?" == spoken[0][1]["text"]
    assert run(st, "save to mac") is True and answered == ["Save to Mac"]


def test_silence_is_no():
    from freefall.server.session import Session

    async def go():
        st = SimpleNamespace(pending={}, emit=lambda *a, **k: asyncio.sleep(0))
        return await Session.request(st, "k", "confirm.request", 0.05, summary="x")

    assert asyncio.run(go()) is None  # dispatch treats None as no (see dispatch.py: `approved is None`)


def test_a_place_after_which_one_counts_among_the_buttons_just_named():
    names = ["Cancel", "Save to iCloud", "Save to Mac"]
    for text, want in (("the first one", "Save to iCloud"), ("second", "Save to Mac"), ("last", "Save to Mac"), ("cancel", "Cancel")):
        st, _, answered = _stub(names=names)
        st.voice_choice = (names, 0.0, "TextEdit")
        assert run(st, "save") is True and answered == []
        assert run(st, text) is True and answered == [want]


def test_the_named_buttons_are_forgotten_with_their_question():
    names = ["Cancel", "Save to iCloud", "Save to Mac"]
    st, _, answered = _stub(names=names)
    st.voice_choice = (names, 0.0, "TextEdit")
    run(st, "save")
    st.voice_choice = (list(names), 1.0, "TextEdit")  # the app asked again
    assert run(st, "the first one") is True and answered == ["Cancel"]
