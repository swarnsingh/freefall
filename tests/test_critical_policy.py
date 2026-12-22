"""T4: the critical-action policy and single-use approvals (Revisions 3 and 4)."""

import asyncio

import pytest

from brain_host import as_brain_host
from freefall.commands import Command
from freefall.decide.fake import FakeDecider
from freefall.elements import ElementTable
from freefall.safety import critical
from freefall.safety.approval import Approvals, fingerprint
from freefall.safety.gate import SafetyGate


@pytest.fixture(autouse=True)
def _macos(monkeypatch):
    as_brain_host(monkeypatch, "macos")


def el(role="AXButton", title="", dialog="", **kw):
    return {"role": role, "title": title, "x": 10, "y": 10, "w": 20, "h": 20, **({"dialog": dialog} if dialog else {}), **kw}


def gate(confirmations=True, risk=0):
    g = SafetyGate(FakeDecider({"risk": risk}), confirmations=confirmations, platform="macos", fast_path=False)
    return g


PRESS = lambda e: Command("el_press", {"element": e}, "press #1", 0)  # noqa: E731


def assess(g, e, app=None, table=None):
    return asyncio.run(g.assess(PRESS(e), None, "", targets=[e], app=app, table=table))


# --- the classifier ---------------------------------------------------------


@pytest.mark.parametrize(
    "title,category",
    [("Don't Save", "delete"), ("Delete", "delete"), ("Pay now", "money"), ("Place your order", "money"),
     ("Send", "send"), ("Sign in", "credentials"), ("Install", "install")],
)
def test_critical_categories(title, category):
    c = critical.classify("AXButton", [title], "Do you want to save changes?" if title == "Don't Save" else "")
    assert c and c.kind == "ask" and c.category == category


@pytest.mark.parametrize(
    "title,category",
    [("Wipe Device", "delete"), ("Clear History", "delete"), ("Upgrade Plan", "money"), ("Subscribe", "money"),
     ("Continue with Google", "credentials"), ("Update Now", "install"), ("Add to Chrome", "install"),
     ("Revoke Access", "security"), ("Make Public", "security"), ("Open Anyway", "security"), ("Format", "delete"), ("Comment", "send"), ("Share", "send")],
)
def test_words_that_are_critical_only_on_a_button(title, category):
    c = critical.classify("AXButton", [title])
    assert c and c.kind == "ask" and c.category == category
    # Typing in a field of that name, or a heading, is ordinary.
    assert critical.classify("AXTextField", [title]) is None or category == "credentials"


@pytest.mark.parametrize(
    "dialog,category",
    [("You will be charged 9.99", "money"), ("Allow remote control of this computer", "security"),
     ("All recipients will be notified", "send"), ("This cannot be undone", "delete")],
)
def test_a_neutral_button_in_a_critical_dialog_asks(dialog, category):
    c = critical.classify("AXButton", ["Confirm"], dialog)
    assert c and c.kind == "ask" and c.category == category
    assert critical.classify("AXButton", ["Cancel"], dialog) is None


def test_any_button_asks_when_the_dialog_asks_something_critical():
    for title, dialog in [("Clean Up Now", "Permanently delete 2,318 files?"), ("Next", "Pay $24.00 for the annual plan?"),
                          ("Done", "Allow this website to see your Keychain items?")]:
        assert critical.classify("AXButton", [title], dialog), title
    for title, dialog in [("Save", "Do you want to keep this document? You will lose it otherwise."), ("Cancel", "Delete it?"),
                          ("Learn More", "Allow access?"), ("Keep Both", "Replace the file?"), ("Bold", "Edit the shared note")]:
        assert critical.classify("AXButton", [title], dialog) is None, title


@pytest.mark.parametrize("title", ["Comments", "Shared", "Uploads", "Updates", "Bookmarks", "Trusted Sites", "Formatting", "Copy Code", "Update"])
def test_near_words_do_not_ask(title):
    assert critical.classify("AXButton", [title]) is None


@pytest.mark.parametrize("title", ["Open", "Close", "Quit", "Cancel", "Search", "Back", "Keep Editing", "Save"])
def test_ordinary_buttons_are_not_critical(title):
    assert critical.classify("AXButton", [title], "") is None


def test_close_window_no_prompt():
    g = gate()
    for title in ("Close", "Quit Notes", "Open"):
        assert assess(g, el(title=title)).action == "allow"


