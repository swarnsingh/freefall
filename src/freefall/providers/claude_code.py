"""Claude on your own Claude plan, through the Claude Code CLI you are signed in to.

`claude-code:haiku` (or sonnet, opus, a full model id) runs the locally
installed, signed-in `claude` binary headless (`claude -p`, stream-json in
and out) and reads its streamed text. No API key and no pay-per-use: the
requests count against the plan's own usage limits, like using Claude Code.

For personal use on your own Mac only. Freefall never reads, stores or passes
on the Claude sign-in: the CLI handles it. API key variables are removed from
the CLI's environment, so a stray ANTHROPIC_API_KEY can never turn this into
paid API use.

Each step is one fresh CLI process that answers one message and exits, so no
chat history builds up across steps (the brain sends its whole context every
step, as with every provider). Starting the CLI takes about 1.5 s, so one
spare process per model is started ahead of time and handed to the next step.
The CLI's own tools, MCP servers, settings, hooks and CLAUDE.md files are all
off: it only writes text.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import shutil
import tempfile
from pathlib import Path
from typing import AsyncIterator, Sequence

from . import plan_usage
from .base import ClaudePlanLimit, Frame, Message, ProviderError, StreamTiming, ToolSpec

MODELS = ("haiku", "sonnet", "opus")
DEFAULT_MODEL = "haiku"
# The short system prompt the CLI runs with. Freefall's own system prompt
# travels in the message, so one spare process fits every mode and task.
CLI_SYSTEM = (
    "You are the planner inside Freefall, a desktop agent. The user message starts with your full "
    "instructions between <instructions> tags: follow them exactly. Reply with plain text only."
)
SIGN_IN_HINT = "Open Terminal, run `claude auth login`, and sign in with your Claude plan."
INSTALL_HINT = "Install Claude Code (https://claude.com/claude-code), then run `claude` once and sign in."
# Never let these reach the CLI: with them it would bill an API account
# instead of using the plan.
_STRIP_ENV = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL", "CLAUDE_CODE_USE_BEDROCK",
              "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CODE_USE_FOUNDRY")
_CANDIDATES = ("/opt/homebrew/bin/claude", "/usr/local/bin/claude", "~/.local/bin/claude", "~/.claude/local/claude")
FIRST_TEXT_TIMEOUT_S = 60.0


def find_claude() -> str | None:
    """The `claude` binary: on PATH, else a usual install place (the app's
    brain may start with launchd's short PATH)."""
    found = shutil.which("claude")
    if found:
        return found
    for c in _CANDIDATES:
        p = Path(c).expanduser()
        if p.is_file() and os.access(p, os.X_OK):
            return str(p)
    return None


def cli_env() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k not in _STRIP_ENV}
    env.setdefault("PATH", "/usr/bin:/bin")
    if "/opt/homebrew/bin" not in env["PATH"]:
        env["PATH"] += ":/opt/homebrew/bin:/usr/local/bin"  # node, for an npm-installed CLI
    # One step at a time, with a new screenshot each. At the usual level Sonnet
    # thought 20-40 s about a full table and then only scrolled; without
    # thinking it wrote the same comparison down, right, in under 8 s.
    # Variables, since an older CLI ignores the ones it does not know.
    env["CLAUDE_CODE_EFFORT_LEVEL"] = "low"
    env["MAX_THINKING_TOKENS"] = "0"
    return env


def argv(binary: str, model: str) -> list[str]:
    return [
        binary, "-p",
        "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
        "--include-partial-messages",
        "--model", model,
        "--system-prompt", CLI_SYSTEM,
        "--tools", "",
        "--strict-mcp-config",
        "--setting-sources", "",
        "--no-session-persistence",
        "--max-turns", "1",
    ]  # fmt: skip


