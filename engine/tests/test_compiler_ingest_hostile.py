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
        for n in range(1, 50001)
    )
    start = time.monotonic()
    meta = ingest.detect_metadata(text, "bill")
    assert len(meta.amended_sections) == 50000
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
