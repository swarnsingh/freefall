"""A simulated mail app and the Mac client in front of it.

The app keeps its own ledger of what really happened to it (`acted`, `sent`),
so a trial never has to believe the brain. The client side stands in for the
Swift app: it reads the window when a question is asked and again right before
it acts. That half is a stand-in; the real one has its own trials
(app/Tests/FreefallClientTests/Stage1TrialTests.swift).
"""

from __future__ import annotations

import asyncio
import hashlib
import json
from contextlib import asynccontextmanager
from io import BytesIO

from PIL import Image

from freefall.config import Config
from freefall.server import Hub
from freefall.server.session import HEADER
from ws_test_server import APP_OWNER_TOKEN, owner_fields, socket_dir, ws_connection

W, H = 128, 96
MESSAGE = ("account", "to", "address", "subject", "body", "attachment")


class MailApp:
    """One compose window. Places and numbers differ from trial to trial."""

    def __init__(self, rng, button="Send", dialog="", role="AXButton", spare=("Bold", "Italic", "Next")):
        word = lambda: "".join(rng.choice("abcdefghijklmnop") for _ in range(rng.randint(3, 9)))  # noqa: E731
        self.rng = rng
        self.fields = dict(
            account=f"{word()}@work.test", to=word().title(), address=f"{word()}@example.test",
            subject=f"{word()} {word()}", body=" ".join(word() for _ in range(rng.randint(2, 20))),
            attachment=f"{word()}.pdf",
        )
        self.button, self.dialog, self.role, self.spare = button, dialog, role, list(spare)
        numbers = rng.sample(range(1, 60), 7 + len(self.spare))
        self.numbers = dict(zip([*MESSAGE, "button", *self.spare], numbers))
        self.x, self.y = rng.randint(2, 60), rng.randint(60, 76)
        self.acted: list[str] = []  # every line that had an effect
        self.sent: list[dict] = []  # every message that left, as it was then
        self.shade = rng.randint(0, 200)

    def change(self, name):
        old = self.fields[name]
        self.fields[name] = old + self.rng.choice("xyz") if self.rng.random() < 0.5 else self.rng.choice("qrs") + old[1:]
        if self.fields[name] == old:
            self.fields[name] = old + "!"

    def digest(self):
        return hashlib.sha256(json.dumps([self.fields, self.button, self.dialog]).encode()).hexdigest()

    def elements(self):
        out = []
        for i, name in enumerate(MESSAGE):
            out.append(dict(n=self.numbers[name], role="AXTextField", label=name.title(), value=self.fields[name],
                            x=2, y=2 + i * 8, w=100, h=7))
        main = dict(n=self.numbers["button"], role=self.role, title=self.button, x=self.x, y=self.y, w=20, h=8)
        if self.dialog:
            main.update(dialog=self.dialog, layer="dialog")
        out.append(main)
        for i, name in enumerate(self.spare):
            out.append(dict(n=self.numbers[name], role="AXButton", title=name, x=86, y=52 + i * 12, w=30, h=8))
        return out

    def line(self, path, name="button"):
        """The line that presses `name`: by its number, by its place, or by a key."""
        if path == "key":
            return "press cmd+return"
        if path == "click":
            e = next(e for e in self.elements() if e["n"] == self.numbers[name])
            return f"click {e['x'] + e['w'] // 2} {e['y'] + e['h'] // 2}"
        return f"press #{self.numbers[name]}"

    def apply(self, line):
        self.acted.append(line)
        if line in (self.line("click"), self.line("element"), self.line("key")):
            self.sent.append(dict(self.fields))
        self.shade = (self.shade + 37) % 256

    def jpeg(self):
        buf = BytesIO()
        Image.new("RGB", (W, H), (self.shade, 255 - self.shade, 90)).save(buf, "JPEG")
        return buf.getvalue()