def build_message(messages: list[Message], images: Sequence[Frame]) -> dict:
    """One stream-json user message: the screenshots, then Freefall's
    instructions and the conversation as text."""
    system = "\n\n".join(m.content for m in messages if m.role == "system")
    convo = [m for m in messages if m.role != "system"]
    parts = [f"<instructions>\n{system}\n</instructions>"] if system else []
    if len(convo) == 1 and convo[0].role == "user":
        parts.append(convo[0].content)
    else:
        for m in convo:
            parts.append(f"<{m.role}>\n{m.content}\n</{m.role}>")
    content: list[dict] = [
        {"type": "image", "source": {"type": "base64", "media_type": f.mime, "data": f.b64()}} for f in images
    ]
    content.append({"type": "text", "text": "\n\n".join(parts)})
    return {"type": "user", "message": {"role": "user", "content": content}}


class _Spare:
    """One started CLI process waiting for its single message."""

    def __init__(self, proc: asyncio.subprocess.Process, model: str):
        self.proc = proc
        self.model = model

    @property
    def alive(self) -> bool:
        return self.proc.returncode is None


_spares: dict[str, _Spare] = {}
# One in-flight refill per model: two calls must not both see "no spare" and
# both spawn, which would orphan the first process.
_refills: dict[str, asyncio.Task] = {}
_closing = False  # set while close_all runs: a refill that lands now is ended
_workdir: str | None = None


def _cwd() -> str:
    """An empty folder of its own: no CLAUDE.md or project settings found there."""
    global _workdir
    if _workdir is None or not Path(_workdir).is_dir():
        _workdir = tempfile.mkdtemp(prefix="freefall-claude-")
    return _workdir


async def _spawn(binary: str, model: str) -> _Spare:
    try:
        proc = await asyncio.create_subprocess_exec(
            *argv(binary, model),
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=cli_env(),
            cwd=_cwd(),
            limit=16 * 1024 * 1024,
        )
    except OSError as exc:
        raise ProviderError(f"could not start Claude Code ({type(exc).__name__}). {INSTALL_HINT}") from exc
    return _Spare(proc, model)


async def _take(binary: str, model: str) -> _Spare:
    spare = _spares.pop(model, None)
    if spare is not None and spare.alive:
        return spare
    return await _spawn(binary, model)


def _refill(binary: str, model: str) -> None:
    """Start the next step's process now, while this one answers."""
    pending = _refills.get(model)
    if pending is not None and not pending.done():
        return  # one refill at a time per model

    async def go():
        if model in _spares and _spares[model].alive:
            return
        try:
            spare = await _spawn(binary, model)
        except Exception:
            return
        if _closing or (model in _spares and _spares[model].alive):
            # Shut down meanwhile, or another spawn already filled the slot:
            # this process has no owner, so it is ended here.
            await _end(spare.proc)
            return
        _spares[model] = spare

    with contextlib.suppress(RuntimeError):
        _refills[model] = asyncio.get_running_loop().create_task(go())


async def _end(proc: asyncio.subprocess.Process) -> None:
    with contextlib.suppress(Exception):
        if proc.stdin and not proc.stdin.is_closing():
            proc.stdin.close()
    try:
        async with asyncio.timeout(2):  # not wait_for: see tests/test_no_wait_for.py
            await proc.wait()
    except (TimeoutError, asyncio.TimeoutError):
        with contextlib.suppress(ProcessLookupError):
            proc.kill()
        with contextlib.suppress(Exception):
            await proc.wait()


async def close_all() -> None:
    global _closing
    _closing = True
    try:
        # Let refills in flight finish; they end their own process (see _refill).
        pending = [t for t in _refills.values() if not t.done()]
        if pending:
            with contextlib.suppress(Exception):
                async with asyncio.timeout(5):
                    await asyncio.gather(*pending, return_exceptions=True)
        for model in list(_spares):
            spare = _spares.pop(model)
            await _end(spare.proc)
    finally:
        _closing = False


def _error_text(ev: dict) -> str:
    text = ev.get("result") or ev.get("error") or ev.get("subtype") or "error"
    return str(text)[:300]


