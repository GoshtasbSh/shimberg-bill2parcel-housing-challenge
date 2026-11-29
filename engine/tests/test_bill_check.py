"""These tests check b2p.compiler.billcheck (Step 2 session E, team lead 2026-11-28):
every Florida bill fixture reads as a Florida bill, a statute as a statute, two
sentences of the handbook as not a bill, and another state's bill names its state.
The Texas and statute texts are synthetic.
"""

from pathlib import Path

import pytest
from b2p.compiler import billcheck, ingest

BILLS = Path(__file__).parent / "fixtures" / "compiler" / "bills"
FLORIDA = sorted(
    p for p in BILLS.iterdir()
    if p.suffix in (".txt", ".html", ".pdf")
    and p.name not in ("broken.pdf", "empty.txt", "scanned-page.pdf")
)  # fmt: skip
HANDBOOK = (
    "Housing Challenge handbook, Benchmark Policy Scenarios, 1. Accessory Dwelling "
    "Units (ADUs).\nAssume detached and semi-detached ADUs of at least 600 square "
    "feet are allowed, and no additional parking is required.\n"
)
TEXAS = (
    "SYNTHETIC TEST BILL\nBy: Example H.B. No. 9999\nA BILL TO BE ENTITLED\n"
    "AN ACT relating to accessory dwelling units.\n"
    "BE IT ENACTED BY THE LEGISLATURE OF THE STATE OF TEXAS:\n"
    "SECTION 1. Chapter 211, Local Government Code, is amended.\n"
    "SECTION 2. This Act takes effect September 1, 2027.\n"
)
STATUTE = (
    "163.3162 Agricultural lands and practices.--\n(1) SHORT TITLE.--This section "
    "may be cited as the Agricultural Lands and Practices Act.\n"
)


@pytest.mark.parametrize("path", FLORIDA, ids=lambda p: p.name)
def test_every_florida_bill_fixture_is_a_florida_bill(path: Path) -> None:
    got = ingest.ingest_bytes(path.read_bytes(), path.name).check
    assert got is not None
    assert (got.kind, got.state) == ("bill", "Florida"), got.reason


def test_two_handbook_sentences_are_not_a_bill() -> None:
    got = billcheck.check(HANDBOOK)
    assert got.kind == "not_a_bill" and got.marks == []
    assert "does not read as a bill" in got.reason


def test_another_states_bill_names_its_state() -> None:
    got = billcheck.check(TEXAS)
    assert (got.kind, got.state) == ("bill", "Texas")
    assert {"bill title", "enacting clause", "bill number",
            "numbered sections"} <= set(got.marks)  # fmt: skip


def test_a_statute_section_reads_as_a_statute() -> None:
    assert billcheck.check(STATUTE).kind == "statute"


def test_a_tie_or_no_legislative_phrase_names_no_state() -> None:
    assert billcheck.named_state("no state here") is None
    assert billcheck.named_state("Texas Statutes and Ohio Statutes") is None
    assert billcheck.named_state("s. 163.01, F.S., and s. 163.02, F.S.") == "Florida"
