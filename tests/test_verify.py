"""T2: the model-free step verifier (brain/verify.py)."""

from freefall.brain import verify
from freefall.brain.verify import MISMATCH, OK, UNKNOWN, check, diff, step_result
from freefall.elements import ElementTable


def table(*els, truncated=False, scan=""):
    rows = {}
    for i, e in enumerate(els, 1):
        rows[i] = {"x": 10 * i, "y": 10, "w": 8, "h": 8, **e}
    return ElementTable("t", 1, 800, 600, rows, truncated=truncated, scan=scan)


BTN = {"role": "AXButton", "title": "New Note"}
AREA = {"role": "AXTextArea", "label": "Body"}
WIN = {"role": "AXWindow", "title": "Notes"}


def test_diff_detects_new_text_area():
    assert diff(table(BTN), table(BTN, AREA)) == {"appears": {"role": "AXTextArea", "label": "body"}}


def test_diff_ignores_elements_with_no_name_or_role():
    noise = {"role": "AXGroup"}
    assert diff(table(BTN), table(BTN, noise, {"title": "x"})) == {"none": True}


def test_diff_reports_a_new_sheet_item():
    sheet = {"role": "AXButton", "title": "Don't Save", "layer": "sheet"}
    assert diff(table(BTN), table(BTN, sheet)) == {"appears": {"role": "AXButton", "label": "don't save"}}


def test_diff_pressed_button_that_vanished():
    assert diff(table(BTN, AREA), table(AREA), acted=BTN) == {"disappears": {"role": "AXButton", "label": "new note"}}


def test_diff_does_not_claim_disappears_on_a_cut_short_table():
    assert diff(table(BTN, AREA), table(AREA, truncated=True), acted=BTN) == {"none": True}


def test_check_appears_ok_mismatch_unknown():
    want = {"appears": {"role": "AXTextArea", "label": "Body"}}
    assert check(want, table(BTN), table(BTN, AREA)) == OK
    assert check(want, table(BTN), table(BTN)) == MISMATCH
    assert check(want, table(BTN, AREA), table(BTN, AREA)) == UNKNOWN  # already there before


def test_check_unknown_on_truncated_table():
    want = {"appears": {"role": "AXTextArea", "label": "Body"}}
    assert check(want, table(BTN), table(BTN, truncated=True)) == UNKNOWN
    assert check(want, table(BTN), table(BTN, scan="node_budget")) == UNKNOWN
    # ...but finding the element is proof even on a cut-short table.
    assert check(want, table(BTN), table(BTN, AREA, truncated=True)) == OK


def test_check_disappears():
    want = {"disappears": {"role": "AXButton", "label": "New Note"}}
    assert check(want, table(BTN), table()) == OK
    assert check(want, table(BTN), table(BTN)) == MISMATCH
    assert check(want, table(), table()) == UNKNOWN  # nothing was there to vanish


def test_check_focused_value_contains_slot():
    want = {"focused_value_contains": "slot:body"}
    typed = {**AREA, "focused": True, "value": "Buy  MILK tomorrow"}
    assert check(want, None, table(typed), {"body": "buy milk"}) == OK
    wrong = {**AREA, "focused": True, "value": "something else"}
    assert check(want, None, table(wrong), {"body": "buy milk"}) == MISMATCH


def test_check_focused_value_unknown_without_focus_slot_or_for_passwords():
    want = {"focused_value_contains": "slot:body"}
    assert check(want, None, table(AREA), {"body": "x"}) == UNKNOWN  # table does not say what is focused
    assert check(want, None, table({**AREA, "focused": True, "value": "x"}), {}) == UNKNOWN  # no slot text
    secure = {"role": "AXSecureTextField", "focused": True, "value": "hunter2", "label": "Password"}
    assert check(want, None, table(secure), {"body": "hunter2"}) == UNKNOWN


def test_window_count_delta():
    want = {"window_count_delta": 1}
    assert check(want, table(WIN), table(WIN, {**WIN, "title": "Untitled"})) == OK
    assert check(want, table(WIN), table(WIN)) == MISMATCH
    assert check(want, table(WIN), table(WIN, truncated=True)) == UNKNOWN
    assert diff(table(WIN), table(WIN, {**WIN, "title": "Untitled"}))["window_count_delta"] == 1


def test_none_and_malformed_expectations_are_unknown():
    t = table(BTN)
    for bad in (None, {}, {"none": True}, {"appears": "x"}, {"appears": {"label": "x"}}, {"a": 1, "b": 2}, "x"):
        assert check(bad, t, t) == UNKNOWN
    assert check({"appears": {"role": "AXButton"}}, t, None) == UNKNOWN


def test_a_control_missing_from_a_cut_short_read_has_not_disappeared():
    send = {"role": "AXButton", "title": "Send"}
    gone = {"disappears": {"role": "AXButton", "label": "Send"}}
    assert check(gone, table(send), table()) == OK
    assert check(gone, table(send), table(truncated=True)) == UNKNOWN
    assert check(gone, table(send), table(scan="node_budget")) == UNKNOWN


def test_a_long_text_is_not_proved_by_its_start():
    want, sent = {"focused_value_contains": "slot:body"}, "x" * 180 + "CORRECT"

    def field(value):
        return table({"role": "AXTextArea", "value": value, "focused": True})

    assert check(want, None, field(sent), {"body": sent}) == OK
    assert check(want, None, field("x" * 180 + "WRONG"), {"body": sent}) == UNKNOWN
    assert check(want, None, field("x" * 120), {"body": sent}) == UNKNOWN
    assert check(want, None, field("bread"), {"body": "milk"}) == MISMATCH


def test_a_control_missing_from_a_cut_short_first_read_has_not_appeared():
    from dataclasses import replace

    want, body = {"appears": {"role": "AXTextArea"}}, table(AREA)
    cut = replace(table(), truncated=True)
    assert check(want, cut, body) == UNKNOWN
    assert step_result(cut, body)[0] == UNKNOWN
    assert check(want, table(), body) == OK
