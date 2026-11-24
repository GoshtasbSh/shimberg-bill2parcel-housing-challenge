"""Tests for the statute check: each amended piece against the official statute text.

The before text of a piece must equal the statute in force before the bill (2024
Florida Statutes for SB 1730) and the after text the statute the bill produced (2025
edition); paragraphs the bill cites but does not print are read from the statute.
Written first by the lead for step 2 of the extraction proof plan (2026-11-23).
"""

from pathlib import Path

import pytest
from b2p.compiler import pieces, statute_check

FIX = Path(__file__).parent / "fixtures"
HTML = FIX / "compiler/bills/sb1730-2025-er.html"
STATUTES = FIX / "v19/statutes"
SECTIONS = ("125.01055", "166.04151")


def _law(year: int) -> dict[str, str]:
    return {s: (STATUTES / f"{s}-{year}.txt").read_text("utf-8") for s in SECTIONS}


@pytest.fixture(scope="module")
def ledger() -> pieces.Ledger:
    lines = pieces.html_marked_lines(HTML.read_text("utf-8"))
    return pieces.build_pieces(lines, source="html")


@pytest.fixture(scope="module")
def report(ledger: pieces.Ledger) -> statute_check.Report:
    return statute_check.check(ledger, before=_law(2024), after=_law(2025))


def _row(report: statute_check.Report, pid: str) -> statute_check.Row:
    return next(r for r in report.rows if r.piece_id == pid)


def test_changed_paragraph_matches_both_editions(report: statute_check.Report) -> None:
    row = _row(report, "Section 1, 125.01055(7)(b)")
    assert row.unit == "125.01055(7)(b)"
    assert row.before == "match"
    assert row.after == "match"


def test_new_paragraph_has_no_before(report: statute_check.Report) -> None:
    """(7)(d)3. (historic district height) is added whole by SB 1730."""
    row = _row(report, "Section 1, 125.01055(7)(d)3.")
    assert row.before == "new"
    assert row.after == "editorial"  # "3 stories" printed as "three stories"


def test_only_the_corrected_typo_differs(report: statute_check.Report) -> None:
    """SB 1730 (7)(e)3. reads "floor area ratio, of density"; the 2025 Florida Statutes
    print "or density". That real difference is shown with its words; nothing else
    differs."""
    differs = [r for r in report.rows if "differs" in (r.before, r.after)]
    assert [r.unit for r in differs] == ["125.01055(7)(e)3.", "166.04151(7)(e)3."]
    assert all(r.diff == ["- of", "+ or"] for r in differs)
    assert report.counts["checked"] >= 60


def test_number_style_is_editorial(report: statute_check.Report) -> None:
    """The bill prints "3 stories"; the published statute "three stories"."""
    row = _row(report, "Section 1, 125.01055(7)(d)1.")
    assert row.after == "editorial"
    assert row.diff == ["- 3", "+ three"]


def test_split_paragraph_is_restructured(report: statute_check.Report) -> None:
    """SB 1730 turns old (7)(f)1. and 2. into new 1.a., b. and c.; joined, they hold
    the old text."""
    parent = _row(report, "Section 1, 125.01055(7)(f)1.")
    child = _row(report, "Section 1, 125.01055(7)(f)1.a.")
    assert parent.before == "restructured"
    assert child.before == "restructured"


def test_a_wrong_before_text_is_caught(ledger: pieces.Ledger) -> None:
    broken = ledger.model_copy(deep=True)
    piece = next(p for p in broken.pieces if p.id == "Section 1, 125.01055(7)(b)")
    piece.before = piece.before.replace("density", "height", 1)
    report = statute_check.check(broken, before=_law(2024), after=_law(2025))
    row = _row(report, "Section 1, 125.01055(7)(b)")
    assert row.before == "differs"
    assert row.statute_before.startswith("A county may not restrict the density")


def test_pieces_outside_the_statute_are_not_checked(
    report: statute_check.Report,
) -> None:
    assert _row(report, pieces.FRONT).before == "not a statute unit"
    assert _row(report, "Section 2").before == "not a statute unit"


def test_cited_paragraph_outside_the_bill_comes_from_the_statute(
    report: statute_check.Report,
) -> None:
    text = report.outside["125.01055(7)(h)"]
    assert text.startswith(
        "A proposed development authorized under this subsection which is located"
    )


def test_without_an_after_edition_after_is_not_checked(ledger: pieces.Ledger) -> None:
    report = statute_check.check(ledger, before=_law(2024), after=None)
    row = _row(report, "Section 1, 125.01055(7)(b)")
    assert row.before == "match"
    assert row.after == "no enacted text yet"


def test_pdf_bill_of_another_year() -> None:
    """HB 1389 (2026), read from its PDF, against the 2025 and 2026 editions: it
    renumbers (7)(a) as (7)(a)1., and the 2026 edition also holds words another 2026
    law added to (7)(n)3. ("farms or farm operations"), shown as a difference."""
    bill = FIX / "compiler/bills/hb1389-2026-er.pdf"
    ledger = pieces.build_pieces(
        pieces.pdf_marked_lines(bill.read_bytes()), source="pdf"
    )
    after = {
        s: (FIX / f"compiler/statutes/{s}-2026.txt").read_text("utf-8")
        for s in SECTIONS
    }
    report = statute_check.check(ledger, before=_law(2025), after=after)
    moved = _row(report, "Section 1, 125.01055(7)(a)1.")
    assert (moved.before, moved.moved_from, moved.after) == (
        "moved",
        "125.01055(7)(a)",
        "match",
    )
    other_law = _row(report, "Section 1, 125.01055(7)(n)3.")
    assert other_law.before == "match" and other_law.after == "differs"
    assert "+ farms" in other_law.diff
    assert not any(d.startswith(('- "', '+ "')) for d in other_law.diff)