def test_dont_save_asks():
    v = assess(gate(), el(title="Don't Save", dialog="Do you want to keep this new document?"))
    assert v.action == "confirm" and v.critical


def test_system_allow_blocked():
    e = el(title="Allow", dialog='"Notes" would like to access your Contacts.')
    for conf in (True, False):
        v = assess(gate(confirmations=conf), e)
        assert v.action == "deny" and "for you to press" in v.reason
    assert assess(gate(), el(title="Allow", dialog=""), app="com.apple.SecurityAgent").action == "deny"


def test_an_ok_button_takes_the_dialogs_category():
    v = assess(gate(), el(title="OK", dialog='Delete "Report 12"? This cannot be undone.'))
    assert v.action == "confirm"


def test_password_field_is_critical():
    v = assess(gate(), el(role="AXSecureTextField", title="Password"))
    assert v.action == "confirm" and v.critical


# --- modes ------------------------------------------------------------------


def final(g, e):
    return asyncio.run(g.finalize(PRESS(e), asyncio.run(g.assess(PRESS(e), None, "", targets=[e]))))


def test_yolo_still_asks_pay():
    pay = el(title="Pay now")
    g = gate(confirmations=False)
    v = asyncio.run(g.assess(PRESS(pay), None, "", targets=[pay]))
    assert v.action == "confirm" and v.critical
    v = asyncio.run(g.finalize(PRESS(pay), v))
    assert v.action == "confirm"  # the switch changes nothing


import pytest  # noqa: E402


@pytest.mark.parametrize(
    "title,dialog",
    [("Send", ""), ("Delete", ""), ("Pay now", ""), ("Move to Trash", ""), ("Install", ""),
     ("Sign in", "Enter your password")],
)
def test_critical_actions_ask_with_confirmations_off(title, dialog):
    """YOLO and the legacy confirmations-off mode never turn a critical ask into anything else."""
    target = el(title=title, dialog=dialog)
    g = gate(confirmations=False)
    v = asyncio.run(g.assess(PRESS(target), None, "", targets=[target]))
    v = asyncio.run(g.finalize(PRESS(target), v))
    assert v.action == "confirm" and v.critical


def test_an_ordinary_risky_step_still_asks_with_confirmations_off():
    other = el(title="Open")
    g = gate(confirmations=False, risk=4)
    v = asyncio.run(g.finalize(PRESS(other), asyncio.run(g.assess(PRESS(other), None, "", targets=[other]))))
    assert v.action == "confirm" and not v.critical


def test_incomplete_scan_critical_confirms():
    t = ElementTable("t", 1, 800, 600, {1: el(title="Open")}, scan="node_budget")
    v = assess(gate(), el(title="Send"), table=t)
    assert v.action == "confirm" and "incomplete" in v.reason
    ok = ElementTable("t", 1, 800, 600, {1: el(title="Open")})
    assert "incomplete" not in assess(gate(), el(title="Send"), table=ok).reason


# --- single-use approvals (Revision 4) --------------------------------------


def test_an_approval_is_spent_by_its_first_use():
    a = Approvals()
    dont = el(title="Don't Save", dialog="Save changes?")
    assert a.grant(dont)
    assert a.take(dont) is True
    assert a.take(dont) is False  # a retry needs a new approval


def test_a_changed_target_invalidates_the_approval():
    a = Approvals()
    a.grant(el(title="Don't Save", dialog="Save changes?"))
    assert a.take(el(title="Delete", dialog="Save changes?")) is False
    assert a.take(el(title="Don't Save", dialog="Something else?")) is False


def test_an_approval_expires_and_belongs_to_its_task():
    now = [0.0]
    a = Approvals(clock=lambda: now[0])
    dont = el(title="Don't Save", dialog="Save changes?")
    a.grant(dont, task_id=7)
    assert a.take(dont, task_id=8) is False
    a.grant(dont, task_id=7)
    now[0] = 61.0
    assert a.take(dont, task_id=7) is False


def test_clear_drops_everything_and_unnamed_targets_cannot_be_approved():
    a = Approvals()
    dont = el(title="Don't Save")
    a.grant(dont)
    a.clear()
    assert a.take(dont) is False
    assert a.grant(el(title="")) is False and fingerprint(None) is None
