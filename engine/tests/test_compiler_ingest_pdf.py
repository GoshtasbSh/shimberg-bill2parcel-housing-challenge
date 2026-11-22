# These tests check the PDF and OCR limits of the compiler ingest stage against odd
# page boxes, form XObject bombs, files that change on disk and odd tool paths.
# Session 07 made them for the second WP1 fix pass; no test runs a real OCR tool.
import hashlib
import subprocess
import sys
from pathlib import Path

import pytest
from b2p.compiler import ingest, pdf
from b2p.compiler.ingest import IngestError
from b2p.io import spawn
from pypdf import PdfReader, PdfWriter
from pypdf.generic import (
    ArrayObject,
    DictionaryObject,
    FloatObject,
    NameObject,
    RectangleObject,
    StreamObject,
)


def boxed_pdf(path: Path, box: list[float], crop: list[float] | None = None) -> Path:
    """Write a one-page PDF whose media box (and crop box, if given) is box."""
    writer = PdfWriter()
    page = writer.add_blank_page(width=612, height=612)
    page.mediabox = RectangleObject(box)
    if crop is not None:
        page.cropbox = RectangleObject(crop)
    with path.open("wb") as handle:
        writer.write(handle)
    return path


def no_ocr_run(monkeypatch: pytest.MonkeyPatch) -> list[list[str]]:
    """Pretend both OCR tools exist and fail the test if a subprocess starts."""
    calls: list[list[str]] = []
    monkeypatch.setattr(pdf.shutil, "which", lambda name: f"/opt/tools/{name}")

    def fake_run(args: list[str], **kwargs: object) -> None:
        calls.append(args)
        raise AssertionError("OCR started")

    monkeypatch.setattr(pdf.subprocess, "run", fake_run)
    return calls


def ocr_code(path: Path) -> str:
    with pytest.raises(IngestError) as err:
        pdf.ocr_pdf(path)
    return err.value.code


