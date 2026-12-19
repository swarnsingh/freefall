"""Barge-in: talking over a running task holds its next action until what
was said is understood (a stop, an update, or side talk), never longer than
VOICE_HOLD_MAX_S."""

import asyncio
import struct
import time
from types import SimpleNamespace

from freefall.brain.loop import STOPPED_BEFORE_SEND
from freefall.commands import parse_line
from freefall.config import Config
from freefall.live.local_live import RATE, LocalLiveAgent
from freefall.server import session as session_mod
from freefall.server.dispatch import WireSink
from freefall.server.session import Session
from test_local_live import QUIET, SPEECH, StubSession, StubSTT


def _session():
    return Session(Config(provider="fake", decider="fake"))


async def _running(s):
    s.job = asyncio.get_running_loop().create_future()


# ---------------------------------------------------------------- session hold
def test_the_next_action_waits_until_the_user_has_been_understood():
    async def go():
        s = _session()
        await _running(s)
        s.voice_hold(True)
        waiter = asyncio.create_task(s.voice_hold_wait())
        await asyncio.sleep(0.05)
        assert not waiter.done()  # still talking: nothing is sent
        s.voice_hold(False)
        assert await asyncio.wait_for(waiter, 1) is True
        assert s.voice_holds == 1

    asyncio.run(go())


def test_no_task_running_means_no_hold():
    async def go():
        s = _session()
        s.voice_hold(True)
        assert await s.voice_hold_wait() is False

    asyncio.run(go())


def test_a_hold_never_lasts_longer_than_the_cap(monkeypatch):
    monkeypatch.setattr(session_mod, "VOICE_HOLD_MAX_S", 0.05)

    async def go():
        s = _session()
        await _running(s)
        s.voice_hold(True)
        t0 = time.monotonic()
        assert await s.voice_hold_wait() is True
        assert time.monotonic() - t0 < 1
        assert await s.voice_hold_wait() is False  # the cap also ended the hold

    asyncio.run(go())


def test_stop_and_a_new_task_end_the_hold():
    async def go():
        s = _session()
        await _running(s)
        s.voice_hold(True)
        await s.stop(notify=False)
        assert await s.voice_hold_wait() is False

    asyncio.run(go())


# ---------------------------------------------------------------- the sink
def test_a_stop_said_over_the_task_means_the_held_line_is_not_sent():
    async def go():
        free = asyncio.Event()
        stopped = []

        async def hold():
            await free.wait()
            return True

        fake = SimpleNamespace(clock=SimpleNamespace(now=time.monotonic), mode="drive", voice_hold_wait=hold)
        sink = WireSink(fake)
        sink.stopping = lambda: bool(stopped)
        task = asyncio.create_task(sink.execute(parse_line("click 10 10"), None))
        await asyncio.sleep(0.05)
        assert not task.done()
        stopped.append(True)  # "stop" was heard while the line waited
        free.set()
        res = await asyncio.wait_for(task, 1)
        assert res.error == STOPPED_BEFORE_SEND

    asyncio.run(go())


# ---------------------------------------------------------------- Live
class HoldSession(StubSession):
    def __init__(self):
        super().__init__()
        self.holds = []

    def voice_hold(self, on):
        self.holds.append(on)


def _feed(agent, *chunks):
    for chunk in chunks:
        for off in range(0, len(chunk), 4800):
            agent.feed_audio(chunk[off : off + 4800])


def test_talking_holds_the_task_and_side_talk_lets_it_go_on(monkeypatch):
    s = HoldSession()

    async def go():
        await _running(s)
        agent = LocalLiveAgent(s, silence_ms=300, stt=StubSTT(["I think we should order lunch"]))
        await agent.start()
        _feed(agent, SPEECH)
        assert s.holds == [True]  # held as soon as they started talking
        _feed(agent, QUIET)
        await asyncio.sleep(0.1)
        await agent.close()

    monkeypatch.setattr(LocalLiveAgent, "_addressed", lambda self, text: _async(0.1))
    asyncio.run(go())
    assert s.holds[0] is True and s.holds[-1] is False
    assert s.started == [] and s.stops == 0  # side talk: the task carries on


def test_stop_said_over_the_task_stops_it():
    s = HoldSession()

    async def go():
        await _running(s)
        agent = LocalLiveAgent(s, silence_ms=300, stt=StubSTT(["stop"]))
        await agent.start()
        _feed(agent, SPEECH, QUIET)
        await asyncio.sleep(0.1)
        await agent.close()

    asyncio.run(go())
    assert s.stops >= 1 and s.holds[0] is True and s.holds[-1] is False


def test_a_click_too_short_for_a_sentence_releases_at_once():
    s = HoldSession()
    click = struct.pack("<h", 9000) * int(RATE * 0.2)

    async def go():
        await _running(s)
        agent = LocalLiveAgent(s, silence_ms=300, stt=StubSTT([]))
        await agent.start()
        _feed(agent, click, QUIET)
        await asyncio.sleep(0.05)
        await agent.close()

    asyncio.run(go())
    assert s.holds and s.holds[-1] is False


async def _async(value):
    return value
