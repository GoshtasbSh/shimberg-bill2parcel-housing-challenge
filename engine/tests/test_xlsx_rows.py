# These tests check b2p.xlsx_rows, the capped reader of one xlsx worksheet.
# Session 03 made them; each workbook is built in tmp_path at run time.
import io
from pathlib import Path

import openpyxl  # type: ignore[import-untyped]
import pytest
from b2p.xlsx_rows import read_rows
from synth_xlsx import with_dimension, with_far_cells, with_row_below


def _book(rows: int = 3) -> bytes:
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = "Data"
    sheet.append(["name", "value"])
    for n in range(rows):
        sheet.append([f"row {n}", n])
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def _read(tmp_path: Path, xlsx: bytes, rows: int = 10, cols: int = 5) -> list:
    path = tmp_path / "book.xlsx"
    path.write_bytes(xlsx)
    return read_rows(path, "Data", rows, cols)


def test_reader_returns_the_rows_of_the_named_sheet(tmp_path: Path) -> None:
    assert _read(tmp_path, _book(1), cols=2) == [("name", "value"), ("row 0", 0)]


def test_reader_cuts_every_row_to_the_column_cap_when_a_cell_sits_far_right(
    tmp_path: Path,
) -> None:
    rows = _read(tmp_path, with_far_cells(_book()), cols=5)
    assert {len(r) for r in rows} == {5}


def test_reader_refuses_a_sheet_stated_wider_than_the_column_cap(
    tmp_path: Path,
) -> None:
    with pytest.raises(ValueError, match="16384 columns"):
        _read(tmp_path, with_dimension(_book(), "A1:XFD4"))


def test_reader_refuses_a_sheet_with_data_below_the_row_cap(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="more than 10 rows"):
        _read(tmp_path, with_row_below(_book(), 15))


def test_reader_ignores_blank_rows_below_the_row_cap(tmp_path: Path) -> None:
    rows = _read(tmp_path, with_row_below(_book(), 15, text=""))
    assert len([r for r in rows if any(v not in (None, "") for v in r)]) == 4


def test_reader_refuses_blank_rows_past_twice_the_row_cap(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="more than 20 rows, blank or not"):
        _read(tmp_path, with_row_below(_book(), 500, text=""))


def test_reader_reads_a_sheet_whose_last_blank_row_is_at_twice_the_row_cap(
    tmp_path: Path,
) -> None:
    rows = _read(tmp_path, with_row_below(_book(), 20, text=""))
    assert len(rows) == 10


def test_reader_refuses_a_missing_sheet(tmp_path: Path) -> None:
    path = tmp_path / "book.xlsx"
    path.write_bytes(_book())
    with pytest.raises(ValueError, match="has no sheet 'Other'"):
        read_rows(path, "Other", 10, 5)
