"""Local speech, grounding and recovery with fake screens, no posted input."""

from dataclasses import replace
import asyncio
import json
from unittest.mock import AsyncMock

import pytest

from brain_host import as_brain_host
from freefall import instant
from freefall.config import Config
from freefall.live import local_live
from freefall.server.session import Session
from freefall.types import Frame
from test_brain import make, _clicks
from test_elements import SEARCH, SEND, client as app_client, payload, table
from test_instant import client, page_moved, send, until, ack
from test_local_live import ConfirmSession, StubSTT, StubSession, SPEECH, QUIET


def speak(agent, audio=SPEECH + QUIET):
    for offset in range(0, len(audio), 1440):
        agent.feed_audio(audio[offset : offset + 1440])


async def eventually(condition):
    async with asyncio.timeout(2):
        while not condition():
            await asyncio.sleep(0.001)


def test_early_transcription_never_acts_on_half_a_sentence():
    async def run():
        session = StubSession()
        stt = StubSTT(["Freefall, click Save", "Freefall, click Save as instead"])
        agent = local_live.LocalLiveAgent(session, stt=stt)
        await agent.start()
        try:
            speak(agent, SPEECH + QUIET[:14400])  # 300 ms internal pause
            await eventually(lambda: stt.calls == 1)
            assert not session.started
            speak(agent)
            await eventually(lambda: session.started)
            assert session.started == [("click Save as instead", True)]
        finally:
            await agent.close()

    asyncio.run(run())


def test_stalled_transcription_does_not_block_next_request(monkeypatch):
    monkeypatch.setattr(local_live, "TRANSCRIBE_TIMEOUT_S", 0.02)

    async def run():
        session = StubSession()
        session.cfg.stt_early = "off"
        stt = StubSTT([])
        calls = []

        async def transcribe(*_):
            calls.append(True)
            if len(calls) == 1:
                await asyncio.Future()
            return "Freefall, scroll down"

        stt.transcribe = transcribe
        agent = local_live.LocalLiveAgent(session, stt=stt)
        await agent.start()
        try:
            speak(agent)
            speak(agent)
            await eventually(lambda: session.started)
            assert session.started == [("scroll down", True)]
            assert sum(k == "error" for k, _ in session.emitted) == 1
        finally:
            await agent.close()

    asyncio.run(run())


@pytest.mark.parametrize("stop", [True, False])
def test_late_audio_cannot_restart_stopped_work_or_approve_a_different_prompt(stop):
    async def run():
        session = ConfirmSession()
        session.cfg.stt_early = "off"
        stt = StubSTT([])
        ready = asyncio.Event()
        resume = asyncio.Event()

        async def transcribe(*_):
            ready.set()
            await resume.wait()
            return "Freefall, open Notes" if stop else "Freefall, yes"

        stt.transcribe = transcribe
        agent = local_live.LocalLiveAgent(session, stt=stt)
        await agent.start()
        try:
            speak(agent)
            async with asyncio.timeout(1):
                await ready.wait()
            if stop:
                speak(agent)
                agent.cancel_tools()
                assert agent._queue.empty()
            else:
                session.voice_confirm = "k2"
            resume.set()
            await asyncio.sleep(0.01)
            assert not session.answers and not session.started
        finally:
            await agent.close()

    asyncio.run(run())


def test_live_click_samples_pointer_at_endpoint_not_after_transcription():
    async def run():
        session = StubSession()
        session.request_pointer = {"x": 1, "y": 2}
        point = {"x": 100, "y": 90}
        session.live_pointer = lambda: point.copy()
        agent = local_live.LocalLiveAgent(session, stt=StubSTT(["Freefall, click here"]))
        await agent.start()
        try:
            speak(agent)
            point["x"] = 999
            await eventually(lambda: session.started)
            assert session.request_pointer == {"x": 100, "y": 90}
        finally:
            await agent.close()

    asyncio.run(run())


def test_the_users_own_close_still_asks_with_confirmations_off(monkeypatch):
    as_brain_host(monkeypatch, "macos")

    async def run():
        async with client("drive", decider="local", confirmations=False) as (ws, s):
            await send(ws, "client.state", frontmost_app="Safari")
            await send(ws, "input.text.append", text="close this tab in Safari")
            q = await until(ws, "confirm.request")
            assert q["confirm_id"]
            assert not s.acted

    asyncio.run(run())


