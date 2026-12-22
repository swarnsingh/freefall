"""The later steps of one request run without a model, each only once the step
before it shows on screen. Anything unclear, unproved or limited ("but do not
...") is the planner's, which looks first. Offline: a fake app, no model."""

import asyncio

import pytest
from test_instant import NoNetwork, ack, as_brain_host, client, page_moved, send, until

from freefall import instant
from freefall.elements import ElementTable
from freefall.server import dispatch

APPS = ("TextEdit", "Notes", "Safari", "Mail")


@pytest.fixture(autouse=True)
def apps(monkeypatch):
    monkeypatch.setattr(instant, "_installed_app", lambda n: n in APPS)
    monkeypatch.setattr(dispatch, "FOCUS_REPORT_LAG_S", 0.1)


def step(rest, app="TextEdit", can_type=False):
    got = instant.next_step(rest, can_type=can_type, platform="macos", app=app)
    return got and (got[0].kind, got[1], got[2])


@pytest.mark.parametrize("rest,app,want", [
    ("new document", "TextEdit", ("press", "new document", "")),
    ("press cmd+n and type \"a and b\"", "TextEdit", ("press", "press cmd+n", 'type "a and b"')),
    ("new tab, then open youtube.com", "Safari", ("press", "new tab", "open youtube.com")),
    ("scroll down", "Safari", ("scroll", "scroll down", "")),
    ("open Notes and tell me the first line", "Safari", ("open", "open Notes", "tell me the first line")),
])
def test_a_plain_step_is_taken(rest, app, want):
    assert step(rest, app) == want


@pytest.mark.parametrize("rest", [
    'type "salt and pepper" and press return', 'type "do not enter"', "type “if only”, then new document",
])
def test_quoted_text_is_typed_whole_and_only_into_a_fresh_place(rest):
    assert step(rest) is None
    kind, part, _ = step(rest, can_type=True)
    assert kind == "type" and part.count('"') + part.count("“") + part.count("”") == 2


@pytest.mark.parametrize("rest", [
    "type hello and press return", "type a poem",  # where the text ends is a guess
    "press return", "press delete", "press cmd+q", "press cmd+w", "press cmd+shift+d",  # may send, remove or close
    "copy", "paste", "undo that", "select all",  # nothing to see, or it depends on what came before
    "close this window", "quit TextEdit", "click", "double click", "again",
    "new document but do not save it", "new document if none is open", "open Notes, don't change anything",
    "scroll down until you see the price", "open Notes?", "open Xyzzyapp", "open the first result", "reminders app", "",
    "new tab",  # the font panel in TextEdit
])
def test_everything_else_is_the_planners(rest):
    assert step(rest, can_type=True) is None


REQUEST = 'open TextEdit, then new document and type "hello"'


async def state(ws, s, app, role=None, after=""):
    extra = {"ax_focus": {"role": role, "title": "", "after_cmd": after}} if role else {}
    await send(ws, "client.state", held=[], frontmost_app=app, pointer={"x": 110, "y": 60}, **extra)


def show(s, n, value, app="TextEdit"):
    latest = s.ring.newest()
    el = dict(role="AXTextArea", title="", value=value, x=1, y=1, w=20, h=20)
    s.elements.put(ElementTable(f"t{n}", latest.seq + 1, latest.width, latest.height, {1: el}, app=app))


def drive(monkeypatch, scenario, request=REQUEST):
    """Start `request`; scenario(ws, s, planned) plays the app. `planned` is
    what reached the planner."""
    as_brain_host(monkeypatch, "macos")
    net = NoNetwork(monkeypatch)
    planned = []

    async def go():
        async with client("drive", decider="fake", app_response_timeout_s=0.15) as (ws, s):
            monkeypatch.setattr(type(s), "uses_elements", True)
            monkeypatch.setattr(type(s), "DIRECT_WAIT_S", 0.5)
            monkeypatch.setattr(s, "require_key", lambda *_: None)
            real = s.start

            async def start(text, mode=None, *a, split=True, **kw):
                if split:
                    return await real(text, mode, *a, split=split, **kw)
                planned.append((text, s.draw_notes[-1]))

            monkeypatch.setattr(s, "start", start)
            await send(ws, "input.text.append", text=request)
            await scenario(ws, s)
            await asyncio.wait_for(s.chain, 5)

    asyncio.run(go())
    assert net.calls == []
    return planned


async def line(ws):
    return (await until(ws, "computer.commands"))["cmds"][0]


async def opened(ws, s, app="TextEdit"):
    c = await line(ws)
    assert c["line"] == 'open "TextEdit"'
    await ack(ws, c)
    await page_moved(ws, s, "black")
    show(s, 40, "an older document")
    await state(ws, s, app)


async def new_document(ws, s, role="AXTextArea", stale=False, changes="TextEdit"):
    c = await line(ws)
    assert c["line"] == "press cmd+n"
    await ack(ws, c)
    await page_moved(ws, s, "white")
    if changes:
        show(s, 50, "", changes)
    await asyncio.sleep(0.15)
    await state(ws, s, "TextEdit", role, "" if stale else c["cmd_id"])


