"""Checks that the final report's known-limits table (section 6.1 of
docs/reports/v2/FINAL-2026-11-22.md) names every class B, C and D row of
docs/reports/v2/COMPLETENESS-WORKLIST.md and every open row of
docs/reports/v2/RISK-REGISTER.md, so the list judges read cannot drift from the
worklist. Session F7 made it (lead request 2026-11-23)."""

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
FINAL = ROOT / "docs/reports/v2/FINAL-2026-11-22.md"
WORKLIST = ROOT / "docs/reports/v2/COMPLETENESS-WORKLIST.md"
RISKS = ROOT / "docs/reports/v2/RISK-REGISTER.md"
CLASSES = ("## Class B", "## Class C", "## Class D")


def first_cells(table: str) -> list[str]:
    """The first cell of every body row of the markdown tables in text."""
    out = []
    for line in table.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        header = cells[0] in {"Item", "id", "#"}
        rule = set(cells[0]) <= {"-", " "}
        if line.startswith("|") and not header and not rule:
            out.append(cells[0])
    return out


def section(text: str, start: str) -> str:
    """The text from the heading that starts with start to the next heading of the
    same or a higher level."""
    at = text.index(start)
    level = start.split(" ", 1)[0]
    rest = text[at + len(start) :]
    ends = [rest.find(f"\n{h} ") for h in ("#" * n for n in range(1, len(level) + 1))]
    cut = min([e for e in ends if e >= 0], default=len(rest))
    return text[at : at + len(start) + cut]


def worklist_ids(text: str) -> list[str]:
    ids: list[str] = []
    for heading in CLASSES:
        ids += first_cells(section(text, heading))
    return ids


def open_risks(text: str) -> list[str]:
    rows = [line for line in text.splitlines() if line.startswith("| R")]
    return [r.split("|")[1].strip() for r in rows if "| open" in r]


def limits_ids(text: str) -> list[str]:
    return first_cells(section(text, "### 6.1 Every open limit"))


def missing(final: str, worklist: str, risks: str) -> list[str]:
    have = set(limits_ids(final))
    return [i for i in worklist_ids(worklist) + open_risks(risks) if i not in have]


def test_every_class_b_c_d_row_and_open_risk_is_in_the_known_limits_table() -> None:
    worklist = WORKLIST.read_text(encoding="utf-8")
    risks = RISKS.read_text(encoding="utf-8")
    assert worklist_ids(worklist), "no class B, C or D rows parsed"
    assert open_risks(risks), "no open risks parsed"
    assert missing(FINAL.read_text(encoding="utf-8"), worklist, risks) == []


@pytest.mark.parametrize("planted", ["| D-9.9 | new Phase S part | V24-S |", "C"])
def test_a_new_worklist_or_risk_row_not_in_the_table_is_caught(planted: str) -> None:
    worklist = WORKLIST.read_text(encoding="utf-8")
    risks = RISKS.read_text(encoding="utf-8")
    if planted == "C":
        risks += "\n| R99 | a | b | `README.md` | open (worklist row 1) |\n"
        want = "R99"
    else:
        at = worklist.index("## Class C")
        worklist = worklist[:at] + planted + "\n\n" + worklist[at:]
        want = "D-9.9"
    assert missing(FINAL.read_text(encoding="utf-8"), worklist, risks) == [want]
