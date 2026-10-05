# These tests check that the millage-dor PDF reader keeps its time cap while it reads
# font glyph widths. Session 03 made them after a review: a hostile Type0 font /W
# array could expand to millions of widths before the first time check. Every PDF
# here is synthetic and built by hand in memory or under tmp_path.
import importlib.util
import time
from pathlib import Path
from types import ModuleType

import pytest
from pypdf.generic import (
    ArrayObject,
    DictionaryObject,
    FloatObject,
    NameObject,
    NumberObject,
)
from synth import REAL_LAYERS


def reader() -> ModuleType:
    """Load layers/millage-dor/pdf_text.py so tests can reach its helpers."""
    path = REAL_LAYERS / "millage-dor" / "pdf_text.py"
    spec = importlib.util.spec_from_file_location("syn_millage_pdf_text", path)
    assert spec is not None and spec.loader is not None
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


def full_ranges(triples: int) -> str:
    """Return /W text of many triples that each give all 65,536 codes one width."""
    return " ".join(["0 65535 500"] * triples)


def type0(w_text: str) -> DictionaryObject:
    """Return an Identity-H Type0 font dictionary whose descendant has this /W."""
    items: list[object] = []
    inner: ArrayObject | None = None
    for word in w_text.replace("[", " [ ").replace("]", " ] ").split():
        if word == "[":
            inner = ArrayObject()
            items.append(inner)
        elif word == "]":
            inner = None
        else:
            (items if inner is None else inner).append(NumberObject(int(word)))
    desc = DictionaryObject({NameObject("/W"): ArrayObject(items)})
    return DictionaryObject(
        {
            NameObject("/Subtype"): NameObject("/Type0"),
            NameObject("/Encoding"): NameObject("/Identity-H"),
            NameObject("/DescendantFonts"): ArrayObject([desc]),
        }
    )


def type0_pairs(pairs: int) -> DictionaryObject:
    """Return a Type0 font whose /W holds pairs of 'code [width]', two items each."""
    items: list[object] = []
    for code in range(pairs):
        items += [NumberObject(code), ArrayObject([FloatObject(500)])]
    desc = DictionaryObject({NameObject("/W"): ArrayObject(items)})
    return DictionaryObject(
        {
            NameObject("/Subtype"): NameObject("/Type0"),
            NameObject("/Encoding"): NameObject("/Identity-H"),
            NameObject("/DescendantFonts"): ArrayObject([desc]),
        }
    )


def pdf_with_font(w_text: str, pages: int = 1) -> bytes:
    """Return a PDF of pages that share one Type0 font (object 4) and one text line."""
    stream = b"BT /F2 10 Tf 72 500 Td (2025 FINAL TAX ROLL) Tj ET"
    kids = " ".join(f"{6 + n} 0 R" for n in range(pages)).encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [%s] /Count %d >>" % (kids, pages),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Type /Font /Subtype /Type0 /BaseFont /Syn /Encoding /Identity-H"
        b" /DescendantFonts [5 0 R] >>",
        b"<< /Type /Font /Subtype /CIDFontType2 /BaseFont /Syn /W [%s] >>"
        % w_text.encode(),
    ]
    content = 6 + pages
    for _ in range(pages):
        objects.append(
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 792 612] /Contents %d 0 R"
            b" /Resources << /Font << /F1 4 0 R /F2 3 0 R >> >> >>" % content
        )
    objects.append(
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream"
    )
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for n, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % n + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\n" % (len(objects) + 1)
    return bytes(out + b"startxref\n%d\n%%%%EOF\n" % xref)


def test_a_type0_font_whose_width_ranges_add_up_past_the_cap_is_refused_quickly() -> (
    None
):
    pdf_text = reader()
    started = time.perf_counter()
    with pytest.raises(ValueError, match="more than 100000 glyph widths"):
        pdf_text._widths(type0(full_ranges(4000)), time.monotonic() + 30)
    assert time.perf_counter() - started < 1.0


def test_a_type0_font_with_more_w_items_than_the_cap_is_refused() -> None:
    pdf_text = reader()
    with pytest.raises(ValueError, match="more than 20000 /W items"):
        pdf_text._widths(type0_pairs(10_001), time.monotonic() + 30)


def test_a_simple_font_with_more_widths_than_the_cap_is_refused() -> None:
    pdf_text = reader()
    font = DictionaryObject(
        {
            NameObject("/Subtype"): NameObject("/TrueType"),
            NameObject("/Widths"): ArrayObject([NumberObject(500)] * 100_001),
        }
    )
    with pytest.raises(ValueError, match="more than 100000 glyph widths"):
        pdf_text._widths(font, time.monotonic() + 30)


def test_a_type0_font_within_the_caps_keeps_its_widths() -> None:
    pdf_text = reader()
    widths, default, step = pdf_text._widths(
        type0("10 [400 600] 20 22 700"), time.monotonic() + 30
    )
    assert widths == {10: 400.0, 11: 600.0, 20: 700.0, 21: 700.0, 22: 700.0}
    assert (default, step) == (1000.0, 2)


def test_width_reading_stops_once_the_reading_deadline_has_passed() -> None:
    pdf_text = reader()
    with pytest.raises(ValueError, match="longer than"):
        pdf_text._widths(type0("0 10 500"), time.monotonic() - 1)


def test_a_pdf_with_a_hostile_type0_font_is_refused_within_two_seconds(
    tmp_path: Path,
) -> None:
    pdf_text = reader()
    path = tmp_path / "hostile.pdf"
    path.write_bytes(pdf_with_font(full_ranges(4000)))
    started = time.perf_counter()
    with pytest.raises(ValueError, match="hostile.pdf is not a readable PDF"):
        pdf_text.pages_of(path)
    assert time.perf_counter() - started < 2.0


def test_a_pdf_past_the_time_cap_while_reading_widths_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pdf_text = reader()
    monkeypatch.setattr(pdf_text, "MAX_SECONDS", -1.0)
    path = tmp_path / "late.pdf"
    path.write_bytes(pdf_with_font("0 10 500"))
    with pytest.raises(ValueError, match="longer than"):
        pdf_text.pages_of(path)


def test_a_font_shared_by_every_page_has_its_widths_read_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pdf_text = reader()
    calls: list[object] = []
    original = pdf_text._widths

    def counted(font: object, deadline: float) -> object:
        calls.append(font)
        return original(font, deadline)

    monkeypatch.setattr(pdf_text, "_widths", counted)
    path = tmp_path / "shared.pdf"
    path.write_bytes(pdf_with_font("0 10 500", pages=5))
    assert len(pdf_text.pages_of(path)) == 5
    assert len(calls) == 2  # the shared Type0 font and the shared Type1 font
