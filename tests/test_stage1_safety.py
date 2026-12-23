"""Stage 1: a yes is for one exact action, a stop says what really happened,
nothing goes to another provider without a yes, and a run is only "done" when
something shows it.

Local fixtures only: fake planner, fake client on a local socket, no input, no
network. The privacy cases below cover the paths they exercise. They do not
prove that no other path exists.
"""

import asyncio
import json

import pytest

from brain_host import as_brain_host
from freefall.brain.loop import Brain
from freefall.commands import parse_line
from freefall.config import Config
from freefall.providers.base import ClaudePlanLimit
from freefall.safety.approval import TTL_S, Review, action_fingerprint
from freefall.server.dispatch import WireSink
from freefall.server.effects import EffectLog, unknown_reply
from test_brain import make
from test_elements import client as elements_client
from test_server import DELETE, ack, client, send, until

# The fake client in test_server declares confirm.bind itself.
BIND: dict = {}


# ------------------------------------------------------------- one exact action
def fp(line, mode="background", target_app=None):
    return action_fingerprint(parse_line(line), mode=mode, target_app=target_app)


def test_any_difference_is_another_action():
    agreed = fp('type "hello ana"')
    assert agreed == fp('type "hello ana"')
    for other in (fp('type "hello bob"'), fp('type "hello ana"', mode="drive"), fp('type "hello ana"', target_app="Mail")):
        assert other != agreed


def test_a_review_opens_once_for_one_command():
    now = [0.0]

    def review():
        r = Review("c1", clock=lambda: now[0])
        return r

    assert not review().take("c1", "a")  # nobody said yes
    for cmd_id, action in (("c2", "a"), ("c1", "b")):
        r = review()
        r.approve("a", "q1")
        assert not r.take(cmd_id, action)
        assert not r.take("c1", "a")  # a wrong use spends it
    r = review()
    r.approve("a", "q1")
    assert r.take("c1", "a") and not r.take("c1", "a")
    r = review()
    r.approve("a", "q1")
    now[0] = TTL_S + 1
    assert not r.take("c1", "a")


def test_the_question_and_the_command_carry_the_same_binding(monkeypatch):
    as_brain_host(monkeypatch, "macos")

    async def run():
        async with client("background", **BIND) as (ws, s):
            work = asyncio.create_task(s.call("act", lines=[DELETE]))
            q = await until(ws, "confirm.request")
            assert q["action"] == dict(line=DELETE, mode="background", frame_seq=17)
            assert not s.sent_cmd_id  # nothing went out before the yes
            await send(ws, "confirm.reply", confirm_id=q["confirm_id"], approved=True)
            c = (await until(ws, "computer.commands"))["cmds"][0]
            assert c["confirm_id"] == q["confirm_id"] and c["line"] == DELETE
            await ack(ws, c)
            assert (await work) == [f"{DELETE} (ok)"]
            assert s.effects.state(c["cmd_id"]) == "finished"

    asyncio.run(run())


@pytest.mark.parametrize("create", [{}, {"confirmations": False}, {"capabilities": ["ax.query"]}])
def test_a_client_that_cannot_bind_a_yes_never_gets_the_line(monkeypatch, create):
    as_brain_host(monkeypatch, "macos")

    async def run():
        async with client("background", **create) as (ws, s):
            s.capabilities.discard("confirm.bind")  # the shared fake client declares it
            work = asyncio.create_task(s.call("act", lines=[DELETE]))
            assert (await until(ws, "error"))["code"] == "approval_unbound"
            assert "denied" in (await work)[0] and not s.sent_cmd_id

    asyncio.run(run())


def test_a_window_the_client_cannot_read_is_left_to_the_user(monkeypatch):
    as_brain_host(monkeypatch, "macos")

    async def run():
        async with client("background", **BIND) as (ws, s):
            work = asyncio.create_task(s.call("act", lines=[DELETE]))
            q = await until(ws, "confirm.request")
            await send(ws, "confirm.reply", confirm_id=q["confirm_id"], approved=False, reason="approval_unbound")
            assert (await until(ws, "error"))["code"] == "approval_unbound"
            assert "denied" in (await work)[0] and not s.sent_cmd_id

    asyncio.run(run())


def test_a_password_box_hands_the_sign_in_to_the_user(monkeypatch):
    as_brain_host(monkeypatch, "macos")

    async def run():
        async with client("background", **BIND) as (ws, s):
            work = asyncio.create_task(s.call("act", lines=[DELETE]))
            said = await until(ws, "say")
            assert said["question"] is True  # the review card shows it, so no answer card does
            q = await until(ws, "confirm.request")
            await send(ws, "confirm.reply", confirm_id=q["confirm_id"], approved=False, reason="approval_password")
            assert "sign in yourself" in (await until(ws, "error"))["message"]
            assert "denied" in (await work)[0] and not s.sent_cmd_id

    asyncio.run(run())


