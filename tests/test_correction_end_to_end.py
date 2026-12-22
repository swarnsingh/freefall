"""A correction (Delhi to Jaipur -> Jaipur to Bangalore) and Stop, end to end:
the real session, planner loop, gate and socket, with a fake planner and a
fake client that queues, runs and drops lines as ClientSession.swift does
(one at a time; "Listening" and "Paused" drop whatever has not run).

Times are measured from the client's own trace, not from what the brain says.
They are fake-client times: they bound the brain's part, not a Mac's. After a
stop the brain plans only on a frame taken since; the Mac app sends one at
least every second (Capture.swift heartbeat), this client every HEARTBEAT_S.
"""

import asyncio
import json
import time

import pytest

from freefall.elements import BrowserPage, ElementTable
from freefall.server import Hub
from freefall.config import Config
from brain_host import as_brain_host
from test_instant import APP_OWNER_TOKEN, frame, owner_fields, send, socket_dir, ws_connection

OLD, NEW = "Research Delhi to Jaipur flights", "Actually, research Jaipur to Bangalore instead"
OLD_LINES = ["click 11 11", "click 12 12", "click 13 13"]
NEW_LINES = ["click 21 21", "click 22 22"]

HEARTBEAT_S = 0.05


class Client:
    """Runs lines like the Mac app: `slow_s` between taking a line and
    posting it, during which a halt still drops it."""

    def __init__(self, ws, slow_s, confirm):
        self.ws, self.slow_s, self.confirm = ws, slow_s, confirm
        self.posted: list[tuple[float, str]] = []  # what really ran
        self.received: list[tuple[float, str]] = []
        self.dropped: list[str] = []
        self.halts: list[float] = []
        self.confirms: list[dict] = []
        self.errors: list[dict] = []
        self.generation = 0
        self.queue: asyncio.Queue = asyncio.Queue()
        self.seq = 17
        self.color = "white"
        self.ack_after: asyncio.Event | None = None  # hold acknowledgements until it is set

    async def picture(self, color=None):
        self.color = color or self.color
        self.seq += 1
        await self.ws.send(frame(self.seq, color=self.color, ts=self.seq))
        await send(self.ws, "media.frame.meta", seq=self.seq, display=7)

    async def heartbeat(self):
        while True:
            await asyncio.sleep(HEARTBEAT_S)
            await self.picture()

    async def read(self):
        async for raw in self.ws:
            e = json.loads(raw)
            data = e["data"]
            if e["type"] == "computer.label.updated" and data["label"] in ("Paused", "Listening"):
                self.generation += 1
                self.halts.append(time.monotonic())
                while not self.queue.empty():
                    self.dropped.append(self.queue.get_nowait()[1]["line"])
            elif e["type"] == "computer.commands":
                for c in data["cmds"]:
                    self.received.append((time.monotonic(), c["line"]))
                    self.queue.put_nowait((self.generation, c))
            elif e["type"] == "confirm.request":
                self.confirms.append(data)
            elif e["type"] == "error":
                self.errors.append(data)

    async def work(self):
        while True:
            ticket, c = await self.queue.get()
            acts = c["line"].startswith("click")
            if acts:
                await asyncio.sleep(self.slow_s)
            if ticket != self.generation:
                self.dropped.append(c["line"])
                continue
            if acts:
                self.posted.append((time.monotonic(), c["line"]))
            if self.ack_after is not None:
                await self.ack_after.wait()
            await send(self.ws, "computer.command.results", results=[dict(cmd_id=c["cmd_id"], at=1, ok=True)])
            if acts:
                await self.picture("black" if self.color == "white" else "white")

    def lines(self, since=0.0):
        return [line for t, line in self.posted if t >= since]


def session(monkeypatch, script, slow_s=0.0, confirm=False, think_s=0.0):
    """Run `script(client, session)` against a brain whose planner follows
    the newest instruction in its prompt."""
    as_brain_host(monkeypatch, "macos")
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")  # stand-in planner: a task's start checks a key is set

    class Planner:
        name = "fake:test"
        timing = None
        prompts: list[str] = []

        async def stream(self, messages, **kw):
            text = "\n".join(str(m.content) for m in messages)
            self.prompts.append(text)
            corrected = "Bangalore" in text
            await asyncio.sleep(think_s)
            for line in NEW_LINES if corrected else OLD_LINES:
                yield line + "\n"
            if not corrected:
                await asyncio.sleep(30)  # the old plan never finishes by itself
            yield 'done "researched Jaipur to Bangalore"\n'

    Planner.prompts = []
    monkeypatch.setattr("freefall.server.session.get_provider", lambda *_: Planner())

    async def go():
        cfg = Config(provider="openai:gpt-6-luna", decider="fake", stt="fake:x", app_response_timeout_s=0.1)
        hub = Hub(cfg, owner_token=APP_OWNER_TOKEN)
        with socket_dir() as tmp:
            async with ws_connection(hub.websocket, tmp + "/ws") as ws:
                await send(
                    ws, "session.create", mode="background", modes=["dry-run", "background"], **owner_fields(),
                    capabilities=["confirm.bind"],
                    displays=[dict(id=7, width_pt=64, height_pt=48, scale=2, origin=[100, 50])],
                )
                await ws.send(frame())
                await send(ws, "media.frame.meta", seq=17, display=7)
                while not hub.sessions:
                    await asyncio.sleep(0.005)
                s = next(iter(hub.sessions))
                await s.ring.wait_first()
                c = Client(ws, slow_s, confirm)
                jobs = [asyncio.create_task(job()) for job in (c.read, c.work, c.heartbeat)]
                try:
                    async with asyncio.timeout(15):
                        await script(c, s)
                finally:
                    for j in jobs:
                        j.cancel()
                    await asyncio.gather(*jobs, return_exceptions=True)
        return c, s, Planner.prompts

    return asyncio.run(go())


