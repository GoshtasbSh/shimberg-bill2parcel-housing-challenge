"""These tests plant hostile PDFs at the OIR premiums reader (layers/oir-premiums)
and check it is bounded like the other layer readers: a %PDF- check, a page cap, a
content and font charge, a form-call cap, a text cap and a per-operator deadline, all
through b2p.pdf_forms.capped_page_texts. Session V32 made them (F1); no download."""

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from b2p import pdf_forms
from b2p.registry import fetch_function
from synth import REAL_LAYERS
from synth_fhfc import shared_stream_pdf
from synth_pdf import form_calls_pdf, one_font_pdf, shared_xobjects_pdf

HELVETICA = b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"


@pytest.fixture(scope="module")
def oir() -> SimpleNamespace:
    return SimpleNamespace(**fetch_function("oir-premiums", REAL_LAYERS).__globals__)


def _read(oir: SimpleNamespace, tmp_path: Path, body: bytes) -> list[str]:
    pdf = tmp_path / "oir.pdf"
    pdf.write_bytes(body)
    out: list[str] = oir.read_pdf(pdf)
    return out


def test_the_oir_caps_are_the_fhfc_caps(oir: SimpleNamespace) -> None:
    """Lead decision V32 Q3: pages 100, content 5M, form calls 1000; 120 s kept."""
    assert (oir.MAX_PAGES, oir.MAX_CONTENT, oir.MAX_FORM_CALLS) == (
        100,
        5_000_000,
        1_000,
    )
    assert oir.PDF_SECONDS == 120.0


def test_a_small_good_pdf_is_read(oir: SimpleNamespace, tmp_path: Path) -> None:
    pages = _read(oir, tmp_path, form_calls_pdf(3, 5))
    assert pages == ["AAAAA\nAAAAA\nAAAAA"] or "AAAAA" in pages[0]


def test_a_file_that_is_no_pdf_is_refused(oir: SimpleNamespace, tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="not a PDF"):
        _read(oir, tmp_path, b"<html>a login page</html>")


def test_a_pdf_of_too_many_pages_is_refused(
    oir: SimpleNamespace, tmp_path: Path
) -> None:
    with pytest.raises(ValueError, match="more than 100 pages"):
        _read(oir, tmp_path, shared_stream_pdf(101, b"BT ET"))


def test_one_form_drawn_too_often_is_refused(
    oir: SimpleNamespace, tmp_path: Path
) -> None:
    with pytest.raises(ValueError, match="draws forms more than 1000 times"):
        _read(oir, tmp_path, form_calls_pdf(5_000, 1))


def test_a_small_pdf_whose_pages_share_one_huge_stream_is_refused(
    oir: SimpleNamespace, tmp_path: Path
) -> None:
    """60 pages sharing one 200 KB stream: 12 MB of content from a tiny file."""
    with pytest.raises(ValueError, match="content bytes"):
        _read(oir, tmp_path, shared_stream_pdf(60, b"0 0 m\n" * 35_000))


def test_many_forms_sharing_one_long_xobject_dictionary_are_refused(
    oir: SimpleNamespace, tmp_path: Path
) -> None:
    with pytest.raises(ValueError, match="content bytes"):
        _read(oir, tmp_path, shared_xobjects_pdf(20_000, 300))


def test_a_page_naming_too_many_fonts_is_refused(
    oir: SimpleNamespace, tmp_path: Path
) -> None:
    with pytest.raises(ValueError, match="fonts"):
        _read(oir, tmp_path, one_font_pdf(5_000, HELVETICA, b"<< >>"))


def test_the_deadline_is_checked_per_operator(
    oir: SimpleNamespace, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A clock that passes the deadline once text reading starts stops the read at
    the next operator, not after the page."""
    calls: list[Any] = []
    ticks = iter([0.0] * 20 + [1e9] * 10_000)

    def clock() -> float:
        calls.append(1)
        return next(ticks)

    monkeypatch.setattr(pdf_forms, "time", SimpleNamespace(monotonic=clock))
    with pytest.raises(ValueError, match="longer than 120.0 seconds"):
        _read(oir, tmp_path, form_calls_pdf(900, 1))
