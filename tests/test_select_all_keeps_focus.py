"""Live finding: 'replace everything with two lines' is Cmd+A then a multi-line type. Cmd+A must not
make the brain forget which field has focus, or the type asks 'multiline text presses Return'."""

from freefall.brain.loop import moves_focus
from freefall.commands import Command


def press(*keys):
    return Command("press", {"keys": list(keys)}, "press " + "+".join(keys), 0)


def test_select_all_does_not_move_focus():
    assert moves_focus(press("cmd", "a")) is False
    assert moves_focus(press("ctrl", "a")) is False
    assert moves_focus(press("CMD", "A")) is False


def test_other_shortcuts_and_keys_still_may_move_focus():
    for keys in (("cmd", "n"), ("cmd", "w"), ("return",), ("escape",), ("tab",), ("down",), ("cmd", "shift", "a"), ("a",)):
        assert moves_focus(press(*keys)) is True, keys


def test_caret_and_clipboard_keys_stay_in_the_field():
    from freefall.brain.loop import stays_in_field

    for keys in (("cmd", "a"), ("cmd", "c"), ("cmd", "End"), ("Home",), ("down",), ("option", "left"), ("shift", "right"), ("backspace",)):
        assert stays_in_field(press(*keys)) is True, keys
    for keys in (("return",), ("tab",), ("escape",), ("space",), ("cmd", "w"), ("cmd", "n"), ("cmd", "option", "c"), ("a",), ("cmd", "v")):
        assert stays_in_field(press(*keys)) is False, keys
    assert stays_in_field(Command("type", {"text": "x"}, "type x", 0)) is False
