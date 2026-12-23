"""Hands-free: a spoken close runs at once, the app's own question is read
out and answered by voice, a plain "yes" answers a prompt, and corrections
update the running task."""

import asyncio

import pytest

from freefall import instant
from freefall.audio.wake import yes_no
from freefall.decide.local import imperative
from freefall.elements import ElementStore, parse_table
from freefall.live.local_live import pick_choice
from freefall.server.dispatch import spoken_question
from freefall.server.session import Session, is_correction, is_steer


@pytest.mark.parametrize(
    "text,app,keys",
    [
        ("close Notes", "Notes", ("cmd", "q")),
        ("Close Notes.", "Notes", ("cmd", "q")),
        ("quit it", "Notes", ("cmd", "q")),
        ("close this app", "Notes", ("cmd", "q")),
        ("Notes band karo", "Notes", ("cmd", "q")),
        ("notes बंद करो", "Notes", ("cmd", "q")),
        ("close it", "Notes", ("cmd", "w")),
        ("close the window", "Notes", ("cmd", "w")),
        ("close the tab", "Safari", ("cmd", "w")),
        ("close this window", "Finder", ("cmd", "w")),
    ],
)
def test_a_spoken_close_is_its_own_confirmation(text, app, keys):
    it = instant.match(text, app=app, platform="macos")
    assert it is not None and it.keys == keys and it.user_close


@pytest.mark.parametrize(
    "text,app",
    [("close Finder", "Finder"), ("quit it", "Finder"), ("close Notes", "Safari"), ("close all tabs", "Safari"),
     ("close the tab", "Notes"), ("close it", "Freefall")],
)
def test_close_requests_it_cannot_do_safely_go_to_the_planner(text, app):
    assert instant.match(text, app=app, platform="macos") is None


@pytest.mark.parametrize(
    "text,want",
    [("yes", True), ("Yes.", True), ("yes close it", True), ("yes, close Notes", True), ("go ahead and close it", True),
     ("proceed", True), ("haan kar do", True), ("no", False), ("no, don't", False),
     ("ok open Safari", None), ("go to YouTube", None), ("yes but wait", None), ("ok search flights", None)],
)
def test_spoken_answers(text, want):
    assert yes_no(text) is want


@pytest.mark.parametrize(
    "said,names,want",
    [
        ("don't save", ["Don’t Save", "Cancel", "Save…"], "Don’t Save"),
        ("do not save", ["Don’t Save", "Cancel", "Save…"], "Don’t Save"),
        ("save", ["Don’t Save", "Cancel", "Save…"], "Save…"),
        ("cancel", ["Don’t Save", "Cancel", "Save…"], "Cancel"),
        ("keep it open", ["Don’t Save", "Cancel", "Save…"], "Cancel"),
        # TextEdit's "keep this new document?": never Save for a "don't".
        ("don't save", ["Delete", "Cancel", "Save"], "Delete"),
        ("not save", ["Delete", "Cancel", "Save"], "Delete"),
        ("no", ["Delete", "Cancel", "Save"], "Delete"),
        ("yes", ["Delete", "Cancel", "Save"], "Save"),
        ("what is this", ["Delete", "Cancel", "Save"], None),
    ],
)
def test_the_named_button_is_picked(said, names, want):
    assert pick_choice(said, names) == want


@pytest.mark.parametrize(
    "text",
    ["no, sorry, Jaipur to Bangalore", "sorry, Jaipur to Bangalore", "I mean Jaipur to Bangalore",
     "not Delhi, Jaipur to Bangalore", "scratch that, Bangalore", "change it to Bangalore", "galat hai, Bangalore"],
)
def test_corrections_update_the_running_task(text):
    assert is_correction(text) and is_steer(text)


@pytest.mark.parametrize("text", ["open Safari", "search flights to Goa", "I think we should order lunch", "sorry"])
def test_new_requests_and_talk_are_not_corrections(text):
    assert not is_correction(text)


@pytest.mark.parametrize(
    "text,want",
    [("book a flight from Delhi to Jaipur", True), ("order a pizza", True), ("set a timer", True),
     ("we should book it later", False), ("I think we should order lunch", False), ("are you listening?", False)],
)
def test_task_verbs_read_as_commands_without_the_wake_word(text, want):
    assert imperative(text) is want


def test_the_question_is_said_in_words():
    assert spoken_question("quits or closes: cmd+q") == "This will close it. Go ahead? Say yes or no."
    assert spoken_question("deletes: cmd+delete").startswith("This will delete something.")
    assert spoken_question("", 'button "Send"') == 'Should I press button "Send"? Say yes or no.'


