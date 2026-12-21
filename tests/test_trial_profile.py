"""T1: scripts/trial_profile.sh runs a command on a fresh, private data folder."""

import os
import stat
import subprocess
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "trial_profile.sh"


def run(*cmd, env=None):
    return subprocess.run([str(SCRIPT), *cmd], capture_output=True, text=True, env=env)


def test_trial_profile_isolates_data_dir(tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    env = {**os.environ, "FREEFALL_DATA_DIR": str(real), "TMPDIR": str(tmp_path)}
    out = run("sh", "-c", 'printf %s "$FREEFALL_DATA_DIR"', env=env)
    assert out.returncode == 0
    used = Path(out.stdout)
    assert used != real and used.parent == tmp_path
    assert used.is_dir() and not any(used.iterdir())
    assert stat.S_IMODE(used.stat().st_mode) == 0o700
    assert f"trial profile: {used}" in out.stderr


def test_each_run_gets_its_own_folder(tmp_path):
    env = {**os.environ, "TMPDIR": str(tmp_path)}
    a = run("sh", "-c", 'printf %s "$FREEFALL_DATA_DIR"', env=env).stdout
    b = run("sh", "-c", 'printf %s "$FREEFALL_DATA_DIR"', env=env).stdout
    assert a != b


def test_it_passes_the_exit_code_and_needs_a_command(tmp_path):
    env = {**os.environ, "TMPDIR": str(tmp_path)}
    assert run("sh", "-c", "exit 3", env=env).returncode == 3
    assert run(env=env).returncode == 2


def test_the_real_folder_is_untouched(tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    (real / "tasks.sqlite").write_text("keep")
    env = {**os.environ, "FREEFALL_DATA_DIR": str(real), "TMPDIR": str(tmp_path)}
    run("sh", "-c", 'touch "$FREEFALL_DATA_DIR/x"', env=env)
    assert sorted(p.name for p in real.iterdir()) == ["tasks.sqlite"]
