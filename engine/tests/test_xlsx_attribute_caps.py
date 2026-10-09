# These tests check that an xlsx is refused before openpyxl parses it when one element
# carries a flood of attributes, which expat turns into one Python dict per element,
# while the longest cell text Excel allows is still read.
# Session 03 made them after a review measured 1.2 GB for 4,250,000 attributes on a row.
import io
from pathlib import Path

import openpyxl  # type: ignore[import-untyped]
import pytest
from b2p import xlsx_rows, zip_guard
from b2p.xlsx_rows import read_rows
from synth_xlsx import encoded, in_sheet_data, with_member, with_part


def _book(text: str = "row 0") -> bytes:
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = "Data"
    sheet.append(["name", "value"])
    sheet.append([text, 0])
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def _write(tmp_path: Path, body: bytes) -> Path:
    path = tmp_path / "book.xlsx"
    path.write_bytes(body)
    return path


def test_read_rows_refuses_a_row_of_a_hundred_thousand_attributes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened: list[Path] = []
    monkeypatch.setattr(
        xlsx_rows.openpyxl, "load_workbook", lambda p, **_: opened.append(p)
    )
    attrs = b"".join(b' a%d=""' % i for i in range(100_000))
    path = _write(tmp_path, in_sheet_data(_book(), b'<row r="9"' + attrs + b"/>"))
    with pytest.raises(ValueError, match="bytes between two '<'"):
        read_rows(path, "Data", 100, 5)
    assert opened == []


def test_read_rows_refuses_a_utf16_sheet_whose_names_hold_the_less_than_byte(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened: list[Path] = []
    monkeypatch.setattr(
        xlsx_rows.openpyxl, "load_workbook", lambda p, **_: opened.append(p)
    )
    # U+013C is the bytes 3C 01 in UTF-16LE, so a byte scan for '<' finds one in
    # every attribute name and never sees the run grow.
    attrs = "".join(f' \u013c{i}=""' for i in range(40_000)).encode()
    book = in_sheet_data(_book(), b'<row r="9"' + attrs + b"/>")
    path = _write(tmp_path, encoded(book, "utf-16"))
    with pytest.raises(ValueError, match="UTF-8"):
        read_rows(path, "Data", 100, 5)
    assert opened == []


def test_read_rows_refuses_a_sheet_that_declares_an_encoding_other_than_utf8(
    tmp_path: Path,
) -> None:
    path = _write(tmp_path, encoded(_book(), "iso-8859-1"))
    with pytest.raises(ValueError, match="UTF-8"):
        read_rows(path, "Data", 100, 5)


def test_read_rows_reads_a_workbook_whose_printer_settings_begin_like_utf16_text(
    tmp_path: Path,
) -> None:
    # The real BEBR households_2025.xlsx printer settings begin 4E 00 50 00 (read
    # 2026-10-09); expat would take such bytes for UTF-16, but they are not XML.
    settings = b"N\x00P\x00I\x00" + bytes(200)
    book = with_member(_book(), "xl/printerSettings/printerSettings1.bin", settings)
    path = _write(tmp_path, book)
    assert read_rows(path, "Data", 5, 2)[1] == ("row 0", 0)


def test_read_rows_reads_a_cell_of_the_longest_text_excel_allows(
    tmp_path: Path,
) -> None:
    text = "&" * 32_767  # written as &amp;, 5 bytes per character
    path = _write(tmp_path, _book(text))
    assert read_rows(path, "Data", 5, 2)[1] == (text, 0)


def test_read_rows_refuses_a_styles_part_whose_many_small_tags_pass_the_attribute_cap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened: list[Path] = []
    monkeypatch.setattr(
        xlsx_rows.openpyxl, "load_workbook", lambda p, **_: opened.append(p)
    )
    attrs = b"".join(b' a%d=""' % i for i in range(2_500))  # about 20 KB a tag
    tags = b"<z" + attrs + b"/>"
    styles = with_part(
        _book(), "xl/styles.xml", b"</styleSheet>", tags * 200 + b"</styleSheet>"
    )
    with pytest.raises(ValueError, match="attributes"):
        read_rows(_write(tmp_path, styles), "Data", 100, 5)
    assert opened == []


def test_read_rows_refuses_a_cell_whose_elements_carry_more_than_the_item_cap(
    tmp_path: Path,
) -> None:
    attrs = b"".join(b' a%d=""' % i for i in range(101))
    cell = (
        b'<row r="9"><c r="A9" t="inlineStr"><is><t' + attrs + b">x</t></is></c></row>"
    )
    with pytest.raises(ValueError, match="attributes"):
        read_rows(_write(tmp_path, in_sheet_data(_book(), cell)), "Data", 100, 5)


def test_the_run_cap_is_two_hundred_fifty_six_kib() -> None:
    assert zip_guard.MAX_RUN_BYTES == 262_144


def test_read_rows_refuses_a_cell_whose_text_is_a_cdata_section(tmp_path: Path) -> None:
    # Expat hands each newline of CDATA to Python as its own piece, so a run of
    # '\n<' passes the run cap; real workbook parts hold no CDATA.
    text = b"<t><![CDATA[\n<\n<]]></t>"
    cell = b'<row r="9"><c r="A9" t="inlineStr"><is>' + text + b"</is></c></row>"
    with pytest.raises(ValueError, match="CDATA"):
        read_rows(_write(tmp_path, in_sheet_data(_book(), cell)), "Data", 100, 5)
