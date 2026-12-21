"""Every test file the README's status table names exists."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_the_status_table_names_real_tests():
    readme = (ROOT / "README.md").read_text()
    named = set(re.findall(r"`(tests/test_[\w]+\.py)`", readme))
    assert len(named) >= 10
    missing = sorted(n for n in named if not (ROOT / n).is_file())
    assert missing == []
