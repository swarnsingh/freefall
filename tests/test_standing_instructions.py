"""Standing instructions: kept with the per-app notes, sent with every task."""

import json

import pytest

from freefall.app_notes import MAX_APPS, MAX_INSTRUCTIONS, STANDING, AppNotes, AppNotesError
from freefall.cli import main

METRIC = "Always use metric units"


def test_off_by_default_and_sent_with_every_app_once_set(tmp_path):
    store = AppNotes(tmp_path / "app-notes.json")
    assert store.instructions() == "" and store.for_app("Mail") is None and store.for_app(None) is None
    store.add("Mail", "Sign as Sam")
    assert store.set_instructions("Always use\n metric units ") == METRIC
    assert store.for_app("Mail") == ("Mail", [STANDING + METRIC, "Sign as Sam"])
    for app in (None, "", "Slack"):
        assert store.for_app(app) == ("every app", [STANDING + METRIC])
    assert store.all() == {"Mail": ["Sign as Sam"]}


def test_kept_through_note_changes_and_removed_when_emptied(tmp_path):
    store = AppNotes(tmp_path / "app-notes.json")
    store.set_instructions(METRIC)
    for i in range(MAX_APPS):  # they take no app's place
        store.add(f"App{i}", "x")
    for i in range(MAX_APPS):
        store.remove(f"App{i}")
    assert store.instructions() == METRIC
    store.set_instructions("  ")
    assert not store.path.exists()


def test_at_most_the_cap(tmp_path):
    store = AppNotes(tmp_path / "app-notes.json")
    store.set_instructions("a" * MAX_INSTRUCTIONS)
    with pytest.raises(AppNotesError):
        store.set_instructions("b" * (MAX_INSTRUCTIONS + 1))
    assert store.instructions() == "a" * MAX_INSTRUCTIONS


def test_the_apps_command_saves_and_lists_them(tmp_path, capsys):
    config = tmp_path / "config.toml"
    config.write_text(f"data_dir = {json.dumps(str(tmp_path / 'data'))}\n")
    base = ["notes", "--json", "--config", str(config)]
    assert main([*base, "instructions", "--", "-metric only"]) == 0
    assert json.loads(capsys.readouterr().out)["instructions"] == "-metric only"
    assert main([*base, "list"]) == 0
    assert json.loads(capsys.readouterr().out)["instructions"] == "-metric only"
