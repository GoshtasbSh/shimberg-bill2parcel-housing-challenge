"""Tests for the bill piece ledger: added and deleted words read from the HTML and the
PDF.

Every printed bill line must land in exactly one piece, the before and after text of
each piece must follow the bill's own coding, and the HTML and the PDF must agree line
by line. Written first by the lead for step 1 of the extraction proof plan (2026-11-23).
"""

from pathlib import Path

import pytest
from b2p.compiler import pieces

BILLS = Path(__file__).parent / "fixtures/compiler/bills"
HTML = BILLS / "sb1730-2025-er.html"
PDF = BILLS / "sb1730-2025-er.pdf"


@pytest.fixture(scope="module")
def html_lines() -> list[pieces.MarkedLine]:
    return pieces.html_marked_lines(HTML.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def pdf_lines() -> list[pieces.MarkedLine]:
    return pieces.pdf_marked_lines(PDF.read_bytes())


def _line(lines: list[pieces.MarkedLine], number: int) -> pieces.MarkedLine:
    return next(ln for ln in lines if ln.number == number)


@pytest.mark.parametrize("source", ["html_lines", "pdf_lines"])
def test_added_words_are_after_only(
    source: str, request: pytest.FixtureRequest
) -> None:
    lines = request.getfixturevalue(source)
    line = _line(lines, 146)
    assert line.after == "ratio and lot coverage."
    assert line.before == "ratio ."
    assert "or allowed on July 1, 2023," in _line(lines, 149).after
    assert "July 1, 2023" not in _line(lines, 149).before


@pytest.mark.parametrize("source", ["html_lines", "pdf_lines"])
def test_deleted_words_are_before_only(
    source: str, request: pytest.FixtureRequest
) -> None:
    """Line 186 strikes "and no": the AI must never read it as current law."""
    line = _line(request.getfixturevalue(source), 186)
    assert line.after == "subsection must be administratively approved without"
    assert line.before == "subsection must be administratively approved and no"
    assert ("del", "and no") in [(k, t.strip()) for k, t in line.runs]


@pytest.mark.parametrize("source", ["html_lines", "pdf_lines"])
def test_numbered_lines_run_in_order(
    source: str, request: pytest.FixtureRequest
) -> None:
    numbers = [ln.number for ln in request.getfixturevalue(source)]
    assert numbers[0] == 1
    assert numbers == sorted(set(numbers))
    assert numbers[-1] >= 700


def test_html_and_pdf_agree_line_by_line(
    html_lines: list[pieces.MarkedLine], pdf_lines: list[pieces.MarkedLine]
) -> None:
    assert pieces.cross_check(html_lines, pdf_lines) == []


def test_cross_check_names_a_differing_line(
    html_lines: list[pieces.MarkedLine],
) -> None:
    changed = [
        ln.model_copy(update={"runs": [("same", "ratio and lot coverage.")]})
        if ln.number == 146
        else ln
        for ln in html_lines
    ]
    found = pieces.cross_check(html_lines, changed)
    assert len(found) == 1 and found[0].startswith("line 146 before:")


@pytest.mark.parametrize("source", ["html_lines", "pdf_lines"])
def test_every_line_is_in_exactly_one_piece(
    source: str, request: pytest.FixtureRequest
) -> None:
    lines = request.getfixturevalue(source)
    ledger = pieces.build_pieces(lines, source=source)
    assert ledger.uncovered == []
    covered = [n for p in ledger.pieces for n in range(p.line_start, p.line_end + 1)]
    assert sorted(covered) == list(range(1, lines[-1].number + 1))
    assert len({p.id for p in ledger.pieces}) == len(ledger.pieces)


@pytest.mark.parametrize("source", ["html_lines", "pdf_lines"])
def test_piece_keeps_before_and_after(
    source: str, request: pytest.FixtureRequest
) -> None:
    ledger = pieces.build_pieces(request.getfixturevalue(source), source=source)
    piece = next(p for p in ledger.pieces if p.line_start <= 149 <= p.line_end)
    assert piece.id.endswith("125.01055(7)(d)1.")
    assert piece.changed
    assert "or allowed on July 1, 2023," in piece.after
    assert "July 1, 2023" not in piece.before
    assert ", or allowed on July 1, 2023," in piece.inserted


def test_front_matter_is_a_piece(html_lines: list[pieces.MarkedLine]) -> None:
    ledger = pieces.build_pieces(html_lines, source="html")
    first = ledger.pieces[0]
    assert first.id == "front matter"
    assert (
        first.line_start == 1 and "An act relating to affordable housing" in first.after
    )


def test_html_and_pdf_give_the_same_pieces(
    html_lines: list[pieces.MarkedLine], pdf_lines: list[pieces.MarkedLine]
) -> None:
    a = pieces.build_pieces(html_lines, source="html")
    b = pieces.build_pieces(pdf_lines, source="pdf")
    assert [(p.id, p.line_start, p.line_end) for p in a.pieces] == [
        (p.id, p.line_start, p.line_end) for p in b.pieces
    ]


def test_generic_markup_tags() -> None:
    lines = pieces.html_marked_lines(
        (BILLS / "synthetic-struck.html").read_text("utf-8")
    )
    assert (
        _line(lines, 4).after
        == "(1) A local government shall allow housing on each parcel."
    )
    assert (
        _line(lines, 4).before
        == "(1) A local government shall allow duplex housing on each parcel."
    )
    assert (
        _line(lines, 7).before
        == "(4) A local government shall allow housing on each parcel."
    )
    assert (
        _line(lines, 8).after
        == "(5) A local government shall keep quarterly records of approvals."
    )


def test_section_instruction_is_its_own_piece(
    html_lines: list[pieces.MarkedLine],
) -> None:
    """ "Section 2. ... is amended to read:" belongs to Section 2, not the last
    clause of 1."""
    ledger = pieces.build_pieces(html_lines, source="html")
    owner = {
        n: p.id for p in ledger.pieces for n in range(p.line_start, p.line_end + 1)
    }
    assert owner[79] == "Section 1"
    assert owner[374] == "Section 2"
    assert owner[78] == pieces.FRONT


def test_piece_context_names_what_it_points_to(
    html_lines: list[pieces.MarkedLine],
) -> None:
    """Each piece lists the paragraphs it cites and the definitions of its
    subsection."""
    by_id = {p.id: p for p in pieces.build_pieces(html_lines, source="html").pieces}
    # (7)(h) is not in SB 1730: the bill amends only some paragraphs, so the cited
    # paragraph is named as outside the bill, to be read from the current statute.
    parking = by_id["Section 1, 125.01055(7)(f)2."]
    assert parking.refers_to == []
    assert parking.refers_outside == ["125.01055(7)(h)"]
    assert (
        "Section 1, 125.01055(7)(b)" in by_id["Section 1, 125.01055(10)(a)1."].refers_to
    )
    density = by_id["Section 1, 125.01055(7)(b)"]
    assert "Section 1, 125.01055(7)(n)" in density.definitions
    assert density.id not in density.definitions
    assert all(d.startswith("Section 1, 125.01055(7)") for d in density.definitions)
