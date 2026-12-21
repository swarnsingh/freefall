"""T11 (brain side): the save offer comes on the second success, a no ends it,
an MCP run is never offered, and two failures in a row switch a skill off."""

from freefall.server import routines
from freefall.tasks.routines import Routine
from freefall.tasks.skill_book import Health, Offers, key


def test_offer_after_second_success():
    o = Offers()
    assert o.record_success("Make a new note.", user=True) is False
    assert o.record_success("make a new note", user=True) is True  # case and punctuation do not matter
    assert o.record_success("make a new note", user=True) is False  # asked once


def test_no_saves_nothing_and_stops_asking():
    o = Offers()
    o.record_success("scroll the list", user=True)
    o.decline("scroll the list")
    assert o.record_success("scroll the list", user=True) is False
    assert o.record_success("scroll the list", user=True) is False


def test_mcp_run_never_offered():
    o = Offers()
    for _ in range(4):
        assert o.record_success("make a new note", user=False) is False
    assert o.successes == {}  # not even counted


def test_an_already_saved_skill_is_not_offered_again():
    o = Offers()
    o.saved("make a new note")
    o.record_success("make a new note", user=True)
    assert o.record_success("make a new note", user=True) is False


def test_auto_disable_after_two_fails_and_one_success_resets_the_count():
    h = Health()
    h.record("a", False)
    h.record("a", True)
    h.record("a", False)
    assert not h.disabled("a")
    h.record("a", False)
    assert h.disabled("a")
    skills = {"a": object(), "b": object()}
    assert list(h.usable(skills)) == ["b"]
    h.enable("a")
    assert not h.disabled("a") and list(h.usable(skills)) == ["a", "b"]


def test_a_switched_off_skill_is_not_matched():
    r = Routine.read({"request": "weekly report", "target": "Notes", "steps": [{"action": "press", "role": "AXButton", "label": "Go"}]})
    h = Health()
    skills = {"weekly report": r}
    assert routines.match(h.usable(skills), "run weekly report") is not None
    h.record("weekly report", False)
    h.record("weekly report", False)
    assert routines.match(h.usable(skills), "run weekly report") is None


def test_only_a_short_key_is_kept_not_the_text():
    assert len(key("x " * 500)) <= 200
