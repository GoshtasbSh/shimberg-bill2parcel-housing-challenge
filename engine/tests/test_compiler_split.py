# These tests check the statute splitter in the compiler split stage.
# Session 07 made them; each test checks one behavior of b2p.compiler.split.
# Expected clause counts are the hand counts recorded in fixtures/compiler/SOURCES.md.
from pathlib import Path

import yaml
from b2p.compiler.ingest import ingest
from b2p.compiler.split import Clause, clause_id, split, split_statute

FIX = Path(__file__).parent / "fixtures" / "compiler"
STATUTES = FIX / "statutes"


def statute(name: str, subsection: str | None = "7") -> list[Clause]:
    return split(ingest(STATUTES / name), subsection=subsection)


def ids(clauses: list[Clause]) -> list[str]:
    return [c.id for c in clauses]


def by_id(clauses: list[Clause]) -> dict[str, Clause]:
    return {c.id: c for c in clauses}


def test_clause_ids_keep_each_marker_as_printed_with_its_trailing_period() -> None:
    assert clause_id("166.04151", ["(7)", "(a)", "1."]) == "166.04151(7)(a)1."


def test_a_bill_clause_id_names_the_bill_section_before_the_statute_path() -> None:
    assert clause_id("163.9901", ["(2)", "(a)"], 1) == "Section 1, 163.9901(2)(a)"


def test_a_bill_clause_id_without_a_statute_appends_the_path_to_the_section() -> None:
    assert clause_id(None, ["(2)", "(b)"], 1) == "Section 1(2)(b)"


def test_a_combined_number_like_7_a_1_opens_three_levels_at_once() -> None:
    clauses = split_statute("(7)(a)1. First rule.\n2. Second rule.", "166.04151")
    assert ids(clauses) == ["166.04151(7)(a)1.", "166.04151(7)(a)2."]


def test_sub_subparagraph_ids_keep_both_periods() -> None:
    assert "166.04151(7)(f)1.a." in ids(statute("166.04151-2026.txt"))


def test_the_footnote_marked_paragraph_is_named_7_n_from_the_txt_fixture() -> None:
    assert "166.04151(7)(n)" in ids(statute("166.04151-2026.txt"))


def test_the_footnote_marked_paragraph_is_named_7_n_from_the_html_fixture() -> None:
    assert "166.04151(7)(n)" in ids(statute("166.04151-2026.html"))


def test_a_footnote_line_in_the_txt_fixture_does_not_join_a_clause_text() -> None:
    assert not any("[1]" in c.text for c in statute("166.04151-2026.txt"))


def test_a_paragraph_letter_i_after_h_is_a_paragraph_not_a_roman_numeral() -> None:
    assert "166.04151(7)(i)" in ids(statute("166.04151-2026.txt"))


def test_parent_context_holds_the_ancestors_own_text() -> None:
    clause = by_id(statute("166.04151-2026.txt"))["166.04151(7)(f)1.a."]
    assert clause.parent_context.startswith("A municipality must, upon request")


def test_an_intro_paragraph_with_children_is_its_own_clause() -> None:
    clause = by_id(statute("166.04151-2026.txt"))["166.04151(7)(o)"]
    assert clause.text == "This subsection does not apply to:"


def test_the_marker_is_removed_from_the_clause_text() -> None:
    clause = by_id(statute("166.04151-2026.txt"))["166.04151(7)(p)"]
    assert clause.text == "This subsection expires October 1, 2033."


def test_history_and_note_lines_are_not_clauses() -> None:
    clauses = statute("166.04151-2026.txt", subsection=None)
    assert not any("History." in c.text or "Note." in c.text for c in clauses)


def test_restricting_to_subsection_7_keeps_only_clauses_whose_id_starts_with_it() -> (
    None
):
    assert all(i.startswith("166.04151(7)") for i in ids(statute("166.04151-2026.txt")))


def test_a_statute_clause_records_its_line_in_the_text() -> None:
    clause = by_id(statute("166.04151-2026.txt"))["166.04151(7)(a)1."]
    assert (clause.line_start, clause.line_end) == (11, 11)


def test_a_statute_clause_names_its_statute_section() -> None:
    assert {c.section for c in statute("125.01055-2026.txt")} == {"125.01055"}


def test_clause_count_for_166_04151_subsection_7_equals_the_hand_count() -> None:
    assert len(statute("166.04151-2026.txt")) == 38


def test_clause_count_for_125_01055_subsection_7_equals_the_hand_count() -> None:
    assert len(statute("125.01055-2026.txt")) == 38


def test_the_html_and_txt_fixtures_give_the_same_subsection_7_clauses() -> None:
    for name in ("166.04151-2026", "125.01055-2026"):
        html = [(c.id, c.text) for c in statute(f"{name}.html")]
        txt = [(c.id, " ".join(c.text.split())) for c in statute(f"{name}.txt")]
        assert html == txt


def test_every_gold_clause_id_for_live_local_exists_in_the_split_output() -> None:
    gold = yaml.safe_load((FIX / "gold" / "livelocal.gold.yaml").read_text())
    produced: set[str] = set()
    for key in ("source_fixture", "also_source_fixture"):
        produced |= set(ids(split(ingest(FIX / gold[key]))))
    assert {r["clause"] for r in gold["rules"]} <= produced


def test_a_marker_alone_on_its_line_takes_its_text_from_the_next_line() -> None:
    clauses = split_statute("(7)(a)\nFirst rule.\n(b) Second rule.", "166.04151")
    assert [(c.id, c.text) for c in clauses][0] == ("166.04151(7)(a)", "First rule.")