async def nothing_more(ws):
    with pytest.raises(TimeoutError):
        async with asyncio.timeout(2.6):
            await until(ws, "computer.commands")


@pytest.mark.parametrize("limit", ["but do not click anything", "but only if a page is open", "unless it is long"])
def test_a_limit_at_the_end_holds_back_every_step(limit):
    assert step("new tab and scroll down and scroll up", "Safari") == ("press", "new tab", "scroll down and scroll up")
    assert step(f"new tab and scroll down and scroll up {limit}", "Safari") is None


def test_three_steps_run_in_order_with_no_model(monkeypatch):
    async def app(ws, s):
        await opened(ws, s)
        await new_document(ws, s)
        c = await line(ws)
        assert c["line"] == 'type "hello"'
        await ack(ws, c)
        await page_moved(ws, s, "black")
        show(s, 1, "hello")
        await until(ws, "task.updated", title='type "hello"', state="done")
        await asyncio.wait_for(s.chain, 5)
        assert not s.stopped

    assert drive(monkeypatch, app) == []


def test_typing_not_read_back_goes_to_the_planner_as_unproved(monkeypatch):
    async def app(ws, s):
        await opened(ws, s)
        await new_document(ws, s)
        await ack(ws, await line(ws))
        await page_moved(ws, s, "black")
        show(s, 1, "helo")  # something changed, but not to what was asked
        await asyncio.wait_for(s.chain, 5)
        assert s.stopped  # no tick for it

    [(text, note)] = drive(monkeypatch, app)
    assert text == REQUEST and "was not seen to work" in note
    assert "'open TextEdit'; 'new document'" in note and "continue with: 'type \"hello\"'" in note


@pytest.mark.parametrize("front", ["Safari", None])
def test_another_app_in_front_stops_the_shortcuts(monkeypatch, front):
    async def app(ws, s):
        if front:
            await opened(ws, s, front)
        else:
            await ack(ws, await line(ws))
            await page_moved(ws, s, "black")
        await nothing_more(ws)

    [(_, note)] = drive(monkeypatch, app)
    assert "'open TextEdit'" in note and "continue with: 'new document" in note


def test_a_front_that_passes_through_another_app_is_waited_for(monkeypatch):
    async def app(ws, s):
        await opened(ws, s, "Ollama")  # a panel closed on the way
        await asyncio.sleep(0.3)
        await state(ws, s, "TextEdit")
        await new_document(ws, s, "AXWindow")

    [(_, note)] = drive(monkeypatch, app)
    assert "'new document'" in note


@pytest.mark.parametrize("role", [None, "AXWindow", "AXList"])
def test_no_text_box_in_focus_means_no_blind_typing(monkeypatch, role):
    async def app(ws, s):
        await opened(ws, s)
        await new_document(ws, s, role)
        await nothing_more(ws)

    [(_, note)] = drive(monkeypatch, app)
    assert "continue with: 'type \"hello\"'" in note and "was not seen" not in note


def test_focus_read_before_the_key_is_not_trusted(monkeypatch):
    async def app(ws, s):
        await opened(ws, s)
        await new_document(ws, s, stale=True)
        await nothing_more(ws)

    assert "continue with: 'type" in drive(monkeypatch, app)[0][1]


@pytest.mark.parametrize("changes", [None, "Safari"])
def test_a_change_in_another_window_does_not_prove_a_step(monkeypatch, changes):
    async def app(ws, s):
        await opened(ws, s)
        await new_document(ws, s, changes=changes)
        await asyncio.wait_for(s.chain, 5)
        assert s.stopped

    [(_, note)] = drive(monkeypatch, app)
    assert "was not seen to work" in note and "'new document" in note


def test_another_window_that_never_stops_changing_does_not_matter(monkeypatch):
    async def app(ws, s):
        async def noise():
            for i in range(100):
                await page_moved(ws, s, ("red", "blue")[i % 2])
                if (t := s.elements.latest) is not None:
                    s.elements.receive(dict(unchanged=True, table=t.table, frame_seq=s.ring.seq, frame=[t.width, t.height]))

        await opened(ws, s)
        t = asyncio.create_task(noise())
        assert (await line(ws))["line"] == "press cmd+n"
        t.cancel()
        await s.stop()

    drive(monkeypatch, app)


def test_stop_between_two_steps_drops_the_rest(monkeypatch):
    async def app(ws, s):
        await opened(ws, s, "Safari")  # so the next step is still waiting
        await until(ws, "task.updated", state="done")
        await s.stop()
        await state(ws, s, "TextEdit")
        await nothing_more(ws)

    assert drive(monkeypatch, app) == []


def test_a_screen_that_never_settles_is_the_planners(monkeypatch):
    async def app(ws, s):
        await opened(ws, s)

        async def noise():
            for i in range(80):
                await page_moved(ws, s, ("red", "blue")[i % 2])

        t = asyncio.create_task(noise())
        await asyncio.wait_for(s.chain, 6)
        t.cancel()

    assert len(drive(monkeypatch, app)) == 1