async def wait_until(test, timeout=5):
    async with asyncio.timeout(timeout):
        while not test():
            await asyncio.sleep(0.002)


def only_new_after(c, sent):
    after = c.lines(since=sent)
    assert not set(after) & set(OLD_LINES), f"old route ran after the correction: {after}"
    assert after == NEW_LINES


def test_correction_while_the_planner_still_thinks(monkeypatch):
    async def script(c, s):
        await send(c.ws, "input.text.append", text=OLD)
        await wait_until(lambda: s.planning is not None)
        c.sent = time.monotonic()
        await send(c.ws, "input.text.append", text=NEW)
        await wait_until(lambda: len(c.posted) == 2)
        await asyncio.wait_for(s.job, 5)

    c, s, prompts = session(monkeypatch, script, think_s=0.2)
    only_new_after(c, c.sent)
    assert not c.errors and "the update wins" in prompts[-1]


def test_correction_while_an_old_line_waits_in_the_client(monkeypatch):
    """The line was sent and not yet run: it must be dropped, not finished."""

    async def script(c, s):
        await send(c.ws, "input.text.append", text=OLD)
        await wait_until(lambda: c.received)
        c.sent = time.monotonic()
        await send(c.ws, "input.text.append", text=NEW)
        await wait_until(lambda: len(c.posted) == 2)
        await asyncio.wait_for(s.job, 5)

    c, s, _ = session(monkeypatch, script, slow_s=0.25)
    only_new_after(c, c.sent)
    assert c.dropped == ["click 11 11"]
    assert c.halts[-1] >= c.sent or any(t >= c.sent for t in c.halts)


@pytest.mark.parametrize("acked", [True, False])
def test_correction_after_an_old_action_ran_does_not_repeat_or_continue_it(monkeypatch, acked):
    """acked=False: the correction overtakes the click's acknowledgement, so
    the brain cannot know that it ran, and says that instead."""

    async def script(c, s):
        if not acked:
            c.ack_after = asyncio.Event()
        await send(c.ws, "input.text.append", text=OLD)
        await wait_until(lambda: len(c.posted) == 1)
        if acked:
            await wait_until(lambda: s.planning.confirmed)
        c.sent = time.monotonic()
        await send(c.ws, "input.text.append", text=NEW)
        if not acked:
            await wait_until(lambda: any(t >= c.sent for t in c.halts))
            c.ack_after.set()
        await wait_until(lambda: len(c.lines(c.sent)) == 2)
        await asyncio.wait_for(s.job, 5)

    c, _, prompts = session(monkeypatch, script, slow_s=0.05)
    only_new_after(c, c.sent)
    known, unknown = "Already done (do not repeat these): click 11 11", "Unknown whether this last action took effect: click 11 11"
    assert (known in prompts[-1], unknown in prompts[-1]) == (acked, not acked)


def test_a_plain_new_request_replaces_the_task_the_same_way(monkeypatch):
    async def script(c, s):
        await send(c.ws, "input.text.append", text=OLD)
        await wait_until(lambda: c.received)
        c.sent = time.monotonic()
        await send(c.ws, "input.text.append", text="Research Jaipur to Bangalore flights")
        await wait_until(lambda: len(c.posted) == 2)
        await asyncio.wait_for(s.job, 5)

    c, _, _ = session(monkeypatch, script, slow_s=0.25)
    only_new_after(c, c.sent)


def test_two_quick_corrections_end_on_the_last(monkeypatch):
    async def script(c, s):
        await send(c.ws, "input.text.append", text=OLD)
        await wait_until(lambda: c.received)
        c.sent = time.monotonic()
        await send(c.ws, "input.text.append", text="Actually, research Delhi to Mumbai instead")
        await send(c.ws, "input.text.append", text=NEW)
        await wait_until(lambda: c.lines(c.sent)[-2:] == NEW_LINES)
        await asyncio.wait_for(s.job, 5)

    c, _, prompts = session(monkeypatch, script, slow_s=0.1, think_s=0.05)
    only_new_after(c, c.sent)


