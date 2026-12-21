"""PR #1: spare Claude processes must not be orphaned by overlapping refills
or by a close that lands while a spawn is in flight."""

import asyncio

from freefall.providers import claude_code as cc


class FakeProc:
    def __init__(self):
        self.returncode = None
        self.stdin = None
        self.ended = False

    async def wait(self):
        self.returncode = 0
        self.ended = True
        return 0

    def kill(self):
        self.returncode = -9
        self.ended = True


def _reset():
    cc._spares.clear()
    cc._refills.clear()
    cc._closing = False


def test_two_refills_for_one_model_leave_one_live_spare(monkeypatch):
    spawned = []

    async def fake_spawn(binary, model):
        await asyncio.sleep(0.05)
        p = FakeProc()
        spawned.append(p)
        return cc._Spare(p, model)

    monkeypatch.setattr(cc, "_spawn", fake_spawn)
    _reset()

    async def go():
        cc._refill("bin", "m")
        cc._refill("bin", "m")  # overlaps the first: no second spawn starts
        await asyncio.sleep(0.2)
        return len(spawned)

    assert asyncio.run(go()) == 1
    assert cc._spares["m"].alive


def test_close_during_a_spawn_ends_the_new_process(monkeypatch):
    gate = {}

    async def slow_spawn(binary, model):
        await asyncio.sleep(0.05)
        p = FakeProc()
        gate["p"] = p
        return cc._Spare(p, model)

    monkeypatch.setattr(cc, "_spawn", slow_spawn)
    _reset()

    async def go():
        cc._refill("bin", "m")
        await asyncio.sleep(0)  # the refill is spawning now
        await cc.close_all()
        return gate["p"]

    proc = asyncio.run(go())
    assert proc.ended
    assert "m" not in cc._spares
