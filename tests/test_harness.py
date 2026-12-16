from pathlib import Path
from runpy import run_path

import pytest

is_local = run_path(str(Path(__file__).resolve().parents[1] / ".agent" / "harness.py"))["is_local"]


@pytest.mark.parametrize(
    "name",
    [
        "docs/初步方案.md",
        "Docs/example/README.md",
        ".env",
        ".env.local",
        "config/local.json",
        "logs/service.log",
        ".idea/workspace.xml",
        "data/jobs.sqlite3",
    ],
)
def test_private_paths_are_rejected(name):
    assert is_local(name)


@pytest.mark.parametrize(
    "name", [".env.example", ".agent/rules.md", "config/default.example.json", "requirements.txt"]
)
def test_templates_and_rules_are_allowed(name):
    assert not is_local(name)
