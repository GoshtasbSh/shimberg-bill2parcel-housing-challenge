# These tests check format and metadata detection in the compiler ingest stage.
# Session 07 made them for the WP1 fix pass; each test checks one behavior.
# Texts are short invented snippets unless a fixture file is named.
import datetime as dt
import functools
from pathlib import Path

import pytest
from b2p.compiler import ingest, pdf
from pypdf import PdfReader, PdfWriter

FIX = Path(__file__).parent / "fixtures" / "compiler"
BILLS = FIX / "bills"
STATUTES = FIX / "statutes"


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
    monkeypatch.setattr(pdf, "_extract", lambda reader, path: text)
    writer = PdfWriter()
    writer.add_blank_page(width=612, height=792)
    path = tmp_path / "plain.pdf"
    with path.open("wb") as handle:
        writer.write(handle)
    assert ingest.ingest_pdf(path).warnings == []


def test_a_statute_that_cites_a_bill_number_is_still_a_statute() -> None:
    text = "166.04151 Foo bar. - Text (1) see SB 102 passed.\nHistory. - s. 1, HB 7."
    assert ingest.detect_format(text) == "statute"


def test_a_statute_sunset_taken_from_a_subsection_carries_a_warning() -> None:
    text = (STATUTES / "166.04151-2026.txt").read_text(encoding="utf-8")
    assert "sunset_applies_to_subsection" in ingest.ingest_text(text).warnings


def statute_metadata() -> ingest.BillMetadata:
    text = (STATUTES / "166.04151-2026.txt").read_text(encoding="utf-8")
    return ingest.detect_metadata(text, "statute")


def test_metadata_on_the_live_local_statute_text_finds_its_section_number() -> None:
    meta = statute_metadata()
    assert meta.amended_sections == ["166.04151"]
    assert meta.title == "Affordable housing"


def test_metadata_guesses_applies_to_state_for_a_statute_section() -> None:
    assert statute_metadata().applies_to == "state"


@functools.cache
def hb1389_metadata() -> ingest.BillMetadata:
    return ingest.ingest(BILLS / "hb1389-2026-er.pdf").metadata


def test_metadata_on_hb_1389_finds_its_bill_number() -> None:
    assert hb1389_metadata().bill_number == "CS/CS/HB 1389"


def test_metadata_on_hb_1389_finds_session_year_2026() -> None:
    assert hb1389_metadata().session_year == 2026


def test_metadata_on_hb_1389_finds_the_enrolled_version() -> None:
    assert hb1389_metadata().version == "er"


def test_metadata_on_hb_1389_lists_the_amended_sections() -> None:
    assert hb1389_metadata().amended_sections == [
        "125.01055",
        "166.04151",
        "196.1978",
        "333.03",
        "760.22",
        "760.26",
        "760.35",
        "420.615",
    ]


def test_metadata_on_hb_1389_finds_the_effective_date() -> None:
    assert hb1389_metadata().effective_date == dt.date(2026, 7, 1)


def test_metadata_on_a_synthetic_bill_lists_the_created_section() -> None:
    text = (BILLS / "synthetic-adu.txt").read_text(encoding="utf-8")
    meta = ingest.detect_metadata(text, "bill")
    assert meta.created_sections == ["163.9901"]
    assert meta.amended_sections == []


def test_metadata_finds_effective_and_sunset_dates_written_as_month_day_year() -> None:
    text = (
        "This subsection expires October 1, 2033.\nThis act takes effect July 1, 2026."
    )
    meta = ingest.detect_metadata(text, "bill")
    assert meta.effective_date == dt.date(2026, 7, 1)
    assert meta.sunset_date == dt.date(2033, 10, 1)


def test_unknown_metadata_stays_none_instead_of_a_guess() -> None:
    meta = ingest.detect_metadata("Some notes about housing.", "statute")
    assert meta == ingest.BillMetadata()


def test_metadata_prefers_a_subsection_sunset_over_a_subparagraph_sunset() -> None:
    text = (STATUTES / "125.01055-2026.txt").read_text(encoding="utf-8")
    assert ingest.detect_metadata(text, "statute").sunset_date == dt.date(2033, 10, 1)


def test_an_instruction_ending_added_to_that_section_lists_its_amended_section() -> (
    None
):
    text = (
        "Section 1. Paragraph (k) of subsection (7) of section 125.01055, Florida "
        "Statutes, is amended, and subsection (9) is added to that section, to read:"
    )
    assert ingest.detect_metadata(text, "bill").amended_sections == ["125.01055"]


def test_the_senate_1730_pdf_lists_its_two_amended_sections() -> None:
    meta = ingest.ingest(BILLS / "sb1730-2025-er.pdf").metadata
    assert meta.amended_sections == ["125.01055", "166.04151"]
