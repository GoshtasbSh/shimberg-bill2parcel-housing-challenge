# These tests check the bill splitter in the compiler split stage.
# Session 07 made them; each test checks one behavior of b2p.compiler.split.
# Expected counts and amended sections are the hand counts recorded in SOURCES.md.
from functools import cache
from pathlib import Path

import pytest
import yaml
from b2p.compiler.ingest import ingest
from b2p.compiler.split import Clause, split, split_bill

FIX = Path(__file__).parent / "fixtures" / "compiler"
BILLS = FIX / "bills"
SYNTHETIC_COUNTS = {
    "adu": 5,
    "missing-middle": 5,
    "transit": 4,
    "parking": 4,
    "fees": 5,
    "contradiction": 5,
    "hallucination": 4,
}
HB1389_AMENDED = [
    "125.01055",
    "166.04151",
    "196.1978",
    "333.03",
    "760.22",
    "760.26",
    "760.35",
    "420.615",
]


@cache
def bill(name: str) -> tuple[Clause, ...]:
    return tuple(split(ingest(BILLS / name)))


def by_id(name: str) -> dict[str, Clause]:
    return {c.id: c for c in bill(name)}


def bill_section(clause: Clause) -> str:
    return clause.id.split(",")[0].split("(")[0]


def test_a_created_section_names_clauses_section_n_then_the_statute_path() -> None:
    assert [c.id for c in bill("synthetic-adu.txt")] == [
        "Section 1, 163.9901(1)",
        "Section 1, 163.9901(2)",
        "Section 1, 163.9901(2)(a)",
        "Section 1, 163.9901(2)(b)",
        "Section 2",
    ]


def test_bill_line_numbers_become_line_start_and_line_end() -> None:
    clause = by_id("synthetic-adu.txt")["Section 1, 163.9901(2)(a)"]
    assert (clause.line_start, clause.line_end) == (16, 16)


def test_a_clause_spanning_two_lines_keeps_both_line_numbers() -> None:
    clause = by_id("synthetic-adu.txt")["Section 1, 163.9901(2)"]
    assert (clause.line_start, clause.line_end) == (14, 15)


def test_a_clause_spanning_two_lines_joins_their_text_with_one_space() -> None:
    clause = by_id("synthetic-adu.txt")["Section 1, 163.9901(2)(b)"]
    assert clause.text.endswith("review for compliance with the Florida Building Code.")


def test_the_instruction_is_not_a_clause() -> None:
    texts = " ".join(c.text for c in bill("synthetic-adu.txt"))
    assert "is created to read:" not in texts


def test_the_catchline_is_not_a_clause() -> None:
    texts = " ".join(c.text for c in bill("synthetic-adu.txt"))
    assert "synthetic benchmark.--" not in texts


def test_a_section_without_statute_numbering_is_one_clause_named_section_n() -> None:
    clause = by_id("synthetic-adu.txt")["Section 2"]
    assert clause.text == "This act shall take effect upon becoming a law."


def test_a_bill_section_without_a_statute_numbers_its_units_after_the_section() -> None:
    text = "    1  Section 4. Intro text.\n    2  (2) First.\n    3  (b) Second."
    assert [c.id for c in split_bill(text)] == [
        "Section 4",
        "Section 4(2)",
        "Section 4(2)(b)",
    ]


def test_struck_text_removed_by_html_ingest_never_appears_in_any_clause() -> None:
    texts = " ".join(c.text for c in bill("synthetic-struck.html"))
    assert not {"duplex", "sixty", "annual"} & set(texts.split())


def test_underlined_text_kept_by_html_ingest_stays_in_its_clause() -> None:
    clause = by_id("synthetic-struck.html")["Section 1, 163.9908(4)"]
    assert "townhouse" in clause.text


def test_a_footnote_after_the_last_bill_line_does_not_join_a_clause() -> None:
    assert not any("footnote" in c.text for c in bill("synthetic-struck.html"))


@pytest.mark.parametrize("name", sorted(SYNTHETIC_COUNTS))
def test_clause_counts_on_the_synthetic_bills_equal_the_hand_counts(
    name: str,
) -> None:
    assert len(bill(f"synthetic-{name}.txt")) == SYNTHETIC_COUNTS[name]


@pytest.mark.parametrize("name", sorted(SYNTHETIC_COUNTS))
def test_every_gold_clause_id_for_the_synthetic_bills_exists_in_the_split_output(
    name: str,
) -> None:
    gold = yaml.safe_load((FIX / "gold" / f"synthetic-{name}.gold.yaml").read_text())
    produced = {c.id for c in split(ingest(FIX / gold["source_fixture"]))}
    assert {r["clause"] for r in gold["rules"]} <= produced


def test_the_pypdf_text_of_hb1389_splits_into_the_hand_counted_bill_sections() -> None:
    sections = {bill_section(c) for c in bill("hb1389-2026-er.pdf")}
    assert sections == {f"Section {n}" for n in range(1, 14)}


def test_the_amended_sections_of_hb1389_equal_the_hand_counted_list() -> None:
    found = [c.section for c in bill("hb1389-2026-er.pdf") if c.section]
    assert list(dict.fromkeys(found)) == HB1389_AMENDED


def test_a_pdf_clause_takes_its_number_from_the_trailing_line_number_column() -> None:
    clause = by_id("hb1389-2026-er.pdf")["Section 1, 125.01055(7)(a)1."]
    assert clause.line_start == 58


def test_a_pdf_clause_does_not_carry_page_header_text() -> None:
    clause = by_id("hb1389-2026-er.pdf")["Section 1, 125.01055(7)(a)1."]
    assert "ENROLLED" not in clause.text and "Page" not in clause.text


