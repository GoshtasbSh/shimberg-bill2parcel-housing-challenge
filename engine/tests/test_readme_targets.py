"""Tests that README.md's make-target table and the Makefile agree (TL-8, fresh-e2e F8):
every Makefile target has one row, every row names a real target, and every `make X`
command the README shows exists. Session V34 made them (2026-11-22).
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TARGET = re.compile(r"^([a-z][a-z0-9-]*):(?!=)", re.M)
ROW = re.compile(r"^\| `make ([a-z][a-z0-9-]*)` \|", re.M)
COMMAND = re.compile(r"`make ([a-z][a-z0-9-]*)")


def makefile_targets(text: str) -> set[str]:
    return set(TARGET.findall(text))


def table_rows(readme: str) -> list[str]:
    start = readme.index("## Make targets")
    end = readme.index("\n## ", start + 1)
    return ROW.findall(readme[start:end])


def test_every_makefile_target_has_exactly_one_readme_row() -> None:
    targets = makefile_targets((ROOT / "Makefile").read_text(encoding="utf-8"))
    rows = table_rows((ROOT / "README.md").read_text(encoding="utf-8"))
    assert sorted(set(rows)) == sorted(rows), "a target has two rows"
    assert sorted(targets - set(rows)) == [], "targets missing from the README table"
    assert sorted(set(rows) - targets) == [], "README rows that name no target"


def test_every_make_command_in_the_readme_exists() -> None:
    targets = makefile_targets((ROOT / "Makefile").read_text(encoding="utf-8"))
    named = set(COMMAND.findall((ROOT / "README.md").read_text(encoding="utf-8")))
    assert sorted(named - targets) == []


def test_the_parser_sees_a_missing_row() -> None:
    readme = "## Make targets\n\n| `make run` | x |\n\n## Next\n"
    assert table_rows(readme) == ["run"]
    assert makefile_targets("run:\n\tx\nrun2:\n\ty\nOUT ?= z\nA := b\n") == {
        "run",
        "run2",
    }
