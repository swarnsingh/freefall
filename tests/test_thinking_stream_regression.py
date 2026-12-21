import pytest
from freefall.commands import Command, LineParser, Rejected

def test_explicit_thinking_is_not_dispatched_across_chunks():
    p = LineParser(width=1280, height=800)
    assert p.feed("<thi") == []
    assert p.feed("nk>\nclick 20 20\npress return\n</thi") == []
    out = p.feed('nk>\ndone "ok"\n')
    assert [c.verb for c in out if isinstance(c, Command)] == ["done"]

def test_unclosed_thinking_rejects_without_dispatch():
    p = LineParser(width=1280, height=800)
    assert p.feed("<think>\nclick 20 20\n") == []
    out = p.flush()
    assert len(out) == 1 and isinstance(out[0], Rejected)

@pytest.mark.xfail(strict=True, reason="pre-opened template state is not passed to the parser")
def test_preopened_thinking_template_does_not_dispatch_planning():
    # The prompt supplied <think>; the model emits only its continuation.
    p = LineParser(width=1280, height=800)
    out = p.feed('click 20 20\n</think>\ndone "ok"\n')
    assert [c.verb for c in out if isinstance(c, Command)] == ["done"]
