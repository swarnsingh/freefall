import asyncio
import json
from pathlib import Path
import sys

from brain_host import as_brain_host

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from typed_report import SCENARIOS, render
from typed_run import PLANS, run_case, run_suite


def test_read_only_report_handles_missing_baseline():
    scenarios = json.loads(SCENARIOS.read_text())
    page = render(scenarios, [{'scenario_id': 'route-replace', 'system': 'freefall', 'correct': False,
                               'elapsed_ms': 25100, 'stall_ms': 0, 'clarifications': 0,
                               'failure_reason': '<unverified>'}])
    assert 'skydive: 0/0' in page
    assert '&lt;unverified&gt;' in page


def test_runner_executes_each_typed_fixture(monkeypatch):
    as_brain_host(monkeypatch, "macos")
    scenarios = json.loads(SCENARIOS.read_text())
    records = asyncio.run(run_suite(scenarios, repeats=1))
    assert [record["scenario_id"] for record in records] == [scenario["id"] for scenario in scenarios]
    assert all(record["correct"] for record in records), records
    assert all(record["mode"] == "offline-fixture" and record["elapsed_ms"] >= 0 for record in records)


def test_runner_records_wrong_browser_as_a_failed_run(monkeypatch):
    as_brain_host(monkeypatch, "macos")
    scenarios = json.loads(SCENARIOS.read_text())
    scenario = next(scenario for scenario in scenarios if scenario["id"] == "default-browser")
    monkeypatch.setitem(PLANS, "default-browser", ['open "Safari"\ndone "Opened"\n'])
    record = asyncio.run(run_case(scenario))
    assert not record["correct"]
    assert "default browser" in record["failure_reason"]
