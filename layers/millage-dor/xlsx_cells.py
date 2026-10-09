"""This helper reads cells of the DOR millage workbooks for millage-dor.

It reads a sheet lazily within a row and column cap, turns a cell into a millage
number (refusing text, negative, non-finite values and values above a chosen
ceiling) and reads the rows of a
TACD workbook in the 2025 Lee layout. Session 03 made it.
"""

import itertools
import math
import zipfile
import zlib
from pathlib import Path
from typing import Any

import openpyxl
from b2p.download import DownloadError, check_zip
from b2p.xlsx_rows import check_cells
from openpyxl.utils.exceptions import InvalidFileException

# A chosen ceiling, not a DOR figure: 1,000 mills is a tax equal to the whole taxable
# value. The 2025 Alachua TACD totals read on 2026-10-04 run 18.9855 to 25.5196.
MAX_MILLAGE = 1000.0
# Chosen caps on what openpyxl would parse, checked first by check_cells. Counted on the
# real workbooks 2026-10-05: at most 89 cells in a row (2025 Lee TACD) and 129,779
# cells and shared strings in all ('Orange County City' TACD; the county file 3,632).
# check_cells also caps the elements inside a cell or shared string (100) and all other
# elements (200,000; the real most 58,540, Orange County City): 199,000 <xf/> in the
# styles read here in 1.5 s and 191 MB, not the 1.69 GB a review measured for 3,900,000.
MAX_ROW_CELLS = 1_000
MAX_CELLS = 500_000
LEE_HEADER = ["District Code", "District Name", "Millage"]  # 2025 Lee TACD workbook
# What a broken or hostile workbook raises while openpyxl opens or reads it; SyntaxError
# covers the XML parse errors of both xml.etree and lxml.
_BROKEN = (
    DownloadError,
    InvalidFileException,
    zipfile.BadZipFile,
    zlib.error,
    OSError,
    EOFError,
    SyntaxError,
    KeyError,
    IndexError,
    TypeError,
    AttributeError,
    ValueError,
)


def read_sheet(
    path: Path, title: str | None, rows: int, cols: int, max_unzipped: int
) -> list[Any]:
    """Return up to rows + 1 rows of cols cells of a sheet (None: the first), read
    lazily so a sparse wide sheet stays small; ValueError when unreadable."""
    lines: list[Any] | None = None
    try:
        check_zip(path, max_unzipped)
        # Before openpyxl, which would expand a DTD's entities and parse every cell.
        check_cells(path, MAX_ROW_CELLS, MAX_CELLS)
        book = openpyxl.load_workbook(path, read_only=True, data_only=True)
        try:
            sheets = [s for s in book.worksheets if title in (None, s.title)]
            if sheets:
                cells = sheets[0].iter_rows(
                    max_row=rows + 1, max_col=cols, values_only=True
                )
                lines = [tuple(line) for line in cells]
        finally:
            book.close()
    except _BROKEN as exc:
        raise ValueError(f"{path.name} is not a readable xlsx workbook: {exc}") from exc
    if lines is None:
        raise ValueError(f"{path.name} has no {title!r} sheet")
    return lines


def number(value: object, where: str) -> float | None:
    """Return a cell as a float, blank as None; raise on text or an odd number."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise ValueError(f"{where}: {value!r} is not a millage number")
    try:
        out = float(value)
    except OverflowError:
        raise ValueError(f"{where}: a number is too large for a millage") from None
    if not math.isfinite(out):
        raise ValueError(f"{where}: {value!r} is not a finite millage number")
    if out < 0:
        raise ValueError(f"{where}: {value!r} is a negative millage number")
    if out > MAX_MILLAGE:
        raise ValueError(f"{where}: {out:.6g} mills is above the {MAX_MILLAGE:g} cap")
    return out


def lee_rows(lines: list[Any], where: str) -> list[tuple[str, str, float, list, list]]:
    """Return code, name, millage, parts and part names of each row of a TACD sheet in
    the 2025 Lee layout: one column per authority, its code in row 1, its name in row 2
    (the 2025 Lee TACD.xlsx, sheet 'Auth Matrix', read 2026-10-04)."""
    lines = [*lines, (), ()]
    if [str(c).strip() for c in lines[0][:3]] != LEE_HEADER:
        raise ValueError(f"{where}: TACD workbook layout not recognized")
    pairs = itertools.zip_longest(lines[0], lines[1])
    heads = [" ".join(f"{c or ''} {n or ''}".split()) for c, n in pairs]
    rows = []
    for line in lines[1:]:
        if not line or line[0] is None or not str(line[0]).strip():
            continue
        at = f"{where} code {line[0]}"
        total = number(line[2], at)
        if total is None:
            raise ValueError(f"{at}: no millage")
        parts, names = [], []
        for j, value in enumerate(line[3:], 3):
            if (n := number(value, at)) is not None:
                parts.append(n)
                names.append(heads[j] if j < len(heads) else "")
        rows.append((str(line[0]).strip(), str(line[1] or ""), total, parts, names))
    return rows
