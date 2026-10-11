# These tests check that the compiler PDF reader keeps its 60 s budget and its page
# content cap when a page draws forms that draw other forms (nested form XObjects).
# The Session 07 recheck made them for finding SEC-1; every PDF is synthetic.
import io
import time

import pytest
from b2p.compiler import pdf
from b2p.compiler.ingest import IngestError
from synth_pdf import _file, dense_form_pdf


def _stream(head: bytes, data: bytes) -> bytes:
    return b"<< %s /Length %d >>\nstream\n%s\nendstream" % (head, len(data), data)


def nested_forms_pdf(fan: int, ops: int) -> bytes:
    """Return a one-page PDF: the page draws X0 once, X0 draws the leaf fan times.

    The leaf form shows ops short strings, so the bytes on disk stay small while
    the text pypdf has to read is fan times the leaf.
    """
    form = b"/Type /XObject /Subtype /Form /BBox [0 0 612 792] /Resources "
    font = b"/Font << /F 3 0 R >>"
    leaf = b"BT /F 12 Tf " + b"(abcdefgh) Tj " * ops + b" ET"
    calls = b"q /X Do Q\n" * fan
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [4 0 R] /Count 1 >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 5 0 R "
        b"/Resources << " + font + b" /XObject << /X0 6 0 R >> >> >>",
        _stream(b"", b"BT /F 12 Tf 72 720 Td (Section 1. A bill page.) Tj ET\n/X0 Do"),
        _stream(form + b"<< " + font + b" /XObject << /X 7 0 R >> >>", calls),
        _stream(form + b"<< " + font + b" >>", leaf),
    ]
    return _file(objects)


def _code(data: bytes) -> str:
    with pytest.raises(IngestError) as err:
        pdf.pdf_bill_text(data, "nested.pdf")
    return err.value.code


def test_a_form_drawn_many_times_inside_a_form_stops_at_the_budget(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ticks = iter(range(10**9))
    monkeypatch.setattr(pdf, "_clock", lambda: float(next(ticks)))
    monkeypatch.setattr(pdf, "PDF_BUDGET_S", 500)
    assert _code(nested_forms_pdf(fan=20, ops=100)) == "unreadable"


def test_nested_forms_are_refused_close_to_the_wall_clock_budget(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(pdf, "PDF_BUDGET_S", 1)
    data = nested_forms_pdf(fan=10, ops=30_000)  # about 5 s to read in full
    start = time.monotonic()
    assert _code(data) == "unreadable"
    assert time.monotonic() - start < 3.0


def test_a_form_nested_in_a_form_counts_toward_the_page_content_cap(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(pdf, "PDF_MAX_PAGE_CONTENT", 4000)
    assert _code(nested_forms_pdf(fan=1, ops=1000)) == "too_large"


def test_a_page_drawing_a_small_nested_form_still_reads_its_text() -> None:
    text = pdf.pdf_bill_text(nested_forms_pdf(fan=2, ops=3), "nested.pdf")
    assert "Section 1. A bill page." in text
    assert text.count("abcdefgh") == 6


def test_nested_form_sizes_are_walked_once_per_form_even_in_a_cycle() -> None:
    # X0 holds "/X1 Do" (6 bytes); X1 holds 10 moveto ops (60 bytes) and lists X0.
    reader = pdf.PdfReader(io.BytesIO(dense_form_pdf(10, nested=True)))
    assert pdf._forms_size(reader.pages[0], 10**9, pdf._clock()) == 66
