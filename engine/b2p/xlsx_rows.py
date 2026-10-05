"""This helper reads one worksheet of an xlsx workbook within a row and column cap.

openpyxl in read-only mode pads every row to the width the sheet states (up to 16,384
columns), so a small hostile file could fill memory; the caps keep each row and the row
count bounded. Session 03 made it for the rents-hud and bebr-projections fetches.
"""

from pathlib import Path
from typing import Any

import openpyxl  # type: ignore[import-untyped]


def _blank(row: tuple[Any, ...]) -> bool:
    return all(v in (None, "") for v in row)


def read_rows(
    path: Path, sheet: str, max_rows: int, max_cols: int
) -> list[tuple[Any, ...]]:
    """Return the first max_rows rows of a sheet, each max_cols cells wide.

    Refuse a sheet that states more than max_cols columns, holds a non-blank row below
    max_rows, is missing or cannot be read; blank rows below the cap are ignored.
    """
    names: list[str] = []
    rows: list[tuple[Any, ...]] | None = None
    wide, extra = None, False
    try:
        book = openpyxl.load_workbook(path, read_only=True, data_only=True)
        try:
            names = list(book.sheetnames)
            if sheet in names:
                ws = book[sheet]
                stated = ws.max_column  # from the sheet's <dimension>; None if absent
                if stated is not None and stated > max_cols:
                    wide = stated
                else:
                    ws.reset_dimensions()  # read every row, not only the stated ones
                    rows = []
                    for row in ws.iter_rows(max_col=max_cols, values_only=True):
                        if len(rows) < max_rows:
                            rows.append(tuple(row))
                        elif not _blank(row):
                            extra = True
                            break
        finally:
            book.close()
    except Exception as exc:  # openpyxl raises many types for broken XML
        raise ValueError(
            f"{path.name} could not be read as an Excel workbook "
            f"({type(exc).__name__}: {exc}); the old data is kept"
        ) from exc
    if wide is not None:
        raise ValueError(
            f"{path.name} sheet {sheet!r} states {wide} columns, more than the cap of "
            f"{max_cols}; the old data is kept"
        )
    if extra:
        raise ValueError(
            f"{path.name} sheet {sheet!r} has more than {max_rows} rows of data; "
            "the old data is kept"
        )
    if rows is None:
        raise ValueError(f"{path.name} has no sheet {sheet!r} (sheets: {names})")
    return rows
