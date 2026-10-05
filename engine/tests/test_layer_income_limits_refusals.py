# These tests check that the income-limits-fhfc reader refuses a county block without
# its 80% or 120% row or with a category printed twice, and checks the time cap while
# page contents are measured. Session 03 made them; the PDFs are synthetic.
from pathlib import Path

import pytest
from synth_fhfc import county_lines, fhfc_pdf, pdf_bytes
from test_layer_income_limits import FHFC, _rows, data

__all__ = ["data"]  # pytest fixture used by name below


def _standard(line: list[tuple[float, str]], pct: int) -> bool:
    """Whether a line is the county's standard (not HERA Special) row at pct."""
    text = line[-1][1]
    return f"{pct}% " in text and " - HS " not in text


def test_a_county_without_its_standard_120_percent_row_is_refused(
    tmp_path: Path,
) -> None:
    lines = [ln for ln in county_lines("Baker") if not _standard(ln, 120)]
    with pytest.raises(ValueError, match="Baker County: a repeated category or no 80%"):
        _rows(pdf_bytes([lines]), tmp_path)


def test_a_county_printing_one_category_twice_is_refused(tmp_path: Path) -> None:
    lines = county_lines("Baker")
    lines.append(next(ln for ln in lines if _standard(ln, 120)))
    with pytest.raises(ValueError, match="Baker County: a repeated category"):
        _rows(pdf_bytes([lines]), tmp_path)


def test_the_time_cap_stops_the_reader_before_any_page_text_is_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def never(*_: object, **__: object) -> str:
        raise AssertionError("page text was read after the time cap passed")

    monkeypatch.setattr(FHFC, "MAX_SECONDS", -1.0)
    monkeypatch.setattr(FHFC.pypdf.PageObject, "extract_text", never)
    path = tmp_path / "limits.pdf"
    path.write_bytes(fhfc_pdf(["Baker"]))
    with pytest.raises(ValueError, match="longer than"):
        FHFC.page_texts(path)
