# These tests check how the compiler ingest stage reads text, files, HTML and PDF.
# Session 07 made them; each test checks one behavior of b2p.compiler.ingest.
# No test here touches the network.
import hashlib
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest
from b2p.compiler import ingest, pdf
from b2p.compiler.ingest import IngestError
from pypdf import PdfWriter

FIX = Path(__file__).parent / "fixtures" / "compiler"
BILLS = FIX / "bills"
STATUTES = FIX / "statutes"


def test_pasted_text_becomes_a_bill_text_with_its_sha256() -> None:
    text = "166.04151 Affordable housing. -\n(1) A municipality may adopt rules."
    result = ingest.ingest_text(text)
    assert result.text == text
    assert result.source == "pasted"
    assert result.sha256 == hashlib.sha256(text.encode("utf-8")).hexdigest()


def test_whitespace_only_text_is_refused_with_code_empty() -> None:
    text = (BILLS / "empty.txt").read_text(encoding="utf-8")
    with pytest.raises(IngestError) as err:
        ingest.ingest_text(text)
    assert err.value.code == "empty"


def test_pasted_text_over_the_size_cap_is_refused_with_code_too_large(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(ingest, "MAX_BYTES", 10)
    with pytest.raises(IngestError) as err:
        ingest.ingest_text("x" * 11)
    assert err.value.code == "too_large"


def test_a_local_txt_file_over_the_size_cap_is_refused_before_it_is_read(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    path = tmp_path / "big.txt"
    path.write_text("x" * 100, encoding="utf-8")
    monkeypatch.setattr(ingest, "MAX_BYTES", 10)

    def no_read(self: Path) -> bytes:
        raise AssertionError("the file was read")

    monkeypatch.setattr(Path, "read_bytes", no_read)
    with pytest.raises(IngestError) as err:
        ingest.ingest(path)
    assert err.value.code == "too_large"


def test_a_file_that_is_neither_utf_8_nor_pdf_is_refused_as_unreadable(
    tmp_path: Path,
) -> None:
    path = tmp_path / "bad.txt"
    path.write_bytes(b"\xff\xfe\xfa not text \x80\x81")
    with pytest.raises(IngestError) as err:
        ingest.ingest(path)
    assert err.value.code == "unreadable"


def test_a_pdf_renamed_txt_is_read_as_a_pdf(tmp_path: Path) -> None:
    path = tmp_path / "bill.txt"
    shutil.copy(BILLS / "hb1389-2026-er.pdf", path)
    result = ingest.ingest(path)
    assert "CS/CS/HB 1389" in result.text


def test_a_zero_byte_pdf_is_refused_and_never_reaches_pypdf(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    path = tmp_path / "zero.pdf"
    path.write_bytes(b"")

    def no_pypdf(*args: object, **kwargs: object) -> None:
        raise AssertionError("pypdf was called")

    monkeypatch.setattr(pdf, "PdfReader", no_pypdf)
    with pytest.raises(IngestError) as err:
        ingest.ingest(path)
    assert err.value.code == "empty"


def test_statute_text_is_detected_as_statute_format() -> None:
    text = (STATUTES / "166.04151-2026.txt").read_text(encoding="utf-8")
    assert ingest.detect_format(text) == "statute"


def test_line_numbered_bill_text_is_detected_as_bill_format() -> None:
    text = (BILLS / "synthetic-adu.txt").read_text(encoding="utf-8")
    assert ingest.detect_format(text) == "bill"


def test_ingest_error_string_starts_with_its_code() -> None:
    err = IngestError("unreadable", "the file could not be read")
    assert str(err).startswith("unreadable: ")


def struck_fixture_text() -> str:
    return ingest.html_to_text(
        (BILLS / "synthetic-struck.html").read_text(encoding="utf-8")
    )


def test_struck_text_inside_s_strike_and_del_tags_is_removed() -> None:
    text = struck_fixture_text()
    for phrase in ("duplex", "sixty", "annual"):
        assert phrase not in text


def test_underlined_text_inside_u_and_ins_tags_is_kept() -> None:
    text = struck_fixture_text()
    assert "allow townhouse housing" in text
    assert "keep quarterly records" in text


def test_footnote_markers_in_sup_tags_are_dropped_so_1_n_reads_n() -> None:
    html = (
        '<div><span><sup><a href="#1">1</a></sup>(n)&#x2003;</span>'
        "<span>As used</span></div>"
    )
    assert ingest.html_to_text(html) == "(n) As used"


def test_html_entities_and_the_em_space_are_decoded() -> None:
    assert ingest.html_to_text("<p>(a)&emsp;A &amp; B&nbsp;C</p>") == "(a) A & B C"


def test_each_numbered_statute_unit_starts_its_own_line() -> None:
    html = (
        '<div class="Subsection"><span>(4)&#x2003;</span><span>Intro:</span>'
        '<div class="Paragraph"><span>(a)&#x2003;</span><span>First;</span></div>'
        '<div class="Paragraph"><span>(b)&#x2003;</span><span>Second.</span></div>'
        "</div>"
    )
    assert ingest.html_to_text(html).splitlines() == [
        "(4) Intro:",
        "(a) First;",
        "(b) Second.",
    ]


def subsection_7_lines(lines: list[str]) -> list[str]:
    lines = [" ".join(line.split()) for line in lines]
    start = next(i for i, line in enumerate(lines) if line.startswith("(7)(a)1."))
    end = next(i for i in range(start, len(lines)) if lines[i].startswith("(p) "))
    return [line for line in lines[start : end + 1] if line and line != "[1]"]


def test_statute_html_matches_the_plain_text_fixture_for_subsection_7() -> None:
    html = (STATUTES / "166.04151-2026.html").read_text(encoding="utf-8")
    txt = (STATUTES / "166.04151-2026.txt").read_text(encoding="utf-8")
    ours = subsection_7_lines(ingest.html_to_text(html).splitlines())
    assert ours == subsection_7_lines(txt.splitlines())


def test_a_local_html_file_is_ingested_through_html_to_text(tmp_path: Path) -> None:
    path = tmp_path / "bill.data"
    shutil.copy(BILLS / "synthetic-struck.html", path)
    result = ingest.ingest(path)
    assert "<pre>" not in result.text
    assert "duplex" not in result.text


HAVE_OCR = bool(shutil.which("pdftoppm") and shutil.which("tesseract"))


def blank_pdf(path: Path, pages: int) -> Path:
    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=612, height=792)
    with path.open("wb") as handle:
        writer.write(handle)
    return path


def fake_tools(monkeypatch: pytest.MonkeyPatch) -> list[list[str]]:
    """Pretend both OCR tools exist and record every subprocess call."""
    calls: list[list[str]] = []
    monkeypatch.setattr(pdf.shutil, "which", lambda name: f"/opt/tools/{name}")

    def fake_run(
        args: list[str], **kwargs: object
    ) -> subprocess.CompletedProcess[bytes]:
        calls.append(args)
        assert kwargs["shell"] is False
        assert 0 <= kwargs["timeout"] <= pdf.OCR_PAGE_TIMEOUT_S  # type: ignore[operator]
        if args[0].endswith("pdftoppm"):
            Path(f"{args[-1]}-{args[args.index('-f') + 1]}.png").write_bytes(b"png")
            return subprocess.CompletedProcess(args, 0, b"", b"")
        return subprocess.CompletedProcess(args, 0, b"Section 1. OCR words.", b"")

    monkeypatch.setattr(pdf.subprocess, "run", fake_run)
    return calls


def test_a_text_pdf_is_read_with_pypdf() -> None:
    text = pdf.pdf_text(BILLS / "hb1389-2026-er.pdf")
    assert "This act shall take effect July 1, 2026." in text


def test_a_pdf_over_the_size_cap_is_refused_with_code_too_large(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(ingest, "MAX_BYTES", 1000)
    with pytest.raises(IngestError) as err:
        ingest.ingest_pdf(BILLS / "hb1389-2026-er.pdf")
    assert err.value.code == "too_large"


def test_a_pdf_over_the_page_cap_is_refused_before_any_page_is_read(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(pdf, "MAX_PAGES", 1)

    def no_extract(self: object, *args: object, **kwargs: object) -> str:
        raise AssertionError("a page was read")

    monkeypatch.setattr("pypdf.PageObject.extract_text", no_extract)
    with pytest.raises(IngestError) as err:
        ingest.ingest_pdf(BILLS / "hb1389-2026-er.pdf")
    assert err.value.code == "too_many_pages"


def test_a_truncated_pdf_is_refused_with_code_unreadable() -> None:
    with pytest.raises(IngestError) as err:
        ingest.ingest_pdf(BILLS / "broken.pdf")
    assert err.value.code == "unreadable"


@pytest.mark.skipif(not HAVE_OCR, reason="pdftoppm or tesseract is not installed")
def test_a_scanned_pdf_falls_back_to_ocr_when_both_tools_are_installed() -> None:
    result = ingest.ingest_pdf(BILLS / "scanned-page.pdf")
    assert "ENROLLED" in result.text


@pytest.mark.skipif(not HAVE_OCR, reason="pdftoppm or tesseract is not installed")
def test_a_scanned_pdf_ocrs_when_the_temp_folder_is_the_tmp_symlink(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # On macOS /tmp links to /private/tmp, and Leptonica in tesseract refuses a /tmp
    # path: with TMPDIR unset (launchd, cron, env -i), Python falls back to /tmp.
    monkeypatch.setenv("TMPDIR", "/tmp")  # noqa: S108 - the /tmp case under test
    monkeypatch.setattr(tempfile, "tempdir", None)
    result = ingest.ingest_pdf(BILLS / "scanned-page.pdf")
    assert "ENROLLED" in result.text


def test_ocr_hands_the_tools_resolved_page_paths_without_symlinks(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "link"
    link.symlink_to(real, target_is_directory=True)
    monkeypatch.setattr(tempfile, "tempdir", str(link))
    calls = fake_tools(monkeypatch)
    pdf.ocr_pdf(blank_pdf(tmp_path / "scan.pdf", 1))
    paths = [c[-1] for c in calls if c[0].endswith("pdftoppm")]
    paths += [c[1] for c in calls if c[0].endswith("tesseract")]
    assert len(paths) == 2
    assert all(Path(p).resolve() == Path(p) for p in paths)
    assert all(str(p).startswith(str(real.resolve())) for p in paths)


def test_a_scanned_pdf_without_ocr_tools_is_refused_with_code_ocr_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(pdf.shutil, "which", lambda name: None)
    with pytest.raises(IngestError) as err:
        ingest.ingest_pdf(BILLS / "scanned-page.pdf")
    assert err.value.code == "ocr_unavailable"


def test_ocr_calls_pdftoppm_once_per_page_with_list_args_and_a_timeout(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    calls = fake_tools(monkeypatch)
    text = pdf.ocr_pdf(blank_pdf(tmp_path / "scan.pdf", 2))
    renders = [c for c in calls if c[0] == "/opt/tools/pdftoppm"]
    assert [(c[c.index("-f") + 1], c[c.index("-l") + 1]) for c in renders] == [
        ("1", "1"),
        ("2", "2"),
    ]
    assert all(c[c.index("-r") + 1] == str(pdf.OCR_DPI) for c in renders)
    assert text.count("OCR words.") == 2


def test_ocr_stops_at_the_ocr_page_cap_and_refuses_with_code_too_many_pages(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    calls = fake_tools(monkeypatch)
    monkeypatch.setattr(pdf, "OCR_MAX_PAGES", 1)
    with pytest.raises(IngestError) as err:
        pdf.ocr_pdf(blank_pdf(tmp_path / "scan.pdf", 2))
    assert err.value.code == "too_many_pages"
    assert calls == []


def test_ocr_stops_when_the_total_time_budget_is_spent(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    calls = fake_tools(monkeypatch)
    ticks = iter(range(0, 1000, 6))
    monkeypatch.setattr(pdf, "OCR_BUDGET_S", 10)
    monkeypatch.setattr(pdf, "_clock", lambda: float(next(ticks)))
    with pytest.raises(IngestError) as err:
        pdf.ocr_pdf(blank_pdf(tmp_path / "scan.pdf", 2))
    assert err.value.code == "unreadable"
    assert len([c for c in calls if c[0].endswith("pdftoppm")]) == 1


def test_a_pdf_bill_that_amends_law_warns_struck_text_undetectable() -> None:
    result = ingest.ingest_pdf(BILLS / "hb1389-2026-er.pdf")
    assert "struck_text_undetectable" in result.warnings


def test_a_pdf_path_with_spaces_and_shell_characters_is_passed_as_one_argument(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    calls = fake_tools(monkeypatch)
    path = blank_pdf(tmp_path / "my bill; rm -rf $HOME.pdf", 1)
    pdf.ocr_pdf(path)
    assert str(path) in calls[0]


def test_every_name_the_compiler_package_exports_can_be_imported() -> None:
    import importlib

    import b2p.compiler

    for name in b2p.compiler.__all__:
        importlib.import_module(f"b2p.compiler.{name}")
