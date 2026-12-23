"""How much of a plan's allowance is used, as the plan's own tool reports it.

Claude Code sends a `rate_limit_event` (with a number only once Claude thinks
it is worth a warning, about 75%); the Codex CLI sends the percentage of each
window. Freefall says it once per step passed and per allowance, in words,
before the next model turn. It only informs: nothing is switched or stopped.
"""

from __future__ import annotations

import time
from datetime import datetime
from typing import Any

STEPS = (50, 75, 90)
CLAUDE_WINDOWS = {"five_hour": "5-hour", "seven_day": "weekly", "seven_day_opus": "weekly Opus", "seven_day_sonnet": "weekly Sonnet"}
CODEX_WINDOWS = {300: "5-hour", 10080: "weekly"}

_told: dict[tuple[str, str], tuple[float, int]] = {}  # (plan, window) -> (resets at, highest step said)
_waiting: dict[tuple[str, str], tuple[int, float]] = {}  # not said yet: (percent, resets at)


def reset() -> None:
    _told.clear()
    _waiting.clear()


def _number(v: Any) -> float | None:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v < 1e11 else None


def note(plan: str, window: str, percent: Any, resets_at: Any = None) -> None:
    used, at = _number(percent), _number(resets_at) or 0.0
    if used is None or used > 1000:
        return
    step = max((s for s in STEPS if used >= s), default=0)
    was_at, said = _told.get((plan, window), (0.0, 0))
    if at > was_at + 3600:
        said = 0  # a new period: the allowance started again
    if step > said:
        _told[plan, window] = (at, step)
        _waiting[plan, window] = (min(100, int(used)), at)


def note_claude(event: dict) -> None:
    info = event.get("rate_limit_info")
    if isinstance(info, dict) and (window := CLAUDE_WINDOWS.get(str(info.get("rateLimitType")))):
        used = _number(info.get("utilization"))
        note("Claude", window, None if used is None else round(used * 100, 1), info.get("resetsAt"))


def note_codex(params: dict) -> None:
    limits = params.get("rateLimits")
    for part in ("primary", "secondary") if isinstance(limits, dict) else ():
        w = limits.get(part)
        if isinstance(w, dict) and (window := CODEX_WINDOWS.get(w.get("windowDurationMins"))):
            note("ChatGPT", window, w.get("usedPercent"), w.get("resetsAt"))


def take_notice(now: float | None = None) -> str:
    """What the user has not been told yet, or ""."""
    now = time.time() if now is None else now
    said = []
    for (plan, window), (percent, at) in _waiting.items():
        if at and at <= now:
            continue  # that period is over
        text = f"You have used {percent}% of your {window} {plan} plan limit."
        if at:
            when, today = datetime.fromtimestamp(at), datetime.fromtimestamp(now)
            day = "today" if when.date() == today.date() else f"on {when:%A}" if at - now < 6 * 86400 else f"on {when.day} {when:%B}"
            text += f" It resets {day} at {when:%H:%M}."
        said.append(text)
    _waiting.clear()
    return " ".join(said)
