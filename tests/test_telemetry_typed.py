"""Run logs keep the length of typed text, never the text itself."""

import json

from freefall.clock import SessionClock
from freefall.telemetry import Telemetry, read_run, scrub


def test_scrub_command_lines():
    assert scrub('type "hunter2"') == 'type "<7 chars>"'
    assert scrub('type #4 "4111 1111 1111 1111"') == 'type #4 "<19 chars>"'
    assert scrub("TYPE “secret”") == 'TYPE "<6 chars>"'
    assert scrub('type "a \\" b"') == 'type "<6 chars>"'
    assert scrub('click 10 20') == 'click 10 20'
    assert scrub('say "hello"') == 'say "hello"'


def test_scrub_nested_and_text_keys():
    out = scrub({"line": 'type "pw"', "lines": ['type "x"'], "text": "secret", "n": 3})
    assert out == {"line": 'type "<2 chars>"', "lines": ['type "<1 chars>"'], "text": "<6 chars>", "n": 3}


def test_log_file_has_no_typed_text(tmp_path, monkeypatch):
    monkeypatch.delenv("FREEFALL_LOG_TYPED", raising=False)
    t = Telemetry(tmp_path, SessionClock())
    t.event("command", line='type "my password 123"', raw='type #2 "card 4111"')
    t.close()
    raw = t.path.read_text()
    assert "password" not in raw and "4111" not in raw
    assert read_run(t.path)[0]["line"] == 'type "<15 chars>"'


def test_opt_in_keeps_typed_text(tmp_path, monkeypatch):
    monkeypatch.setenv("FREEFALL_LOG_TYPED", "1")
    t = Telemetry(tmp_path, SessionClock())
    t.event("command", line='type "debug me"')
    t.close()
    assert json.loads(t.path.read_text())["line"] == 'type "debug me"'
