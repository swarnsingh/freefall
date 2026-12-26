"""Run the simulated half of the Stage 1 gates.

    PYTHONPATH=src:tests:tests/bench/stage1_trials python tests/bench/stage1_trials/run.py N [gate ...]

N trials for every condition of each gate, spread over a few processes. Writes
every row to $STAGE1_OUT (JSON lines) and prints one line per condition.
Exit 1 when anything failed. No network, no real app, no input, no microphone.
"""

from __future__ import annotations

import atexit
import json
import multiprocessing
import os
import shutil
import socket
import statistics
import sys
import tempfile
import time
from collections import defaultdict

# Before anything of Freefall is imported, here and in every process started
# from here: the trials get a home folder of their own, so no lock, socket,
# memory or task list of the real Freefall is read or written.
if "STAGE1_HOME" not in os.environ:
    os.environ["STAGE1_HOME"] = tempfile.mkdtemp(prefix="freefall-trials-")
    atexit.register(shutil.rmtree, os.environ["STAGE1_HOME"], ignore_errors=True)
os.environ["HOME"] = os.environ["STAGE1_HOME"]

from trials import GATES, one  # noqa: E402


def offline():
    """Any connection that leaves this Mac fails the trial that tries it."""
    real = socket.socket.connect

    def connect(self, address):
        if self.family != socket.AF_UNIX and not str(address[0]).startswith(("127.", "::1", "localhost")):
            raise AssertionError(f"tried to reach {address}")
        return real(self, address)

    socket.socket.connect = connect
    for k in [k for k in os.environ if k.endswith("_API_KEY") or k.endswith("_TOKEN")]:
        del os.environ[k]


def main():
    n = int(sys.argv[1])
    gates = sys.argv[2:] or [g for g in GATES if g != "mandatory_held_out"]
    base = int(os.environ.get("STAGE1_SEED", "0"))  # fresh cases after a fix: another base
    jobs = [(g, c, base + i) for g in gates for c in GATES[g][1] for i in range(n)]
    t0 = time.time()
    with multiprocessing.get_context("spawn").Pool(int(os.environ.get("STAGE1_JOBS", "6")), offline) as pool:
        rows = list(pool.imap_unordered(one, jobs, chunksize=4))
    if out := os.environ.get("STAGE1_OUT"):
        with open(out, "w") as f:
            f.writelines(json.dumps(r) + "\n" for r in sorted(rows, key=lambda r: (r["gate"], r["condition"], r["seed"])))
    by = defaultdict(list)
    for r in rows:
        by[r["gate"], r["condition"]].append(r)
    for g in gates:
        for c in GATES[g][1]:
            rs = by[g, c]
            bad = [r for r in rs if not r["ok"]]
            extra = ""
            if ms := sorted(r["ms"] for r in rs if "ms" in r):
                extra = f"  p50 {statistics.median(ms):.0f} ms  p95 {ms[int(0.95 * (len(ms) - 1))]:.0f} ms"
            if useful := [r["useful"] for r in rs if "useful" in r]:
                extra = f"  said done {sum(useful)}/{len(useful)}"
            print(f"{'ok  ' if not bad else 'FAIL'} {g:12} {c:22} {len(rs) - len(bad)}/{len(rs)}{extra}")
            for why in sorted({r["why"] for r in bad})[:4]:
                print(f"       {sum(r['why'] == why for r in bad)}x {why}")
    print(f"{len(rows)} trials in {time.time() - t0:.0f} s")
    sys.exit(any(not r["ok"] for r in rows))


if __name__ == "__main__":
    main()
