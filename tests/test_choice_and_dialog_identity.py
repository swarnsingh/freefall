"""Review findings on PR #1: a spoken answer must name the button clearly,
and a spoken dialog keeps the text that says what it will do."""

import pytest

from freefall.live.local_live import pick_choice
from freefall.server.dispatch import spoken_question
from freefall.server.session import spoken_dialog

NAMES = ["Delete", "Cancel", "Save"]


@pytest.mark.parametrize(
    "said",
    [
        "don't click save",  # negated name, no synonym to fall back on
        "i don't want to save",
        "save or delete",  # two different buttons: unclear
        "not that, save",
    ],
)
def test_negated_or_ambiguous_answers_press_nothing(said):
    assert pick_choice(said, NAMES) is None


@pytest.mark.parametrize(
    "said, want",
    [
        ("save", "Save"),
        ("cancel", "Cancel"),
        ("don't save", "Delete"),  # a negation that means another button
    ],
)
def test_clear_answers_still_pick(said, want):
    assert pick_choice(said, NAMES) == want


def test_dialog_keeps_the_sentence_that_says_what_it_does():
    text = "Report A will be deleted. Are you sure?"
    out = spoken_dialog(text)
    assert "Report A will be deleted." in out
    assert "Are you sure?" in out


def test_dialog_without_a_preceding_sentence_is_unchanged():
    assert spoken_dialog("Are you sure?").startswith("Are you sure?")


def test_confirmation_names_the_command_it_will_run():
    q = spoken_question("deletes: cmd+delete", "", "press cmd+delete")
    assert q == "This will delete something: press cmd+delete. Go ahead? Say yes or no."
