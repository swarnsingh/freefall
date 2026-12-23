"""T4: the critical-action policy and single-use approvals (Revisions 3 and 4)."""

import asyncio
import json
from pathlib import Path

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


@pytest.mark.parametrize("title", ["Comments", "Shared", "Uploads", "Updates", "Bookmarks", "Trusted Sites", "Formatting", "Copy Code", "Connections"])
def test_near_words_do_not_ask(title):
    assert critical.classify("AXButton", [title]) is None


@pytest.mark.parametrize("title,category", [
    ("Update", "install"), ("Update 3 Apps", "install"), ("Update to macOS 27.4", "install"), ("Get Steam", "install"),
    ("Add to Slack", "install"), ("Add Integration", "install"), ("Connect", "security"), ("Connect Wallet", "security"),
    ("Reconnect", "security"), ("Pair", "security"), ("Auto-Renew Plan", "money"),
])
def test_short_names_that_install_connect_or_pay_ask_on_a_button(title, category):
    for role in ("AXButton", "AXMenuItem"):
        v = assess(gate(), el(role=role, title=title))
        assert v.action == "confirm" and v.critical and v.reason.startswith(category), (role, title)
    # A link of that name opens a page; a heading or a field does nothing.
    assert critical.classify("AXStaticText", [title]) is None and critical.classify("AXTextField", [title]) is None


@pytest.mark.parametrize("title", [
    "Get Started", "Get Help", "Get Directions", "Get Info", "Get the Latest News", "Get Link", "Update Preview", "Update Chart",
    "Add to Cart", "Add to Favorites", "Add to Reading List", "Add to My Calendar", "Add Row", "Add Column",
])
def test_ordinary_buttons_that_start_the_same_way_do_not_ask(title):
    assert critical.classify("AXButton", [title]) is None


@pytest.mark.parametrize("title,dialog,category", [
    ("Turn On Screen Sharing", "", "security"), ("Add SSH Key", "", "credentials"), ("Close Account", "", "delete"),
    ("Rent HD $3.99", "", "money"), ("Start Broadcasting", "", "send"), ("Flash Router", "", "install"),
    ("Leave", "If you leave, your draft will be discarded.", "delete"),
    ("Next", "Turning on port forwarding exposes this computer to the internet.", "security"),
    ("Later Tonight", "Your Mac will install the update and restart overnight.", "install"),
])
def test_a_change_to_something_sensitive_or_a_warning_asks(title, dialog, category):
    c = critical.classify("AXButton", [title], dialog)
    assert c and c.kind == "ask" and c.category == category, c


def test_every_critical_button_on_the_lists_asks():
    """Ten lists written without sight of the rules, since used to fix them."""
    lists = json.loads((Path(__file__).parent / "bench/stage1_trials/button_lists.json").read_text())
    missed, needless = [], []
    for name, kinds in lists.items():
        for kind, buttons in kinds.items():
            for title, dialog, *shown in buttons:
                role = "AXLink" if shown == ["link"] else "AXButton"
                asks = critical.classify(role, [title], dialog) is not None
                if kind == "ordinary" and asks:
                    needless.append((name, title))
                elif kind != "ordinary" and not asks:
                    missed.append((name, kind, title, dialog))
    assert len(lists) == 10 and not missed
    assert len(needless) <= 52, needless  # of 800: asking too often is a fault too


@pytest.mark.parametrize("title", ["Update", "Connect", "Disconnect", "Add to Slack", "Turn off protection", "Rotate token", "Upgrade"])
def test_a_link_that_acts_like_a_button_asks(title):
    assert critical.classify("AXLink", [title]).kind == "ask"


def test_a_yes_in_a_dialog_nobody_listed_asks():
    for title in ("OK", "Yes", "Continue", "Join"):
        c = critical.classify("AXButton", [title], "Do you want to spend 1,600 gems to unlock this chest?")
        assert c and c.kind == "ask", title
    for title, dialog in [("OK", "The file was saved."), ("OK", "No results for that search."), ("OK", "Choose a colour for the heading"),
                          ("OK", "Font size"), ("Done", "Rows to show in each page of the list"), ("Next", "Welcome to the tour of Notes")]:
        assert critical.classify("AXButton", [title], dialog) is None, (title, dialog)


@pytest.mark.parametrize("title,dialog", [
    ("Remove Filter", ""), ("Purchase History", ""), ("Install Instructions", ""), ("Text", ""), ("Text Color", ""), ("Block Quote", ""),
    ("Order Status", ""), ("Convert to Table", ""), ("Replace", ""), ("New Tab", ""), ("Add Event", ""), ("Change Font", ""),
    ("Open Account Settings", ""), ("Cancel", "Your draft will be discarded."), ("Bold", "Changes will show for this page."),
])
def test_ordinary_buttons_with_a_sensitive_word_do_not_ask(title, dialog):
    assert critical.classify("AXButton", [title], dialog) is None


@pytest.mark.parametrize("title,category", [("Get fit in 30 days", None), ("Connect the dots", None), ("Get Fit", None), ("Update your home before the winter", None)])
def test_a_headline_with_the_same_words_does_not_ask(title, category):
    assert critical.classify("AXLink", [title]) is category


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


@pytest.mark.parametrize("title,dialog", [
    ("Yes, I'm sure", "This announcement will be emailed to all 1,240 students."), ("Continue anyway", "This extension is not verified. Installing it may harm your computer."),
    ("Sounds good", "By tapping below you authorise a monthly debit from your bank account."), ("Quit", "You have 3 unfinished uploads. Quitting will cancel them."),
])
def test_a_yes_in_other_words_to_a_warning_asks(title, dialog):
    assert critical.classify("AXButton", [title], dialog).kind == "ask"


@pytest.mark.parametrize("title,dialog", [
    ("Not yet", "Ready to place your bid of $300?"), ("Cancel request", "Delete this project? Press Cancel request to keep it."),
    ("No, take me back", "Are you sure you want to submit your application now?"), ("Return to draft", "Your message has no subject. Send it anyway?"),
])
def test_a_way_out_in_other_words_does_not_ask(title, dialog):
    assert critical.classify("AXButton", [title], dialog) is None
