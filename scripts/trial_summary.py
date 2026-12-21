"""p50 and p95 of first-action and completion times over repeated live trials.

    .venv/bin/python scripts/trial_summary.py <results.json> [<results.json> ...]

Each results.json is written by a live trial run (a dict of task name to
{took_s, first_action_s, ...}). Prints one row per task and one overall row.
"""

from __future__ import annotations

import json
import sys


def percentile(values: list[float], q: float) -> float | None:
    """Linear-interpolated percentile (q in 0..100), or None for no values."""
    xs = sorted(values)
    if not xs:
        return None
    k = (len(xs) - 1) * q / 100
    lo, hi = int(k), min(int(k) + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (k - lo)


def summarise(runs: list[dict]) -> dict[str, dict[str, float | int | None]]:
    """Per task: trials, first-action p50/p95 and completion p50/p95 (seconds)."""
    by_task: dict[str, dict[str, list[float]]] = {}
    for result in runs:
        for name, r in result.items():
            if not isinstance(r, dict) or "took_s" not in r:
                continue
            row = by_task.setdefault(name, {"first": [], "took": []})
            if isinstance(r.get("first_action_s"), (int, float)):
                row["first"].append(float(r["first_action_s"]))
            row["took"].append(float(r["took_s"]))
    out = {}
    for name, row in sorted(by_task.items()):
        out[name] = {
            "trials": len(row["took"]),
            "first_p50": percentile(row["first"], 50),
            "first_p95": percentile(row["first"], 95),
            "took_p50": percentile(row["took"], 50),
            "took_p95": percentile(row["took"], 95),
        }
    return out


def main(paths: list[str]) -> int:
    runs = [json.load(open(p)) for p in paths]
    rows = summarise(runs)
    if not rows:
        print("no trials found")
        return 1
    fmt = lambda v: "-" if v is None else f"{v:.2f}"
    print("task            trials  first p50  first p95  done p50  done p95")
    for name, r in rows.items():
        print(f"{name:<15} {r['trials']:>6}  {fmt(r['first_p50']):>9}  {fmt(r['first_p95']):>9}  {fmt(r['took_p50']):>8}  {fmt(r['took_p95']):>8}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
