# These tests check format and metadata detection edge cases in the ingest stage.
# Session 07 made them for the WP1 fix pass; each test checks one behavior.
# Texts are short invented snippets unless a fixture file is named.
import datetime as dt
from pathlib import Path

import pytest
from b2p.compiler import ingest
from pypdf import PdfReader, PdfWriter

BILLS = Path(__file__).parent / "fixtures" / "compiler" / "bills"


def hb1389_page_1() -> str:
    return PdfReader(BILLS / "hb1389-2026-er.pdf").pages[0].extract_text()


def test_page_1_of_hb_1389_alone_is_detected_as_a_bill() -> None:
    assert ingest.detect_format(hb1389_page_1()) == "bill"


def test_page_1_of_hb_1389_alone_yields_its_bill_number() -> None:
    meta = ingest.ingest_text(hb1389_page_1()).metadata
    assert meta.bill_number == "CS/CS/HB 1389"


def test_an_impossible_date_in_the_text_leaves_the_date_none() -> None:
    text = "Section 1. Words.\nThis act shall take effect April 31, 2026."
    assert ingest.detect_metadata(text, "bill").effective_date is None


def test_the_act_effective_date_beats_an_earlier_section_effective_date() -> None:
    text = (
        "Section 1. This section shall take effect October 1, 2026.\n"
        "Section 2. This act shall take effect July 1, 2027."
    )
    meta = ingest.detect_metadata(text, "bill")
    assert meta.effective_date == dt.date(2027, 7, 1)


def test_a_repeal_of_another_section_is_not_a_sunset() -> None:
    text = "Section 1. Section 163.1, Florida Statutes, is repealed July 1, 2027."
    assert ingest.detect_metadata(text, "bill").sunset_date is None


def test_a_subparagraph_expiry_in_a_bill_is_not_the_bill_sunset() -> None:
    text = "Section 1. Words.\nThis subparagraph expires July 1, 2030."
    assert ingest.detect_metadata(text, "bill").sunset_date is None


def test_an_act_expiry_in_a_bill_is_the_bill_sunset() -> None:
    text = "Section 1. Words.\nThis act expires July 1, 2030."
    assert ingest.detect_metadata(text, "bill").sunset_date == dt.date(2030, 7, 1)


def test_a_reenacted_and_amended_section_is_listed_as_amended() -> None:
    text = (
        "Section 1. Section 420.615, Florida Statutes, is reenacted and "
        "amended to read:"
    )
    assert ingest.detect_metadata(text, "bill").amended_sections == ["420.615"]


def test_an_amended_section_with_a_comma_before_to_read_is_listed() -> None:
    text = "Section 1. Section 420.615, Florida Statutes, is amended, to read:"
    assert ingest.detect_metadata(text, "bill").amended_sections == ["420.615"]


def test_a_title_keeps_a_semicolon_inside_parentheses() -> None:
    text = (BILLS / "synthetic-hallucination.txt").read_text(encoding="utf-8")
    title = ingest.detect_metadata(text, "bill").title or ""
    assert title.endswith("used to test planted hallucinated quotes)")


def test_a_pdf_bill_that_amends_no_law_carries_no_struck_warning(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    text = "Section 1. Section 163.9901, Florida Statutes, is created to read:"
    monkeypatch.setattr(ingest, "_extract", lambda reader, path: text)
    writer = PdfWriter()
    writer.add_blank_page(width=612, height=792)
    path = tmp_path / "plain.pdf"
    with path.open("wb") as handle:
        writer.write(handle)
    assert ingest.ingest_pdf(path).warnings == []


def test_a_statute_that_cites_a_bill_number_is_still_a_statute() -> None:
    text = "166.04151 Foo bar. - Text (1) see SB 102 passed.\nHistory. - s. 1, HB 7."
    assert ingest.detect_format(text) == "statute"
