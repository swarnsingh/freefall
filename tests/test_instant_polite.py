"""Spoken politeness ("can you ... for me?") still runs as an instant command."""

import pytest

from freefall import instant


@pytest.mark.parametrize(
    "text, kind, value",
    [
        ("can you open notes for me?", "open", "notes"),
        ("Could you please open Safari", "open", "Safari"),
        ("uh scroll down", "scroll", 360),
        ("can you scroll down for me?", "scroll", 360),
        ("open the notes app for me", "open", "notes"),
    ],
)
def test_polite_requests_are_instant(text, kind, value):
    i = instant.match(text, platform="macos")
    assert i is not None and i.kind == kind
    assert (i.text or i.dy) == value


@pytest.mark.parametrize("text", ["can you open notes and write hello", "can you email Anna for me?"])
def test_real_tasks_still_go_to_the_model(text):
    assert instant.match(text, platform="macos") is None


def test_quoted_text_keeps_its_words():
    assert instant.match('type "for me?"', platform="macos").text == "for me?"