@pytest.mark.parametrize("changed", [True, False])
def test_close_rechecks_focus_after_confirmation(monkeypatch, changed):
    as_brain_host(monkeypatch, "macos")
    # A close the user did not say themselves (no user_close) still asks,
    # and the front app is checked again after the answer.
    real = instant.match
    monkeypatch.setattr(
        instant, "match", lambda *a, **k: (lambda i: replace(i, user_close=False) if i else i)(real(*a, **k))
    )

    async def run():
        async with client("drive", decider="local") as (ws, s):
            await send(ws, "client.state", frontmost_app="Safari")
            await send(ws, "input.text.append", text="close this tab in Safari")
            q = await until(ws, "confirm.request")
            assert not s.acted
            if changed:
                await send(ws, "client.state", frontmost_app="Notes")
            await send(ws, "confirm.reply", confirm_id=q["confirm_id"], approved=True)
            if changed:
                assert "focus" in (await until(ws, "error"))["message"]
                assert not s.acted and not s.sent_cmd_id
            else:
                cmd = (await until(ws, "computer.commands"))["cmds"][0]
                assert cmd["line"] == "press cmd+w"
                await ack(ws, cmd)
                await page_moved(ws, s, "gray")
                await until(ws, "task.updated", state="done")

    asyncio.run(run())


def test_exact_click_requires_unique_enabled_top_layer_button():
    assert instant.click_label("Could you click on the Search button?") == "search"
    assert instant.click_label("click Search then type tea") is None
    assert instant.exact_button("search", table(SEARCH)) == 2
    assert instant.exact_button("search", table(SEARCH, dict(SEARCH, n=4))) is None
    assert instant.exact_button("search", table(dict(SEARCH, enabled=False))) is None
    assert instant.exact_button("search", table(SEARCH, dict(SEND, layer="sheet"))) is None
    assert instant.exact_button("search", table(SEARCH, dict(SEARCH, n=4, layer="sheet"))) == 4
    assert instant.exact_button("search", table(dict(SEARCH, title="Search all"))) is None


@pytest.mark.parametrize("risky", [True, False])
def test_private_named_click_uses_live_table_and_gate(monkeypatch, risky):
    as_brain_host(monkeypatch, "macos")

    async def run():
        async with app_client() as (ws, s):
            await send(ws, "ax.elements", **payload(SEARCH, SEND))
            await send(ws, "input.text.append", text="click Send" if risky else "click the Search button")
            if risky:
                q = await until(ws, "confirm.request")
                assert "Send" in q["summary"] and not s.sent_cmd_id
                await send(ws, "confirm.reply", confirm_id=q["confirm_id"], approved=False)
                await until(ws, "error")
                assert not s.sent_cmd_id
            else:
                cmd = (await until(ws, "computer.commands"))["cmds"][0]
                assert cmd["line"] == "press #2"
                assert cmd["element"] == {"n": 2, "table": "t1"}
                await ack(ws, cmd)
                await page_moved(ws, s, "gray")
                await until(ws, "task.updated", state="done")

    asyncio.run(run())


@pytest.mark.parametrize("app, expected", [("Notes", True), ("Mail", False)])
def test_whole_screen_hint_is_limited_to_matching_app_and_centre(app, expected):
    async def run():
        s = Session(Config(provider="fake", decider="local"))
        s.local = False
        s.capabilities.add("ax.query")
        s.state["frontmost_app"] = "Notes"
        frame = s.ring.push(Frame(b"fake", 128, 96, 0))
        s.request = AsyncMock(return_value=dict(app=app, frame=[128, 96], elements=[SEARCH, dict(SEND, value="private")]))
        try:
            b = s.brain()
            await b.ground_target("Click Search", frame)
            assert ("105 18" in str(b.feedback)) is expected
            assert "private" not in str(b.feedback)
        finally:
            await s.close()

    asyncio.run(run())


