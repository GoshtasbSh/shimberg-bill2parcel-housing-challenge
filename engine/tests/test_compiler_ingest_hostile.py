# These tests check that hostile or broken inputs to the compiler ingest stage are
# refused with a listed IngestError code instead of a raw exception or a hang.
# Session 07 made them for the WP1 fix pass; no test here touches the network.
import os
import shutil
import subprocess
import time
from pathlib import Path

import pytest
from b2p.compiler import ingest
from b2p.compiler.ingest import IngestError
from pypdf import PdfWriter
from pypdf.generic import DictionaryObject, NameObject, StreamObject

BILLS = Path(__file__).parent / "fixtures" / "compiler" / "bills"


def blank_pdf(path: Path, pages: int = 1, size: float = 612) -> Path:
    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=size, height=size)
    with path.open("wb") as handle:
        writer.write(handle)
    return path


def tools_that(monkeypatch: pytest.MonkeyPatch, error: Exception) -> list[list[str]]:
    """Pretend both OCR tools exist and make every subprocess call raise error."""
    calls: list[list[str]] = []
    monkeypatch.setattr(ingest.shutil, "which", lambda name: f"/opt/tools/{name}")

    def fake_run(args: list[str], **kwargs: object) -> None:
        calls.append(args)
        raise error

    monkeypatch.setattr(ingest.subprocess, "run", fake_run)
    return calls


def code_of(call: object, *args: object) -> str:
    with pytest.raises(IngestError) as err:
        call(*args)  # type: ignore[operator]
    return err.value.code


def test_html_with_a_byte_order_mark_still_drops_struck_text() -> None:
    data = "﻿<!doctype html><html><body><s>gone</s>kept</body></html>"
    result = ingest.ingest_bytes(data.encode("utf-8"), "page")
    assert result.text == "kept"


def test_pasted_html_drops_struck_text() -> None:
    result = ingest.ingest_text("<html><body><s>gone</s>kept</body></html>")
    assert result.text == "kept"


def test_a_missing_path_is_refused_with_code_unreadable(tmp_path: Path) -> None:
    assert code_of(ingest.ingest, tmp_path / "nope.pdf") == "unreadable"


def test_a_directory_is_refused_with_code_unreadable(tmp_path: Path) -> None:
    assert code_of(ingest.ingest, tmp_path) == "unreadable"


def test_a_missing_pdf_path_is_refused_with_code_unreadable(tmp_path: Path) -> None:
    assert code_of(ingest.ingest_pdf, tmp_path / "nope.pdf") == "unreadable"


def test_a_fifo_is_refused_without_blocking(tmp_path: Path) -> None:
    fifo = tmp_path / "pipe.txt"
    os.mkfifo(fifo)
    assert code_of(ingest.ingest, fifo) == "unreadable"


def test_a_pdf_with_a_mangled_filter_name_is_refused_with_code_unreadable(
    tmp_path: Path,
) -> None:
    data = (BILLS / "hb1389-2026-er.pdf").read_bytes()
    assert b"/FlateDecode" in data
    path = tmp_path / "mangled.pdf"
    path.write_bytes(data.replace(b"/FlateDecode", b"/FlateDecoX"))
    assert code_of(ingest.ingest_pdf, path) == "unreadable"


def test_a_pdf_whose_reader_raises_attribute_error_is_refused_as_unreadable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def broken(*args: object, **kwargs: object) -> None:
        raise AttributeError("'NumberObject' object has no attribute 'get'")

    monkeypatch.setattr(ingest, "PdfReader", broken)
    assert code_of(ingest.ingest_pdf, BILLS / "hb1389-2026-er.pdf") == "unreadable"


