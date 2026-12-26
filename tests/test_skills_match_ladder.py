"""T8: rephrased requests find a saved skill (rarely, safely); the ladder order is fixed."""

import asyncio

import pytest

from freefall.server import ladder, skills_match
from freefall.server.skills_match import Match, Tie, match, read
from freefall.tasks.routines import Routine


def skill(request, target="Notes", label="New Note"):
    return Routine.read({"request": request, "target": target, "steps": [{"action": "press", "role": "AXButton", "label": label}]})


SKILLS = {"export report": skill("export the weekly sales report to pdf")}


def test_rephrased_request_matches():
    m = match(SKILLS, "please export my weekly sales report to a pdf", "Notes")
    assert isinstance(m, Match) and m.name == "export report" and m.score > 0.8
    assert isinstance(match(SKILLS, "Can you export the weekly sales report to PDF", "notes"), Match)


def test_negation_mismatch_rejects():
    assert match(SKILLS, "export the weekly sales report to pdf without the charts", "Notes") is None
    assert match(SKILLS, "do not export the weekly sales report to pdf", "Notes") is None
    constrained = {"x": skill("export only the weekly sales report to pdf")}
    assert match(constrained, "export the weekly sales report to pdf", "Notes") is None


def test_other_app_rejects():
    assert match(SKILLS, "export the weekly sales report to pdf", "Safari") is None
    assert match(SKILLS, "export the weekly sales report to pdf", None) is None


def test_a_different_first_action_or_too_few_shared_words_rejects():
    assert match(SKILLS, "delete the weekly sales report to pdf", "Notes") is None
    assert match(SKILLS, "export the report", "Notes") is None
    assert match(SKILLS, "export weekly sales report to pdf plus a long list of unrelated extra words here", "Notes") is None


def test_tie_asks_instead_of_guessing():
    two = {"a": skill("export the weekly sales report to pdf"), "b": skill("export the weekly sales report to pdf")}
    tie = match(two, "export the weekly sales report to pdf", "Notes")
    assert isinstance(tie, Tie) and tie.names == ("a", "b")


def test_a_clearly_better_skill_beats_the_runner_up():
    two = {"a": skill("export the weekly sales report to pdf"),
           "b": skill("export the weekly sales report to pdf with every chart and a cover page")}
    m = match(two, "export the weekly sales report to pdf", "Notes")
    assert isinstance(m, Match) and m.name == "a"


def test_the_text_a_request_supplies_is_not_matched_on():
    notes = {"new note": Routine.read({
        "request": "make a new note saying [body]", "target": "Notes", "version": 2,
        "steps": [{"action": "type", "role": "AXTextArea", "label": "Body", "slot": "body"}]})}
    assert read("make a new note saying buy milk and eggs").terms == read("make a new note saying [body]").terms
    for supplied in ("buy milk", "call the plumber about the leaking tap on Friday"):
        m = match(notes, f"make a new note saying {supplied}", "Notes")
        assert isinstance(m, Match) and m.score == 1.0  # the supplied words add nothing, whatever they are
    assert match(notes, "make a note", "Notes") is None  # too few content words


# --- the ladder ---------------------------------------------------------------


def test_ladder_order_instant_first():
    calls = []

    def rung(kind, answer):
        def ask():
            calls.append(kind)
            return answer
        return ask

    r = ladder.route({"instant": rung("instant", "go"), "skill": rung("skill", "s"), "auto": rung("auto", "a")})
    assert (r.kind, r.payload, calls) == ("instant", "go", ["instant"])  # nothing after the answer is asked
    calls.clear()
    r = ladder.route({"instant": rung("instant", None), "skill": rung("skill", "s"), "auto": rung("auto", "a")})
    assert (r.kind, calls) == ("skill", ["instant", "skill"])
    calls.clear()
    r = ladder.route({"instant": rung("instant", None), "skill": rung("skill", None), "auto": rung("auto", "a")})
    assert (r.kind, calls, r.tried) == ("auto", ["instant", "skill", "auto"], ("instant", "skill", "auto"))
    r = ladder.route({"instant": rung("instant", None)})
    assert r.kind == "plan" and r.payload is None and r.ms >= 0


def test_a_rung_that_is_off_is_skipped_and_order_is_fixed_whatever_the_dict_order():
    r = ladder.route({"auto": lambda: "a", "instant": lambda: None, "skill": None})
    assert r.kind == "auto" and r.tried == ("instant", "auto")
    r = ladder.route({"auto": lambda: "a", "skill": lambda: "s"})
    assert r.kind == "skill"
