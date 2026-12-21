import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from typed_fixture import run, validate


def test_fixture_gate_passes():
    assert not any(run(ROOT / 'benchmarks/typed/scenarios.json', ROOT / 'benchmarks/typed/fixture-traces.json').values())


def test_replacement_rejects_stale_action():
    s = {'expect': {'cancel_first': True}}
    assert 'stale first-task action after cancellation' in validate(s, [
        {'kind': 'cancel', 'task': 1}, {'kind': 'action', 'task': 1, 'name': 'search'}])


def test_answer_rejects_invisible_response():
    s = {'commands': ['Q'], 'expect': {'answer': '4', 'no_stale_answer': True}}
    assert 'answer not visibly updated' in validate(s, [{'kind': 'answer', 'text': '4', 'visible': False}])


def test_wait_and_browser_failures():
    assert 'unnecessary wait' in validate({'expect': {}}, [{'kind': 'wait', 'unnecessary': True}])
    assert 'did not honor system default browser' in validate({'expect': {'browser': 'system-default'}},
        [{'kind': 'action', 'browser': 'Safari'}])
