"""PR #1: a spoken answer presses only the dialog that was read out. A table
from another app, or a dialog whose question changed, is not that dialog."""

from types import SimpleNamespace

from freefall.elements import ElementTable
from freefall.server.session import Session


def _table(app, question):
    els = {1: {"layer": "sheet", "role": "AXButton", "title": "Save", "dialog": question}}
    return ElementTable(table="t", frame_seq=1, width=800, height=600, elements=els, app=app)


def _stub(latest):
    return SimpleNamespace(elements=SimpleNamespace(latest=latest))


def test_same_app_and_question_is_the_same_dialog():
    q = "Do you want to save the changes to Report A? You can save or discard them."
    st = _stub(_table("TextEdit", q))
    assert Session._same_dialog(st, "TextEdit", Session_spoken(q))


def test_another_apps_table_is_not_the_same_dialog():
    q = "Do you want to save the changes to Report A?"
    st = _stub(_table("Notes", q))
    assert not Session._same_dialog(st, "TextEdit", Session_spoken(q))


def test_a_changed_question_is_not_the_same_dialog():
    st = _stub(_table("TextEdit", "Do you want to save the changes to Report B?"))
    recorded = Session_spoken("Do you want to save the changes to Report A?")
    assert not Session._same_dialog(st, "TextEdit", recorded)


def test_no_table_means_no_match():
    assert not Session._same_dialog(_stub(None), "TextEdit", "anything")


def Session_spoken(q):
    from freefall.server.session import spoken_dialog

    return spoken_dialog(q)
