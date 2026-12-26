"""T5: the planner path checks the last acknowledged step against the new table."""

from freefall.brain import verify
from freefall.brain.loop import Brain
from freefall.commands import Command, command_element
from freefall.elements import ElementTable


def table(*els, **kw):
    rows = {i: {"x": 10 * i, "y": 10, "w": 8, "h": 8, **e} for i, e in enumerate(els, 1)}
    return ElementTable("t", 1, 800, 600, rows, **kw)


SEND = {"role": "AXButton", "title": "Send"}
OPEN = {"role": "AXButton", "title": "Open"}
SHEET = {"role": "AXStaticText", "title": "Sent", "layer": "sheet"}


class Stub:
    """Just enough of the Brain for _verify_last_step."""

    _verify_last_step = Brain._verify_last_step

    def __init__(self, cmd, before, after):
        self._step_to_verify = (cmd, before, command_element(cmd)) if cmd else None
        self._unseen, self.table = False, after
        self.feedback, self.logged = [], []

    def _log(self, kind, **kw):
        self.logged.append((kind, kw))


def press(el):
    return Command("el_press", {"element": el}, "press #1", 0)


def test_a_visible_change_is_logged_ok_and_adds_no_note():
    b = Stub(press(SEND), table(SEND), table(SEND, SHEET))
    b._verify_last_step()
    assert b.logged[0][1]["status"] == verify.OK and b.feedback == []


def test_unverified_critical_step_notes_attempted_result_unknown():
    b = Stub(press(SEND), table(SEND), table(SEND))
    b._verify_last_step()
    assert b.logged[0][1]["status"] == verify.UNKNOWN
    assert len(b.feedback) == 1 and "attempted, result unknown" in b.feedback[0]
    assert "do not repeat it blindly" in b.feedback[0] and b._unseen


def test_ordinary_unchanged_step_adds_no_note():
    b = Stub(press(OPEN), table(OPEN), table(OPEN))
    b._verify_last_step()
    assert b.logged[0][1]["status"] == verify.UNKNOWN and b.feedback == []


def test_each_step_is_checked_once():
    cmd = press(SEND)
    b = Stub(cmd, table(SEND), table(SEND))
    b._verify_last_step()
    b._verify_last_step()
    assert len(b.logged) == 1 and len(b.feedback) == 1


def test_missing_or_same_tables_check_nothing():
    same = table(SEND)
    for before, after in ((None, same), (same, None), (same, same)):
        b = Stub(press(SEND), before, after)
        b._verify_last_step()
        assert b.logged == [] and b.feedback == []
    assert Stub(None, same, table(SEND, SHEET))._verify_last_step() is None


def test_step_result_never_reports_a_mismatch_without_an_expectation():
    status, expect = verify.step_result(table(SEND), table(SEND), SEND)
    assert status == verify.UNKNOWN and expect == {"none": True}
    assert verify.step_result(None, table(SEND))[0] == verify.UNKNOWN
