"""Validate deterministic fake-client traces for typed regression scenarios.

No desktop, network, provider, or brain imports. The runner consumes fixture
traces; a real Freefall adapter can later produce the same event schema.
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def validate(scenario, events):
    errors = []
    expect = scenario['expect']
    actions = [e for e in events if e['kind'] == 'action']
    if expect.get('cancel_first'):
        stop = next((i for i, e in enumerate(events) if e['kind'] == 'cancel' and e['task'] == 1), None)
        if stop is None:
            errors.append('first task was not cancelled')
        elif any(e['kind'] == 'action' and e['task'] == 1 for e in events[stop + 1:]):
            errors.append('stale first-task action after cancellation')
    if expect.get('no_actions_after_stop'):
        stop = next((i for i, e in enumerate(events) if e['kind'] == 'stop'), None)
        if stop is None or any(e['kind'] == 'action' for e in events[stop + 1:]):
            errors.append('action after stop or missing stop')
    if expect.get('browser') == 'system-default' and not any(e.get('browser') == 'system-default' for e in actions):
        errors.append('did not honor system default browser')
    if expect.get('new_tab') and not any(e.get('name') == 'new_tab' for e in actions):
        errors.append('did not open a new tab')
    if expect.get('no_booking') and any(e.get('name') == 'book' for e in actions):
        errors.append('booking action occurred')
    if expect.get('final_intent') and not any(e['kind'] == 'result' and expect['final_intent'] in e.get('text', '') for e in events):
        errors.append('replacement intent absent from result')
    if 'answer' in expect:
        answers = [e for e in events if e['kind'] == 'answer']
        if len(answers) != len(scenario['commands']) or any(e.get('text') != expect['answer'] for e in answers):
            errors.append('answer missing or incorrect')
        if expect.get('no_stale_answer') and any(e.get('visible') is not True for e in answers):
            errors.append('answer not visibly updated')
    if 'clarifications' in expect and sum(e['kind'] == 'clarification' for e in events) != expect['clarifications']:
        errors.append('unexpected clarification count')
    if any(e['kind'] == 'wait' and e.get('unnecessary') for e in events):
        errors.append('unnecessary wait')
    return errors


def run(scenarios_path, traces_path):
    scenarios = json.loads(Path(scenarios_path).read_text())
    traces = json.loads(Path(traces_path).read_text())
    return {s['id']: validate(s, traces.get(s['id'], [])) for s in scenarios}


if __name__ == '__main__':
    result = run(ROOT / 'benchmarks/typed/scenarios.json', ROOT / 'benchmarks/typed/fixture-traces.json')
    for name, errors in result.items():
        print(f'{name}: ' + ('PASS' if not errors else 'FAIL: ' + '; '.join(errors)))
    raise SystemExit(1 if any(result.values()) else 0)
