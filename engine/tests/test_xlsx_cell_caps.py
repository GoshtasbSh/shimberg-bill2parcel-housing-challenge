# These tests check that an xlsx with too many cells in a row, too many cells in all or
# too many shared strings is refused before openpyxl parses it, and that a DOCTYPE with
# no entity is refused too. Session 03 made them after a review: openpyxl parses every
# cell of a row before the column cap cuts it, so a 5 KB zip of one row of a million
# empty cells cost 377 MB.
import importlib.util
import io
from pathlib import Path
from typing import Any

import openpyxl  # type: ignore[import-untyped]
import pytest
from b2p import xlsx_rows
from b2p.xlsx_rows import read_rows
from b2p.zip_guard import check_cells
from synth_xlsx import (
    with_doctype,
    with_member,
    with_rows,
    with_strings,
    with_wide_row,
)

LAYERS = Path(__file__).resolve().parents[2] / "layers"


def _book() -> bytes:
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = "Data"
    sheet.append(["name", "value"])
    sheet.append(["row 0", 0])
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def _write(tmp_path: Path, body: bytes) -> Path:
    path = tmp_path / "book.xlsx"
    path.write_bytes(body)
    return path


def _millage_cells() -> Any:
    spec = importlib.util.spec_from_file_location(
        "b2p_test_xlsx_cells_caps", LAYERS / "millage-dor" / "xlsx_cells.py"
    )
    module = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


def test_read_rows_refuses_a_row_of_a_million_cells_before_openpyxl_opens_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened: list[Path] = []
    monkeypatch.setattr(
        xlsx_rows.openpyxl, "load_workbook", lambda p, **_: opened.append(p)
    )
    path = _write(tmp_path, with_wide_row(_book(), 1_000_000))
    with pytest.raises(ValueError, match="more than 5 cells"):
        read_rows(path, "Data", 100, 5)
    assert opened == []


def test_read_rows_reads_a_row_with_exactly_the_column_cap_of_cells(
    tmp_path: Path,
) -> None:
    path = _write(tmp_path, with_wide_row(_book(), 5))
    assert read_rows(path, "Data", 100, 5)[1][:2] == ("row 0", 0)


def test_read_rows_refuses_more_cells_in_all_than_its_cell_cap(tmp_path: Path) -> None:
    path = _write(tmp_path, with_rows(_book(), 10, 5))
    with pytest.raises(ValueError, match="more than 40 cells and shared strings"):
        read_rows(path, "Data", 100, 5, max_cells=40)


def test_read_rows_cell_cap_defaults_to_rows_times_columns(tmp_path: Path) -> None:
    path = _write(tmp_path, with_rows(_book(), 10, 5))
    with pytest.raises(ValueError, match="more than 50 cells and shared strings"):
        read_rows(path, "Data", 10, 5)


def test_read_rows_counts_shared_strings_against_the_cell_cap(tmp_path: Path) -> None:
    path = _write(tmp_path, with_strings(_book(), 1_000_000))
    with pytest.raises(ValueError, match="cells and shared strings"):
        read_rows(path, "Data", 100, 5, max_cells=1_000)


def test_cells_outside_a_row_such_as_the_calc_chain_do_not_count(
    tmp_path: Path,
) -> None:
    chain = b"<calcChain>" + b'<c r="A1" i="1"/>' * 100 + b"</calcChain>"
    path = _write(tmp_path, with_member(_book(), "xl/calcChain.xml", chain))
    check_cells(path, 5, 50)


def test_cells_after_a_nested_row_still_count_toward_the_outer_row(
    tmp_path: Path,
) -> None:
    row = b"<row>" + b"<c/>" * 4 + b"<row><c/></row>" + b"<c/>" * 4 + b"</row>"
    sheet = b"<worksheet><sheetData>" + row + b"</sheetData></worksheet>"
    path = _write(tmp_path, with_member(_book(), "xl/worksheets/extra.xml", sheet))
    with pytest.raises(ValueError, match="more than 5 cells"):
        check_cells(path, 5, 1_000)


def test_millage_read_sheet_refuses_a_row_of_a_million_cells(tmp_path: Path) -> None:
    path = _write(tmp_path, with_wide_row(_book(), 1_000_000))
    with pytest.raises(ValueError, match="cells"):
        _millage_cells().read_sheet(path, "Data", 10, 5, 20_000_000)


def test_millage_read_sheet_reads_a_row_wider_than_the_columns_it_keeps(
    tmp_path: Path,
) -> None:
    path = _write(tmp_path, with_wide_row(_book(), 300, row_no=3))
    lines = _millage_cells().read_sheet(path, "Data", 10, 5, 20_000_000)
    assert lines[1][:2] == ("row 0", 0) and len(lines[2]) == 5


def test_check_cells_refuses_a_doctype_that_declares_no_entity(tmp_path: Path) -> None:
    path = _write(tmp_path, with_doctype(_book(), b"<!DOCTYPE worksheet>"))
    with pytest.raises(ValueError, match="DTD"):
        check_cells(path, 100, 1_000)


def test_check_cells_refuses_a_doctype_with_an_external_system_id(
    tmp_path: Path,
) -> None:
    doctype = b'<!DOCTYPE worksheet SYSTEM "http://example.invalid/x.dtd">'
    path = _write(tmp_path, with_doctype(_book(), doctype))
    with pytest.raises(ValueError, match="DTD"):
        check_cells(path, 100, 1_000)
