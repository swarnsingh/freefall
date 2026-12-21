"""Read-only typed-command comparison. Never imports the app or starts a task."""
import argparse
import html
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCENARIOS = ROOT / 'benchmarks/typed/scenarios.json'


def render(scenarios, records):
    ids = {s['id'] for s in scenarios}
    rows = []
    for r in records:
        if r['scenario_id'] not in ids:
            raise ValueError(f"unknown scenario: {r['scenario_id']}")
        if r['system'] not in ('freefall', 'skydive'):
            raise ValueError('system must be freefall or skydive')
        if not isinstance(r['correct'], bool) or r['elapsed_ms'] < 0:
            raise ValueError('invalid outcome')
        rows.append(r)
    summary = []
    for system in ('freefall', 'skydive'):
        own = [r for r in rows if r['system'] == system]
        summary.append(f'<p>{system}: {sum(r["correct"] for r in own)}/{len(own)} correct (stored runs only)</p>')
    body = ''.join('<tr>' + ''.join(f'<td>{html.escape(str(r.get(k,"")))}</td>' for k in ('scenario_id','system','correct','elapsed_ms','stall_ms','clarifications','failure_reason')) + '</tr>' for r in rows)
    return '<!doctype html><html lang="en"><meta charset="utf-8"><title>Typed command comparison</title><h1>Typed command comparison</h1><p>Read-only stored results. Missing baselines are not inferred. This page cannot start tasks.</p>' + ''.join(summary) + '<table><thead><tr><th>Scenario</th><th>System</th><th>Correct</th><th>Elapsed ms</th><th>Stall ms</th><th>Clarifications</th><th>Failure reason</th></tr></thead><tbody>' + body + '</tbody></table></html>'


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--records', type=Path, required=True, help='previously recorded JSON array')
    p.add_argument('--output', type=Path, required=True)
    args = p.parse_args()
    scenarios = json.loads(SCENARIOS.read_text())
    records = json.loads(args.records.read_text())
    args.output.write_text(render(scenarios, records))


if __name__ == '__main__':
    main()
