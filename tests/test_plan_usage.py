"""The notice that a plan's allowance is half, three quarters or nearly used."""

import asyncio
from datetime import datetime

import pytest

from freefall.providers import plan_usage as pu

NOW = datetime(2026, 12, 23, 9, 0).timestamp()
TONIGHT = datetime(2026, 12, 23, 22, 30).timestamp()


@pytest.fixture(autouse=True)
def _fresh():
    pu.reset()
    yield
    pu.reset()


def claude(used, kind="seven_day", at=TONIGHT):
    pu.note_claude({"type": "rate_limit_event", "rate_limit_info": {"status": "allowed_warning", "rateLimitType": kind, "utilization": used, "resetsAt": at}})


def codex(used, mins=300, at=TONIGHT):
    pu.note_codex({"rateLimits": {"primary": {"usedPercent": used, "windowDurationMins": mins, "resetsAt": at}, "secondary": None}})


def test_claude_says_it_once_for_each_step():
    claude(0.87)
    assert pu.take_notice(NOW) == "You have used 87% of your weekly Claude plan limit. It resets today at 22:30."
    claude(0.88)
    assert pu.take_notice(NOW) == ""
    claude(0.91)
    assert "91%" in pu.take_notice(NOW)


def test_chatgpt_at_half_and_again_in_the_next_period():
    codex(49)
    assert pu.take_notice(NOW) == ""
    codex(50)
    assert pu.take_notice(NOW).startswith("You have used 50% of your 5-hour ChatGPT plan limit.")
    codex(55, at=TONIGHT + 5 * 3600)
    assert "55%" in pu.take_notice(NOW)


@pytest.mark.parametrize("bad", [None, "87", True, -1, float("nan"), float("inf")])
def test_odd_numbers_say_nothing(bad):
    claude(bad)
    codex(bad)
    pu.note_claude({"rate_limit_info": None})
    pu.note_codex({"rateLimits": []})
    claude(0.9, kind="overage")
    claude(0.9, at=NOW - 5)  # that period is over
    assert pu.take_notice(NOW) == ""


def test_the_brain_tells_the_user_before_the_next_turn(monkeypatch):
    from test_brain import make

    brain, *_ = make('done "verified"\n', verify_done=False)
    told = []

    async def tell(text):
        told.append(text)

    brain.tell_user = tell
    codex(80, at=None)
    asyncio.run(brain.run("test"))
    assert told == ["You have used 80% of your 5-hour ChatGPT plan limit."]