@pytest.mark.parametrize("what", ["mode", "target_app"])
def test_a_change_between_the_yes_and_the_brains_last_check_sends_nothing(monkeypatch, what):
    """The brain's half of the adversarial case: something about the action
    changes after the yes. The client's half (the change comes after this
    check) is in ApprovalBindingTests.swift."""
    as_brain_host(monkeypatch, "macos")
    real = WireSink.execute

    async def changed_first(self, *args, **kw):
        if self.s.review is not None:
            setattr(self.s, what, {"mode": "drive", "target_app": "Another"}[what])
        return await real(self, *args, **kw)

    monkeypatch.setattr(WireSink, "execute", changed_first)

    async def run():
        async with client("background", drive_consent=True, **BIND) as (ws, s):
            work = asyncio.create_task(s.call("act", lines=[DELETE]))
            q = await until(ws, "confirm.request")
            await send(ws, "confirm.reply", confirm_id=q["confirm_id"], approved=True)
            out = await work
            assert f"{DELETE} (ok)" not in out and not s.sent_cmd_id

    asyncio.run(run())


def test_the_clients_refusal_is_not_tried_again(monkeypatch):
    """The client saw another recipient right before it acted."""
    as_brain_host(monkeypatch, "macos")

    async def run():
        async with client("background", **BIND) as (ws, s):
            work = asyncio.create_task(s.call("act", lines=[DELETE, "click 4 6"]))
            q = await until(ws, "confirm.request")
            await send(ws, "confirm.reply", confirm_id=q["confirm_id"], approved=True)
            c = (await until(ws, "computer.commands"))["cmds"][0]
            result = dict(cmd_id=c["cmd_id"], at=1, ok=False, error="approval_changed", observed={"effect": "cancelled"})
            await send(ws, "computer.command.results", results=[result])
            out = await work  # `until` fails on a second computer.commands
            assert not any(line.endswith("(ok)") for line in out)
            assert s.sent_cmd_id == c["cmd_id"] and s.effects.state(c["cmd_id"]) == "cancelled"

    asyncio.run(run())


# ------------------------------------------------------------- what a stop did
def test_effects_are_never_called_undone():
    seen = []
    log = EffectLog(seen.append)
    for cmd_id in ("a", "b", "c", "d"):
        log.sent(cmd_id, "press")
    log.report(dict(cmd_id="a", ok=True))
    log.report(dict(cmd_id="b", effect="cancelled"))
    assert [e.cmd_id for e in log.stop()] == ["c", "d"]
    assert [log.state(c) for c in "abcd"] == ["finished", "cancelled", "unknown", "unknown"]
    log.report(dict(cmd_id="c", ok=True))  # a late answer settles it
    log.report(dict(cmd_id="a", effect="cancelled"))  # and never rewrites what is known
    assert [log.state(c) for c in "abcd"] == ["finished", "cancelled", "finished", "unknown"]
    assert {e.state for e in seen} <= {"finished", "cancelled", "unknown"}


def test_no_answer_is_unknown():
    assert unknown_reply(None)
    assert unknown_reply(dict(ok=False, error="x", observed={"effect": "unknown"}))
    assert not unknown_reply(dict(ok=False, error="stale_target", observed={"effect": "cancelled"}))
    assert not unknown_reply(dict(ok=True))


@pytest.mark.parametrize("effect", ["finished", "cancelled", "unknown"])
def test_a_stop_records_what_the_client_reports(monkeypatch, effect):
    as_brain_host(monkeypatch, "macos")

    async def run():
        async with client("background", **BIND) as (ws, s):
            work = asyncio.create_task(s.call("act", lines=["click 4 6", "click 8 9"]))
            c = (await until(ws, "computer.commands"))["cmds"][0]
            await send(
                ws,
                "computer.input.nack",
                scope="escape",
                cmd_ids=[c["cmd_id"]],
                released=[],
                effects=[dict(cmd_id=c["cmd_id"], effect=effect)],
            )
            await until(ws, "computer.label.updated", label="Paused")  # and no second command
            await asyncio.wait([work], timeout=2)
            assert s.effects.state(c["cmd_id"]) == effect
            assert s.sent_cmd_id == c["cmd_id"] and s.review is None

    asyncio.run(run())


def test_an_unknown_outcome_is_said_and_never_repeated(monkeypatch):
    as_brain_host(monkeypatch, "macos")

    async def run():
        async with client("background", **BIND) as (ws, s):
            work = asyncio.create_task(s.call("act", lines=["click 4 6", "click 4 6"]))
            c = (await until(ws, "computer.commands"))["cmds"][0]
            result = dict(cmd_id=c["cmd_id"], at=1, ok=False, error="failed", observed={"effect": "unknown"})
            await send(ws, "computer.command.results", results=[result])
            out = await work
            assert "outcome_unknown" in out[0] and s.sent_cmd_id == c["cmd_id"]
            assert s.effects.state(c["cmd_id"]) == "unknown"

    asyncio.run(run())


