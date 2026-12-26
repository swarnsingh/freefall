"""#94: a run that ends by asking the user is not reported as a failure."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

from freefall.brain import RunResult
from freefall.config import Config
from freefall.server.session import Session


def test_asked_is_noted_not_an_error():
    async def run():
        session = Session(Config())
        session.emit = AsyncMock()
        task = session.tasks.add("continue", activate=True)
        session.current = task.id

        async def asks(_):
            return RunResult("asked", summary="What would you like me to continue?", turns=1)

        try:
            await session.plan(SimpleNamespace(run=asks, cfg=SimpleNamespace(guide=False), said=[]), task)
            assert not [c for c in session.emit.await_args_list if c.args == ("error",)]
            assert session.tasks.notes(task.id) == ["What would you like me to continue?"]
            # The model only asked: the app must never show this as Done.
            assert session.describe(session.tasks.get(task.id))["state"] != "done"
            assert session.describe_mcp(session.tasks.get(task.id))["outcome"] == "needs_input"
        finally:
            await session.close()

    asyncio.run(run())
