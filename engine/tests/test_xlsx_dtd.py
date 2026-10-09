# These tests check that a workbook part carrying a DTD is refused before openpyxl
# parses it. Session 03 made them after a review: openpyxl parses sheet XML with the
# standard library, which expands internal entities, so a tiny xlsx could grow to
# gigabytes in memory.
import importlib.util
import io
import zipfile
from pathlib import Path
from typing import Any

import openpyxl  # type: ignore[import-untyped]
import pytest
from b2p.xlsx_rows import read_rows
from b2p.zip_guard import check_cells
from synth_xlsx import padded, with_entity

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


def _cells() -> Any:
    spec = importlib.util.spec_from_file_location(
        "b2p_test_xlsx_cells", LAYERS / "millage-dor" / "xlsx_cells.py"
    )
    module = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


def test_read_rows_refuses_a_sheet_that_declares_an_entity(tmp_path: Path) -> None:
    path = _write(tmp_path, with_entity(_book()))
    with pytest.raises(ValueError, match="DTD"):
        read_rows(path, "Data", 10, 5)


def test_read_rows_refuses_a_dtd_placed_after_a_long_comment(tmp_path: Path) -> None:
    path = _write(tmp_path, with_entity(_book(), comment=100_000))
    with pytest.raises(ValueError, match="DTD"):
        read_rows(path, "Data", 10, 5)


def test_read_rows_refuses_a_utf16_sheet_that_declares_a_dtd(tmp_path: Path) -> None:
    path = _write(tmp_path, with_entity(_book(), encoding="utf-16"))
    with pytest.raises(ValueError, match="UTF-16"):
        read_rows(path, "Data", 10, 5)


def test_millage_read_sheet_refuses_a_sheet_that_declares_an_entity(
    tmp_path: Path,
) -> None:
    path = _write(tmp_path, with_entity(_book()))
    with pytest.raises(ValueError, match="DTD"):
        _cells().read_sheet(path, "Data", 10, 5, 10_000_000)


def test_check_cells_passes_a_workbook_with_a_binary_member(tmp_path: Path) -> None:
    path = _write(tmp_path, padded(_book(), 1000))
    check_cells(path, 100, 1_000)
    assert read_rows(path, "Data", 10, 5)[1][:2] == ("row 0", 0)


def test_check_cells_names_the_member_that_holds_the_dtd(tmp_path: Path) -> None:
    path = _write(tmp_path, with_entity(_book()))
    with zipfile.ZipFile(path) as archive:
        sheets = [n for n in archive.namelist() if n.startswith("xl/worksheets/")]
    with pytest.raises(ValueError, match=sheets[0]):
        check_cells(path, 100, 1_000)