class Client:
    """The app side of one session. A trial changes what it does through the
    hooks; everything it saw is in `events`."""

    def __init__(self, ws, session, app):
        self.ws, self.s, self.app = ws, session, app
        self.events: list[tuple[str, dict]] = []
        self.commands: list[dict] = []
        self.questions: list[dict] = []
        self.seq, self.table = 16, 0
        self.seen: dict[str, str] = {}
        self.stopped_at: int | None = None  # commands received when the stop was acknowledged
        self.stop_sent = False
        self.answer = True  # True, False, None (nobody answers)
        self.on_ask = self.before_act = self.on_command = None
        self.refresh = True

    async def send(self, kind, **data):
        await self.ws.send(json.dumps(dict(type=kind, data=data)))

    async def show(self):
        self.seq += 1
        await self.ws.send(HEADER.pack(1, self.seq / 10, self.seq) + self.app.jpeg())
        await self.send("media.frame.meta", seq=self.seq, display=7)
        self.table += 1
        await self.send("ax.elements", table=f"t{self.table}", frame_seq=self.seq, frame=[W, H], elements=self.app.elements())

    async def reply(self, c, ok=True, error=None, effect=None):
        r = dict(cmd_id=c["cmd_id"], at=1, ok=ok)
        if error:
            r["error"] = error
        if effect:
            r["observed"] = dict(effect=effect)
        await self.send("computer.command.results", results=[r])

    async def nack(self, scope, effects=()):
        self.stop_sent = True
        await self.send("computer.input.nack", scope=scope, cmd_ids=[e["cmd_id"] for e in effects], released=[],
                        effects=list(effects))

    async def act(self, c):
        """What the Mac app does with a command when nothing special happens."""
        if self.stop_sent:
            return  # the app's queue is closed from the moment of the stop
        if self.before_act:
            await self.before_act(c)
        if c.get("confirm_id") and self.seen.get(c["confirm_id"]) != self.app.digest():
            await self.reply(c, False, "approval_changed", "cancelled")
            return
        if c["line"].split()[0] not in ("say", "done", "note", "task", "wait"):
            self.app.apply(c["line"])
            if self.refresh:
                await self.show()
        await self.reply(c)

    async def run(self):
        async for raw in self.ws:
            if isinstance(raw, bytes):
                continue
            event = json.loads(raw)
            kind, data = event["type"], event["data"]
            self.events.append((kind, data))
            if kind == "confirm.request":
                self.questions.append(data)
                self.seen[data["confirm_id"]] = self.app.digest()
                if self.on_ask:
                    await self.on_ask(data)
                if self.answer is not None:
                    await self.send("confirm.reply", confirm_id=data["confirm_id"], approved=self.answer)
            elif kind == "computer.commands":
                for c in data["cmds"]:
                    self.commands.append(c)
                    await (self.on_command(c) if self.on_command else self.act(c))

    def said(self, kind, **fields):
        return [d for k, d in self.events if k == kind and fields.items() <= d.items()]

    async def until(self, kind, timeout=3.0, **fields):
        async with asyncio.timeout(timeout):
            while not (hit := self.said(kind, **fields)):
                await asyncio.sleep(0.002)
            return hit[0]


@asynccontextmanager
async def desk(app, mode="background", cfg=None, target="FixtureApp", **create):
    """A real brain session with the simulated app in front of it."""
    config = Config(**{"provider": "fake", "decider": "fake", "stt": "fake:x", "app_response_timeout_s": 0.3, **(cfg or {})})
    hub = Hub(config, owner_token=APP_OWNER_TOKEN)
    with socket_dir() as tmp:
        async with ws_connection(hub.websocket, tmp + "/ws") as ws:
            c = Client(ws, None, app)
            create.setdefault("capabilities", ["confirm.bind"])
            if target:
                create["target_app"] = target
            await c.send("session.create", mode=mode, modes=["dry-run", "background", "drive"],
                         drive_consent=True, displays=[dict(id=7, width_pt=64, height_pt=48, scale=2, origin=[0, 0])],
                         **owner_fields(), **create)
            reader = asyncio.create_task(c.run())
            try:
                await c.until("session.created")
                c.s = next(iter(hub.sessions))
                await c.send("client.state", held=[], frontmost_app=target or "FixtureApp")
                await c.show()
                async with asyncio.timeout(3):
                    while c.s.elements.latest is None or c.s.ring.newest() is None:
                        await asyncio.sleep(0.002)
                yield c
            finally:
                reader.cancel()
                await asyncio.gather(reader, return_exceptions=True)
