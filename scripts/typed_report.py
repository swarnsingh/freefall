"""Read-only typed-command comparison. Never imports the app or starts a task."""
import argparse
import html
import json
from pathlib import Path
from statistics import median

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
        correct = [r for r in own if r['correct']]
        detail = f'{system}: {len(correct)}/{len(own)} correct (stored runs only)'
        for mode in sorted({r.get('mode', 'unspecified') for r in correct}):
            elapsed = [r['elapsed_ms'] for r in correct if r.get('mode', 'unspecified') == mode]
            detail += f' · {html.escape(mode)} median {median(elapsed):g} ms'
        summary.append(f'<p>{detail}</p>')
    columns = {
        'scenario_id': 'Scenario', 'system': 'System', 'mode': 'Mode', 'correct': 'Correct',
        'elapsed_ms': 'Elapsed ms', 'stall_ms': 'Stall ms', 'clarifications': 'Clarifications',
        'failure_reason': 'Failure reason',
    }
    header = ''.join(f'<th scope="col">{title}</th>' for title in columns.values())
    body = ''.join(
        '<tr>' + ''.join(f'<td>{html.escape(str(r.get(key, "")))}</td>' for key in columns) + '</tr>'
        for r in rows
    )
    return (
        '<!doctype html><html lang="en"><meta charset="utf-8"><title>Typed command comparison</title>'
        '<h1>Typed command comparison</h1><p>Timings come from recorded runs in the indicated mode.</p>'
        + ''.join(summary)
        + f'<table><thead><tr>{header}</tr></thead><tbody>{body}</tbody></table></html>'
    )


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
