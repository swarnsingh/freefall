"""Local-only JSONL log of timings and events. Nothing ever leaves the machine.

One file per session under `runs/`. Each line is a JSON object with `t`
(session seconds), `type` and fields. Frames are not stored, only their
sizes and timestamps. Typed text is replaced by its length (`type "<12
chars>"`), since it can hold passwords, card numbers or private messages;
set FREEFALL_LOG_TYPED=1 to keep it for debugging. Treat runs/ as private
either way: it still holds commands, app names and spoken requests.
"""

from __future__ import annotations

import json
import os
import re
import time
import uuid
from codecs import BOM_UTF8
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from .clock import SessionClock


# `type "..."` and `type #N "..."` with straight or smart quotes, the forms
# the command parser accepts. The quoted part is what goes to the keyboard.
TYPED = re.compile(r'(\btype(?:\s+#\d+)?\s+)(?:"(?:[^"\\]|\\.)*"?|“[^”]*”?)', re.IGNORECASE)
# Fields that hold typed text on their own, outside a command line.
TEXT_KEYS = {"text", "typed", "typed_line", "pasted"}


def _typed_len(m: re.Match) -> str:
    quoted = m.group(0)[len(m.group(1)) :]
    n = max(len(quoted) - 2, 0)
    return f'{m.group(1)}"<{n} chars>"'


def scrub(value: Any, key: str = "") -> Any:
    """`value` with typed text replaced by its length."""
    if isinstance(value, str):
        if key in TEXT_KEYS:
            return f"<{len(value)} chars>"
        return TYPED.sub(_typed_len, value)
    if isinstance(value, dict):
        return {k: scrub(v, k if isinstance(k, str) else "") for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [scrub(v, key) for v in value]
    if hasattr(value, "__dict__") and not isinstance(value, type):
        # Dataclasses and parsed lines are logged through `default=str`:
        # scrub their string form too.
        return TYPED.sub(_typed_len, str(value))
    return value


class Telemetry:
    def __init__(
        self,
        runs_dir: str | Path,
        clock: SessionClock,
        session_id: str | None = None,
        enabled: bool = True,
        keep_typed: bool | None = None,
    ):
        self.clock = clock
        if keep_typed is None:
            keep_typed = os.environ.get("FREEFALL_LOG_TYPED") == "1"
        self.keep_typed = keep_typed
        self.session_id = session_id or time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]
        self.enabled = enabled
        self.path: Path | None = None
        self._fh = None
        if enabled:
            d = Path(runs_dir)
            # Commands and requests land here: a new runs dir and every log are owner-only.
            # An existing dir keeps the mode its owner gave it.
            d.mkdir(mode=0o700, parents=True, exist_ok=True)
            self.path = d / f"{self.session_id}.jsonl"
            fd = os.open(self.path, os.O_CREAT | os.O_APPEND | os.O_WRONLY, 0o600)
            self._fh = os.fdopen(fd, "a", encoding="utf-8")

    def event(self, type_: str, **fields: Any) -> None:
        if not self._fh:
            return
        if not self.keep_typed:
            fields = scrub(fields)
        rec = {"t": round(self.clock.now(), 4), "type": type_, **fields}
        self._fh.write(json.dumps(rec, default=str) + "\n")
        self._fh.flush()

    def close(self) -> None:
        if self._fh:
            self._fh.close()
            self._fh = None


class RunRecordError(ValueError):
    def __init__(self, line: int, message: str, *, unterminated: bool = False) -> None:
        super().__init__(f"line {line}: {message}")
        self.unterminated = unterminated


def iter_run(path: str | Path) -> Iterator[dict[str, Any]]:
    """Read events in order, identifying a possibly interrupted final write."""
    path = Path(path)
    if path.exists() and not path.is_file():
        # A device such as /dev/zero, or a FIFO: reading it never ends, so it
        # is not a run log. Reported like any other unreadable record.
        raise RunRecordError(0, "not a regular file")
    with path.open("rb") as fh:
        for lineno, row in enumerate(fh, 1):
            # Windows PowerShell may prepend a BOM to the file, never to each record.
            if lineno == 1:
                row = row.removeprefix(BOM_UTF8)
            if not row.strip():
                continue
            unterminated = not row.endswith(b"\n")
            # Decode each record separately so a partial UTF-8 sequence at EOF
            # does not prevent earlier records from being read.
            try:
                line = row.decode("utf-8")
            except UnicodeDecodeError as exc:
                raise RunRecordError(
                    lineno,
                    "invalid UTF-8",
                    unterminated=unterminated and exc.reason == "unexpected end of data",
                ) from None
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                raise RunRecordError(lineno, "invalid JSON record", unterminated=unterminated) from None
            if not isinstance(record, dict) or not isinstance(record.get("type"), str):
                raise RunRecordError(lineno, "expected an event object with a string type")
            yield record


def read_run(path: str | Path) -> list[dict[str, Any]]:
    return list(iter_run(path))
