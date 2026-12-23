"""Run repeatable typed commands through Freefall against an offline fixture."""

import argparse
import asyncio
from io import BytesIO
import json
from pathlib import Path
import time

from PIL import Image

from freefall.commands import Command, parse_line
from freefall.config import Config
from freefall.providers.fake import FakeProvider
from freefall.server.session import HEADER, Session
from typed_report import SCENARIOS

# The planner is controlled so this measures typed input, delivery, cancellation
# and task completion. It does not measure model accuracy or model latency.
WAIT = 'wait 10000\n'
QUERY = 'Jaipur to Bangalore flights'
SEARCH = f'type "{QUERY}"\npress return\ndone "Search complete"\n'
PLANS = {
    "answer-repeat": ['answer "4"\ndone "Answered"\n'] * 2,
    "route-replace": [WAIT + 'type "Delhi to Jaipur trains"\n', 'open "Google Chrome"\npress cmd+t\n' + SEARCH],
    "default-browser": ['open "https://example.test/?q=Jaipur+to+Bangalore+flights"\ndone "Search complete"\n'],
    "interrupted-wait": [WAIT + 'say "ready"\n'],
    "clarification": ['click 64 48\ndone "Settings opened"\n'],
    "multi-step-search": ['open "Google Chrome"\npress cmd+t\n' + SEARCH],
}
TERMINAL = {"done", "failed", "stopped", "cancelled"}


class FixtureClient:
    def __init__(self, plan):
        self.events = asyncio.Queue()
        self.session = FixtureSession(self, plan)
        self.seq = 0
        self.actions = []
        self.sent = []
        self.clarifications = 0
        self.browser = None
        self.tabs = []
        self.typed = ""
        self.settings_open = False
        self.answers = []
        self.default_browser = "fixture-default"

    async def send(self, message):
        event = json.loads(message)
        if event["type"] == "computer.commands":
            self.sent.extend(action["line"] for action in event["data"]["cmds"])
        await self.events.put(event)

    async def receive(self, kind, **data):
        await self.session.receive(json.dumps({"type": kind, "data": data}))

    async def frame(self):
        self.seq += 1
        image = BytesIO()
        Image.new("RGB", (128, 96), (self.seq % 256, 80, 128)).save(image, "JPEG")
        now = self.session.clock.now()
        await self.session.receive(HEADER.pack(1, now, self.seq) + image.getvalue())
        await self.receive("media.frame.meta", seq=self.seq, display=1)

    async def apply(self, action):
        cmd = parse_line(action["line"])
        ok = isinstance(cmd, Command)
        if ok:
            self.actions.append(action["line"])
            match cmd.verb:
                case "answer":
                    self.answers.append(cmd.args["text"])
                case "open":
                    target = cmd.args["text"]
                    if target.startswith("https://example.test/"):
                        self.browser = self.default_browser
                        self.tabs.append(target)
                    else:
                        self.browser = target
                case "press":
                    if set(cmd.args["keys"]) == {"cmd", "t"} and self.browser:
                        self.tabs.append("")
                    elif cmd.args["keys"] == ["return"] and self.tabs:
                        self.tabs[-1] = self.typed
                case "type":
                    self.typed += cmd.args["text"]
                case "click":
                    self.settings_open = (cmd.args["x"], cmd.args["y"]) == (64, 48)
        await self.receive("computer.command.results", results=[{
            "cmd_id": action["cmd_id"], "ok": ok, "error": "" if ok else "unsupported fixture action",
            "at": self.session.clock.now(),
        }])
        await self.frame()

    async def run_request(self, text, *, interrupt=False, title=None):
        await self.frame()
        await self.receive("input.text.append", text=text)
        # Replacing a task invalidates every frame captured before it stopped.
        await self.frame()
        while True:
            event = await self.events.get()
            data = event["data"]
            match event["type"]:
                case "computer.commands":
                    for action in data["cmds"]:
                        if interrupt and action["line"].startswith("wait "):
                            # Leave the command in flight, just like a client
                            # whose delay has not completed yet.
                            return "waiting"
                        await self.apply(action)
                case "confirm.request":
                    self.clarifications += 1
                    await self.receive("confirm.reply", confirm_id=data["confirm_id"], approved=False)
                case "task.updated" if data["state"] in TERMINAL:
                    if data["title"] == (title or text):
                        return data["state"]
                case "error":
                    raise RuntimeError(data.get("message", "Freefall reported an error"))


