"""Read the clipboard's text so the gate can check what a paste would type.

Only on macOS, and only when the brain runs on the same Mac as the input
(the CLI, or the app's brain on 127.0.0.1): there the pasteboard the brain
reads is the one Cmd+V pastes from. Elsewhere `local_clipboard` returns None
and the gate keeps its earlier behavior (a paste is risk-scored, its text
unseen).
"""

from __future__ import annotations

import os
import subprocess
import sys
from typing import Callable

PBPASTE = "/usr/bin/pbpaste"
# A paste longer than this is not checked line by line: the gate asks.
CLIPBOARD_CAP = 20000


class ClipboardUnreadable(Exception):
    """The clipboard could not be read; the gate asks instead of guessing."""


def read_macos_clipboard() -> str:
    """The pasteboard's plain text ("" when it holds no text)."""
    env = dict(os.environ, LANG="en_US.UTF-8", LC_ALL="en_US.UTF-8")
    try:
        out = subprocess.run([PBPASTE], capture_output=True, timeout=1.0, env=env, check=True)
    except (OSError, subprocess.SubprocessError) as exc:
        raise ClipboardUnreadable(str(exc)) from exc
    return out.stdout.decode("utf-8", errors="replace")


def local_clipboard(platform: str | None) -> Callable[[], str] | None:
    """A clipboard reader when the client's clipboard is this machine's, else None."""
    if sys.platform == "darwin" and platform in (None, "macos") and os.path.exists(PBPASTE):
        return read_macos_clipboard
    return None
