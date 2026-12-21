# These tests check that the PDF readers charge the arrays pypdf walks each time it
# builds a font (a /Encoding /Differences array, a Type3 /CharProcs dictionary and a
# Type0 /W array) once per font name, before pypdf builds any font, and that the
# income-limits-fhfc reader checks its deadline between pages. Session 03 made them
# after a review ran 200 names sharing one long /Differences array for 36 seconds.
import importlib
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import pypdf
import pytest
from b2p import pdf_forms
from b2p.pdf_forms import FONT_UNITS, PYPDF_ENTRY_LIMIT, font_units
from pypdf.generic import ArrayObject, DictionaryObject, NameObject, NumberObject
from synth_pdf import one_font_pdf
from synth_script import load_script

FHFC = load_script("income-limits-fhfc", "fetch.py")
TACD = load_script("millage-dor", "pdf_text.py")
READERS = [(FHFC, FHFC.page_texts), (TACD, TACD.pages_of)]
HELVETICA = b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"


@pytest.fixture
def built(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """Count the fonts pypdf builds while a test runs."""
    calls: list[int] = []
    # pypdf 6.21 moved its font class from pypdf._font to pypdf.generic._font.
    fonts = getattr(pypdf, "_font", None) or importlib.import_module(
        "pypdf.generic._font"
    )
    real = fonts.Font.from_font_resource

    def spy(font: Any) -> Any:
        calls.append(1)
        return real(font)

    monkeypatch.setattr(fonts.Font, "from_font_resource", spy)
    return calls


def _differences(entries: int) -> bytes:
    return b"<< /Type /Encoding /Differences [0 %s] >>" % (b"/A " * entries)


def _type0_widths(triples: int) -> bytes:
    w = b" ".join(b"%d %d 500" % (n, n) for n in range(triples))
    return b"<< /Type /Font /Subtype /CIDFontType2 /BaseFont /X /W [%s] >>" % w


SHAPES = {
    "differences": (
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding 5 0 R >>",
        _differences(200_000),
    ),
    "type0 widths": (
        b"<< /Type /Font /Subtype /Type0 /BaseFont /X /Encoding /Identity-H "
        b"/DescendantFonts [5 0 R] >>",
        _type0_widths(100_000),
    ),
    "type3 char procs": (
        b"<< /Type /Font /Subtype /Type3 /FontBBox [0 0 1 1] "
        b"/FontMatrix [0.001 0 0 0.001 0 0] /CharProcs 5 0 R >>",
        b"<< %s >>" % b" ".join(b"/g%d 1" % n for n in range(100_000)),
    ),
}


@pytest.mark.parametrize("shape", sorted(SHAPES))
@pytest.mark.parametrize(("module", "read"), READERS)
def test_many_names_sharing_one_long_font_array_are_refused_before_pypdf_builds_one(
    tmp_path: Path, built: list[int], module: ModuleType, read: Any, shape: str
) -> None:
    pdf = tmp_path / "fonts.pdf"
    pdf.write_bytes(one_font_pdf(200, *SHAPES[shape], pages=2))  # empty content
    assert pdf.stat().st_size < module.MAX_CONTENT // 2
    # pypdf 6.21 refuses an array past its own element limit while it parses the
    # file, before the reader's budget is charged; either refusal builds no font.
    ours = f"has more than {module.MAX_CONTENT}"
    theirs = "is not a readable PDF: Reached maximum array element count"
    with pytest.raises(ValueError, match=f"^fonts.pdf ({ours}|{theirs})"):
        read(pdf)
    assert built == []


def _font(key: str, value: Any, subtype: str = "/Type1") -> DictionaryObject:
    return DictionaryObject(
        {NameObject("/Subtype"): NameObject(subtype), NameObject(key): value}
    )


def test_font_units_counts_each_differences_entry_and_each_char_proc() -> None:
    diff = ArrayObject([NumberObject(0)] + [NameObject("/A")] * 4)
    encoding = DictionaryObject({NameObject("/Differences"): diff})
    assert font_units(_font("/Encoding", encoding), {}, 1_000) == FONT_UNITS + 5
    procs = DictionaryObject({NameObject(f"/g{n}"): NumberObject(1) for n in range(3)})
    assert font_units(_font("/CharProcs", procs, "/Type3"), {}, 1_000) == (
        FONT_UNITS + 3
    )


class _Widths:
    """A /W array of length entries of (n, n, 500) triples that counts its reads."""

    def __init__(self, length: int) -> None:
        self.length, self.read = length, 0

    def __len__(self) -> int:
        return self.length

    def __iter__(self) -> Iterator[int]:
        for n in range(self.length):
            self.read += 1
            yield (n // 3) if n % 3 < 2 else 500


def test_a_huge_w_array_is_charged_by_its_length_but_read_only_up_to_the_cap() -> None:
    w = _Widths(30_000_000)
    descendant = DictionaryObject({NameObject("/W"): w})
    font = _font("/DescendantFonts", ArrayObject([descendant]), "/Type0")
    sizes: dict[Any, int] = {}
    assert font_units(font, sizes, 1_000) >= FONT_UNITS + 30_000_000
    assert w.read <= 3 * (PYPDF_ENTRY_LIMIT + 1) + 3
    font_units(font, sizes, 1_000)  # a second name for the same font
    assert w.read <= 3 * (PYPDF_ENTRY_LIMIT + 1) + 3


def test_the_limits_reader_checks_its_deadline_between_pages(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Pages with empty content never call the operator visitor, so only a check
    # between pages can stop them. The clock moves one second on every reading.
    ticks = iter(range(1_000))
    clock = SimpleNamespace(monotonic=lambda: next(ticks))
    monkeypatch.setattr(pdf_forms, "time", clock)  # V32: the shared reader's clock
    monkeypatch.setattr(FHFC, "MAX_SECONDS", 4.5)  # the 3 cost checks pass
    pdf = tmp_path / "pages.pdf"
    pdf.write_bytes(one_font_pdf(1, HELVETICA, b"<< >>", pages=3))
    with pytest.raises(ValueError, match="took longer than 4.5 seconds"):
        FHFC.page_texts(pdf)
