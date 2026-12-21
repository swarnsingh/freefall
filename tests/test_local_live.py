"""Local Live: hands-free with on-device speech, a wake word, and no key."""

import asyncio
import struct
from types import SimpleNamespace

import pytest

from freefall.audio.wake import is_wake_stop, strip_wake
from freefall.live.local_live import RATE, LocalLiveAgent, LocalLiveError

SPEECH = struct.pack("<h", 9000) * int(RATE * 0.6)
QUIET = b"\x00\x00" * int(RATE * 1.0)


@pytest.mark.parametrize(
    "text, request_",
    [
        ("Freefall, open Notes", "open Notes"),
        ("Hey Freefall open Notes.", "open Notes."),
        ("Free fall: scroll down", "scroll down"),
        ("Free-fall, Freefall, type hello", "type hello"),
        ("फ्रीफॉल, Notes kholo", "Notes kholo"),
        ("फ्री फॉल नोट्स खोलो", "नोट्स खोलो"),
        ("I told Freefall to scroll", None),
        ("Freefalling, open mail", None),
        ("Freefall's new feature", None),
        ("open the calendar", None),
        ("Freefall!", None),
    ],
)
def test_strip_wake(text, request_):
    assert strip_wake(text) == request_


@pytest.mark.parametrize("word", ["stop", "Stop.", "ruko", "bas", "रुको", "बस", "band karo"])
def test_stop_words(word):
    assert is_wake_stop(word)


def test_open_notes_is_not_stop():
    assert not is_wake_stop("open Notes")


class StubSTT:
    def __init__(self, words):
        self.words = list(words)
        self.calls = 0

    async def transcribe(self, pcm, rate):
        self.calls += 1
        return self.words.pop(0)


class StubSession:
    def __init__(self):
        self.cfg = SimpleNamespace(stt="parakeet:v3", provider="chatgpt:default")
        self.job = None
        self.started, self.emitted, self.labels = [], [], []
        self.stops = 0

    async def emit(self, kind, **data):
        self.emitted.append((kind, data))

    async def label(self, value):
        self.labels.append(value)

    async def stop(self, notify=True):
        self.stops += 1
        self.job = None

    def guard_tripped(self):
        return False

    async def start(self, text, user=False):
        self.started.append((text, user))
        self.job = asyncio.get_running_loop().create_future()  # a running task


def run(words):
    s = StubSession()
    stt = StubSTT(words)

    async def go():
        agent = LocalLiveAgent(s, silence_ms=300, stt=stt)
        await agent.start()
        for _ in words:
            for chunk in (SPEECH, QUIET):
                for off in range(0, len(chunk), 4800):
                    agent.feed_audio(chunk[off : off + 4800])
            await asyncio.sleep(0.05)
        await asyncio.sleep(0.1)
        await agent.close()
        return agent

    return s, stt, asyncio.run(go())


def test_side_talk_is_ignored_and_addressed_request_starts_a_task():
    s, stt, agent = run(["chalo lunch karte hain", "Freefall, open Notes", "I'll call you later"])
    assert stt.calls == 3
    assert s.started == [("open Notes", True)]
    # Side talk is never shown: only the request is emitted.
    assert [d["text"] for k, d in s.emitted if k == "live.transcript"] == ["open Notes"]
    assert agent.ignored == 2
    assert s.stops == 0  # side talk did not cancel the running task


def test_new_request_replaces_running_task():
    s, _, _ = run(["Freefall, open Notes", "Freefall, open Safari"])
    assert [t for t, _ in s.started] == ["open Notes", "open Safari"]
    assert s.stops == 1


def test_freefall_stop_stops_without_starting():
    s, _, _ = run(["Freefall, open Notes", "Freefall ruko"])
    assert [t for t, _ in s.started] == ["open Notes"]
    assert s.stops == 1
    assert s.labels[-1] == "Listening"


def test_silence_is_never_transcribed():
    s = StubSession()
    stt = StubSTT(["Freefall, open Notes"])

    async def go():
        agent = LocalLiveAgent(s, silence_ms=300, stt=stt)
        await agent.start()
        for _off in range(0, len(QUIET) * 3, 4800):
            agent.feed_audio(b"\x00\x00" * 2400)
        await asyncio.sleep(0.05)
        await agent.close()

    asyncio.run(go())
    assert stt.calls == 0


def test_refuses_cloud_speech():
    s = StubSession()
    s.cfg.stt = "openai:gpt-4o-mini-transcribe"
    with pytest.raises(LocalLiveError):
        LocalLiveAgent(s)


def test_cancel_tools_returns_a_list():
    s = StubSession()
    assert LocalLiveAgent(s, stt=StubSTT([])).cancel_tools() == []


from freefall.audio.wake import yes_no  # noqa: E402


@pytest.mark.parametrize("text", ["yes", "Yes, do it.", "haan", "ha ji", "okay", "go ahead", "हाँ", "theek hai"])
def test_yes(text):
    assert yes_no(text) is True


@pytest.mark.parametrize("text", ["no", "No, leave it.", "nahi", "cancel", "नहीं", "mat karo"])
def test_no(text):
    assert yes_no(text) is False


@pytest.mark.parametrize("text", ["yes I'll call you later", "open Notes", "I don't know"])
def test_not_an_answer(text):
    assert yes_no(text) is None


class ConfirmSession(StubSession):
    def __init__(self):
        super().__init__()
        self.voice_confirm = "k1"
        self.answers = []

    def resolve(self, key, value):
        self.answers.append((key, value))
        self.voice_confirm = None


