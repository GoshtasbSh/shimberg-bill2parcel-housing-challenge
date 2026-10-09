# These tests check that a PDF stream listing many filters is refused before pypdf
# decodes it, and that every decode is checked against the reading deadline: in
# b2p.pdf_decode, in b2p.pdf_forms.page_cost and in both PDF readers. Session 03 made
# them after a review read a 277 KB file with one form of 3,000 /FlateDecode stages
# for 13.2 s and passed it. They count decodes; nothing is timed. The decoded-byte
# tests were added after a review filled 2 GB from a 1.7 MB file of object streams.
import contextlib
import importlib.util
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType
from typing import Any

import pypdf
import pypdf.filters
import pytest
from b2p import pdf_decode
from b2p.pdf_decode import (
    MAX_DECODED,
    MAX_FILTERS,
    TooManyFilters,
    TooMuchDecoded,
    TooSlow,
    check_stream,
    guarded_decoding,
)
from b2p.pdf_forms import page_cost
from pypdf.generic import ArrayObject, DictionaryObject, NameObject, StreamObject
from synth import REAL_LAYERS
from synth_pdf import chained_pdf, dense_form_pdf, object_stream_pdf

STAGES = 1_000
WHERE = ["contents", "form", "font", "xref"]


def _load(layer: str, script: str) -> ModuleType:
    path = REAL_LAYERS / layer / script
    spec = importlib.util.spec_from_file_location(f"syn_chain_{path.stem}", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


FHFC = _load("income-limits-fhfc", "fetch.py")
TACD = _load("millage-dor", "pdf_text.py")
READERS = [(FHFC, FHFC.page_texts), (TACD, TACD.pages_of)]


@pytest.fixture
def decodes(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[int]]:
    """Record the filter count of every stream pypdf decodes."""
    seen: list[int] = []
    original = pypdf.filters.decode_stream_data

    def spy(stream: Any) -> bytes:
        found = stream.get("/Filter")
        found = found.get_object() if hasattr(found, "get_object") else found
        seen.append(len(found) if isinstance(found, list) else int(found is not None))
        return original(stream)

    monkeypatch.setattr(pypdf.filters, "decode_stream_data", spy)
    yield seen


def _filters(*names: str) -> DictionaryObject:
    chain = ArrayObject(NameObject(n) for n in names)
    return DictionaryObject({NameObject("/Filter"): chain})


def test_check_stream_accepts_the_filter_shapes_the_real_files_use() -> None:
    single = DictionaryObject({NameObject("/Filter"): NameObject("/FlateDecode")})
    for stream in (DictionaryObject(), single, _filters("/FlateDecode")):
        check_stream(stream, None)
    check_stream(_filters("/FlateDecode", "/DCTDecode"), None)  # DeSoto's image


def test_check_stream_refuses_a_stream_with_more_filters_than_the_cap() -> None:
    check_stream(_filters(*["/FlateDecode"] * MAX_FILTERS), None)
    with pytest.raises(TooManyFilters, match=f"more than {MAX_FILTERS} filters"):
        check_stream(_filters(*["/FlateDecode"] * (MAX_FILTERS + 1)), None)


def _by_ref(count: int) -> StreamObject:
    """Return a stream whose /Filter is a reference to an array of count filters."""
    chain = ArrayObject([NameObject("/FlateDecode")] * count)
    stream = StreamObject()
    stream[NameObject("/Filter")] = pypdf.PdfWriter()._add_object(chain)
    return stream


def test_check_stream_follows_a_filter_given_by_reference() -> None:
    check_stream(_by_ref(MAX_FILTERS), None)
    with pytest.raises(TooManyFilters, match=f"more than {MAX_FILTERS} filters"):
        check_stream(_by_ref(MAX_FILTERS + 1), None)
    with pytest.raises(TooManyFilters):
        check_stream(_by_ref(STAGES), None)


def test_check_stream_refuses_once_the_deadline_has_passed() -> None:
    with pytest.raises(TooSlow):
        check_stream(DictionaryObject(), 0.0)


@pytest.mark.parametrize("where", ["contents", "form", "font"])
def test_page_cost_refuses_a_long_filter_chain_before_decoding_it(
    tmp_path: Path, decodes: list[int], where: str
) -> None:
    pdf = tmp_path / "chain.pdf"
    pdf.write_bytes(chained_pdf(STAGES, where))
    page = pypdf.PdfReader(pdf).pages[0]
    with pytest.raises(TooManyFilters):
        page_cost(page, 10**12, 10, 10)
    assert STAGES not in decodes


def test_page_cost_checks_the_deadline_before_it_decodes_any_stream(
    tmp_path: Path, decodes: list[int]
) -> None:
    pdf = tmp_path / "dense.pdf"
    pdf.write_bytes(dense_form_pdf(10))  # one compressed form, one page content
    page = pypdf.PdfReader(pdf).pages[0]
    with pytest.raises(TooSlow):
        page_cost(page, 10**12, 10, 10, deadline=0.0)
    assert decodes == []


@pytest.mark.parametrize("where", WHERE)
def test_guarded_decoding_refuses_a_long_chain_in_any_stream_pypdf_decodes(
    tmp_path: Path, decodes: list[int], where: str
) -> None:
    pdf = tmp_path / "chain.pdf"
    pdf.write_bytes(chained_pdf(STAGES, where))
    with pytest.raises(TooManyFilters), guarded_decoding(None):
        page = pypdf.PdfReader(pdf).pages[0]  # the xref stream is decoded here
        found = page["/Resources"]
        for ref in (
            page["/Contents"],
            found["/XObject"]["/X0"],
            found["/Font"]["/F0"]["/ToUnicode"],
        ):
            ref.get_object().get_data()
    assert STAGES not in decodes


def test_guarded_decoding_puts_pypdfs_own_decoder_back_when_it_ends() -> None:
    original = pypdf.filters.decode_stream_data
    with pytest.raises(TooSlow), guarded_decoding(0.0):
        assert pypdf.filters.decode_stream_data is not original
        raise TooSlow("late")
    assert pypdf.filters.decode_stream_data is original


def test_a_refusal_pypdf_swallows_still_stops_every_later_decode_and_the_read(
    tmp_path: Path, decodes: list[int]
) -> None:
    chained, plain = tmp_path / "chain.pdf", tmp_path / "plain.pdf"
    chained.write_bytes(chained_pdf(STAGES, "contents"))
    plain.write_bytes(dense_form_pdf(10))
    with pytest.raises(TooManyFilters), guarded_decoding(None):
        with contextlib.suppress(ValueError):  # as pypdf does around a broken form
            pypdf.PdfReader(chained).pages[0].get_contents()
        form = pypdf.PdfReader(plain).pages[0]["/Resources"]["/XObject"]["/X0"]
        with pytest.raises(TooManyFilters):
            form.get_object().get_data()  # one /FlateDecode, refused all the same
    assert decodes == []


@pytest.mark.parametrize("where", WHERE)
@pytest.mark.parametrize(("module", "read"), READERS)
def test_both_readers_refuse_a_stream_with_a_long_filter_chain(
    tmp_path: Path, decodes: list[int], module: ModuleType, read: Any, where: str
) -> None:
    pdf = tmp_path / "chain.pdf"
    pdf.write_bytes(chained_pdf(STAGES, where))
    refused = f"^chain.pdf has a stream with more than {MAX_FILTERS} filters"
    with pytest.raises(ValueError, match=refused):
        read(pdf)
    assert STAGES not in decodes


@pytest.mark.parametrize("where", ["contents", "form", "font"])
@pytest.mark.parametrize(("module", "read"), READERS)
def test_both_readers_refuse_a_long_filter_chain_given_by_reference(
    tmp_path: Path, decodes: list[int], module: ModuleType, read: Any, where: str
) -> None:
    pdf = tmp_path / "chain.pdf"
    pdf.write_bytes(chained_pdf(STAGES, where, by_ref=True))
    refused = f"^chain.pdf has a stream with more than {MAX_FILTERS} filters"
    with pytest.raises(ValueError, match=refused):
        read(pdf)
    assert STAGES not in decodes


@pytest.mark.parametrize(("module", "read"), READERS)
def test_both_readers_decode_nothing_once_their_deadline_has_passed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    decodes: list[int],
    module: ModuleType,
    read: Any,
) -> None:
    monkeypatch.setattr(module, "MAX_SECONDS", -1.0)
    pdf = tmp_path / "dense.pdf"
    pdf.write_bytes(dense_form_pdf(10))
    with pytest.raises(ValueError, match="reading took longer than -1.0 seconds"):
        read(pdf)
    assert decodes == []


