"""Where app windows sit on screen, for spoken spatial commands ("switch to
the window left of Safari"). macOS only; read on the Mac the brain runs on,
so the session uses it only for a client on the same machine.

Only owner names and bounds are read, never window titles or pixels."""

from __future__ import annotations

import sys
from dataclasses import dataclass

# Not apps a user switches to by position.
SKIP_OWNERS = frozenset(
    {"window server", "dock", "systemuiserver", "control center", "notification center", "freefall", "loginwindow",
     "spotlight", "wallpaper", "screenshot"}
)
MIN_SIDE = 120  # smaller windows are palettes, badges and overlays
MIN_SHIFT = 60  # points the target's centre must lie past the reference's


@dataclass(frozen=True)
class Win:
    app: str
    x: float
    y: float
    w: float
    h: float

    @property
    def cx(self) -> float:
        return self.x + self.w / 2

    @property
    def cy(self) -> float:
        return self.y + self.h / 2


def on_screen() -> list[Win]:
    """Normal app windows on screen, front to back: the first window of each
    app only (switching brings an app forward, not one of its windows)."""
    if sys.platform != "darwin":
        return []
    try:
        import Quartz

        info = Quartz.CGWindowListCopyWindowInfo(
            Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements,
            Quartz.kCGNullWindowID,
        ) or []
    except Exception:
        return []
    out, seen = [], set()
    for w in info:
        try:
            if w.get("kCGWindowLayer") != 0 or float(w.get("kCGWindowAlpha", 1)) <= 0:
                continue
            app = str(w.get("kCGWindowOwnerName") or "").strip()
            b = w.get("kCGWindowBounds") or {}
            win = Win(app, float(b["X"]), float(b["Y"]), float(b["Width"]), float(b["Height"]))
        except Exception:
            continue
        if not app or app.lower() in SKIP_OWNERS or app.lower() in seen or min(win.w, win.h) < MIN_SIDE:
            continue
        seen.add(app.lower())
        out.append(win)
    return out


def neighbour(wins: list[Win], ref_app: str | None, side: str) -> str | None:
    """The app whose front window lies on `side` (left, right, above, below)
    of `ref_app`'s window (None: the front window), nearest first. None when
    there is no such reference or nothing lies that way."""
    seen: set[str] = set()
    wins = [w for w in wins if not (w.app.casefold() in seen or seen.add(w.app.casefold()))]  # front window per app
    if not wins:
        return None
    if ref_app:
        want = ref_app.casefold()
        ref = next((w for w in wins if w.app.casefold() == want), None)
        if ref is None:
            ref = next((w for w in wins if w.app.casefold().startswith(want)), None)
    else:
        ref = wins[0]
    if ref is None:
        return None
    best = None
    for w in wins:
        if w is ref or w.app.casefold() == ref.app.casefold():
            continue
        along, across = {
            "left": (ref.cx - w.cx, w.cy - ref.cy),
            "right": (w.cx - ref.cx, w.cy - ref.cy),
            "above": (ref.cy - w.cy, w.cx - ref.cx),
            "below": (w.cy - ref.cy, w.cx - ref.cx),
        }[side]
        if along < MIN_SHIFT:
            continue
        score = along + 0.5 * abs(across)
        if best is None or score < best[0]:
            best = (score, w.app)
    return best[1] if best else None
