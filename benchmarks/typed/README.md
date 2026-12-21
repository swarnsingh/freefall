# Typed-command scenarios (initial schema)

`scenarios.json` defines fixture cases for a future isolated runner. It is not an executable suite yet. A runner must use fake app/model interfaces and record correctness, elapsed time, stalls, clarifications, interruption, stale actions, answer display, and failure reason. It must never use live desktop apps in CI.

`python3 scripts/typed_report.py --records stored.json --output report.html` reads stored JSON only. It does not launch Freefall or Skydive. `stored.json` is an array of records with `scenario_id`, `system` (`freefall` or `skydive`), `correct` (boolean), `elapsed_ms`, `stall_ms`, `clarifications`, and `failure_reason`. Skydive records must be imported from prior recorded runs with provenance; none are supplied here. Live observations in `docs/typed-command-testing-handoff.md` are not silently converted into automated fixture results.