def _read_fonts(pdf: Path) -> None:
    """Resolve every font the first page names, as page_cost does."""
    fonts = pypdf.PdfReader(pdf).pages[0]["/Resources"]["/Font"]
    for name in fonts:
        fonts[name].get_object()


def test_guarded_decoding_refuses_once_the_file_decodes_more_than_the_byte_cap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(pdf_decode, "MAX_DECODED", 100_000)
    pdf = tmp_path / "objstm.pdf"
    pdf.write_bytes(object_stream_pdf(3, 40_000))  # 120,000 bytes in all
    refused = "decodes more than 100000 stream bytes"
    with pytest.raises(TooMuchDecoded, match=refused), guarded_decoding(None):
        _read_fonts(pdf)


def test_guarded_decoding_reads_object_streams_within_the_byte_cap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(pdf_decode, "MAX_DECODED", 100_000)
    pdf = tmp_path / "objstm.pdf"
    pdf.write_bytes(object_stream_pdf(2, 40_000))  # 80,000 bytes in all
    with guarded_decoding(None):
        _read_fonts(pdf)


def test_guarded_decoding_stops_one_stream_larger_than_the_cap_inside_its_decode(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(pdf_decode, "MAX_DECODED", 10_000)
    pdf = tmp_path / "objstm.pdf"
    pdf.write_bytes(object_stream_pdf(1, 1_000_000))
    refused = "past the 10000 byte decode limit"
    with pytest.raises(TooMuchDecoded, match=refused), guarded_decoding(None):
        _read_fonts(pdf)


def test_guarded_decoding_lowers_pypdfs_output_limits_and_puts_them_back() -> None:
    names = [
        "zlib_maximum_output_length",
        "lzw_maximum_output_length",
        "run_length_maximum_output_length",
        "array_based_stream_maximum_output_length",
    ]
    before = [getattr(pypdf.get_configuration(), n) for n in names]
    with guarded_decoding(None):
        inside = [getattr(pypdf.get_configuration(), n) for n in names]
    assert inside == [MAX_DECODED] * 4
    assert [getattr(pypdf.get_configuration(), n) for n in names] == before


@pytest.mark.parametrize(("module", "read"), READERS)
def test_both_readers_refuse_a_small_pdf_whose_object_streams_decode_past_the_cap(
    tmp_path: Path, module: ModuleType, read: Any
) -> None:
    pdf = tmp_path / "objstm.pdf"
    pdf.write_bytes(object_stream_pdf(3, MAX_DECODED // 2))
    assert pdf.stat().st_size < 200_000
    refused = f"^objstm.pdf decodes more than {MAX_DECODED} stream bytes"
    with pytest.raises(ValueError, match=refused):
        read(pdf)
