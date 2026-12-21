from freefall.commands import Command
from freefall.server.dispatch import FREEFALL_BUNDLE, own_input_refusal


def cmd(verb, **args):
    return Command(verb=verb, args=args, raw=verb, index=0)


def test_keys_are_refused_while_freefall_is_in_front():
    assert "own window" in own_input_refusal(cmd("type", text="https://example.org"), "drive", FREEFALL_BUNDLE)
    assert own_input_refusal(cmd("press", keys=["return"]), "drive", FREEFALL_BUNDLE)


def test_other_apps_modes_and_verbs_are_not_refused():
    assert own_input_refusal(cmd("type", text="hi"), "drive", "com.apple.TextEdit") is None
    assert own_input_refusal(cmd("type", text="hi"), "drive", None) is None  # no fresh report
    assert own_input_refusal(cmd("type", text="hi"), "background", FREEFALL_BUNDLE) is None
    assert own_input_refusal(cmd("click", x=1, y=2), "drive", FREEFALL_BUNDLE) is None
