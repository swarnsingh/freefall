"""PR #1 calculator failure: the planner pressed All Clear after entering a
sum and started it again, three times. A reset is refused once the task has
already pressed a few buttons; a fresh task may still clear."""

from freefall.commands import Command
from freefall.server.dispatch import RESET_AFTER_PRESSES, restarts_work


def _press(name):
    el = {"role": "AXButton", "title": name, "x": 0, "y": 0, "w": 10, "h": 10}
    return Command("el_press", {"el": 1, "element": el, "table": "t"}, "press #1", 0)


def test_all_clear_after_work_is_refused():
    assert restarts_work(_press("All Clear"), RESET_AFTER_PRESSES)
    assert restarts_work(_press("AC"), 10)


def test_all_clear_at_the_start_is_allowed():
    assert not restarts_work(_press("All Clear"), 0)
    assert not restarts_work(_press("All Clear"), RESET_AFTER_PRESSES - 1)


def test_ordinary_keys_are_never_refused():
    assert not restarts_work(_press("Four"), 50)
    assert not restarts_work(_press("Equals"), 50)
