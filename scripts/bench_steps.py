"""Jobs with several plain steps: how long they take and whether they end right.

    PYTHONPATH=src python scripts/bench_steps.py --runs 20 --out new.json
    PYTHONPATH=/other/checkout/src python scripts/bench_steps.py --runs 20 --out old.json
    python scripts/bench_steps.py --compare old.json new.json

No real app, model, screen or network. The brain is the real Session, planner
loop and safety gate. The Mac is simulated: an app that opens late, a window
that takes a moment, a focus that may not be in a text box, another app that
jumps in front. The model is a stand-in that always knows the right next lines
and takes --think-ms to answer, so a real model can only do worse. The numbers
say what Freefall adds or saves under that stated delay, not how fast a real
job is. Every run ends by comparing the simulated Mac with the right result:
"done" with the wrong result is counted as WRONG, apart from an honest stop.
"""

import argparse
import asyncio
import contextvars
import json
import os
import random
import statistics
import tempfile
import time
from io import BytesIO
from pathlib import Path

G = "https://www.google.com/search?q="
# request, the lines that do it, trouble the simulated Mac makes
JOBS = {
    "new note": ('open TextEdit, then new document and type "milk and eggs"',
                 ['open "TextEdit"', "press cmd+n", 'type "milk and eggs"'], ""),
    "new tab": ("open Safari, then new tab, then scroll down", ['open "Safari"', "press cmd+t", "scroll 64 48 0 360"], ""),
    "slow app": ('open TextEdit, then new document and type "milk"', ['open "TextEdit"', "press cmd+n", 'type "milk"'], "slow"),
    "no text box": ('open TextEdit, then new document and type "milk"',
                    ['open "TextEdit"', "press cmd+n", "click 30 30", 'type "milk"'], "nofocus"),
    "app jumps in front": ('open TextEdit, then new document and type "milk"',
                           ['open "TextEdit"', "press cmd+n", 'type "milk"'], "steal"),
    "busy screen": ('open TextEdit, then new document and type "milk"', ['open "TextEdit"', "press cmd+n", 'type "milk"'], "busy"),
    "with a limit": ("open Safari, then new tab but do not scroll", ['open "Safari"', "press cmd+t"], ""),
}


class Mac:
    """What is really on the simulated screen."""

    def __init__(self, trouble):
        self.trouble, self.front, self.docs, self.tabs, self.scrolled = trouble, "Finder", [], 0, 0
        self.focused, self.stray = False, []

    def result(self):
        return dict(front=self.front, docs=self.docs, tabs=self.tabs, scrolled=self.scrolled, stray=self.stray)

    async def apply(self, cmd, changed, rng):
        a = cmd.args
        if cmd.verb == "open":
            await asyncio.sleep(rng.uniform(1.0, 1.8) if self.trouble == "slow" else rng.uniform(0.15, 0.5))
            if self.front != a["text"]:
                self.front = "Ollama"  # a closing panel passes the front through another app
                await changed()
                await asyncio.sleep(rng.uniform(0.1, 0.5))
            self.front = a["text"]
            await changed()
            if self.trouble == "steal":
                self.trouble = ""
                self.front = "Mail"
                await changed()
        elif cmd.verb == "press" and set(a["keys"]) == {"cmd", "n"}:
            await asyncio.sleep(rng.uniform(0.1, 0.4))
            if self.front == "TextEdit":
                self.docs.append("")
                self.focused = self.trouble != "nofocus"
            else:
                self.stray.append(f"cmd+n in {self.front}")
            await changed()
        elif cmd.verb == "press" and set(a["keys"]) == {"cmd", "t"}:
            await asyncio.sleep(rng.uniform(0.1, 0.4))
            if self.front == "Safari":
                self.tabs += 1
            else:
                self.stray.append(f"cmd+t in {self.front}")
            await changed()
        elif cmd.verb == "click":
            self.focused = bool(self.docs)
            await changed()
        elif cmd.verb == "type":
            if self.front == "TextEdit" and self.focused:
                self.docs[-1] += a["text"]
            else:
                self.stray.append(f"typed in {self.front}")
            await changed()
        elif cmd.verb == "scroll":
            self.scrolled += 1
            await changed()