def test_correction_while_the_safety_prompt_is_open_drops_the_old_action(monkeypatch):
    """The gate still asks, the old answer is worthless once corrected."""
    monkeypatch.setattr(__import__(__name__), "OLD_LINES", ["press cmd+q", "click 12 12"])

    async def script(c, s):
        await send(c.ws, "input.text.append", text=OLD)
        await wait_until(lambda: c.confirms)
        c.sent = time.monotonic()
        await send(c.ws, "input.text.append", text=NEW)
        await wait_until(lambda: len(c.posted) == 2)
        # A late Allow for the old question.
        await send(c.ws, "confirm.reply", confirm_id=c.confirms[0]["confirm_id"], approved=True)
        await asyncio.wait_for(s.job, 5)
        await asyncio.sleep(0.1)

    c, _, _ = session(monkeypatch, script)
    assert not any("cmd+q" in line for _, line in c.received)
    assert c.lines(c.sent) == NEW_LINES


@pytest.mark.parametrize("kind", ["stop", "correction"])
def test_the_brain_takes_effect_quickly_and_nothing_late_runs(monkeypatch, kind, record_property):
    """Latency over several runs, from the client's trace: request sent ->
    the client is told to drop old lines -> (correction) first new action."""
    halts, firsts = [], []

    for _ in range(5):
        async def script(c, s):
            await send(c.ws, "input.text.append", text=OLD)
            await wait_until(lambda: c.received)
            c.sent = time.monotonic()
            if kind == "stop":
                await send(c.ws, "computer.input.nack", scope="escape", cmd_ids=[], released=[])
                await wait_until(lambda: s.current is None)
                await asyncio.sleep(0.4)
            else:
                await send(c.ws, "input.text.append", text=NEW)
                await wait_until(lambda: len(c.posted) == 2)

        c, s, _ = session(monkeypatch, script, slow_s=0.2)
        halts.append(next(t for t in c.halts if t >= c.sent) - c.sent)
        assert not set(c.lines(c.sent)) & set(OLD_LINES)
        if kind == "stop":
            assert not c.lines(c.sent)
        else:
            firsts.append(next(t for t, line in c.received if line in NEW_LINES) - c.sent)
    halts.sort()
    print(f"\n{kind}: halt p50 {halts[2] * 1000:.0f} ms, max {halts[-1] * 1000:.0f} ms"
          + (f"; first new line p50 {sorted(firsts)[2] * 1000:.0f} ms, max {max(firsts) * 1000:.0f} ms" if firsts else ""))
    assert halts[-1] < 1.0


# ------------------------------------------------ an instant open, by page evidence
BEFORE = BrowserPage(1, 1, "https://mail.example/", "Inbox", 2, 2)
SAME = BrowserPage(1, 1, "https://example.com/", "Example", 2, 2)


def shows(s, page):
    s.elements.put(ElementTable("t", s.ring.seq + 1, 128, 96, {}, truncated=True, page=page))


@pytest.mark.parametrize("before,after,delay,moves,done,said", [
    (BEFORE, BrowserPage(1, 2, "https://www.example.com/", "Example", 3, 3), 0.0, True, True, ""),
    (BEFORE, BrowserPage(1, 2, "https://www.example.com/", "Example", 3, 3), 0.6, True, True, ""),  # slow load
    # Opened behind another window: the picture is the same, the browser says so itself.
    (BEFORE, BrowserPage(1, 2, "https://example.com/", "Example", 3, 3), 0.0, False, True, ""),
    (SAME, SAME, 0.0, True, False, "already open"),  # results that were there before
    (BEFORE, BrowserPage(1, 3, "https://other.example/", "Other", 3, 1), 0.0, True, False, "different"),  # wrong tab
    (BEFORE, BEFORE, 0.0, False, False, "different"),  # nothing happened
    (BEFORE, BrowserPage(1, 2, "about:blank", "", 3, 3), 0.0, True, False, "could not be read"),  # never loads
])
def test_instant_open_is_judged_by_the_browser_page(monkeypatch, before, after, delay, moves, done, said):
    async def script(c, s):
        monkeypatch.setattr(type(s), "OPEN_LOAD_S", 1.2)
        s.capture_mode = "screen"
        s.capabilities = {*s.capabilities, "ax.elements"}
        shows(s, before)
        s.elements.latest.frame_seq = s.ring.seq
        await send(c.ws, "input.text.append", text="open example.com")
        await wait_until(lambda: c.received)
        if moves:
            await c.picture("black")
        await asyncio.sleep(0.05 + delay)
        shows(s, after)
        await asyncio.wait_for(s.job, 5)
        await asyncio.sleep(0.05)

    c, s, _ = session(monkeypatch, script)
    if done:
        assert not s.stopped and not c.errors
    else:
        assert s.stopped and said in c.errors[-1]["message"] and "cannot confirm" in c.errors[-1]["message"]
