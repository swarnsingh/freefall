"""Before a question the planner can settle itself, it writes the line again
once. Nothing runs meanwhile, and the same line a second time asks the user.
Fake planner and client over the real session; no network and no input."""

import asyncio

import pytest

from brain_host import as_brain_host
from freefall.decide.local import LocalDecider
from freefall.elements import BrowserPage, ElementTable
from test_background_recovery import planner
from test_server import client

BOX = dict(x=10, y=10, w=60, h=12)  # on a 128 x 96 screen
SAVE = {"role": "AXButton", "title": "Save changes", **BOX}
NOTE = {"role": "AXTextField", "title": "Note", **BOX, "y": 40}


def job(monkeypatch, turns, *, els=(SAVE, NOTE), yes=True, task="compare the invoices with the payments", pages=None, ran=()):
    """Run the turns. (lines sent, questions asked, what each turn was told)."""
    as_brain_host(monkeypatch, "macos")
    seen, sent, asked = [], [], []
    planner(monkeypatch, turns, seen)
    monkeypatch.setattr("freefall.server.session.get_decider", lambda *_: LocalDecider())

    async def run():
        async with client("background", platform="macos") as (_, s):
            s.cfg.provider = "openrouter:test/planner"
            s.cfg.app_response_timeout_s = 0.01
            s.capabilities = {*s.capabilities, "elements", "confirm.bind"}
            monkeypatch.setattr(type(s), "uses_elements", True)
            frame = s.ring.newest()

            def show():
                url = pages[min(len(sent), len(pages) - 1)] if pages else "https://books.example/1"
                s.elements.put(ElementTable(f"t{len(sent)}", frame.seq, frame.width, frame.height,
                                            {i + 1: dict(e) for i, e in enumerate(els)}, page=BrowserPage(1, 1, url, "Billing")))

            async def request(key, kind, timeout, **kw):
                if kind == "confirm.request":
                    asked.append(kw["summary"])
                    return yes
                if kind == "computer.commands":
                    sent.append(kw["cmds"][0]["line"])
                    show()
                return {"ok": True}

            monkeypatch.setattr(s, "request", request)
            show()
            brain = s.brain(planning=True)
            brain._repeats = lambda cmd: False  # the same picture each time: not what is tested
            brain._ran_unmarked.update(ran)
            await asyncio.wait_for(brain.run(task), 20)

    asyncio.run(run())
    return sent, asked, [told for _, told in seen]


def test_ask_on_a_button_that_ran_without_it_goes_back_to_the_planner_once(monkeypatch):
    sent, asked, told = job(monkeypatch, [["press #1"], ["ask press #1", 'note "after"'], ["press #1"], ['done "x"']])
    assert sent[:2] == ["press #1", "press #1"] and not asked
    assert "you wrote ask" in told[2] and "is asked" in told[2]
    assert 'note "after"' not in sent, "the lines after it were written as if it had run"


@pytest.mark.parametrize("yes", [True, False])
def test_ask_a_second_time_is_the_users_to_answer(monkeypatch, yes):
    sent, asked, _ = job(monkeypatch, [["press #1"], ["ask press #1"], ["ask press #1"], ['done "x"']], yes=yes)
    assert len(asked) == 1 and "hard to undo" in asked[0]
    assert sent.count("press #1") == 1 + yes


def test_ask_on_a_first_plain_save_goes_back_once(monkeypatch):
    sent, asked, told = job(monkeypatch, [["ask press #1"], ["press #1"], ['done "x"']])
    assert sent[0] == "press #1" and not asked and "you wrote ask" in told[1]


@pytest.mark.parametrize("name", ["Save and send", "Save & publish", "Save for everyone", "Export", "Close"])
def test_ask_on_any_other_button_goes_straight_to_the_user(monkeypatch, name):
    _, asked, told = job(monkeypatch, [["ask press #1"], ['done "x"']], els=({**SAVE, "title": name}, NOTE))
    assert len(asked) == 1 and not any("you wrote ask" in t for t in told)


@pytest.mark.parametrize("text", ["Saving will be emailed to the customer", "This cannot be undone.", "Saving notifies the whole team"])
def test_a_page_that_warns_asks_at_once(monkeypatch, text):
    _, asked, told = job(monkeypatch, [["press #1"], ["ask press #1"], ['done "x"']],
                         els=(SAVE, NOTE, {"role": "AXStaticText", "value": text, **BOX, "y": 60}))
    assert len(asked) == 1 and not any("you wrote ask" in t for t in told)


LINK = {"role": "AXLink", "title": "Back to billing", **BOX, "y": 60}