# ------------------------------------------------------- changing the provider
def limited(next_spec, build):
    class Claude:
        name = "claude-code:sonnet"
        plan_limit_next = next_spec
        plan_limit_fallback = staticmethod(build)

        async def stream(self, *args, **kwargs):
            if False:
                yield ""
            raise ClaudePlanLimit("Claude plan limit reached", status=429)

    return Claude()


@pytest.mark.parametrize("answer", [None, False, "raises", "nobody"])
def test_nothing_goes_to_another_provider_without_a_yes(answer):
    brain, other, _, _ = make('done "x"\n', verify_done=False)
    built, asked = [], []

    async def ask(ran_out, nxt):
        asked.append((ran_out, nxt))
        if answer == "raises":
            raise RuntimeError("the client went away")
        return answer

    brain.provider = limited("chatgpt:gpt-6.1-terra", lambda: built.append(1) or other)
    if answer != "nobody":
        brain.ask_provider = ask
    result = asyncio.run(brain.run("test"))
    assert result.status != "done" and not built and not other.calls
    assert asked == ([] if answer == "nobody" else [("Claude", "chatgpt:gpt-6.1-terra")])  # once


def test_an_unnamed_destination_is_never_offered():
    brain, other, _, _ = make('done "x"\n', verify_done=False)

    async def ask(*_):
        raise AssertionError("asked about a provider it cannot name")

    brain.provider, brain.ask_provider = limited("", lambda: other), ask
    result = asyncio.run(brain.run("test"))
    assert result.status != "done" and not other.calls


@pytest.mark.parametrize("approved", [True, False])
def test_the_provider_question_names_who_gets_what(approved):
    async def run():
        async with client("background", **BIND) as (ws, s):
            brain = s.brain()
            work = asyncio.create_task(brain.ask_provider("Claude", "chatgpt:gpt-6.1-terra"))
            q = await until(ws, "confirm.request")
            assert "OpenAI" in q["summary"] and "screenshots" in q["summary"] and "action" not in q
            await send(ws, "confirm.reply", confirm_id=q["confirm_id"], approved=approved)
            assert (await work) is approved

    asyncio.run(run())


def test_the_plain_brain_has_nobody_to_ask():
    assert Brain.ask_provider is None


# ---------------------------------------------------------- one-app mode, marked
@pytest.mark.parametrize("private", [True, False])
def test_marked_data_from_outside_the_app_stays_out_of_the_prompt(monkeypatch, private):
    """Exercised paths only: memory and the pointer, in the planner's hints."""
    marker = "MARK-7f3a"

    async def run():
        extra = dict(capture="app", target_app="FixtureApp") if private else {}
        async with client("background", **BIND, **extra) as (ws, s):
            assert s.private_capture is private
            s.memory = f"Recent tasks (newest first): {marker}"
            s.state["pointer"] = {"x": 4321.5, "y": 8765.5}
            hints = "\n".join(s.brain(planning=True).hints)
            assert (marker in hints) is not private
            assert ("4321.5" in hints) is not private

    asyncio.run(run())


def test_the_effect_log_holds_no_content():
    log = EffectLog()
    log.sent("c1", "type")
    log.report(dict(cmd_id="c1", ok=False, error="MARK-7f3a", observed={"effect": "unknown", "value": "MARK-7f3a"}))
    assert "MARK-7f3a" not in json.dumps(log.recent())


def test_config_cannot_turn_the_question_off(monkeypatch):
    as_brain_host(monkeypatch, "macos")
    from freefall.safety.gate import SafetyGate, Verdict

    gate = SafetyGate(platform="macos", live=True, confirmations=Config(confirmations=False).confirmations)
    v = gate.ordered_verdict(parse_line("press cmd+return"), Verdict("confirm", "sends: cmd+return"))
    assert v.action == "confirm"


def test_one_app_mode_never_passes_on_another_apps_name(monkeypatch):
    """The app leaves the name out already. If it did not, the brain does."""
    from freefall.providers.fake import FakeProvider

    planner = FakeProvider(script='say "Hello."\n')
    monkeypatch.setattr("freefall.server.session.get_provider", lambda *a, **k: planner)

    async def run():
        async with elements_client(capture="app") as (ws, s):
            await send(ws, "client.state", held=[], frontmost_app="Zebra Diary", frontmost_bundle="test.zebra.diary")
            await send(ws, "input.text.append", text="what is this")
            await until(ws, "computer.commands")  # its answer, so the model was asked
            assert planner.calls and "ebra" not in repr(planner.calls)

    asyncio.run(run())
