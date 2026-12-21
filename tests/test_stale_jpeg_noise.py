"""A first click after a slow turn used to be refused as a stale target when
anything else in the frame changed: re-encoding moves the click point's
pixels by a level or two. Only a real change under the target counts."""

from io import BytesIO

from PIL import Image, ImageDraw

from freefall.commands import parse_line
from freefall.server.dispatch import stale
from freefall.types import Frame


def _jpeg(draw, quality=70):
    im = Image.new("RGB", (400, 300), (40, 40, 44))
    d = ImageDraw.Draw(im)
    for i in range(6):  # buttons with labels: real-looking detail at the click point
        d.rounded_rectangle((20 + 60 * i, 200, 70 + 60 * i, 250), 10, fill=(90, 90, 96))
        d.text((38 + 60 * i, 215), str(i), fill=(240, 240, 240))
    draw(d)
    buf = BytesIO()
    im.save(buf, "JPEG", quality=quality)
    return buf.getvalue()


def _frame(jpeg, t):
    return Frame(jpeg, 400, 300, t, display=1)


CLICK = parse_line("click 105 225")  # button "1"


def test_a_change_elsewhere_does_not_make_the_target_stale():
    old = _frame(_jpeg(lambda d: None), 0.0)
    # The screen-recording badge in a corner changed, nothing under the click.
    new = _frame(_jpeg(lambda d: d.rectangle((5, 5, 60, 25), fill=(200, 60, 60))), 3.0)
    assert old.jpeg != new.jpeg
    assert not stale(CLICK, old, new, 3.0)


def test_the_same_pixels_encoded_a_little_differently_are_not_stale():
    """What the capture sends: the same window, re-encoded. Pixels at the
    click point move by a level or two (seen live: max 1 in Calculator)."""
    old = _frame(_jpeg(lambda d: None, quality=70), 0.0)
    new = _frame(_jpeg(lambda d: None, quality=74), 3.0)
    assert old.jpeg != new.jpeg
    assert not stale(CLICK, old, new, 3.0)


def test_a_change_under_the_target_is_stale():
    old = _frame(_jpeg(lambda d: None), 0.0)
    new = _frame(_jpeg(lambda d: d.rectangle((80, 200, 130, 250), fill=(230, 230, 230))), 3.0)
    assert stale(CLICK, old, new, 3.0)


def test_a_new_label_under_the_target_is_stale():
    old = _frame(_jpeg(lambda d: None), 0.0)
    new = _frame(_jpeg(lambda d: d.text((95, 228), "X", fill=(255, 255, 0))), 3.0)
    assert stale(CLICK, old, new, 3.0)


def test_a_colour_only_change_under_the_target_is_stale():
    """PR #1: an equal-brightness colour change (grey-level comparison missed it)."""
    old = _frame(_jpeg(lambda d: d.rectangle((80, 200, 130, 250), fill=(200, 60, 60))), 0.0)
    new = _frame(_jpeg(lambda d: d.rectangle((80, 200, 130, 250), fill=(60, 200, 60))), 3.0)
    assert stale(CLICK, old, new, 3.0)