class ClaudeCodeProvider:
    supports_images = True
    supports_audio_in = False

    def __init__(self, model: str):
        self.model = model or DEFAULT_MODEL
        self.name = f"claude-code:{self.model}"
        self.timing = StreamTiming()
        # No command by then: the planner drops this reply and plans the turn
        # once more (brain/loop.py PlannerStalled) instead of sitting there.
        self.first_command_timeout_s = 25.0
        # Called when the model shows that it is at work (thinking) before its
        # first word; the loop then waits on, up to its own hard limit.
        self.on_working = None
        self._binary: str | None = None

    def _bin(self) -> str:
        if self._binary is None:
            self._binary = find_claude()
            if self._binary is None:
                raise ProviderError(f"Claude Code is not installed. {INSTALL_HINT}")
        return self._binary

    async def warm(self) -> None:
        """Start a spare CLI process now, so the first step does not wait for it."""
        binary = await asyncio.to_thread(self._bin)
        if not (self.model in _spares and _spares[self.model].alive):
            _spares[self.model] = await _spawn(binary, self.model)

    async def close(self) -> None:
        await close_all()

    async def stream(
        self,
        messages: list[Message],
        *,
        images: Sequence[Frame] = (),
        tools: Sequence[ToolSpec] = (),
        max_tokens: int = 800,
    ) -> AsyncIterator[str]:
        self.timing = StreamTiming()
        binary = self._bin()
        spare = await _take(binary, self.model)
        _refill(binary, self.model)
        proc = spare.proc
        assert proc.stdin is not None and proc.stdout is not None
        try:
            try:
                proc.stdin.write((json.dumps(build_message(messages, images)) + "\n").encode())
                await proc.stdin.drain()
            except (BrokenPipeError, ConnectionResetError) as exc:
                raise ProviderError(f"Claude Code exited before the request. {SIGN_IN_HINT}") from exc
            self.timing.mark_headers()
            got_text = False
            while True:
                try:
                    timeout = None if got_text else FIRST_TEXT_TIMEOUT_S
                    async with asyncio.timeout(timeout):
                        line = await proc.stdout.readline()
                except (TimeoutError, asyncio.TimeoutError) as exc:
                    raise ProviderError("Claude Code did not answer in time", status=504) from exc
                if not line:
                    err = b""
                    if proc.stderr is not None:
                        with contextlib.suppress(Exception):
                            async with asyncio.timeout(1):
                                err = await proc.stderr.read(2000)
                    hint = SIGN_IN_HINT if b"login" in err.lower() or b"auth" in err.lower() else ""
                    raise ProviderError(f"Claude Code ended without an answer. {hint}".strip())
                try:
                    ev = json.loads(line)
                except ValueError:
                    continue
                kind = ev.get("type")
                if kind == "stream_event":
                    event = ev.get("event") or {}
                    delta = event.get("delta") or {}
                    if not got_text and self.on_working is not None:
                        self.on_working()
                    if event.get("type") == "content_block_delta" and delta.get("type") == "text_delta":
                        text = delta.get("text")
                        if isinstance(text, str) and text:
                            got_text = True
                            self.timing.mark_token()
                            yield text
                    elif event.get("type") == "message_delta" and (event.get("delta") or {}).get(
                        "stop_reason"
                    ) == "max_tokens":
                        self.timing.truncated = True
                elif kind == "rate_limit_event":
                    plan_usage.note_claude(ev)
                elif kind == "result":
                    usage = ev.get("usage") or {}
                    self.timing.input_tokens = sum(
                        int(usage.get(k) or 0)
                        for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
                    )
                    self.timing.output_tokens = usage.get("output_tokens")
                    self.timing.mark_done()
                    if ev.get("is_error"):
                        text = _error_text(ev)
                        low = text.lower()
                        if any(marker in low for marker in (
                            "hit your limit", "usage limit", "plan limit", "subscription limit",
                        )):
                            raise ClaudePlanLimit(f"Claude plan limit reached: {text}", status=429)
                        if "rate limit" in low:
                            raise ProviderError(f"Claude Code rate limited: {text}", status=429)
                        if "login" in low or "auth" in low or "credential" in low:
                            raise ProviderError(f"Claude Code is not signed in. {SIGN_IN_HINT}", status=401)
                        raise ProviderError(f"Claude Code error: {text}")
                    return
        finally:
            await _end(proc)


def create(model: str, config) -> ClaudeCodeProvider:
    return ClaudeCodeProvider(model)
