# These tests check that the millage-dor PDF reader bounds font width reading for the
# whole file, not only for each font: a file-wide count of fonts read and of glyph width
# entries, and the time cap inside simple font widths and the page font loop. Session 03
# made them after a review: many fonts sharing one 100,000-entry /Widths array each
# cost a full expansion, so a 440 KB file took 56 s. Every PDF here is synthetic.
import time
from pathlib import Path

import pypdf
import pytest
from pypdf.generic import ArrayObject, DictionaryObject, NameObject, NumberObject
from test_layer_millage_fonts import pdf_with_font, raw_pdf, reader


def shared_widths_pdf(fonts: int, widths: int) -> bytes:
    """Return a one-page PDF whose page lists fonts Type1 fonts that share one /Widths.

    The page draws nothing, so only font width reading can spend time or memory.
    """
    array = 5 + fonts
    names = b" ".join(b"/F%d %d 0 R" % (n, 5 + n) for n in range(fonts))
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 792 612] /Contents 4 0 R"
        b" /Resources << /Font << %s >> >> >>" % names,
        b"<< /Length 0 >>\nstream\n\nendstream",
    ]
    objects += [
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Syn /FirstChar 0"
        b" /Widths %d 0 R >>" % array
    ] * fonts
    objects.append(b"[" + b" ".join([b"500"] * widths) + b"]")
    return raw_pdf(objects)


def _write(tmp_path: Path, fonts: int, widths: int) -> Path:
    path = tmp_path / "fonts.pdf"
    path.write_bytes(shared_widths_pdf(fonts, widths))
    return path


def test_fonts_that_share_one_large_widths_array_are_refused_by_the_file_budget(
    tmp_path: Path,
) -> None:
    pdf_text = reader()
    path = _write(tmp_path, 3, 100_000)  # each font alone is within the per-font cap
    with pytest.raises(
        ValueError, match="^fonts.pdf has fonts with more than 200000 glyph width"
    ):
        pdf_text.pages_of(path)


def test_fonts_whose_width_entries_reach_the_file_budget_exactly_are_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pdf_text = reader()
    monkeypatch.setattr(pdf_text, "MAX_FONT_ENTRIES", 3 * 2 * 10)  # read and kept
    assert len(pdf_text.pages_of(_write(tmp_path, 3, 10))) == 1


def test_fonts_one_width_entry_past_the_file_budget_are_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pdf_text = reader()
    monkeypatch.setattr(pdf_text, "MAX_FONT_ENTRIES", 3 * 2 * 10 - 1)
    with pytest.raises(ValueError, match="more than 59 glyph width entries"):
        pdf_text.pages_of(_write(tmp_path, 3, 10))


# A Type0 /W of '0 10 500 20 [400 600]' is 5 items read, 11 range widths and 2 listed.
TYPE0_W, TYPE0_ENTRIES = "0 10 500 20 [400 600]", 5 + 11 + 2


def test_a_type0_font_whose_entries_reach_the_file_budget_exactly_is_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pdf_text = reader()
    monkeypatch.setattr(pdf_text, "MAX_FONT_ENTRIES", TYPE0_ENTRIES)
    path = tmp_path / "type0.pdf"
    path.write_bytes(pdf_with_font(TYPE0_W))
    assert len(pdf_text.pages_of(path)) == 1


def test_a_type0_font_one_entry_past_the_file_budget_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pdf_text = reader()
    monkeypatch.setattr(pdf_text, "MAX_FONT_ENTRIES", TYPE0_ENTRIES - 1)
    path = tmp_path / "type0.pdf"
    path.write_bytes(pdf_with_font(TYPE0_W))
    with pytest.raises(ValueError, match="^type0.pdf has fonts with more than 17 "):
        pdf_text.pages_of(path)


def test_a_pdf_that_reads_more_fonts_than_the_cap_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pdf_text = reader()
    monkeypatch.setattr(pdf_text, "MAX_FONTS", 2)
    with pytest.raises(ValueError, match="^fonts.pdf reads more than 2 fonts"):
        pdf_text.pages_of(_write(tmp_path, 3, 1))


def test_a_pdf_that_reads_as_many_fonts_as_the_cap_is_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pdf_text = reader()
    monkeypatch.setattr(pdf_text, "MAX_FONTS", 3)
    assert len(pdf_text.pages_of(_write(tmp_path, 3, 1))) == 1


def test_simple_font_width_reading_stops_once_the_deadline_has_passed() -> None:
    pdf_text = reader()
    font = DictionaryObject(
        {
            NameObject("/Subtype"): NameObject("/TrueType"),
            NameObject("/Widths"): ArrayObject([NumberObject(500)] * 10),
        }
    )
    with pytest.raises(ValueError, match="longer than"):
        pdf_text._widths(font, time.monotonic() - 1)


def test_the_page_font_loop_stops_once_the_deadline_has_passed_with_fonts_cached(
    tmp_path: Path,
) -> None:
    pdf_text = reader()
    page = pypdf.PdfReader(_write(tmp_path, 3, 1)).pages[0]
    refs = page["/Resources"]["/Font"].values()
    cache = {(ref.idnum, ref.generation): None for ref in refs}  # nothing left to read
    with pytest.raises(ValueError, match="longer than"):
        pdf_text._page(page, time.monotonic() - 1, cache, pdf_text.usage("fonts.pdf"))
