# These tests check the bill splitter on real Florida Senate bills and on lost lines.
# Session 07 made them; each test checks one behavior of b2p.compiler.split.
# Expected sections and amended sections are the hand counts recorded in SOURCES.md.
from functools import cache
from pathlib import Path

import pytest
from b2p.compiler.ingest import BillText, ingest, ingest_text
from b2p.compiler.split import Clause, split, split_bill

BILLS = Path(__file__).parent / "fixtures" / "compiler" / "bills"
SENATE = ["sb1730-2025-er.pdf", "sb1730-2025-er.html", "sb962-2026-filed.pdf"]
SB1730_STATUTES = ["125.01055", "166.04151", "420.5098"]
SB962_IDS = [
    f"Section {n}, {s}(7)(n){tail}"
    for n, s in ((1, "125.01055"), (2, "166.04151"))
    for tail in ("", "1.", "2.", "3.", "4.")
] + ["Section 3"]


@cache
def bill(name: str) -> tuple[Clause, ...]:
    return tuple(split(ingest(BILLS / name)))


def by_id(name: str) -> dict[str, Clause]:
    return {c.id: c for c in bill(name)}


def bill_section(clause: Clause) -> str:
    return clause.id.split(",")[0].split("(")[0]


@pytest.mark.parametrize("name", ["sb1730-2025-er.pdf", "sb1730-2025-er.html"])
def test_senate_bill_1730_splits_into_its_five_hand_counted_bill_sections(
    name: str,
) -> None:
    assert {bill_section(c) for c in bill(name)} == {
        f"Section {n}" for n in range(1, 6)
    }


@pytest.mark.parametrize("name", ["sb1730-2025-er.pdf", "sb1730-2025-er.html"])
def test_senate_bill_1730_names_the_hand_counted_statute_sections(name: str) -> None:
    found = [c.section for c in bill(name) if c.section]
    assert list(dict.fromkeys(found)) == SB1730_STATUTES


@pytest.mark.parametrize("name", ["sb1730-2025-er.pdf", "sb1730-2025-er.html"])
def test_a_flush_senate_unit_line_opens_its_clause_at_its_printed_line(
    name: str,
) -> None:
    assert by_id(name)["Section 1, 125.01055(7)(a)"].line_start == 99


def test_a_filed_senate_bill_with_a_senate_page_header_gives_the_hand_counted_ids() -> (
    None
):
    assert [c.id for c in bill("sb962-2026-filed.pdf")] == SB962_IDS


@pytest.mark.parametrize("name", SENATE)
def test_a_senate_clause_does_not_carry_the_senate_page_header(name: str) -> None:
    assert "Florida Senate -" not in " ".join(c.text for c in bill(name))


@pytest.mark.parametrize("name", SENATE)
def test_a_senate_clause_does_not_carry_the_legislature_page_header(name: str) -> None:
    assert "Legislature CS" not in " ".join(c.text for c in bill(name))


def test_a_leading_year_header_does_not_hide_the_bill_lines_below_it() -> None:
    text = "2025 Legislature CS for SB 9\n1 Section 1. Short title.\n2 More text."
    assert [c.text for c in split_bill(text)] == ["Short title. More text."]


def test_a_trailing_bill_number_header_does_not_hide_the_bill_lines_below_it() -> None:
    text = "Florida Senate - 2026 SB 104\nSection 1. Short title. 1\nMore text. 2\n"
    assert [c.text for c in split_bill(text)] == ["Short title. More text."]


def numbered(*lines: str) -> BillText:
    return ingest_text("\n".join(f"{n:5d} {t}" for n, t in enumerate(lines, 1)))


def test_a_bill_line_whose_number_is_out_of_order_is_reported_as_a_warning() -> None:
    bill_text = numbered("Section 1. Short title.", "Kept.")
    bill_text.text += "\n    1 Out of order."
    split(bill_text)
    assert "dropped_bill_lines_1" in bill_text.warnings


def test_a_bill_without_lost_lines_gets_no_dropped_lines_warning() -> None:
    bill_text = numbered("Section 1. Short title.", "Kept.")
    split(bill_text)
    assert not [w for w in bill_text.warnings if w.startswith("dropped")]


def test_a_repeated_clause_id_is_reported_as_a_warning() -> None:
    bill_text = numbered(
        "Section 1. Section 166.99, Florida Statutes, is created to read:",
        "166.99 Title.--",
        "(1) one.",
        "(a) first a.",
        "(a) second a.",
    )
    split(bill_text)
    assert "duplicate_clause_id Section 1, 166.99(1)(a)" in bill_text.warnings


def test_an_unknown_numbered_line_before_the_bill_does_not_hide_the_lines_below() -> (
    None
):
    text = "Draft copy 4500\nSection 1. Short title. 1\nMore text. 2\n"
    assert [c.text for c in split_bill(text)] == ["Short title. More text."]


def section_1_and_2_ids(name: str) -> list[str]:
    return [c.id for c in bill(name) if c.id.startswith(("Section 1,", "Section 2,"))]


def test_the_senate_1730_pdf_misses_only_html_ids_under_a_wholly_struck_unit() -> None:
    # The old (7)(f)2. is struck whole; a PDF cannot show it, so b. and c. go under it.
    pdf = set(section_1_and_2_ids("sb1730-2025-er.pdf"))
    missing = set(section_1_and_2_ids("sb1730-2025-er.html")) - pdf
    assert missing == {
        f"Section {n}, {s}(7)(f)1.{u}."
        for n, s in ((1, "125.01055"), (2, "166.04151"))
        for u in "bc"
    }


def test_the_senate_1730_pdf_names_the_renumbered_sunset_paragraph_7_p() -> None:
    clause = by_id("sb1730-2025-er.pdf")["Section 1, 125.01055(7)(p)"]
    assert clause.text == "This subsection expires October 1, 2033."


def test_the_senate_1730_pdf_names_the_renumbered_exemption_list_under_7_o() -> None:
    clause = by_id("sb1730-2025-er.pdf")["Section 2, 166.04151(7)(o)1."]
    assert clause.text == "Airport-impacted areas as provided in s. 333.03."


def test_the_senate_1730_pdf_warns_that_struck_text_is_undetectable() -> None:
    assert "struck_text_undetectable" in ingest(BILLS / "sb1730-2025-er.pdf").warnings
