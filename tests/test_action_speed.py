"""Settings > Safety > Action speed: deliberate spaces actions and waits for
the screen to settle, fast waits less for a reaction, balanced is unchanged."""

import asyncio
import time
from types import SimpleNamespace

import pytest

from freefall.commands import parse_line
from freefall.config import Config
from freefall.server import dispatch
from freefall.server.dispatch import WireSink
from freefall.server.session import Session


def _session(speed=None):
    s = Session(Config(provider="fake", decider="fake"))
    if speed:
        s.action_speed = speed
    return s


@pytest.mark.parametrize("speed", ["deliberate", "balanced", "fast"])
def test_each_speed_shapes_the_brain(speed):
    s = _session(speed)
    cfg = s.cfg
    b = s.brain()
    wait, quiet = b.cfg.app_response_timeout_s, b.cfg.settle_quiet_s
    if speed == "deliberate":
        assert wait >= cfg.app_response_timeout_s and quiet >= 0.6
    elif speed == "fast":
        assert wait <= 0.8 and quiet == 0
    else:
        assert (wait, quiet) == (cfg.app_response_timeout_s, cfg.settle_quiet_s)


def _sink(speed):
    fake = SimpleNamespace(
        clock=SimpleNamespace(now=time.monotonic),
        mode="drive",
        action_speed=speed,
        scripted_ok=lambda m: True,
        local=False,
        validate_mode=lambda m: (_ for _ in ()).throw(RuntimeError("posted")),
    )
    return WireSink(fake)


def _two_actions(sink):
    async def go():
        times = []
        for line in ("click 10 10", "click 20 20"):
            t0 = time.monotonic()
            with pytest.raises(RuntimeError, match="posted"):  # stops just before posting
                await sink.execute(parse_line(line), None)
            times.append(time.monotonic() - t0)
        return times

    return asyncio.run(go())


def test_deliberate_spaces_actions(monkeypatch):
    monkeypatch.setitem(dispatch.ACTION_GAP, "deliberate", 0.2)
    first, second = _two_actions(_sink("deliberate"))
    assert first < 0.1 and second >= 0.15


def test_balanced_and_fast_do_not_wait():
    for speed in ("balanced", "fast"):
        first, second = _two_actions(_sink(speed))
        assert first < 0.1 and second < 0.1


def test_a_stop_during_the_gap_sends_nothing(monkeypatch):
    monkeypatch.setitem(dispatch.ACTION_GAP, "deliberate", 0.2)
    sink = _sink("deliberate")
    sink.last_action_t = time.monotonic()
    sink.stopping = lambda: True
    res = asyncio.run(sink.execute(parse_line("click 10 10"), None))
    assert res.error == dispatch.STOPPED_BEFORE_SEND


def test_session_create_takes_the_speed_and_refuses_others(tmp_path):
    from test_routines import App

    async def go():
        s = App(tmp_path).session
        await s.create(dict(mode="background", modes=["background"], action_speed="deliberate"))
        assert s.action_speed == "deliberate"
        await s.create(dict(mode="background", modes=["background"]))
        assert s.action_speed == "balanced"
        with pytest.raises(ValueError):
            await s.create(dict(mode="background", modes=["background"], action_speed="ludicrous"))
        await s.close()

    asyncio.run(go())