@pytest.mark.parametrize("recover", [False, True])
def test_planner_before_first_line_has_one_bounded_retry(recover):
    brain, provider, backend, _ = make("", max_turns=4)
    provider.first_command_timeout_s = 0.02
    attempts = []

    async def stream(messages, **kwargs):
        attempts.append(messages[1].content)
        if len(attempts) == 1 or not recover:
            yield "click 20"  # no complete line
            await asyncio.Future()
        yield 'click 70 30\ndone "ok"\n'
        await asyncio.Future()  # a hung completion cannot hold done hostage

    provider.stream = stream

    async def run():
        async with asyncio.timeout(1):
            return await brain.run("click Search")

    result = asyncio.run(run())
    assert len(attempts) == 2 and "timed out" in attempts[1]
    assert _clicks(backend) == int(recover)
    assert result.status == ("done" if recover else "error")


def test_provider_failure_after_dispatch_is_never_replayed():
    brain, provider, backend, _ = make("")
    provider.first_command_timeout_s = 0.02
    attempts = []

    async def stream(*args, **kwargs):
        attempts.append(True)
        yield "click 70 30\n"
        await eventually(lambda: _clicks(backend))
        raise TimeoutError("late provider failure")

    provider.stream = stream
    result = asyncio.run(brain.run("click Search"))
    assert result.status == "error" and len(attempts) == _clicks(backend) == 1


def test_planner_that_goes_quiet_after_a_command_ends_the_reply(monkeypatch):
    """PR #1: a stream that stalls after a dispatched command must not hold the
    turn forever, and the command is not replayed."""
    import freefall.brain.loop as loop

    monkeypatch.setattr(loop, "POST_COMMAND_IDLE_S", 0.05)
    brain, provider, backend, _ = make("", max_turns=1)
    provider.first_command_timeout_s = 0.02
    attempts = []

    async def stream(*args, **kwargs):
        attempts.append(True)
        yield "click 70 30\n"
        await asyncio.Future()  # then silence

    provider.stream = stream

    async def run():
        async with asyncio.timeout(5):
            return await brain.run("click Search")

    asyncio.run(run())
    assert len(attempts) == 1 and _clicks(backend) == 1


def test_a_close_that_could_not_be_seen_is_not_sent_again(monkeypatch):
    """Quitting TextEdit left only Finder on screen; it was reopened and quit again."""
    as_brain_host(monkeypatch, "macos")

    async def run():
        async with client("drive", decider="local") as (ws, s):
            async def outcome(*_):
                return "away"

            s.close_outcome = outcome
            await send(ws, "client.state", frontmost_app="Safari")
            await send(ws, "input.text.append", text="close this tab in Safari")
            q = await until(ws, "confirm.request")
            await send(ws, "confirm.reply", confirm_id=q["confirm_id"], approved=True)
            cmd = (await until(ws, "computer.commands"))["cmds"][0]
            await ack(ws, cmd)
            kinds = []
            while not kinds or kinds[-1]["type"] != "error":
                kinds.append(json.loads(await asyncio.wait_for(ws.recv(), 3)))
            assert "could not see whether it closed" in kinds[-1]["data"]["message"]
            assert not [e for e in kinds if e["type"] == "computer.commands"]

    asyncio.run(run())


@pytest.mark.parametrize("quiet", [False, True])
def test_a_model_that_shows_it_is_thinking_gets_more_time(monkeypatch, quiet):
    """A long table takes longer than the first-line limit. Thinking keeps the
    turn alive; a model that then goes silent is still dropped."""
    import freefall.brain.loop as loop

    monkeypatch.setattr(loop, "WORKING_EXTRA_S", 0.6)
    monkeypatch.setattr(loop, "WORKING_QUIET_S", 0.1)
    brain, provider, backend, _ = make("", max_turns=4)
    provider.first_command_timeout_s, provider.on_working = 0.05, None
    attempts = []

    async def stream(*args, **kwargs):
        attempts.append(True)
        for _ in range(6):
            await asyncio.sleep(0.03)
            provider.on_working()
        if quiet:
            await asyncio.Future()
        yield 'click 70 30\ndone "ok"\n'

    provider.stream = stream

    async def run():
        async with asyncio.timeout(5):
            return await brain.run("click Search")

    result = asyncio.run(run())
    assert (result.status, _clicks(backend)) == (("error", 0) if quiet else ("done", 1))
    assert len(attempts) == (2 if quiet else 1) and provider.on_working is None
