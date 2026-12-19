"""The planner reads what a `#N` line really pressed: `press #12 [button "4"]`.
Live, Calculator's planner pressed #12 meaning 3 and got 4, five turns running."""

from freefall.brain.loop import Brain
from freefall.commands import parse_line
from freefall.elements import ElementTable

TABLE = ElementTable(
    "t1", 1, 492, 848,
    {12: {"role": "AXButton", "title": "4", "x": 36, "y": 498, "w": 96, "h": 96},
     18: {"role": "AXButton", "title": "3", "x": 252, "y": 606, "w": 96, "h": 96}},
)


def test_an_element_line_names_what_it_pressed():
    cmd = parse_line("press #12", width=492, height=848, elements=TABLE)
    assert Brain._names(None, cmd) == ' [button "4"]'


def test_a_pixel_line_adds_nothing():
    cmd = parse_line("click 84 546", width=492, height=848)
    assert Brain._names(None, cmd) == ""
