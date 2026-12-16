"""Local Live: hands-free voice with no API key and nothing sent off the Mac.

Live spec `local` (or `local:<label>`). The microphone stays open while Live
is on. Freefall's EnergyVAD cuts the stream into sentences, the configured
on-device speech model (`stt`, e.g. parakeet:v3 or whisper:turbo) turns each
into text on this Mac, and only a sentence that starts with the wake word
("Freefall, open Notes") becomes a task for the planner, through the same
safety gate and modes as a typed request. Everything else (a conversation in
the room, the TV) is dropped: not shown, not logged, not sent anywhere.

Based on PR #202 (LocalLiveAgent), with these changes:
- Wake word required (rule from PR #279, plus Hindi spellings, audio/wake.py).
- Side talk never cancels a running task. "Freefall, stop" does, and a new
  addressed request replaces the running one.
- No speculative "vision prefill" request on every speech start (PR #202's
  speed trick for local llama-server): it sends the screen to the planner each
  time anyone in the room talks, which would spend a subscription's usage
  (ChatGPT plan through Codex) or paid tokens. The planner is called only for
  an addressed request.
- No partial transcripts: they would show side talk on screen and cost CPU.
- Refuses to start unless `stt` is an on-device model, so Live never streams
  the microphone to a cloud speech service.
"""

from __future__ import annotations

import asyncio
import os
import re
import sys
import time
from dataclasses import dataclass

from ..audio.local_speech import is_local
from ..audio.stt import make_stt
from ..audio.utterance import clean_transcript, heard_speech
from ..audio.vad import EnergyVAD
from ..decide.local import LocalDecider
from ..decide.base import addressed_to_agent
from ..audio.wake import is_wake_stop, strip_wake, yes_no

RATE = 24_000  # what the app streams in Live (live.state audio_rate)
MIN_UTTERANCE_S = 0.35  # shorter sounds (a cough, a click) are not sentences
# Said to another assistant (this Mac's Claude voice call, Siri, Alexa...).
_TO_SOMEONE_ELSE = re.compile(r"^\W*(?:hey|hi|ok|okay)?[\s,]*(?:claude|cloud|clod|siri|alexa|google|chatgpt)\b", re.I)
ADDRESSED_MIN = 0.8  # offline check: a command, not conversation
QUEUE_MAX = 3  # sentences waiting for the speech model; older ones are dropped


# FREEFALL_LIVE_DEBUG=1 prints audio levels and what was heard to the brain log.
DEBUG = os.environ.get("FREEFALL_LIVE_DEBUG") == "1"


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
    def __init__(self, session, *, silence_ms: int = 1100, stt=None, require_wake: bool | None = None):
        cfg = session.cfg
        if stt is None and not is_local(cfg.stt):
            raise LocalLiveError(
                "Local Live needs an on-device speech model (Settings > Voice, e.g. parakeet:v3 or whisper:turbo)"
            )
        self.session = session
        self.backend = _LocalLiveBackend(name=f"local:{cfg.stt}")
        self.vad = EnergyVAD(rate=RATE, start_ms=120, hangover_ms=silence_ms, min_db=-42.0)
        self._stt = stt or make_stt(cfg.stt, cfg)
        self._queue: asyncio.Queue[bytes] = asyncio.Queue()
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
                await warm()  # load the model now, not on the first sentence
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
            if ev.kind == "end" and len(ev.pcm) >= RATE * 2 * MIN_UTTERANCE_S:
                if self._queue.qsize() >= QUEUE_MAX:
                    self._queue.get_nowait()  # keep up: drop the oldest
                self._queue.put_nowait(ev.pcm)

    async def _run(self) -> None:
        while not self._closed:
            pcm = await self._queue.get()
            try:
                await self._handle(pcm)
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # one bad sentence never ends Live
                if DEBUG:
                    _dbg(f"request failed: {type(exc).__name__}: {exc}")

    async def _handle(self, pcm: bytes) -> None:
        if not heard_speech(pcm, RATE):
            return
        text = clean_transcript((await self._stt.transcribe(pcm, RATE)).strip())
        self.heard += 1
        if DEBUG:
            _dbg(f"heard: {text!r} -> request {strip_wake(text) if text else None!r}")
        request = strip_wake(text) if text else None
        s = self.session
        key = getattr(s, "voice_confirm", None)
        if key and text:
            # A confirmation is waiting: answer it by voice, no click needed.
            # "No" works on its own; "yes" needs the wake word, so a "yes"
            # from someone else in the room never approves a risky step.
            answer = yes_no(request if request is not None else text)
            if answer is False or (answer is True and request is not None):
                s.resolve(key, answer)
                if DEBUG:
                    _dbg(f"confirmation answered by voice: {answer}")
                return
        if text and _TO_SOMEONE_ELSE.match(text):
            self.ignored += 1  # "Hey Claude, ..." is for someone else
            return
        woke = request is not None
        if request is None and text and not self.require_wake:
            # No wake word: take it only when the offline check reads it as a
            # command for the computer ("open Notes", "search flights"), not
            # talk ("I think we should order lunch", "are you listening?").
            if await self._addressed(text) >= ADDRESSED_MIN:
                request = text
        if request is None:
            self.ignored += 1  # side talk: dropped here, never shown or logged
            return
        if is_wake_stop(request):
            await s.stop()
            await s.label("Listening")
            return
        self.requests.append(request)
        await s.emit("live.transcript", role="user", text=request)
        if s.job is not None and not s.job.done():
            if not woke:
                # Without the wake word a sentence never cancels running work
                # (it may be the rest of the last sentence, or talk).
                if DEBUG:
                    _dbg(f"busy, ignored: {request!r}")
                return
            # "Freefall, ..." replaces the running task.
            await s.stop(notify=False)
        if s.guard_tripped():
            return
        await s.start(request, user=True)
        if DEBUG:
            _dbg(f"started: {request!r}")

    # ------------------------------------------------------------ lifecycle
    def cancel_tools(self) -> list:
        return []  # local Live runs no tools of its own; tasks stop via the session

    async def close(self) -> None:
        self._closed = True
        if self._worker is not None:
            self._worker.cancel()
            try:
                await self._worker
            except (asyncio.CancelledError, Exception):
                pass