def missing(mac, lines):
    """What a perfect model would still do on this screen."""
    opened = bool(mac.docs or mac.tabs)
    todo = [] if mac.front == lines[0].split('"')[1] else lines[:1]
    for x in lines[1:]:
        done = (opened if x.startswith("press") else mac.focused if x.startswith("click")
                else bool(mac.docs and mac.docs[-1]) if x.startswith("type") else bool(mac.scrolled))
        todo += [] if done or x.startswith("open") else [x]
    return todo


REPORT_AFTER_S = 3.0  # 0: an app from before it kept reporting
LOCK = contextvars.ContextVar("lock")  # one simulated Mac's own acting lock


async def one(name, think_ms, rng):
    from freefall import instant
    from freefall.commands import Command, parse_line
    from freefall.config import Config
    from freefall.providers.fake import FakeProvider
    from freefall.safety import acting
    from freefall.server.session import HEADER, Session
    from PIL import Image

    instant._installed_app = lambda n: n in ("TextEdit", "Safari", "Mail")
    # Never the real lock: it would keep the installed app from acting.
    LOCK.set(Path(tempfile.mkdtemp()) / acting.FILE_NAME)
    acting.lock_path = LOCK.get
    request, lines, trouble = JOBS[name]
    busy = trouble == "busy"
    mac, events, calls = Mac(trouble), asyncio.Queue(), 0

    class Wire:
        async def send(self, message):
            await events.put(json.loads(message))

    class Model(FakeProvider):
        async def stream(self, *args, **kw):
            """Looks at the screen it was sent and writes only what is missing."""
            nonlocal calls
            calls += 1
            self.scripts, self.first_token_s = ["\n".join([*missing(mac, lines), 'done "ok"']) + "\n"], (
                think_ms * rng.uniform(0.8, 1.2) / 1000)
            async for piece in super().stream(*args, **kw):
                yield piece

    class S(Session):
        def brain(self, provider=None, decider=None, planning=False, model=None):
            return super().brain(provider, decider, planning, Model() if planning and model is None else model)

    s = S(Config(provider="fake:demo", decider="local", early_done=False), ws=Wire())
    # The "Mac" is simulated in this process: nothing real can be reached.
    s.scripted_ok, s.owner = lambda mode: True, True
    await s.create({"mode": "drive", "modes": ["drive", "dry-run"], "platform": "macos", "app_notes": False,
                    "drive_consent": True, "capabilities": ["draw", "confirm.bind"],
                    "displays": [dict(id=1, width_pt=128, height_pt=96, scale=1, origin=[0, 0])]})
    s.capture_mode = "screen"
    seq, ran, ran_at, args_after = 0, "", 0.0, REPORT_AFTER_S

    async def receive(kind, **data):
        await s.receive(json.dumps({"type": kind, "data": data}))

    async def changed():
        nonlocal seq
        seq += 1
        image = BytesIO()
        Image.new("RGB", (128, 96), (hash(json.dumps(mac.result())) % 256, seq * 90 % 256, 128)).save(image, "JPEG")
        await s.receive(HEADER.pack(1, s.clock.now(), seq) + image.getvalue())
        await receive("media.frame.meta", seq=seq, display=1)
        await report()
        els = [dict(n=1, role="AXTextArea", title="Body", value=mac.docs[-1], x=4, y=4, w=60, h=60)] if mac.docs else []
        els += [dict(n=2 + i, role="AXRadioButton", title="Start Page", x=4 + 9 * i, y=70, w=8, h=8) for i in range(mac.tabs)]
        els += [dict(n=40, role="AXLink", title="Article", x=70, y=40 - 9 * mac.scrolled, w=20, h=8)]
        await receive("ax.elements", table=f"t{seq}", frame_seq=seq, frame=[128, 96], elements=els, app=mac.front)

    async def report():
        focus = {"ax_focus": {"role": "AXTextArea" if mac.focused else "AXWindow", "title": "Body",
                              "after_cmd": ran}}
        await receive("client.state", held=[], frontmost_app=mac.front, pointer={"x": 5, "y": 5}, **focus)

    async def noise():
        """Another window (a chat, a video) that never stops changing."""
        while busy:
            await asyncio.sleep(0.12)
            await changed()

    async def heartbeat():
        """The app looks twice a second (ClientSession.stateTimer) but reports
        only a change, or for a while after a command (reportsState)."""
        last = None
        while True:
            await asyncio.sleep(0.5)
            now = (mac.front, mac.focused, ran)
            if now != last or time.monotonic() - ran_at < args_after:
                last = now
                await report()

    asked = []
    sent, refused, state, last_task = [], [], None, None
    await changed()
    started = time.monotonic()
    await receive("input.text.append", text=request)

    async def play():
        nonlocal last_task, ran, ran_at
        while True:
            event = await events.get()
            data = event["data"]
            if event["type"] == "computer.commands":
                for c in data["cmds"]:
                    sent.append(c["line"])
                    cmd = parse_line(c["line"])
                    await receive("computer.command.results",
                                  results=[dict(cmd_id=c["cmd_id"], ok=isinstance(cmd, Command), at=s.clock.now())])
                    ran, ran_at = c["cmd_id"], time.monotonic()
                    await mac.apply(cmd, changed, rng)
            elif event["type"] == "confirm.request":
                asked.append(data.get("line") or data.get("summary") or "?")  # nobody answers: it must not act
                await receive("confirm.reply", confirm_id=data["confirm_id"], approved=False)
            elif event["type"] == "task.updated":
                last_task = data.get("task_id", last_task)
            elif event["type"] == "error":
                refused.append(data.get("message", ""))

    player, beat, other = (asyncio.create_task(c) for c in (play(), heartbeat(), noise()))
    try:
        async with asyncio.timeout(40):
            while True:
                await asyncio.sleep(0.02)
                chain = getattr(s, "chain", None)
                if (chain is None or chain.done()) and (s.job is None or s.job.done()) and events.empty():
                    break
        # The newest task is how the whole job ended.
        state = "stopped" if refused or last_task in s.stopped else "done"
    except TimeoutError:
        state = "timeout"
    took = time.monotonic() - started
    if player.done():
        player.result()  # a mistake in the simulation is not a result
    player.cancel()
    beat.cancel()
    other.cancel()
    await s.close()
    typed = [x.split('"')[1] for x in lines if x.startswith("type")]
    want = dict(front=lines[0].split('"')[1], docs=typed, tabs=int("press cmd+t" in lines),
                scrolled=sum(x.startswith("scroll") for x in lines), stray=[])
    right = mac.result() == want
    return dict(job=name, seconds=round(took, 2), model_calls=calls, right=right, state=state, sent=sent,
                got=None if right else mac.result(), said=refused[:2], asked=asked[:2])


