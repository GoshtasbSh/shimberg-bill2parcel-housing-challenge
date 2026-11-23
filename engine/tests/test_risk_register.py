"""Checks docs/reports/v2/RISK-REGISTER.md, the model risk register of design decision
D-1.34: it exists, every row names a mitigation and cites a repository file that exists
(and each test it names exists in that file), every status is mitigated or open, and an
open risk names its worklist row. Session F7 made it (lead request 2026-11-23)."""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
DOC = ROOT / "docs/reports/v2/RISK-REGISTER.md"
COLUMNS = ["id", "Risk", "Mitigation", "Proof", "Status"]
PATH = re.compile(r"`([A-Za-z0-9_./-]+\.[A-Za-z0-9]+)(?:::([A-Za-z0-9_]+))?`")
STATUS = re.compile(r"^(mitigated|open)\b")


def rows(text: str) -> list[list[str]]:
    """Return the register table's body rows as cell lists (header and rule skipped)."""
    out: list[list[str]] = []
    lines = [line for line in text.splitlines() if line.startswith("|")]
    header = [c.strip() for c in lines[0].strip("|").split("|")] if lines else []
    if header != COLUMNS:
        raise ValueError(f"register header is {header}, expected {COLUMNS}")
    for line in lines[2:]:
        out.append([c.strip() for c in line.strip("|").split("|")])
    return out


def problems(text: str, root: Path = ROOT) -> list[str]:
    """Return every problem of a register text; an empty list means it is whole."""
    found: list[str] = []
    body = rows(text)
    if not body:
        found.append("no risk rows")
    for cells in body:
        if len(cells) != len(COLUMNS):
            found.append(f"{cells[0] if cells else '?'}: {len(cells)} cells")
            continue
        rid, _risk, mitigation, proof, status = cells
        if not mitigation:
            found.append(f"{rid}: no mitigation")
        paths = PATH.findall(proof)
        if not paths:
            found.append(f"{rid}: proof cites no file")
        for p, name in paths:
            if not (root / p).is_file():
                found.append(f"{rid}: {p} does not exist")
            elif name and f"def {name}(" not in (root / p).read_text(encoding="utf-8"):
                found.append(f"{rid}: {p} has no test {name}")
        if not STATUS.match(status):
            found.append(f"{rid}: status {status!r} is not mitigated or open")
        elif status.startswith("open") and "worklist row" not in status:
            found.append(f"{rid}: open risk names no worklist row")
    return found


def test_the_register_exists_and_every_row_cites_an_existing_file() -> None:
    assert DOC.is_file()
    assert problems(DOC.read_text(encoding="utf-8")) == []


@pytest.mark.parametrize(
    ("row", "why"),
    [
        ("| R1 | a | b | no file here | mitigated |", "proof cites no file"),
        ("| R1 | a | b | `engine/no_such_file.py` | mitigated |", "does not exist"),
        ("| R1 | a | | `README.md` | mitigated |", "no mitigation"),
        ("| R1 | a | b | `README.md` | fine |", "is not mitigated or open"),
        ("| R1 | a | b | `README.md` | open |", "names no worklist row"),
        (
            "| R1 | a | b | `engine/tests/test_risk_register.py::test_nope`"
            " | mitigated |",
            "has no test test_nope",
        ),
    ],
)
def test_a_planted_bad_row_is_caught(row: str, why: str) -> None:
    text = (
        "| id | Risk | Mitigation | Proof | Status |\n| --- | --- | --- | --- | --- |\n"
    )
    found = problems(text + row + "\n")
    assert any(why in p for p in found), found


def test_a_test_name_after_the_file_is_allowed() -> None:
    text = (
        "| id | Risk | Mitigation | Proof | Status |\n| --- | --- | --- | --- | --- |\n"
        "| R1 | a | b | `engine/tests/test_risk_register.py::"
        "test_a_test_name_after_the_file_is_allowed` | mitigated |\n"
    )
    assert problems(text) == []