def _table(seq, *els):
    return parse_table(dict(table=f"t{seq}", frame_seq=seq, frame=[1000, 800], elements=list(els)))


class _FakeSession:
    voice_choice = None
    status = "Working"
    open_choice = Session.open_choice
    watch_close_sheet = Session.watch_close_sheet
    screen_signature = staticmethod(Session.screen_signature)
    uses_elements = True

    def __init__(self):
        self.elements = ElementStore()
        self.events = []

    async def emit(self, kind, **data):
        self.events.append((kind, data))

    async def label(self, value, detail=None):
        self.events.append(("label", dict(label=value, detail=detail)))


def test_the_apps_own_question_is_read_out_and_left_open_for_a_spoken_answer():
    async def run():
        s = _FakeSession()
        before = _table(1, dict(n=1, role="AXTextArea", x=10, y=10, w=500, h=500))
        s.elements.put(before)
        q = 'Do you want to keep this new document “Untitled”?'
        sheet = _table(
            2,
            *[dict(n=i, role="AXButton", title=t, layer="sheet", dialog=q, x=100 * i, y=300, w=80, h=30)
              for i, t in enumerate(["Delete", "Cancel", "Save"], 1)],
        )
        asyncio.get_running_loop().call_later(0.05, s.elements.put, sheet)
        await s.watch_close_sheet("TextEdit", before)
        return s

    s = asyncio.run(run())
    assert s.open_choice() == ["Delete", "Cancel", "Save"]
    said = [d["text"] for k, d in s.events if k == "say"]
    assert said and "TextEdit asks: Do you want to keep" in said[0] and said[0].endswith("Say Delete, Cancel or Save.")


def test_no_question_means_nothing_is_left_open():
    async def run():
        s = _FakeSession()
        before = _table(1, dict(n=1, role="AXTextArea", x=10, y=10, w=500, h=500))
        s.elements.put(before)
        await asyncio.wait_for(s.watch_close_sheet("Notes", before), 5)
        return s

    s = asyncio.run(run())
    assert s.open_choice() == [] and not s.events


# --- the close is judged by what the screen shows, not by "the key was sent" ----------------------


def _outcome(*later, uses_elements=True):
    async def run():
        s = _FakeSession()
        s.uses_elements = uses_elements
        before = _table(1, dict(n=1, role="AXTextArea", x=10, y=10, w=500, h=500))
        s.elements.put(before)
        for i, t in enumerate(later):
            asyncio.get_running_loop().call_later(0.05 * (i + 1), s.elements.put, t)
        return await asyncio.wait_for(s.watch_close_sheet("TextEdit", before), 5)

    return asyncio.run(run())


def test_a_close_that_changed_nothing_is_reported_unchanged():
    assert _outcome() == "unchanged"  # live: Cmd+W to a background TextEdit did nothing


def test_without_element_tables_the_outcome_is_unknown_not_a_failure():
    assert _outcome(uses_elements=False) == "unknown"


def test_a_window_that_went_away_is_changed():
    gone = _table(2, dict(n=1, role="AXMenuButton", title="File", x=0, y=0, w=40, h=20))
    assert _outcome(gone) == "changed"


def test_the_apps_question_is_asked():
    sheet = _table(2, dict(n=1, role="AXButton", title="Save", layer="sheet", dialog="Keep this?", x=1, y=1, w=9, h=9))
    assert _outcome(sheet) == "asked"


def test_only_other_apps_seen_is_no_proof_that_the_close_failed():
    from dataclasses import replace

    finder = replace(_table(2, dict(n=1, role="AXButton", title="New Folder", x=1, y=1, w=9, h=9)), app="Finder")
    assert _outcome(finder) == "away"


@pytest.mark.parametrize("seen, was, now, want", [
    ("away", True, False, "changed"),  # it quit
    ("away", True, True, "away"),
    ("away", None, False, "away"),  # never known by that name: proves nothing
    ("unchanged", True, None, "unchanged"),
    ("asked", True, False, "asked"),
])
def test_an_app_that_is_no_longer_running_did_close(monkeypatch, seen, was, now, want):
    import freefall.server.session as session

    class S:
        async def watch_close_sheet(self, app, before):
            return seen

    monkeypatch.setattr(session, "app_open", lambda name: now)
    assert asyncio.run(Session.close_outcome(S(), "TextEdit", None, was)) == want
