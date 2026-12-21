# Typed command benchmark

From the repo root with Freefall installed in the Python environment, run:

```sh
python scripts/typed_run.py --repeats 3 --output /tmp/freefall-typed.json
python scripts/typed_report.py --records /tmp/freefall-typed.json --output /tmp/freefall-typed.html
```

The runner sends each typed request through the Freefall session. A scripted planner and a simulated client make the six scenarios repeatable. It records elapsed time, observed fixture outcomes and failure reasons. It exits with a nonzero status if any scenario fails and still writes the records. No model account, microphone, or desktop app is involved.

Fixture timings cover Freefall's typed request and action handling. For a live comparison, collect equivalent Freefall and Skydive records separately. The report reads stored results only and displays the run mode when the record provides it.
