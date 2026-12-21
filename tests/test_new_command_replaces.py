"""A new command from the user replaces a running (maybe stuck) task at once
instead of being refused as busy."""

import asyncio

from freefall.config import Config
from freefall.server.session import Session


def _session():
    return Session(Config(provider="fake", decider="fake"))


def test_a_typed_command_replaces_a_stuck_task():
    async def go():
        s = _session()
        stuck = asyncio.get_running_loop().create_future()  # never finishes
        s.job = asyncio.ensure_future(stuck)
        started = []

        async def start(text, **kw):
            assert s.job.done()  # the old task was stopped first
            started.append((text, kw.get("user")))

        s.start = start
        await s.start_now("open Safari")
        assert started == [("open Safari", True)]

    asyncio.run(go())


def test_with_nothing_running_it_just_starts():
    async def go():
        s = _session()
        started, stops = [], []

        async def start(text, **kw):
            started.append(text)

        async def stop(notify=True):
            stops.append(notify)

        s.start, s.stop = start, stop
        await s.start_now("open Notes")
        assert started == ["open Notes"] and stops == []

    asyncio.run(go())
