"""The fast-path ladder: which way a request is answered.

The order is fixed, and each rung is asked only if the one before gave no
answer. A rung that answers returns its payload; the decision and its timing
are returned so a benchmark can say which rung made a task fast.

  1. instant   a command that needs no model ("scroll down", "next tab",
               "open <url>"; direct links are part of this rung)
  2. skill     "run <name>" for a saved skill
  3. auto      a rephrased request that clearly means a saved skill (opt-in)
  4. tool      a safe tool (later: ticket T14; always no answer today)
  5. plan      the planner

Nothing here calls a model. A rung's own errors are not hidden.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass

RUNGS = ("instant", "skill", "auto", "tool", "plan")


@dataclass(frozen=True)
class Route:
    kind: str
    payload: object = None
    ms: float = 0.0
    tried: tuple[str, ...] = ()


def route(rungs: dict[str, Callable[[], object | None]]) -> Route:
    """Ask each given rung in the fixed order; the first non-None answer wins.
    A kind not in RUNGS is ignored, and "plan" is the answer when none gave one."""
    start, tried = time.perf_counter(), []
    for kind in RUNGS[:-1]:
        ask = rungs.get(kind)
        if ask is None:
            continue
        tried.append(kind)
        payload = ask()
        if payload is not None:
            return Route(kind, payload, (time.perf_counter() - start) * 1000, tuple(tried))
    return Route("plan", None, (time.perf_counter() - start) * 1000, tuple(tried))
