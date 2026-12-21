"""PR #1 follow-up: when the user says "close the window", the planner's Cmd+W
runs without a second question. Quit is freed only by "quit". Negations,
deletes and sends keep asking."""

from types import SimpleNamespace

import pytest

from freefall.server.session import relax_close_combos

W = {"cmd", "w"}
Q = {"cmd", "q"}


def gate():
    return SimpleNamespace(close_combos=[set(W), set(Q)])


def test_close_frees_cmd_w_only():
    g = gate()
    relax_close_combos(g, "close the window")
    assert g.close_combos == [Q]


def test_quit_frees_cmd_q_only():
    g = gate()
    relax_close_combos(g, "quit Safari")
    assert g.close_combos == [W]


@pytest.mark.parametrize("text", ["open Notes", "don't close it", "do not close the window", "never quit Safari"])
def test_other_requests_change_nothing(text):
    g = gate()
    relax_close_combos(g, text)
    assert g.close_combos == [W, Q]


def test_windows_shortcuts_follow_the_same_words():
    g = SimpleNamespace(close_combos=[{"alt", "f4"}, {"ctrl", "w"}])
    relax_close_combos(g, "close this window")
    assert g.close_combos == [{"alt", "f4"}]