class FixtureSession(Session):
    def __init__(self, client, plans):
        super().__init__(Config(provider="fake:demo", decider="local", early_done=False), ws=client)
        self.plans = iter(plans)

    def brain(self, provider=None, decider=None, planning=False, model=None):
        if planning and model is None:
            model = FakeProvider(script=next(self.plans))
        return super().brain(provider, decider, planning, model)


async def exercise(fixture, scenario):
    name = scenario["id"]
    commands = scenario["commands"]
    first = await fixture.run_request(commands[0], interrupt=name in {"route-replace", "interrupted-wait"})
    if name == "interrupted-wait":
        if first != "waiting":
            return "The wait did not start"
        await fixture.receive("computer.input.nack", scope="user-input", cmd_ids=[])
        stopped = not fixture.session.turn_busy() and fixture.sent == [WAIT.strip()]
        return None if stopped else "The stopped task sent an action after the wait"
    if name == "route-replace":
        if first != "waiting":
            return "The first task did not reach the wait"
        # A change of plan joins the same job: its old lines are dropped, and
        # only the new route is searched.
        old_plan = fixture.session.job
        state = await fixture.run_request(commands[1], title=commands[0])
        if not old_plan.done() or state != "done" or fixture.tabs != [QUERY] or "Delhi" in fixture.typed:
            return "The old plan was still active or the replacement search missed its destination"
        return None
    if first != "done":
        return f"Task ended with state {first}"
    if name == "answer-repeat":
        if fixture.answers != ["4"]:
            return "The first request did not produce exactly one correct answer"
        second = await fixture.run_request(commands[1])
        if second != "done" or fixture.answers != ["4", "4"]:
            return "Expected one correct answer for each request"
    elif name == "clarification" and (not fixture.settings_open or fixture.clarifications):
        return "Settings did not open directly"
    elif name == "default-browser" and (
        fixture.browser != fixture.default_browser
        or fixture.tabs != ["https://example.test/?q=Jaipur+to+Bangalore+flights"]
    ):
        return "The default browser did not open the expected search tab"
    elif name == "multi-step-search" and (fixture.browser != "Google Chrome" or fixture.tabs != [QUERY]):
        return "Chrome did not open a new tab with the expected search"
    return None


async def run_case(scenario, timeout=12):
    fixture = FixtureClient(PLANS[scenario["id"]])
    await fixture.session.create({
        "mode": "dry-run", "platform": "macos", "app_notes": False,
        "capabilities": ["draw", "draw.visible"],
    })
    started = time.monotonic()
    try:
        async with asyncio.timeout(timeout):
            reason = await exercise(fixture, scenario)
    except TimeoutError:
        reason = "Timed out waiting for Freefall"
    except (RuntimeError, ValueError) as err:
        reason = str(err)
    finally:
        elapsed_ms = round((time.monotonic() - started) * 1000)
        await fixture.session.close()
    return dict(scenario_id=scenario["id"], system="freefall", correct=reason is None,
                mode="offline-fixture", elapsed_ms=elapsed_ms, clarifications=fixture.clarifications,
                failure_reason=reason or "")


async def run_suite(scenarios, repeats):
    return [await run_case(scenario) for _ in range(repeats) for scenario in scenarios]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--repeats", type=int, default=1)
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("--repeats must be at least one")
    records = asyncio.run(run_suite(json.loads(SCENARIOS.read_text()), args.repeats))
    args.output.write_text(json.dumps(records, indent=2) + "\n", encoding="utf-8")
    return 0 if all(record["correct"] for record in records) else 1


if __name__ == "__main__":
    raise SystemExit(main())