@pytest.mark.parametrize("line", ["press #1", "ask press #1"])
def test_a_number_from_the_page_that_was_just_left_is_never_asked_about(monkeypatch, line):
    sent, asked, told = job(monkeypatch, [["press #3", line], ['done "x"']], els=({**SAVE, "title": "Send reminder"}, NOTE, LINK))
    assert not asked and "press #1" not in sent and "before you had seen the page" in told[1]


def test_the_same_button_in_the_next_reply_still_asks(monkeypatch):
    _, asked, _ = job(monkeypatch, [["press #3"], ["press #1"], ['done "x"']], els=({**SAVE, "title": "Send reminder"}, NOTE, LINK), yes=False)
    assert len(asked) == 1


@pytest.mark.parametrize("other", [
    {"title": "Cull animal"},  # the rules do not know what it does: (ask?)
    {"title": "Save changes", "dialog": "Saving will email every customer"},
])
def test_a_button_nobody_knows_or_in_a_dialog_asks_at_once(monkeypatch, other):
    _, asked, told = job(monkeypatch, [["press #1"], ["ask press #1"], ['done "x"']], els=({**SAVE, **other}, NOTE))
    assert asked and not any("you wrote ask" in t for t in told)


def test_the_same_name_on_another_site_asks_at_once(monkeypatch):
    _, asked, _ = job(monkeypatch, [["press #1"], ["ask press #1"], ['done "x"']],
                      els=({**SAVE, "title": "Export"}, NOTE), pages=["https://books.example/1", "https://bank.example/1"])
    assert len(asked) == 1
    _, asked, told = job(monkeypatch, [["press #1"], ["ask press #1"], ['done "x"']], els=({**SAVE, "title": "Export"}, NOTE))
    assert not asked and any("you wrote ask" in t for t in told), "on the same site it goes back"


def test_a_risky_button_asks_even_if_it_was_noted_as_run(monkeypatch):
    noted = ("", "books.example", "AXButton", "send")
    _, asked, told = job(monkeypatch, [["ask press #1"], ['done "x"']], els=({**SAVE, "title": "Send"}, NOTE), ran=[noted])
    assert len(asked) == 1 and not any("you wrote ask" in t for t in told)
    # The same note does hold a harmless button back, so the note above was read.
    _, asked, told = job(monkeypatch, [["ask press #1"], ['done "x"']], ran=[(*noted[:3], "save changes")])
    assert not asked and any("you wrote ask" in t for t in told)


def test_typing_that_names_no_field_goes_back_once(monkeypatch):
    sent, asked, told = job(monkeypatch, [['type "69.75"', "press return"], ['type #2 "69.75"'], ['done "x"']])
    assert sent[0] == 'type #2 "69.75"' and not asked and "press return" not in sent
    assert "which field" in told[1]


def test_typing_that_names_no_field_twice_asks(monkeypatch):
    sent, asked, _ = job(monkeypatch, [['type "69.75"'], ['type "69.75"'], ['done "x"']], yes=False)
    assert len(asked) == 1 and 'type "69.75"' not in sent


def test_typing_asks_at_once_where_no_field_is_listed(monkeypatch):
    _, asked, told = job(monkeypatch, [['type "69.75"'], ['done "x"']], els=(SAVE,), yes=False)
    assert len(asked) == 1 and not any("which field" in t for t in told)


def test_a_click_on_nothing_listed_goes_back_once(monkeypatch):
    sent, asked, told = job(monkeypatch, [["click 100 80", "press return"], ["press #1"], ['done "x"']])
    assert sent[0] == "press #1" and not asked and "press return" not in sent
    assert "nothing in the list" in told[1]


def test_another_unclear_line_right_after_asks(monkeypatch):
    """Whatever the second line is, it is not handed back again."""
    _, asked, _ = job(monkeypatch, [["click 100 80"], ["click 102 81"], ['done "x"']], yes=False)
    assert len(asked) == 1
    _, asked, _ = job(monkeypatch, [["click 100 80"], ['type "69.75"'], ['done "x"']], yes=False)
    assert len(asked) == 1


def test_a_click_on_a_named_control_is_judged_by_its_name(monkeypatch):
    _, asked, told = job(monkeypatch, [["click 40 16"], ['done "x"']], els=({**SAVE, "title": "Send"}, NOTE))
    assert len(asked) == 1 and not any("nothing in the list" in t for t in told)


def test_a_click_that_would_not_ask_just_runs(monkeypatch):
    sent, asked, _ = job(monkeypatch, [["click 100 80"], ['done "x"']], task="look at the page")
    assert sent[0] == "click 100 80" and not asked


def test_a_forbidden_text_is_still_refused_not_handed_back(monkeypatch):
    sent, _, told = job(monkeypatch, [['type "rm -rf /"'], ['done "x"']])
    assert 'type "rm -rf /"' not in sent and not any("which field" in t for t in told)
