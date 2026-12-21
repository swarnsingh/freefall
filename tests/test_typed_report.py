import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from typed_report import render


def test_read_only_report_handles_missing_baseline():
    scenarios = json.loads((Path(__file__).resolve().parents[1] / 'benchmarks/typed/scenarios.json').read_text())
    page = render(scenarios, [{'scenario_id': 'route-replace', 'system': 'freefall', 'correct': False,
                               'elapsed_ms': 25100, 'stall_ms': 0, 'clarifications': 0,
                               'failure_reason': '<unverified>'}])
    assert 'skydive: 0/0' in page
    assert '&lt;unverified&gt;' in page