def test_a_page_with_a_negative_media_box_width_is_too_large_for_ocr(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    calls = no_ocr_run(monkeypatch)
    path = boxed_pdf(tmp_path / "neg.pdf", [0, 0, -14400, 14400])
    assert ocr_code(path) == "too_large"
    assert calls == []


def test_a_page_with_a_reversed_media_box_is_too_large_for_ocr(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    calls = no_ocr_run(monkeypatch)
    path = boxed_pdf(tmp_path / "rev.pdf", [14400, 0, 0, 14400])
    assert ocr_code(path) == "too_large"
    assert calls == []


def test_a_page_with_a_zero_area_media_box_is_unreadable_for_ocr(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    no_ocr_run(monkeypatch)
    assert ocr_code(boxed_pdf(tmp_path / "flat.pdf", [0, 0, 612, 0])) == "unreadable"


def test_a_crop_box_larger_than_the_media_box_is_too_large_for_ocr(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    no_ocr_run(monkeypatch)
    path = boxed_pdf(tmp_path / "crop.pdf", [0, 0, 612, 792], [0, 0, 14400, 14400])
    assert ocr_code(path) == "too_large"


def form_bomb_pdf(path: Path, ops: int) -> Path:
    """Write a one-page PDF whose tiny page content draws one large form XObject."""
    writer = PdfWriter()
    page = writer.add_blank_page(width=612, height=792)
    form = StreamObject()
    form.set_data(b"BT /F1 12 Tf " + b"(ab) Tj " * ops + b"ET")
    form.update(
        {
            NameObject("/Type"): NameObject("/XObject"),
            NameObject("/Subtype"): NameObject("/Form"),
            NameObject("/BBox"): ArrayObject(
                [FloatObject(0), FloatObject(0), FloatObject(612), FloatObject(792)]
            ),
        }
    )
    content = StreamObject()
    content.set_data(b"/Fm1 Do")
    page[NameObject("/Contents")] = writer._add_object(content)
    xobjects = DictionaryObject({NameObject("/Fm1"): writer._add_object(form)})
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/XObject"): xobjects}
    )
    with path.open("wb") as handle:
        writer.write(handle)
    return path


def test_a_page_that_draws_a_huge_form_xobject_is_refused_as_too_large(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(pdf, "PDF_MAX_PAGE_CONTENT", 4000)
    path = form_bomb_pdf(tmp_path / "form.pdf", ops=1000)
    with pytest.raises(IngestError) as err:
        pdf.pdf_text(path)
    assert err.value.code == "too_large"


def test_pdf_text_size_is_counted_in_utf_8_bytes_not_characters(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(pdf, "_page_text", lambda page, name, start: "é" * 600)
    monkeypatch.setattr(ingest, "MAX_BYTES", 1000)
    reader = PdfReader(boxed_pdf(tmp_path / "one.pdf", [0, 0, 612, 792]))
    with pytest.raises(IngestError) as err:
        pdf._extract(reader, "one.pdf")
    assert err.value.code == "too_large"


def test_ocr_of_a_local_pdf_reads_the_same_bytes_that_were_hashed(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    path = boxed_pdf(tmp_path / "scan.pdf", [0, 0, 612, 792])
    original = path.read_bytes()
    seen: list[bytes] = []

    def swap_file(reader: object, name: str) -> str:
        path.write_bytes(b"%PDF-1.7 a different file")
        return ""

    def fake_run(args: list[str], **kwargs: object) -> None:
        seen.append(Path(args[-2]).read_bytes())
        raise subprocess.CalledProcessError(1, "pdftoppm")

    monkeypatch.setattr(pdf, "_extract", swap_file)
    monkeypatch.setattr(pdf.shutil, "which", lambda name: f"/opt/tools/{name}")
    monkeypatch.setattr(pdf.subprocess, "run", fake_run)
    with pytest.raises(IngestError):
        ingest.ingest(path)
    assert hashlib.sha256(seen[0]).digest() == hashlib.sha256(original).digest()


def test_ocr_text_over_the_size_cap_is_refused_as_too_large(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(pdf.shutil, "which", lambda name: f"/opt/tools/{name}")

    def fake_run(
        args: list[str], **kwargs: object
    ) -> subprocess.CompletedProcess[bytes]:
        if args[0].endswith("pdftoppm"):
            Path(f"{args[-1]}-1.png").write_bytes(b"png")
            return subprocess.CompletedProcess(args, 0, b"", b"")
        return subprocess.CompletedProcess(args, 0, b"x" * 3000, b"")

    monkeypatch.setattr(pdf.subprocess, "run", fake_run)
    path = boxed_pdf(tmp_path / "scan.pdf", [0, 0, 612, 792])
    monkeypatch.setattr(ingest, "MAX_BYTES", 2000)
    assert ocr_code(path) == "too_large"


def test_a_relative_tool_path_from_which_is_made_absolute(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    calls: list[list[str]] = []
    monkeypatch.setattr(pdf.shutil, "which", lambda name: f"bin/{name}")

    def fake_run(args: list[str], **kwargs: object) -> None:
        calls.append(args)
        raise subprocess.CalledProcessError(1, "pdftoppm")

    monkeypatch.setattr(pdf.subprocess, "run", fake_run)
    ocr_code(boxed_pdf(tmp_path / "scan.pdf", [0, 0, 612, 792]))
    assert Path(calls[0][0]).is_absolute()


def test_pdf_text_reads_its_file_through_the_ingest_read_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    path = boxed_pdf(tmp_path / "one.pdf", [0, 0, 612, 612])
    reads: list[Path] = []
    real = ingest.read_file
    monkeypatch.setattr(ingest, "read_file", lambda p: reads.append(p) or real(p))
    pdf.pdf_text(path)
    assert reads == [path]


@pytest.mark.parametrize("first", ["b2p.compiler.pdf", "b2p.compiler.ingest"])
def test_either_compiler_module_imports_first_in_a_fresh_interpreter(
    first: str,
) -> None:
    code = f"import {first}; import b2p.compiler.ingest as i; i._pdf_bill"
    # V21: posix_spawn via b2p.io.spawn, never fork (call_lint spawn rules)
    result = spawn([sys.executable, "-c", code], timeout=120)
    assert result.returncode == 0, result.stderr.decode()


def test_ocr_tools_are_started_with_posix_spawn_not_fork(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """fork in a process whose DuckDB or pyarrow threads run can crash the child on
    macOS; posix_spawn runs no fork handlers, so the tools start the same way."""
    import subprocess

    def no_fork(*args: object, **kwargs: object) -> None:
        raise AssertionError("an OCR tool was started with fork")

    monkeypatch.setattr(subprocess, "_fork_exec", no_fork)
    assert pdf._run(["/bin/echo", "page"], 5.0) == b"page\n"
