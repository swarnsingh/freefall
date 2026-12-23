"""Hands-free commands with on-device transcription and an optional wake word.

Only the final transcript may start a task. The configured planner can receive
that request and screen frames. Background speech never triggers a prefill.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import re
import sys
import time
from dataclasses import dataclass

from ..audio.early import EarlyTranscriber, early_enabled
from ..audio.local_speech import is_local
from ..audio.stt import make_stt
from ..audio.utterance import clean_transcript, heard_speech, is_stop
from ..audio.vad import EnergyVAD
from ..decide.local import LocalDecider
from ..decide.base import addressed_to_agent
from ..audio.wake import is_wake_stop, strip_wake, yes_no

RATE = 24_000  # what the app streams in Live (live.state audio_rate)
MIN_UTTERANCE_S = 0.35  # shorter sounds (a cough, a click) are not sentences
# Said to another assistant (this Mac's Claude voice call, Siri, Alexa...).
_TO_SOMEONE_ELSE = re.compile(r"^\W*(?:hey|hi|ok|okay)?[\s,]*(?:claude|cloud|clod|siri|alexa|google|chatgpt)\b", re.I)
ADDRESSED_MIN = 0.8  # offline check: a command, not conversation
LOCAL_PAUSE_MS = 750
TRANSCRIBE_TIMEOUT_S = 12.0
QUEUE_MAX = 3  # sentences waiting for the speech model; older ones are dropped
# Act before the full pause: once the early transcript of what was said is
# ready and reads as a whole request, this much quiet ends the sentence
# instead of LOCAL_PAUSE_MS. A request that trails off ("open Chrome and")
# keeps the full pause.
EARLY_COMMIT_MS = 400
_TRAILING = re.compile(r"(?:\b(?:and|then|or|but|to|for|with|in|on|the|a|an|of|also|plus|from|into)|[,;:])\W*$", re.I)
# Said right after an early start: the rest of the same request.
CONTINUE_WINDOW_S = 3.0
# Without the wake word, an update ("make it bigger") steers the running task
# only this soon after the user's last request: later it may be side talk.
STEER_WINDOW_S = 20.0
_CONTINUES = re.compile(r"^\W*(?:and|then|also|plus|after\s+that|and\s+then|in|on|with|to|for)\b", re.I)


# FREEFALL_LIVE_DEBUG=1 prints audio levels and error types only.
DEBUG = os.environ.get("FREEFALL_LIVE_DEBUG") == "1"


@dataclass
class _Sentence:
    pcm: bytes
    early: EarlyTranscriber | None
    confirmation: str | None
    pointer: dict | None
    generation: int
    early_commit: bool = False
    choices: tuple = ()  # the buttons open when speech started

    def discard(self) -> None:
        if self.early:
            self.early.cancel()


_CHOICE_SYNONYMS = {
    # what people say -> words a button name may hold
    "don't save": ("don't save", "delete", "discard", "don't keep"),
    "no": ("don't save", "delete", "discard", "don't keep"),
    "nahi": ("don't save", "delete", "discard"),
    "save": ("save", "keep"),
    "yes": ("save", "keep", "ok", "quit", "close"),
    "haan": ("save", "keep", "ok", "quit", "close"),
    "delete": ("delete", "don't save", "discard"),
    "discard": ("discard", "delete", "don't save"),
    "cancel": ("cancel",),
    "keep it open": ("cancel",),
    "leave it": ("cancel",),
    "rehne do": ("cancel",),
}


def _norm(t: str) -> str:
    t = t.casefold().replace("’", "'")
    t = re.sub(r"\bdo not\b|\bdont\b|\bnot\b|\bnever\b", "don't", t)
    return " ".join(re.findall(r"[\w']+", t))


_ORDINALS = {"first": 0, "1st": 0, "second": 1, "2nd": 1, "third": 2, "3rd": 2, "fourth": 3, "4th": 3, "last": -1}
_ORDINAL_FILLER = {"the", "one", "button", "option", "choice", "please", "a", "number", "item"}


def pick_ordinal(text: str, names: list[str]) -> str | None:
    """The button said by its place ("the first one", "second", "last"), only
    when the whole reply is that and the place exists. Anything else, such as
    "the first one but not now", is not an answer."""
    words = _norm(text).split()
    places = [w for w in words if w in _ORDINALS]
    if len(places) != 1 or any(w not in _ORDINALS and w not in _ORDINAL_FILLER for w in words):
        return None
    try:
        return names[_ORDINALS[places[0]]]
    except IndexError:
        return None


_CHOICE_STOP = {"the", "button", "one", "please", "a", "an", "i", "choose", "pick", "press", "click", "select"}


def ambiguous_choice(text: str, names: list[str]) -> list[str]:
    """Two or more buttons the reply fits equally ("save" with "Save to iCloud"
    and "Save to Mac"): the names to ask about, else []. A reply that is only a
    negation or no word of any button is not ambiguous, just not an answer."""
    words = [w for w in _norm(text).split() if w not in _CHOICE_STOP]
    if not words or "don't" in words:
        return []
    fits = [n for n in names if set(words) <= set(_norm(n).split())]
    return fits if len(fits) >= 2 else []


def pick_choice(text: str, names: list[str]) -> str | None:
    """The button among `names` the user named ("don't save", "cancel"),
    or None. The longest name said wins, so "don't save" is not "save"."""
    said = f" {_norm(text)} "
    norm = {n: _norm(n) for n in names}
    # Fail closed: a negation anywhere before a name ("don't click Save",
    # "I'd rather not save") or two different buttons named ("save or
    # delete?") means the choice is unclear, so nothing is pressed.
    hits = [n for n, k in norm.items() if k and f" {k} " in said]
    negated_name = False
    if hits:
        longest = max(hits, key=lambda n: len(norm[n]))
        before = said.split(f" {norm[longest]} ", 1)[0]
        negated = "don't" in before.split()[-6:] or re.search(r"\b(?:not|never|without|instead)\b", before)
        rivals = {n for n in hits if n != longest and norm[n] not in norm[longest]}
        if rivals:
            return None
        if not negated or norm[longest].startswith("don't "):
            return longest
        # "don't click Save": the name is negated, so only a synonym that is
        # itself a negation ("don't save" -> Delete) may still answer.
        negated_name = True
    for phrase, wants in sorted(_CHOICE_SYNONYMS.items(), key=lambda kv: -len(kv[0])):
        if negated_name and not phrase.startswith("don't "):
            continue
        if f" {phrase} " in said:
            for want in wants:
                found = [n for n, k in norm.items() if k == want or k.startswith(want + " ")]
                if len(found) == 1:
                    return found[0]
            return None
    return None


def _dbg(msg: str) -> None:
    print(f"local-live: {msg}", file=sys.stderr, flush=True)


class LocalLiveError(RuntimeError):
    pass


@dataclass
class _LocalLiveBackend:
    """What the session reads from `live.backend` (name, frame rate)."""

    name: str = "local:hands-free"
    max_fps: float = 1.0


class LocalLiveAgent:
    def __init__(self, session, *, silence_ms: int = LOCAL_PAUSE_MS, stt=None, require_wake: bool | None = None):
        cfg = session.cfg
        if stt is None and not is_local(cfg.stt):
            raise LocalLiveError(
                "Local Live needs an on-device speech model (Settings > Voice, e.g. parakeet:v3 or whisper:turbo)"
            )
        self.session = session
        self.backend = _LocalLiveBackend(name=f"local:{cfg.stt}")
        self.vad = EnergyVAD(rate=RATE, start_ms=120, hangover_ms=silence_ms, min_db=-42.0)
        self._stt = stt or make_stt(cfg.stt, cfg)
        self._queue: asyncio.Queue[_Sentence] = asyncio.Queue()
        self._early_enabled = early_enabled(cfg)
        self._early: EarlyTranscriber | None = None
        self._confirmation: str | None = None
        self._choices: tuple = ()
        self._generation = 0
        self._last_error = -float("inf")
        self._worker: asyncio.Task | None = None
        self._closed = False
        # Wake word optional by default; FREEFALL_LIVE_WAKE_WORD=1 requires it.
        if require_wake is None:
            require_wake = os.environ.get("FREEFALL_LIVE_WAKE_WORD") == "1"
        self.require_wake = require_wake
        self._decider = LocalDecider()
        self.heard = 0  # sentences transcribed
        self.ignored = 0  # sentences without the wake word
        self.requests: list[str] = []  # addressed requests, in order
        self._dbg_t, self._dbg_bytes, self._dbg_peak = time.monotonic(), 0, -120.0
        self.early_commits = 0
        self.dropped = 0  # sentences skipped because transcription fell behind
        self._overflow = False
        self._committed: tuple[float, str] | None = None  # (when, request) of the last early start
        self._last_request_t = -float("inf")  # when the user's last request started a task here
        if DEBUG:
            _dbg(f"local Live on: stt={cfg.stt}")

    async def _addressed(self, text: str) -> float:
        try:
            answers = await self._decider.decide([addressed_to_agent()], text=text)
            probs = [a.probability for a in answers if a.probability is not None]
            return min(probs) if probs else 0.0
        except Exception:
            return 0.0

    async def start(self) -> None:
        warm = getattr(self._stt, "warm", None)
        if warm is not None:
            try:
                async with asyncio.timeout(TRANSCRIBE_TIMEOUT_S):
                    await warm()
            except Exception:
                pass
        self._worker = asyncio.create_task(self._run())

    # ---------------------------------------------------------------- audio
    def feed_audio(self, pcm: bytes) -> None:
        if self._closed or not pcm:
            return
        if DEBUG:
            from ..audio.vad import rms_dbfs

            self._dbg_bytes += len(pcm)
            self._dbg_peak = max(self._dbg_peak, rms_dbfs(pcm))
            if time.monotonic() - self._dbg_t > 5:
                _dbg(f"audio {self._dbg_bytes // 48000:.0f}s received, loudest {self._dbg_peak:.0f} dBFS")
                self._dbg_t, self._dbg_bytes, self._dbg_peak = time.monotonic(), 0, -120.0
        for ev in self.vad.feed(pcm, emit_speech=False):
            if ev.kind == "start":
                self._confirmation = getattr(self.session, "voice_confirm", None)
                self._choices = tuple(self.session.open_choice()) if hasattr(self.session, "open_choice") else ()
                self._hold(True)  # barge-in: a running task waits while they talk
                if self._early_enabled and self._queue.empty():
                    self._early = EarlyTranscriber(self._stt, RATE, noise_db=self.vad.noise_db)
                return
            if ev.kind == "end":
                early, self._early = self._early, None
                if early:
                    early.feed(pcm, ev.pcm)
                snapshot = getattr(self.session, "live_pointer", None)
                sentence = _Sentence(
                    ev.pcm, early, self._confirmation, snapshot() if snapshot else None, self._generation,
                    choices=self._choices,
                )
                if len(ev.pcm) < RATE * 2 * MIN_UTTERANCE_S:
                    sentence.discard()
                    self._hold(False)  # a cough or a click: carry on
                    return
                if self._queue.qsize() >= QUEUE_MAX:
                    self._drop_oldest()
                self._queue.put_nowait(sentence)
                return
        if self._early:
            self._early.feed(pcm, self.vad.utterance)
            self._maybe_commit_early()

    def _maybe_commit_early(self) -> None:
        """End the sentence now when the early transcript is in, covers all
        that was said, reads as a whole request, and the speaker has been
        quiet for EARLY_COMMIT_MS: no need to wait out the full pause."""
        e = self._early
        task = e._task if e else None
        if e is None or task is None or not task.done() or not e._valid or task.cancelled():
            return
        if task.exception() is not None or e._silent * 1000 < EARLY_COMMIT_MS * RATE:
            return
        text = clean_transcript(task.result() or "")
        if not text or _TRAILING.search(text):
            return
        pcm = self.vad.utterance()
        if len(pcm) < RATE * 2 * MIN_UTTERANCE_S:
            return
        self.vad.flush()
        self._early = None
        snapshot = getattr(self.session, "live_pointer", None)
        sentence = _Sentence(
            pcm, e, self._confirmation, snapshot() if snapshot else None, self._generation,
            early_commit=True, choices=self._choices,
        )
        if self._queue.qsize() >= QUEUE_MAX:
            self._drop_oldest()
        self._queue.put_nowait(sentence)
        self.early_commits += 1
        if DEBUG:
            _dbg(f"early start after {e._silent * 1000 // RATE} ms of quiet")

    def _drop_oldest(self) -> None:
        """Transcription is behind: the oldest queued sentence is skipped.
        Counted, and said to the user once (PR #1: a silent drop looked like
        a command that was never heard)."""
        self._queue.get_nowait().discard()
        self.dropped += 1
        self._overflow = True

    async def _run(self) -> None:
        while not self._closed:
            sentence = await self._queue.get()
            if self._overflow:
                self._overflow = False
                with contextlib.suppress(Exception):
                    await self.session.emit(
                        "error", code="local_live_backlog",
                        message="Speech was skipped while the speech model caught up. Please repeat that.",
                    )
            try:
                await self._handle(sentence)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                # Never put microphone transcripts or exception text in logs.
                if DEBUG:
                    _dbg(f"request failed: {type(exc).__name__}")
                now = time.monotonic()
                if now - self._last_error >= 10 and not self._closed:
                    self._last_error = now
                    try:
                        await self.session.emit(
                            "error", code="local_live", message="Voice request failed. Still listening, please repeat."
                        )
                    except Exception:
                        pass
            finally:
                sentence.discard()
                if self._queue.empty() and not self.vad._active:
                    self._hold(False)  # handled: the task goes on, or a stop/update took over

    def _hold(self, on: bool) -> None:
        hold = getattr(self.session, "voice_hold", None)
        if hold is not None:
            try:
                hold(on)
            except Exception:
                pass

    def _steers_running(self, text: str) -> bool:
        """An update ("make it bigger") to the task the user started here
        within STEER_WINDOW_S, while it still runs."""
        from ..server.session import is_correction, is_steer

        job = getattr(self.session, "job", None)
        running = job is not None and not job.done()
        if running and is_correction(text):
            return True  # "no, sorry, Jaipur to Bangalore": any time while it runs
        return running and time.monotonic() - self._last_request_t <= STEER_WINDOW_S and is_steer(text)

    async def _handle(self, sentence: _Sentence) -> None:
        pcm = sentence.pcm
        if not heard_speech(pcm, RATE):
            return
        async with asyncio.timeout(TRANSCRIBE_TIMEOUT_S):
            transcript = await sentence.early.take() if sentence.early else None
            if not transcript:
                transcript = await self._stt.transcribe(pcm, RATE)
        if self._closed or sentence.generation != self._generation:
            return
        text = clean_transcript(transcript)
        self.heard += 1
        request = strip_wake(text) if text else None
        s = self.session
        key = getattr(s, "voice_confirm", None)
        # A queued answer cannot approve a prompt that appeared later or
        # replace a task when the original prompt has already gone away.
        if yes_no(request or text) is not None and key != sentence.confirmation:
            return
        if key and text:
            # A confirmation is waiting: answer it by voice, no click needed.
            # A yes counts only when the question was already showing when
            # they started to speak (checked above), so an earlier sentence
            # never approves a prompt that appeared after it.
            answer = yes_no(request if request is not None else text)
            if answer is not None:
                s.resolve(key, answer)
                if DEBUG:
                    _dbg(f"confirmation answered by voice: {answer}")
                return
        # Only the buttons that were open when they started speaking count, and
        # only a clearly addressed answer ("Freefall, save" or a confident
        # "save"): background speech that happens to name a button is ignored.
        choices = list(sentence.choices) if sentence.choices and s.open_choice() == list(sentence.choices) else []
        pick = pick_choice(request if request is not None else text, choices) if choices and text else None
        if pick and request is None and await self._addressed(text) < ADDRESSED_MIN:
            pick = None
        if pick:
            # The app asked after a spoken close ("Save changes?"): press the
            # button they named. Their answer is final.
            await s.emit("live.transcript", role="user", text=text)
            await s.answer_choice(pick)
            return
        if not key and request is not None and yes_no(request) is True:
            # "Freefall, yes" with nothing to answer: never a task of its own.
            self.ignored += 1
            return
        if text and _TO_SOMEONE_ELSE.match(text):
            self.ignored += 1  # "Hey Claude, ..." is for someone else
            return
        woke = request is not None
        commanded = False  # a command for the computer, said without the wake word
        committed, self._committed = self._committed, None
        if (
            committed is not None
            and time.monotonic() - committed[0] <= CONTINUE_WINDOW_S
            and s.job is not None
            and not s.job.done()
            and (_CONTINUES.match(request or text or "") or (not woke and await self._addressed(text) >= ADDRESSED_MIN))
            and not (is_wake_stop(request or text or "") or is_stop(request or text or ""))
        ):
            # They went on after an early start: one request, planned again
            # in full (the planner has not acted in this short window).
            await s.stop(notify=False)
            request = f"{committed[1]} {request or text}".strip()
            if s.guard_tripped() or self._closed:
                return
            await s.emit("live.transcript", role="user", text=request)
            s.request_pointer = sentence.pointer
            if hasattr(s, "mark_spoken"):
                s.mark_spoken()
            await s.start(request, user=True)
            self.requests.append(request)
            del self.requests[:-20]
            return
        if request is None and text and not self.require_wake:
            # No wake word: take it only when the offline check reads it as a
            # command for the computer ("open Notes", "search flights"), not
            # talk ("I think we should order lunch", "are you listening?").
            if is_stop(text) or is_wake_stop(text) or await self._addressed(text) >= ADDRESSED_MIN:
                request = text
                commanded = True
            elif self._steers_running(text):
                request = text  # "make it bigger" right after a request: an update to it
        if request is None:
            self.ignored += 1  # side talk: dropped here, never shown or logged
            return
        if is_wake_stop(request) or is_stop(request):
            await s.stop()
            await s.label("Listening")
            return
        if s.job is not None and not s.job.done():
            steer = getattr(s, "steer", None)
            recent = time.monotonic() - self._last_request_t <= STEER_WINDOW_S
            if steer is not None and (
                woke
                or recent
                or _CONTINUES.match(request)
                or self._steers_running(request)
                or await self._addressed(request) >= ADDRESSED_MIN
            ):
                # "keep the chart, but move the legend right": an update to
                # the running task, planned with what already ran.
                if hasattr(s, "mark_spoken"):
                    s.mark_spoken()
                if await steer(request):
                    self._committed = None
                    self._last_request_t = time.monotonic()
                    self.requests.append(request)
                    del self.requests[:-20]
                    return
            if not (woke or commanded):
                self.ignored += 1
                return
            # A new command replaces the running task at once: the user never
            # waits on a task that is stuck or no longer wanted.
            await s.stop(notify=False)
        if s.guard_tripped() or self._closed:
            return
        generation = self._generation
        await s.emit("live.transcript", role="user", text=request)
        if self._closed or generation != self._generation or s.guard_tripped():
            return
        s.request_pointer = sentence.pointer
        if hasattr(s, "mark_spoken"):
            s.mark_spoken()
        await s.start(request, user=True)
        self._last_request_t = time.monotonic()
        if sentence.early_commit:
            self._committed = (time.monotonic(), request)
        self.requests.append(request)
        del self.requests[:-20]

    # ------------------------------------------------------------ lifecycle
    def cancel_tools(self) -> list:
        # Stop invalidates even a final that is still inside the recognizer.
        self._generation += 1
        if self._early:
            self._early.cancel()
            self._early = None
        self.vad.flush()
        while not self._queue.empty():
            self._queue.get_nowait().discard()
        self._hold(False)
        return []

    async def close(self) -> None:
        self._closed = True
        self.cancel_tools()
        if self._worker is not None:
            self._worker.cancel()
            try:
                await self._worker
            except (asyncio.CancelledError, Exception):
                pass
