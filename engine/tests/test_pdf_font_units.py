# These tests check that the income-limits-fhfc and millage-dor PDF readers charge the
# fonts a page names against their content cap before pypdf builds any font: each
# font's /ToUnicode bytes and the codes its bfrange lines expand to, once per font
# name. Session 03 made them after a review found 100 fonts sharing one large
# /ToUnicode stream ran 46 seconds in a 234 KB file.
import importlib.util
from pathlib import Path
from types import ModuleType
from typing import Any

import pypdf
import pytest
from b2p.pdf_forms import FONT_UNITS, font_units, page_cost
from pypdf.generic import ArrayObject, DictionaryObject, NameObject, NumberObject
from synth import REAL_LAYERS
from synth_pdf import char_map, shared_font_map_pdf


def _load(layer: str, script: str) -> ModuleType:
    path = REAL_LAYERS / layer / script
    spec = importlib.util.spec_from_file_location(f"syn_fonts_{path.stem}", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


FHFC = _load("income-limits-fhfc", "fetch.py")
TACD = _load("millage-dor", "pdf_text.py")
READERS = [(FHFC, FHFC.page_texts), (TACD, TACD.pages_of)]
WIDE_RANGE = (
    b"begincmap\n1 begincodespacerange\n<0000> <FFFF>\nendcodespacerange\n"
    b"1 beginbfrange\n<0000> <FFFF> <0041>\nendbfrange\nendcmap\n"
)


@pytest.fixture
def built(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """Count the character maps pypdf builds while a test runs."""
    calls: list[int] = []
    real = pypdf._cmap.prepare_cm

    def spy(font: Any) -> bytes:
        calls.append(1)
        return real(font)

    monkeypatch.setattr(pypdf._cmap, "prepare_cm", spy)
    return calls


def _write(tmp_path: Path, fonts: int, cmap: bytes, in_form: bool = False) -> Path:
    path = tmp_path / "fonts.pdf"
    path.write_bytes(shared_font_map_pdf(fonts, cmap, in_form))
    return path


@pytest.mark.parametrize(("module", "read"), READERS)
def test_many_fonts_sharing_one_large_char_map_are_refused_before_pypdf_builds_one(
    tmp_path: Path, built: list[int], module: ModuleType, read: Any
) -> None:
    pdf = _write(tmp_path, 100, char_map(5_000))  # 100 x 70,000 bytes, 7.1 MB
    assert pdf.stat().st_size < 50_000
    with pytest.raises(
        ValueError, match=f"^fonts.pdf has more than {module.MAX_CONTENT}"
    ):
        read(pdf)
    assert built == []


@pytest.mark.parametrize(("module", "read"), READERS)
def test_fonts_listed_inside_a_form_are_charged_too(
    tmp_path: Path, built: list[int], module: ModuleType, read: Any
) -> None:
    pdf = _write(tmp_path, 100, char_map(5_000), in_form=True)
    with pytest.raises(
        ValueError, match=f"^fonts.pdf has more than {module.MAX_CONTENT}"
    ):
        read(pdf)
    assert built == []


@pytest.mark.parametrize(("module", "read"), READERS)
def test_a_tiny_bfrange_is_charged_by_the_codes_it_expands_to(
    tmp_path: Path, built: list[int], module: ModuleType, read: Any
) -> None:
    pdf = _write(tmp_path, 100, WIDE_RANGE)  # 100 x 65,536 codes from 100 bytes
    with pytest.raises(
        ValueError, match=f"^fonts.pdf has more than {module.MAX_CONTENT}"
    ):
        read(pdf)
    assert built == []


@pytest.mark.parametrize(("module", "read"), READERS)
def test_a_page_naming_more_fonts_than_the_cap_is_refused(
    tmp_path: Path,
    built: list[int],
    monkeypatch: pytest.MonkeyPatch,
    module: ModuleType,
    read: Any,
) -> None:
    monkeypatch.setattr(module, "MAX_PAGE_FONTS", 5)
    with pytest.raises(ValueError, match="^fonts.pdf names more than 5 fonts"):
        read(_write(tmp_path, 6, char_map(10)))
    assert built == []


def test_the_limits_reader_reads_fonts_under_the_caps(tmp_path: Path) -> None:
    assert FHFC.page_texts(_write(tmp_path, 3, char_map(30))) == ["A"]


def test_the_tacd_reader_reads_fonts_under_the_caps(tmp_path: Path) -> None:
    assert TACD.pages_of(_write(tmp_path, 3, char_map(30)))[0][0] == "A"


def test_font_units_counts_the_glyph_widths_a_type0_range_expands_to() -> None:
    w = [NumberObject(n) for n in (0, 9, 500)] + [NumberObject(20)]
    w.append(ArrayObject([NumberObject(600)] * 4))
    descendant = DictionaryObject({NameObject("/W"): ArrayObject(w)})
    font = DictionaryObject(
        {
            NameObject("/Subtype"): NameObject("/Type0"),
            NameObject("/DescendantFonts"): ArrayObject([descendant]),
        }
    )
    # 1 descendant, 5 /W elements, then 10 widths from the range and 4 from the list
    assert font_units(font, {}, 1_000) == FONT_UNITS + 1 + 5 + 10 + 4


def test_the_page_font_caps_sit_far_above_the_real_files() -> None:
    # Measured 2026-10-05: at most 7 font names on one page of the 2026 FHFC file and
    # 6 on one page of the 58 2025 TACD PDFs.
    assert FHFC.MAX_PAGE_FONTS >= 10 * 7
    assert TACD.MAX_PAGE_FONTS >= 10 * 6


def test_page_cost_counts_bfrange_codes_with_hex_and_array_targets(
    tmp_path: Path,
) -> None:
    cmap = (
        b"beginbfrange <00> <05> [<41> <42>] <10> <11> <43> endbfrange "
        b"beginbfrange <20> <20> <44>"  # left open: pypdf reads it to the end
    )
    page = pypdf.PdfReader(_write(tmp_path, 1, cmap)).pages[0]
    content = len(b"BT /F0 12 Tf 10 10 Td (A) Tj ET\n")
    expected = content + FONT_UNITS + len(cmap) + 6 + 2 + 1
    assert page_cost(page, 10_000_000, 10, 10) == expected
