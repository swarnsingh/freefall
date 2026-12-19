"""press "4": the one element named exactly that, so a digit key's label is
never mixed up with its #N id (Calculator lists #12 as "4", #18 as "3")."""

from freefall.commands import Rejected, parse_line
from freefall.elements import ElementTable

CALC = {
    5: {"role": "AXButton", "title": "All Clear"},
    11: {"role": "AXButton", "title": "Multiply"},
    12: {"role": "AXButton", "title": "4"},
    16: {"role": "AXButton", "title": "1"},
    17: {"role": "AXButton", "title": "2"},
    18: {"role": "AXButton", "title": "3"},
    23: {"role": "AXButton", "title": "Equals"},
}


def table(elements=CALC):
    return ElementTable("t1", 1, 492, 848, dict(elements))


def parse(line, elements=None):
    return parse_line(line, elements=table() if elements is None else elements)


def test_a_digit_label_presses_that_key_not_the_element_with_that_number():
    c = parse('press "3"')
    assert c.verb == "el_press" and c.args["el"] == 18
    c = parse('press "4"')
    assert c.args["el"] == 12


def test_named_operators_and_click_too():
    assert parse('press "Multiply"').args["el"] == 11
    assert parse("click 'Equals'").args["el"] == 23


def test_names_must_match_exactly_and_once():
    two = table({1: {"role": "AXButton", "title": "OK"}, 2: {"role": "AXButton", "title": "OK"}})
    assert getattr(parse('press "OK"', two), "verb", None) != "el_press"
    assert getattr(parse('press "multiply"'), "verb", None) != "el_press"


def test_a_disabled_element_is_never_picked_by_name():
    t = table({1: {"role": "AXButton", "title": "Send", "enabled": False}})
    assert getattr(parse('press "Send"', t), "verb", None) != "el_press"


def test_without_a_table_nothing_changes():
    c = parse_line('press "4"', elements=None)
    assert getattr(c, "verb", None) != "el_press" or isinstance(c, Rejected)


def test_press_hash_n_still_works():
    assert parse("press #12").args["el"] == 12