def run_confirm(words):
    s = ConfirmSession()
    stt = StubSTT(words)

    async def go():
        agent = LocalLiveAgent(s, silence_ms=300, stt=stt)
        await agent.start()
        for _ in words:
            for chunk in (SPEECH, QUIET):
                for off in range(0, len(chunk), 4800):
                    agent.feed_audio(chunk[off : off + 4800])
            await asyncio.sleep(0.05)
        await asyncio.sleep(0.1)
        await agent.close()

    asyncio.run(go())
    return s


def test_plain_yes_answers_a_prompt_that_was_already_showing():
    # Hands-free: no wake word and no click. The second yes finds nothing
    # pending and never starts a task.
    s = run_confirm(["yes", "Freefall, yes"])
    assert s.answers == [("k1", True)]
    assert s.started == []


def test_plain_no_is_enough():
    s = run_confirm(["no, leave it"])
    assert s.answers == [("k1", False)]


def test_a_new_request_still_goes_through_while_asking():
    s = run_confirm(["Freefall, open Notes"])
    assert s.answers == [] and s.started == [("open Notes", True)]


def test_a_command_needs_no_wake_word():
    s, _, agent = run(["I think we should order lunch now.", "open Safari", "Are you listening to me?"])
    assert [t for t, _ in s.started] == ["open Safari"]
    assert agent.ignored == 2


def test_wake_word_can_be_required(monkeypatch):
    monkeypatch.setenv("FREEFALL_LIVE_WAKE_WORD", "1")
    s, _, _ = run(["open Safari", "Freefall, open Notes"])
    assert [t for t, _ in s.started] == ["open Notes"]


def test_talk_to_claude_is_ignored():
    s, _, _ = run(["Hey Claude, can you wake up?", "Cloud, open Safari"])
    assert s.started == []


def test_without_wake_word_a_new_command_replaces_running_work():
    # The user never waits on a task that is stuck: a command for the
    # computer takes over at once (side talk is still dropped, see above).
    s, _, _ = run(["open Notes", "close Safari"])
    assert [t for t, _ in s.started] == ["open Notes", "close Safari"] and s.stops == 1


async def _say(agent, quiet_ms):
    """Speech, then `quiet_ms` of quiet in 100 ms chunks, letting tasks run."""
    for off in range(0, len(SPEECH), 4800):
        agent.feed_audio(SPEECH[off : off + 4800])
        await asyncio.sleep(0)
    for _ in range(quiet_ms // 100):
        agent.feed_audio(b"\x00\x00" * 2400)
        await asyncio.sleep(0.01)


def early_run(words, script):
    s = StubSession()
    stt = StubSTT(words)

    async def go():
        agent = LocalLiveAgent(s, silence_ms=750, stt=stt)
        agent._early_enabled = True
        await agent.start()
        await script(agent, s)
        await asyncio.sleep(0.1)
        await agent.close()
        return agent

    return s, asyncio.run(go())


def test_a_whole_request_starts_before_the_full_pause():
    async def script(agent, s):
        await _say(agent, 600)  # less than the 750 ms pause
        await asyncio.sleep(0.05)
        assert s.started == [("open Notes", True)]

    _, agent = early_run(["open Notes"], script)
    assert agent.early_commits == 1


def test_a_request_that_trails_off_waits_for_the_full_pause():
    async def script(agent, s):
        await _say(agent, 600)
        await asyncio.sleep(0.05)
        assert s.started == []  # "open Chrome and" is not finished

    _, agent = early_run(["open Chrome and", "open Chrome and"], script)
    assert agent.early_commits == 0


def test_going_on_after_an_early_start_plans_the_whole_request_again():
    async def script(agent, s):
        await _say(agent, 600)
        await asyncio.sleep(0.05)
        await _say(agent, 1000)
        await asyncio.sleep(0.05)

    s, agent = early_run(["open Chrome", "and search for flights to Delhi"], script)
    assert s.started == [("open Chrome", True), ("open Chrome and search for flights to Delhi", True)]
    assert s.stops == 1


class SteerSession(StubSession):
    def __init__(self):
        super().__init__()
        self.steered = []

    async def steer(self, text):
        from freefall.server.session import is_steer

        if self.job is None or self.job.done() or not is_steer(text):
            return False
        self.steered.append(text)
        return True


def test_a_spoken_update_soon_after_a_request_steers_the_running_task(monkeypatch):
    s = SteerSession()
    stt = StubSTT(["open the sales chart", "make it bigger", "open Notes"])

    async def go():
        agent = LocalLiveAgent(s, silence_ms=300, stt=stt)
        await agent.start()
        for _ in range(3):
            for chunk in (SPEECH, QUIET):
                for off in range(0, len(chunk), 4800):
                    agent.feed_audio(chunk[off : off + 4800])
            await asyncio.sleep(0.05)
        await asyncio.sleep(0.1)
        await agent.close()

    monkeypatch.setattr(LocalLiveAgent, "_addressed", lambda self, text: _async(0.9 if "open" in text else 0.3))
    asyncio.run(go())
    assert s.steered == ["make it bigger"]
    # "open Notes" is not an update but a new command: it replaces the task.
    assert [t for t, _ in s.started] == ["open the sales chart", "open Notes"]


async def _async(value):
    return value


def test_a_backlog_drop_is_counted_and_said(monkeypatch):
    """PR #1: a sentence skipped under backlog is never silent."""
    import freefall.live.local_live as ll

    agent = ll.LocalLiveAgent.__new__(ll.LocalLiveAgent)
    agent._queue = asyncio.Queue()
    agent.dropped = 0
    agent._overflow = False
    for _ in range(ll.QUEUE_MAX):
        agent._queue.put_nowait(type("S", (), {"discard": lambda self: None})())
    agent._drop_oldest()
    assert agent.dropped == 1 and agent._overflow