def test_a_word_hyphenated_across_pdf_lines_is_joined_without_a_space() -> None:
    clause = by_id("hb1389-2026-er.pdf")["Section 7, 333.03(5)(a)"]
    assert "within one-quarter of a mile laterally" in clause.text


def test_a_whole_amended_section_without_numbering_is_one_clause() -> None:
    clause = by_id("hb1389-2026-er.pdf")["Section 9, 760.26"]
    assert "It is unlawful to discriminate in land use decisions" in clause.text


def test_split_dispatches_on_bill_format() -> None:
    assert bill("synthetic-adu.txt")[0].id.startswith("Section 1, ")


RENUMBERED = (
    "    1  Section 3. Section 163.9902, Florida Statutes, is amended to read:\n"
    "    2  163.9902 Synthetic renumbering.--\n"
    "    3  (1) Intro, for example\n"
    "    4  e.g. a wrapped line.\n"
    "    5  (b)(a) New b, old a.\n"
    "    6  (c)(b) New c, old b.\n"
    "    7  2.3. New 2, old 3."
)


def test_a_renumbered_marker_run_keeps_the_new_number_and_drops_the_struck_one() -> (
    None
):
    assert [c.id for c in split_bill(RENUMBERED)] == [
        "Section 3, 163.9902(1)",
        "Section 3, 163.9902(1)(b)",
        "Section 3, 163.9902(1)(c)",
        "Section 3, 163.9902(1)(c)2.",
    ]


def test_a_renumbered_marker_run_leaves_the_struck_number_out_of_the_text() -> None:
    texts = [c.text for c in split_bill(RENUMBERED)]
    assert texts[1:] == ["New b, old a.", "New c, old b.", "New 2, old 3."]


def test_a_line_starting_with_e_g_continues_its_clause() -> None:
    assert split_bill(RENUMBERED)[0].text == "Intro, for example e.g. a wrapped line."


def test_a_reenacted_section_names_its_clauses_section_n_then_the_statute_path() -> (
    None
):
    text = (
        "    1  Section 5. Section 420.615, Florida Statutes, is reenacted to\n"
        "    2  read:\n"
        "    3  420.615 Affordable housing land donation.--\n"
        "    4  (2) Words."
    )
    assert [c.id for c in split_bill(text)] == ["Section 5, 420.615(2)"]


@pytest.mark.parametrize("name", ["sb1730-2025-er.html", "sb1730-2025-er.pdf"])
def test_a_wrapped_date_number_ending_a_sentence_stays_in_its_clause(
    name: str,
) -> None:
    # SB 1730 line 372 ends "annually by February" and line 373 holds only "1.".
    for section in ("Section 1, 125.01055", "Section 2, 166.04151"):
        clause = by_id(name)[f"{section}(10)(b)"]
        assert clause.text.endswith("annually by February 1.")
        assert f"{section}(10)(b)1." not in by_id(name)


def test_a_marker_alone_after_a_finished_sentence_still_opens_its_clause() -> None:
    text = "\n".join(
        [
            "1 Section 1. Section 163.9901, Florida Statutes, is created to read:",
            "2 163.9901 Test.-",
            "3 (1) The county shall act as follows:",
            "4 (a)",
            "5 1. A first step.",
        ]
    )
    ids = [c.id for c in split_bill(text)]
    assert ids == ["Section 1, 163.9901(1)", "Section 1, 163.9901(1)(a)1."]


def test_a_bare_number_continuing_a_sentence_is_text_not_a_marker() -> None:
    text = "\n".join(
        [
            "1 Section 1. Section 163.9901, Florida Statutes, is created to read:",
            "2 163.9901 Test.-",
            "3 (1)(a) The county shall report by February",
            "4 1.",
            "5 (b) Next.",
        ]
    )
    clauses = split_bill(text)
    assert [(c.id, c.text, c.line_end) for c in clauses] == [
        ("Section 1, 163.9901(1)(a)", "The county shall report by February 1.", 4),
        ("Section 1, 163.9901(1)(b)", "Next.", 5),
    ]


def test_a_bare_number_followed_by_its_own_child_stays_a_marker() -> None:
    text = "\n".join(
        [
            "1 Section 1. Section 163.9901, Florida Statutes, is created to read:",
            "2 163.9901 Test.-",
            "3 (1)(a) The county shall report by February",
            "4 1.",
            "5 a. A child.",
        ]
    )
    ids = [c.id for c in split_bill(text)]
    assert ids == ["Section 1, 163.9901(1)(a)", "Section 1, 163.9901(1)(a)1.a."]


def test_a_cross_reference_wrapped_to_a_line_start_is_not_a_marker() -> None:
    # SB 102 (2023) lines 1501 to 1502: "... pursuant to sub-subparagraph" then
    # "2.e. The department shall ..." is a reference, not a new sub-subparagraph
    # (step 8 found it as a duplicate piece id, 2026-11-24).
    text = (
        "    1  Section 4. Intro text.\n"
        "    2  (2)(a) First.\n"
        "    3  1. One.\n"
        "    4  a. Item.\n"
        "    5  2. Two, as determined pursuant to sub-subparagraph\n"
        "    6  1.a. The department shall act."
    )
    clauses = split_bill(text)
    assert [c.id for c in clauses] == [
        "Section 4",
        "Section 4(2)(a)",
        "Section 4(2)(a)1.",
        "Section 4(2)(a)1.a.",
        "Section 4(2)(a)2.",
    ]
    assert clauses[-1].text.endswith("sub-subparagraph 1.a. The department shall act.")