def test_a_pdftoppm_timeout_is_refused_with_code_unreadable(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    tools_that(monkeypatch, subprocess.TimeoutExpired("pdftoppm", 60))
    assert code_of(ingest.ocr_pdf, blank_pdf(tmp_path / "s.pdf")) == "unreadable"


def test_a_tesseract_failure_is_refused_with_code_unreadable(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    tools_that(monkeypatch, subprocess.CalledProcessError(1, "tesseract"))
    assert code_of(ingest.ocr_pdf, blank_pdf(tmp_path / "s.pdf")) == "unreadable"


def test_an_ocr_tool_that_cannot_start_is_refused_with_code_unreadable(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    tools_that(monkeypatch, PermissionError("not executable"))
    assert code_of(ingest.ocr_pdf, blank_pdf(tmp_path / "s.pdf")) == "unreadable"


def test_a_pdf_path_that_looks_like_an_option_reaches_pdftoppm_as_absolute(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    blank_pdf(tmp_path / "-v")
    monkeypatch.chdir(tmp_path)
    calls = tools_that(monkeypatch, subprocess.CalledProcessError(1, "pdftoppm"))
    with pytest.raises(IngestError):
        ingest.ocr_pdf(Path("-v"))
    assert calls[0][-2] == str(tmp_path.resolve() / "-v")


def test_a_page_too_large_to_render_is_refused_before_ocr_starts(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    calls = tools_that(monkeypatch, AssertionError("OCR started"))
    path = blank_pdf(tmp_path / "huge.pdf", size=14400)
    assert code_of(ingest.ocr_pdf, path) == "too_large"
    assert calls == []


def test_a_legal_size_page_is_within_the_render_limit() -> None:
    legal = 8.5 * 14 * ingest.OCR_DPI**2
    assert legal <= ingest.OCR_MAX_PIXELS


def test_many_unique_amended_sections_are_listed_in_linear_time() -> None:
    text = " ".join(
        f"Section {n}. Section {n // 10000 + 1}.{n % 10000:05d}, Florida Statutes, "
        "is amended to read:"
        for n in range(1, 5001)
    )
    start = time.monotonic()
    meta = ingest.detect_metadata(text, "bill")
    assert len(meta.amended_sections) == 5000
    assert time.monotonic() - start < 10


def test_a_scanned_pdf_reaches_ocr_through_a_relative_path_unchanged(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    shutil.copy(BILLS / "scanned-page.pdf", tmp_path / "scan.pdf")
    monkeypatch.chdir(tmp_path)
    calls = tools_that(monkeypatch, subprocess.CalledProcessError(1, "pdftoppm"))
    with pytest.raises(IngestError):
        ingest.ingest(Path("scan.pdf"))
    assert calls[0][-2].startswith("/")


def test_a_text_of_many_blank_lines_is_classified_quickly() -> None:
    start = time.monotonic()
    assert ingest.ingest_text("x" + "\n" * 50_000 + "y").format == "statute"
    assert time.monotonic() - start < 10


def test_a_statute_of_many_blank_lines_without_a_header_is_read_quickly() -> None:
    text = "\n" * 50_000 + "166.04151 Affordable housing (1) Words."
    start = time.monotonic()
    assert ingest.detect_metadata(text, "statute").title is None
    assert time.monotonic() - start < 10


def shared_stream_pdf(path: Path, pages: int, ops: int) -> Path:
    """Write a PDF whose pages all point at one content stream of ops text operators."""
    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=612, height=792)
    stream = StreamObject()
    stream.set_data(b"BT /F1 12 Tf " + b"(ab) Tj " * ops + b"ET")
    ref = writer._add_object(stream.flate_encode())
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    fonts = DictionaryObject({NameObject("/F1"): writer._add_object(font)})
    for page in writer.pages:
        page[NameObject("/Contents")] = ref
        page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): fonts})
    with path.open("wb") as handle:
        writer.write(handle)
    return path


def test_a_pdf_whose_pages_share_one_huge_content_stream_is_refused_quickly(
    tmp_path: Path,
) -> None:
    path = shared_stream_pdf(tmp_path / "bomb.pdf", pages=3, ops=300_000)
    assert path.stat().st_size < 100_000
    start = time.monotonic()
    assert code_of(ingest.ingest_pdf, path) == "too_large"
    assert time.monotonic() - start < 10


def test_pdf_text_extraction_stops_when_the_time_budget_runs_out(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    ticks = iter(range(0, 10_000, 100))
    monkeypatch.setattr(ingest, "_clock", lambda: float(next(ticks)))
    monkeypatch.setattr(ingest, "PDF_BUDGET_S", 150)
    path = shared_stream_pdf(tmp_path / "slow.pdf", pages=5, ops=100)
    assert code_of(ingest.pdf_text, path) == "unreadable"


def test_pdf_text_extraction_stops_when_the_text_passes_the_size_cap(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    path = shared_stream_pdf(tmp_path / "long.pdf", pages=3, ops=2000)
    monkeypatch.setattr(ingest, "MAX_BYTES", 5000)
    assert code_of(ingest.pdf_text, path) == "too_large"


def test_a_local_pdf_is_read_from_disk_once(monkeypatch: pytest.MonkeyPatch) -> None:
    reads: list[Path] = []
    real = ingest._read_file
    monkeypatch.setattr(ingest, "_read_file", lambda p: reads.append(p) or real(p))
    ingest.ingest(BILLS / "hb1389-2026-er.pdf")
    assert len(reads) == 1


def test_an_ocr_call_gets_no_more_time_than_the_budget_has_left(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    timeouts: list[object] = []
    monkeypatch.setattr(ingest.shutil, "which", lambda name: f"/opt/tools/{name}")

    def fake_run(args: list[str], **kwargs: object) -> None:
        timeouts.append(kwargs["timeout"])
        raise subprocess.CalledProcessError(1, "pdftoppm")

    monkeypatch.setattr(ingest.subprocess, "run", fake_run)
    starts = iter([0.0])
    monkeypatch.setattr(ingest, "_clock", lambda: next(starts, 590.0))
    with pytest.raises(IngestError):
        ingest.ocr_pdf(blank_pdf(tmp_path / "s.pdf"))
    assert timeouts == [10.0]


def test_html_with_struck_text_that_is_never_closed_is_refused_as_unreadable() -> None:
    page = "<html><p>keep this</p><s>" + "rest of the page " * 100
    assert code_of(ingest.ingest_text, page) == "unreadable"


def test_a_sup_tag_is_dropped_whole_so_1_sup_st_reads_1() -> None:
    assert ingest.html_to_text("<p>the 1<sup>st</sup> day</p>") == "the 1 day"


def test_a_too_large_file_message_names_the_file_but_not_its_folder(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    path = tmp_path / "bill.txt"
    path.write_text("Section 1. Words.", encoding="utf-8")
    monkeypatch.setattr(ingest, "MAX_BYTES", 5)
    with pytest.raises(IngestError) as err:
        ingest.ingest(path)
    assert "bill.txt" in err.value.message
    assert str(tmp_path) not in err.value.message


def test_an_empty_file_message_names_the_file_but_not_its_folder(
    tmp_path: Path,
) -> None:
    path = tmp_path / "blank.txt"
    path.write_text("   \n", encoding="utf-8")
    with pytest.raises(IngestError) as err:
        ingest.ingest(path)
    assert "blank.txt" in err.value.message
    assert str(tmp_path) not in err.value.message


def test_a_text_of_many_unclosed_title_parentheses_is_read_quickly() -> None:
    text = "Section 1. " + "An act relating to (" * 20_000
    start = time.monotonic()
    ingest.detect_metadata(text, "bill")
    assert time.monotonic() - start < 2


def test_a_text_of_many_titles_without_a_semicolon_is_read_quickly() -> None:
    text = "Section 1. " + "An act relating to x " * 20_000
    start = time.monotonic()
    ingest.detect_metadata(text, "bill")
    assert time.monotonic() - start < 2


def test_a_path_with_a_nul_byte_is_refused_with_code_unreadable() -> None:
    assert code_of(ingest.ingest, "bill\x00.txt") == "unreadable"
