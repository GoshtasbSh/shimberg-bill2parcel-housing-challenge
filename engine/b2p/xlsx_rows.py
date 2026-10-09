"""This helper reads one worksheet of an xlsx workbook within a row and column cap.

openpyxl in read-only mode pads every row to the width the sheet states (up to 16,384
columns), so a small hostile file could fill memory; the caps keep each row and the row
count bounded. openpyxl still parses every cell of a row before the column cap cuts it
and keeps the shared strings, styles and other elements it reads, so check_cells counts
every element first with expat and refuses a row of more than max_cols cells, more
than max_cells cells and shared strings in all, or too many elements of other kinds;
it also refuses a part that declares a DTD, whose entities would grow past any byte
cap.
Session 03 made it for the rents-hud and bebr-projections fetches.
"""

from pathlib import Path
from typing import Any

import openpyxl  # type: ignore[import-untyped]

from b2p.zip_guard import check_cells


def _blank(row: tuple[Any, ...]) -> bool:
    return all(v in (None, "") for v in row)


def read_rows(
    path: Path, sheet: str, max_rows: int, max_cols: int, max_cells: int | None = None
) -> list[tuple[Any, ...]]:
    """Return the first max_rows rows of a sheet, each max_cols cells wide.

    The caller runs check_zip first. Refuse a workbook with a part that declares a DTD,
    a row of any sheet with more than max_cols cells, more than max_cells (default
    max_rows * max_cols) cells and shared strings in all, a cell or shared string of
    more than MAX_ITEM_ELEMENTS elements or MAX_ITEM_ATTRIBUTES attributes, more than
    MAX_OTHER_ELEMENTS other elements or MAX_OTHER_ATTRIBUTES attributes on them (all
    in b2p.zip_guard), and a sheet that states more
    than max_cols columns, holds a non-blank row below max_rows, has more than twice
    max_rows rows (blank or not), is missing or cannot be read; blank rows between
    the two limits are ignored. The real HUD and BEBR sheets hold no blank row
    elements (counted 2026-10-05), so the second limit only stops a sheet of empty
    rows from being read one by one.
    """
    # Before openpyxl, which would expand a DTD's entities and parse every row's cells.
    check_cells(path, max_cols, max_rows * max_cols if max_cells is None else max_cells)
    names: list[str] = []
    rows: list[tuple[Any, ...]] | None = None
    wide, extra, blanks = None, False, False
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
                    cells = ws.iter_rows(max_col=max_cols, values_only=True)
                    for n, row in enumerate(cells):
                        if n < max_rows:
                            rows.append(tuple(row))
                        elif not _blank(row):
                            extra = True
                            break
                        elif n >= 2 * max_rows:
                            blanks = True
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
    if blanks:
        raise ValueError(
            f"{path.name} sheet {sheet!r} has more than {2 * max_rows} rows, blank or "
            "not; the old data is kept"
        )
    if rows is None:
        raise ValueError(f"{path.name} has no sheet {sheet!r} (sheets: {names})")
    return rows
