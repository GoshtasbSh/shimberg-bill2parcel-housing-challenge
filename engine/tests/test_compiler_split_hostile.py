# These tests check the compiler splitter on hostile, huge or oddly wrapped input.
# Session 07 made them; each test checks one behavior of b2p.compiler.split.
# Timing limits are loose bounds that only a quadratic slowdown would break; the
# linear-time tests compare two input sizes with the garbage collector off and keep
# the best of three tries, so heap pressure late in a long run does not fail them.
import gc
import time
from collections.abc import Callable
from pathlib import Path

import pytest
from b2p.compiler.ingest import IngestError, ingest_text
from b2p.compiler.split import split, split_bill, split_statute

BILLS = Path(__file__).parent / "fixtures" / "compiler" / "bills"


def seconds(run: Callable[[], object]) -> float:
    gc.collect()
    gc.disable()
    try:
        start = time.perf_counter()
        run()
        return time.perf_counter() - start
    finally:
        gc.enable()


def growth(make: Callable[[int], Callable[[], object]], size: int) -> float:
    """Best time on four times the input over best time on the input, lowest of
    three tries: linear work gives about 4, quadratic work about 16 on every try."""
    ratios = []
    for _ in range(3):
        small = min(seconds(make(size)) for _ in range(5))
        large = min(seconds(make(4 * size)) for _ in range(5))
        ratios.append(large / max(small, 1e-6))
        if ratios[-1] < 10.0:
            break
    return min(ratios)


def test_a_one_megabyte_whitespace_line_in_a_trailing_number_bill_splits_fast() -> None:
    text = (
        " Section 1. Short title. 1\n"
        " (1) A local government shall allow it. 2\n"
        "a" + " " * 1_000_000 + "x\n"
        " (2) Done. 3\n"
    )
    assert seconds(lambda: split_bill(text)) < 1.0


def test_a_one_megabyte_tab_and_space_line_in_a_trailing_number_bill_splits_fast() -> (
    None
):
    text = (
        " Section 1. Short title. 1\n" + "a" + " \t" * 500_000 + "x\n" + " (1) A. 2\n"
    )
    assert seconds(lambda: split_bill(text)) < 1.0


def test_a_statute_clause_of_many_lines_splits_in_linear_time() -> None:
    def make(n: int) -> Callable[[], object]:
        text = "166.99 Title.-\n(1) Start\n" + "word\n" * n
        return lambda: split_statute(text, "166.99")

    assert growth(make, 20_000) < 10.0


def test_an_unnumbered_bill_section_of_many_lines_splits_in_linear_time() -> None:
    def make(n: int) -> Callable[[], object]:
        text = "Section 1. An act.\n" + "word\n" * n
        return lambda: split_bill(text)

    assert growth(make, 20_000) < 10.0


def test_a_wrapped_line_starting_with_an_s_citation_joins_the_previous_clause() -> None:
    lines = (BILLS / "synthetic-adu.txt").read_text().splitlines()
    lines[15] = (
        "   15         s. 163.3202 and an existing single-family building, as follows:"
    )
    ids = [c.id for c in split(ingest_text("\n".join(lines)))]
    assert ids == [
        "Section 1, 163.9901(1)",
        "Section 1, 163.9901(2)",
        "Section 1, 163.9901(2)(a)",
        "Section 1, 163.9901(2)(b)",
        "Section 2",
    ]


def test_a_skipped_level_line_keeps_its_text_in_the_previous_clause() -> None:
    text = "166.99 Title.-\n(2) A local government must\ns. 163.3202 apply.\n"
    assert split_statute(text, "166.99")[0].text == (
        "A local government must s. 163.3202 apply."
    )


def test_a_word_hyphenated_across_leading_number_lines_is_joined_without_a_space() -> (
    None
):
    lines = (BILLS / "synthetic-adu.txt").read_text().splitlines()
    lines[15] = "   15         with an existing single-"
    lines.insert(16, "   16         family building, subject to the following:")
    lines = lines[:17] + [f"   {int(ln.split()[0]) + 1}" + ln[5:] for ln in lines[17:]]
    clauses = {c.id: c for c in split(ingest_text("\n".join(lines)))}
    assert "existing single-family building" in clauses["Section 1, 163.9901(2)"].text


def test_a_catchline_dash_at_a_line_end_still_joins_with_a_space() -> None:
    text = (
        "    1  Section 1. Section 163.9901, Florida Statutes, is created to read:\n"
        "    2         163.9901 Title.--\n"
        "    3         The whole section text.\n"
    )
    assert split_bill(text)[0].text == "163.9901 Title.-- The whole section text."


@pytest.mark.parametrize("text", ["Section 1.", "166.99 Title.-\nHistory.-s. 1."])
def test_split_refuses_text_with_no_clauses_with_empty(text: str) -> None:
    with pytest.raises(IngestError) as err:
        split(ingest_text(text))
    assert err.value.code == "empty"


def test_split_refuses_a_subsection_that_holds_no_clauses_with_empty() -> None:
    bill = ingest_text((BILLS / "synthetic-adu.txt").read_text())
    with pytest.raises(IngestError) as err:
        split(bill, subsection="9")
    assert err.value.code == "empty"


def test_an_s_citation_wrapped_under_a_subparagraph_joins_it_in_leading_layout() -> (
    None
):
    text = (
        "    1  Section 1. Section 125.01055, Florida Statutes, is amended to read:\n"
        "    2         125.01055 Affordable housing.-\n"
        "    3         (7)(a)1. A thing as defined in\n"
        "    4         s. 420.0004 applies here, with a height of 10 feet.\n"
    )
    assert [(c.id, c.text) for c in split_bill(text)] == [
        (
            "Section 1, 125.01055(7)(a)1.",
            "A thing as defined in s. 420.0004 applies here, with a height of 10 feet.",
        )
    ]


def test_an_s_citation_wrapped_under_a_subparagraph_joins_it_in_flush_layout() -> None:
    text = (
        "Section 1. Section 125.01055, Florida Statutes, is amended to read: 1\n"
        "125.01055 Affordable housing.- 2\n"
        "(7)(a)1. A thing as defined in 3\n"
        "s. 420.0004 applies here, with a height of 10 feet. 4\n"
    )
    assert [(c.id, c.text) for c in split_bill(text)] == [
        (
            "Section 1, 125.01055(7)(a)1.",
            "A thing as defined in s. 420.0004 applies here, with a height of 10 feet.",
        )
    ]


def test_a_level_skipping_marker_folded_into_a_statute_clause_adds_a_warning() -> None:
    bill = ingest_text("166.99 Title.-\n(1) intro\n1. sub one\n2. sub two\n")
    split(bill)
    assert "skipped_level_marker 3" in bill.warnings


def test_a_level_skipping_marker_folded_into_a_bill_clause_adds_a_warning() -> None:
    warnings: list[str] = []
    split_bill("Section 1. An act. 1\n(1) intro 2\n1. sub one 3\n", warnings)
    assert warnings == ["skipped_level_marker 3"]


def test_a_wrapped_s_citation_adds_no_skipped_level_warning() -> None:
    bill = ingest_text(
        "166.99 Title.-\n(2) A local government must\ns. 163.3202 apply.\n"
    )
    split(bill)
    assert not [w for w in bill.warnings if w.startswith("skipped_level_marker")]
