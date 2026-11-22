# These tests check that the income-limits-fhfc reader refuses a county block without
# its 80% or 120% row or with a category printed twice, and checks the time cap while
# page contents are measured, and that a fetch does not resume a stale download.
# Session 03 made them; the PDFs are synthetic.
from pathlib import Path

import pyarrow.parquet as pq  # type: ignore[import-untyped]
import pytest
from b2p import pdf_forms
from synth import LAST_MODIFIED, Routes, local_server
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
    monkeypatch.setattr(pdf_forms.pypdf.PageObject, "extract_text", never)
    path = tmp_path / "limits.pdf"
    path.write_bytes(fhfc_pdf(["Baker"]))
    with pytest.raises(ValueError, match="longer than"):
        FHFC.page_texts(path)


class Resumes(Routes):
    """Answers a Range request with the rest of the file, the way a real server may."""

    def do_GET(self) -> None:
        body = self.server.routes[self.path]  # type: ignore[attr-defined]
        asked = self.headers.get("Range")
        start = int(asked.removeprefix("bytes=").rstrip("-")) if asked else 0
        self.send_response(206 if start else 200)
        if start:
            self.send_header(
                "Content-Range", f"bytes {start}-{len(body) - 1}/{len(body)}"
            )
        self.send_header("Content-Length", str(len(body) - start))
        self.send_header("Last-Modified", LAST_MODIFIED)
        self.end_headers()
        self.wfile.write(body[start:])


def test_fetch_ignores_a_stale_part_file_left_by_a_failed_run(
    tmp_path: Path, data: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stale = data / "tmp" / "income-limits-fhfc.pdf.part"
    stale.parent.mkdir(parents=True)
    stale.write_bytes(b"%PDF-1.4 stale bytes of another version of the file\n")
    with local_server({FHFC.PDF_PATH: fhfc_pdf()}, Resumes) as base:
        monkeypatch.setenv("B2P_INCOME_LIMITS_FHFC_BASE_URL", base)
        out = tmp_path / "out"
        out.mkdir()
        snap = FHFC.fetch(out, None)
    assert snap.rows == pq.read_table(out / "income-limits-fhfc.parquet").num_rows
    assert not list(data.rglob("*.part"))