async def run(runs, think_ms, seed, at_once):
    gate, rng = asyncio.Semaphore(at_once), random.Random(seed)
    cases = [(n, random.Random(rng.random())) for _ in range(runs) for n in JOBS]
    rng.shuffle(cases)

    async def guarded(n, r):
        async with gate:
            return await one(n, think_ms, r)

    return await asyncio.gather(*(guarded(n, r) for n, r in cases))


def compare(old, new):
    out = ["| Job | Before, median (range) | After, median (range) | Model calls | Wrong before | Wrong after | Stopped before/after |",
           "|---|---:|---:|---:|---:|---:|---:|"]
    for n in JOBS:
        a, b = ([r for r in x if r["job"] == n] for x in (old, new))
        t = lambda x: (lambda v: f"{statistics.median(v):.1f} s ({min(v):.1f}–{max(v):.1f})" if v else "none right")(
            [r["seconds"] for r in x if r["right"]])
        calls = lambda x: f"{statistics.mean(r['model_calls'] for r in x):.1f}"
        wrong = lambda x: f"{sum(not r['right'] and r['state'] == 'done' for r in x)}/{len(x)}"
        stop = lambda x: sum(not r["right"] and r["state"] != "done" for r in x)
        out.append(f"| {n} | {t(a)} | {t(b)} | {calls(a)} → {calls(b)} | {wrong(a)} | {wrong(b)} | {stop(a)}/{stop(b)} |")
    return "\n".join(out)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=20, help="runs of each job")
    ap.add_argument("--think-ms", type=float, default=3000, help="simulated time of one model answer")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--at-once", type=int, default=12)
    ap.add_argument("--report-after", type=float, default=3.0, help="0 for the old app, which reported only changes")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--compare", nargs=2, type=Path)
    args = ap.parse_args()
    REPORT_AFTER_S = args.report_after
    if args.compare:
        print(compare(*(json.loads(p.read_text()) for p in args.compare)))
    else:
        os.environ["HOME"] = tempfile.mkdtemp()  # nothing of the user's is read or written
        rows = asyncio.run(run(args.runs, args.think_ms, args.seed, args.at_once))
        if args.out:
            args.out.write_text(json.dumps(rows, indent=1))
        print(compare(rows, rows))
