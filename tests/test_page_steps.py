"""Requests made of pages to open ("search Google for A, then open another tab
and search for B") run without a model, each page checked in the browser
before the next (live: the planner took 15 s and more for two searches)."""

import asyncio

import pytest
from test_instant import NoNetwork, ack, as_brain_host, client, page_moved, send, until

from freefall import instant
from freefall.elements import BrowserPage, ElementTable

G = "https://www.google.com/search?q="


@pytest.mark.parametrize("text,links,rest", [
    ("Search Google for trains to Agra, then open another tab and search for Agra weather",
     [G + "trains+to+Agra", G + "Agra+weather"], ""),
    ("Open a new tab and search Google for hotels in Delhi", [G + "hotels+in+Delhi"], ""),
    ("search google for salt and pepper, then search youtube for lofi music",
     [G + "salt+and+pepper", "https://www.youtube.com/results?search_query=lofi+music"], ""),
    ("search google for cats then open gmail", [G + "cats", "https://mail.google.com"], ""),
    ("search google for cats, then compare the first two", [G + "cats"], "compare the first two"),
    ("open youtube.com, then open gmail", ["https://youtube.com", "https://mail.google.com"], ""),
    ("in a new tab search for best phones and in another tab search for best laptops",
     [G + "best+phones", G + "best+laptops"], ""),
    # What needs reading, choosing or doing stays the planner's, after the pages.
    ("Search Google for flights to Goa and tell me the cheapest", [G + "flights+to+Goa"], "tell me the cheapest"),
    ("open a new tab, search for red shoes, send it to Dana", [G + "red+shoes"], "send it to Dana"),
])
def test_page_steps(text, links, rest):
    intent, first, left = instant.link_steps(text)
    assert list(intent.links) == links and left == rest and text.startswith(first)


@pytest.mark.parametrize("text", [
    "search google for cats",  # `match` has it
    "search for the budget file and open gmail",  # maybe the app in front
    "search google for this page", "open Safari and search for cats", "search for cats then open another tab",
    'search google for "a b" and open github.com', "what is up and search google for cats?",
    "delete my files, then search google for cats", "search google for cats\nopen a new tab", "",
    "search Google for life back then", "search google for every now and then", "open youtube.com, then",
    "search google for life back then and open gmail", "in a new tab search for what we wore then",
    "open file:///etc/passwd, then open gmail", "open javascript:alert(1) and open gmail",
])
def test_everything_else_is_the_planners(text):
    assert instant.link_steps(text) is None


def test_a_long_request_is_read_quickly():
    import time

    t = time.perf_counter()
    for text in ("search google for " + "a, " * 190, "open " + " and" * 140, "in a tab " * 65, "then " * 118):
        instant.link_steps(text)
    assert time.perf_counter() - t < 0.5


def show(s, n, url, tabs):
    latest = s.ring.newest()
    s.elements.put(ElementTable(f"t{n}", latest.seq + 1, latest.width, latest.height, {},
                                page=BrowserPage(1, n, url, "page", tabs, tabs)))


REQUEST = "Search Google for cats, then open another tab and search for dogs"


def drive(monkeypatch, second, check):
    as_brain_host(monkeypatch, "macos")
    net = NoNetwork(monkeypatch)

    async def run():
        async with client("background", decider="fake", app_response_timeout_s=0.15) as (ws, s):
            monkeypatch.setattr(type(s), "OPEN_LOAD_S", 0.6)
            monkeypatch.setattr(type(s), "uses_elements", True)
            show(s, 1, "https://example.com/", 1)
            await send(ws, "input.text.append", text=REQUEST)
            c = (await until(ws, "computer.commands"))["cmds"][0]
            assert c["line"] == f'open "{G}cats"'
            await ack(ws, c)
            await page_moved(ws, s, "black")
            await asyncio.sleep(0.1)
            show(s, 2, G + "cats", 2)
            c = (await until(ws, "computer.commands"))["cmds"][0]  # only now, the first being there
            assert c["line"] == f'open "{G}dogs"'
            await ack(ws, c)
            await page_moved(ws, s, "white")
            await asyncio.sleep(0.1)
            if second:
                show(s, 3, second, 3)
            await check(ws, s)

    asyncio.run(run())
    assert net.calls == []


def test_two_searches_run_in_order_without_a_model(monkeypatch):
    async def check(ws, s):
        await until(ws, "task.updated", title=REQUEST, state="done")
        await asyncio.wait_for(s.job, 3)
        assert not s.stopped

    drive(monkeypatch, G + "dogs", check)


@pytest.mark.parametrize("second", [None, "https://other.example/"])
def test_a_page_that_does_not_show_is_not_called_done(monkeypatch, second):
    async def check(ws, s):
        error = await until(ws, "error", code="instant")
        assert "Opened 1 of 2 pages" in error["message"]
        await asyncio.wait_for(s.job, 3)
        assert s.stopped

    drive(monkeypatch, second, check)
