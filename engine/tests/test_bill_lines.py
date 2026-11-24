"""Checks the bill's numbered lines (lead walk 2026-11-23): every kept line with the
printed line number that rule citations use, so the review page can show the whole
bill and highlight a rule's lines. Real enrolled SB 1730 PDF fixture; no network."""

from pathlib import Path

from b2p.public import ingest_bytes, numbered_lines

BILL = Path(__file__).parent / "fixtures/compiler/bills/sb1730-2025-er.pdf"


def test_the_lines_carry_the_printed_numbers_the_citations_use() -> None:
    text = ingest_bytes(BILL.read_bytes(), BILL.name).text
    lines = numbered_lines(text)
    numbers = [n for n, _ in lines]
    assert numbers == sorted(set(numbers))  # rising, no repeats
    by_number = dict(lines)
    assert by_number[99] == "(7)(a) A county must authorize multifamily and mixed-use"
    assert by_number[741] == "Section 5. This act shall take effect July 1, 2025."
    assert len(lines) > 700
