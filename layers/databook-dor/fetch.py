"""This script fetches three DOR Data Book workbooks per year (just value, millage and
taxes levied, new construction; 2014 to 2024) and keeps only the Alachua row of each
County sheet, as tidy rows keyed by (data_year, co_no, measure) with the source cell.
Session V11b made it (06-DESIGN D-1.38); b2p data fetch databook-dor --counties 11 runs
it, the catalogue of every workbook goes in the Parquet metadata, and raw files are
deleted after reading. The V11b review round dated each sheet on its own: its own
"Data Extract" line, else the portal listing's modified date, else NOT FOUND. Step 2
session A (team lead 2026-11-28) made it take any county on the statewide server
(B2P_STATEWIDE=1, b2p.fetch_scope): each workbook is read once and each county's row
goes to its own partition.
"""

import calendar
import datetime as dt
import os
import re
import sys
import zipfile
from pathlib import Path
from typing import Any

import openpyxl  # type: ignore[import-untyped]
import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.parquet as pq  # type: ignore[import-untyped]
import xlrd  # type: ignore[import-untyped]
from b2p import dor_portal as portal
from b2p import fetch_scope as fs
from b2p.download import DownloadError, check_zip, snapshot_of
from b2p.fetch_scope import county_name, fetch_counties
from b2p.io import atomic_path
from b2p.manifests import Snapshot
from b2p.vintage import (
    DATABOOK_FILES,
    Catalogue,
    SheetAsOf,
    SkippedVintage,
    VintageInput,
    locked_sha,
    with_catalogue,
)
from b2p.xlsx_rows import check_cells

LAYER = "databook-dor"
FOLDER = f"{portal.ROOT}/Databook Historical Data"
YEARS = tuple(range(2014, 2025))  # origins 2015 to 2025 (D-1.38)
ALACHUA = 11
CAP = 5_000_000  # chosen: the largest workbook listed for 2014 to 2024 was 143,360 B
MAX_ROWS, MAX_COLS = 300, 60  # chosen: the real sheets are at most 79 by 24
_MATCH = {f: re.compile(f.replace("_", "[ _]"), re.IGNORECASE) for f in DATABOOK_FILES}
_BOOK = re.compile(r".*\.xlsx?", re.IGNORECASE)
_EXTRACT = re.compile(r"data\s+extract\s*:\s*([a-z]+)\.?\s+(\d{4})", re.IGNORECASE)
_EXTRACT_TEXT = re.compile(r"data\s+extract", re.IGNORECASE)  # parsed or not
_MONTHS = {m.lower(): i for i, m in enumerate(calendar.month_abbr) if m}
SCHEMA = pa.schema(
    [
        ("co_no", pa.int16()),
        ("data_year", pa.int16()),
        ("file", pa.string()),
        ("measure", pa.string()),
        ("sheet", pa.string()),
        ("header", pa.string()),
        ("sheet_note", pa.string()),
        ("value", pa.float64()),
        ("value_text", pa.string()),
        ("source_cell", pa.string()),
        ("as_of", pa.date32()),  # null when the sheet's as-of is NOT FOUND
        ("as_of_source", pa.string()),
    ]
)
Sheets = dict[str, list[list[Any]]]


def _warn(text: str) -> None:
    print(f"{LAYER}: {text}", file=sys.stderr)


def _years() -> list[int]:
    raw = os.environ.get("B2P_DATABOOK_YEARS", "").strip()
    if not raw:
        return list(YEARS)
    picked = [int(y) for y in raw.split(",") if y.strip().isdigit()]
    if not picked or any(y not in YEARS for y in picked):
        raise ValueError(f"B2P_DATABOOK_YEARS {raw!r}: use {YEARS[0]} to {YEARS[-1]}")
    return picked


def _read_xls(path: Path) -> Sheets:
    try:
        book = xlrd.open_workbook(path, on_demand=True)
    except Exception as exc:  # xlrd raises many types for a broken file
        raise ValueError(f"{path.name} is not a readable xls: {exc}") from exc
    try:
        sheets: Sheets = {}
        for i in range(book.nsheets):
            ws = book.sheet_by_index(i)
            if ws.nrows > MAX_ROWS or ws.ncols > MAX_COLS:
                raise ValueError(f"{path.name} sheet {ws.name!r} passes the caps")
            sheets[ws.name] = [ws.row_values(r) for r in range(ws.nrows)]
        return sheets
    finally:
        book.release_resources()


def _read_xlsx(path: Path) -> Sheets:
    check_zip(path, 50_000_000)
    check_cells(path, MAX_COLS, MAX_ROWS * MAX_COLS * 8)
    try:
        book = openpyxl.load_workbook(path, read_only=True, data_only=True)
    except (zipfile.BadZipFile, KeyError, OSError, ValueError) as exc:
        raise ValueError(f"{path.name} is not a readable xlsx: {exc}") from exc
    try:
        sheets: Sheets = {}
        for ws in book.worksheets:
            ws.reset_dimensions()
            rows = []
            for n, row in enumerate(ws.iter_rows(max_col=MAX_COLS, values_only=True)):
                if n >= MAX_ROWS:
                    raise ValueError(f"{path.name} sheet {ws.title!r} passes the caps")
                rows.append(list(row))
            sheets[ws.title] = rows
        return sheets
    finally:
        book.close()


def _text(value: Any) -> str:
    """Return a cell as one line of text; whole floats lose their .0 (1997.0)."""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return " ".join(str(value).split()) if value is not None else ""


def _cell(row: int, col: int) -> str:
    """Return an A1 reference from zero based row and column numbers."""
    letters, n = "", col + 1
    while n:
        n, rest = divmod(n - 1, 26)
        letters = chr(65 + rest) + letters
    return f"{letters}{row + 1}"


def _extracts(rows: list[list[Any]]) -> tuple[list[tuple[dt.date, str]], list[str]]:
    """Return the Data Extract lines of one sheet: (last day of the stated month,
    'cell: text') of each line that parses, and 'cell: text' of each that does not
    (an unknown month name), which counts as no line."""
    parsed, raw = [], []
    for r, row in enumerate(rows):
        for c, value in enumerate(row):
            if not isinstance(value, str) or not _EXTRACT_TEXT.search(value):
                continue
            where = f"{_cell(r, c)}: {value.strip()!r}"
            match = _EXTRACT.search(value)
            month = match and _MONTHS.get(match[1][:3].lower())
            if match and month:
                year = int(match[2])
                day = calendar.monthrange(year, month)[1]
                parsed.append((dt.date(year, month, day), where))
            else:
                raw.append(where)
    return parsed, raw


def _portal_date(modified: str) -> dt.date | None:
    """Return the UTC date of a listing's TimeLastModified, None when absent or bad."""
    try:
        return dt.datetime.fromisoformat(modified.strip().replace("Z", "+00:00")).date()
    except ValueError:
        return None


def _sheet_asof(
    name: str, rows: list[list[Any]], item: portal.Entry, folder: str, n: int
) -> SheetAsOf:
    """Date one sheet: the last day of the month its own Data Extract lines state;
    with no line, or a line whose month does not parse, the modified date the
    portal listing gives the file (an upper bound); with neither, NOT FOUND."""
    parsed, raw = _extracts(rows)
    lines = "; ".join(w for _, w in parsed)
    if parsed and not raw:
        return SheetAsOf(
            sheet=name, asof=max(d for d, _ in parsed), asof_source="data extract line",
            asof_evidence=f"last day of the stated month; {lines}", rows=n,
        )  # fmt: skip
    notes = "no 'Data Extract: <Month> <Year>' line in the sheet"
    if raw:
        notes = f"extract text whose month does not parse: {'; '.join(raw)}"
        notes += f"; parsed lines not used: {lines}" if lines else ""
    listing = portal.listing_url(folder, "Files")
    read = dt.datetime.now(dt.UTC).date().isoformat()
    day = _portal_date(item.modified)
    if day is None:
        return SheetAsOf(
            sheet=name, asof="NOT FOUND", asof_source="NOT FOUND", rows=n,
            asof_evidence=f"{notes}; the portal listing {listing} gives "
            f"{item.name!r} no TimeLastModified (read {read})",
        )  # fmt: skip
    return SheetAsOf(
        sheet=name, asof=day, asof_source="portal modified date", rows=n,
        asof_evidence=f"{listing} lists {item.name!r} with TimeLastModified "
        f"{item.modified} (read {read}), an upper bound; {notes}",
    )  # fmt: skip


def _groups(above: list[Any], width: int) -> list[str]:
    """Return the group heading over each column: the row above the header, filled
    rightward from each non-blank cell after column A (the millage sheets head their
    columns County-Wide Levies and Less Than County-Wide Levies). The fill runs past
    a group's last column, so _tidy uses it only to tell repeated headers apart."""
    out, last = [""], ""
    for c in range(1, width):
        text = _text(above[c]) if c < len(above) else ""
        last = text or last
        out.append(last)
    return out


name_key = fs.name_key  # one spelling rule for every fetch (b2p.fetch_scope)
_ALIASES = fs.ALIASES
# A footnote mark after a county name: the millage sheets of 2014 to 2024 write
# "Orange1" and "Osceola1" (Tax Roll Reconciliation "Orange2", "Osceola2") for the
# note that their data leave out the Reedy Creek Improvement District (read
# 2026-12-20). No Florida county name ends in a digit or an asterisk.
_FOOTNOTE = re.compile(r"[\s*\d]+$")


def _row_key(label: str) -> str:
    """Return the name key of a column A label with any footnote mark after it."""
    return name_key(_FOOTNOTE.sub("", label.lstrip("* ")))


def _tidy(
    sheets: Sheets, year: int, file: str, counties: list[int] | None = None
) -> dict[int, list[dict[str, Any]]]:
    """Return each county's row of every sheet with a County header row (default
    Alachua), one record per header column; refuse a sheet with no row for a county
    or with two."""
    counties = counties or [ALACHUA]
    keys = {co: fs.county_keys(co) for co in counties}
    result: dict[int, list[dict[str, Any]]] = {co: [] for co in counties}
    for co, want in keys.items():
        result[co] = _tidy_one(sheets, year, file, co, want)
    return result


def _tidy_one(
    sheets: Sheets, year: int, file: str, co: int, want: tuple[str, ...]
) -> list[dict[str, Any]]:
    who = "Alachua" if co == ALACHUA else county_name(co)
    out: list[dict[str, Any]] = []
    for name, rows in sheets.items():
        head = next(
            (
                i
                for i, r in enumerate(rows[:12])
                if r and _text(r[0]).lower() == "county"
            ),
            None,
        )
        if head is None:
            continue
        hits = [
            i for i in range(head + 1, len(rows))
            if rows[i] and _row_key(_text(rows[i][0])) in want
        ]  # fmt: skip
        if len(hits) != 1:
            raise ValueError(f"{year} {file} sheet {name!r}: {len(hits)} {who} rows")
        r = hits[0]
        note = _text(rows[1][0]) if len(rows) > 1 and rows[1] else ""
        groups = _groups(rows[head - 1] if head else [], len(rows[head]))
        texts = [_text(h) for h in rows[head]]
        for c, raw in enumerate(rows[head][1:], start=1):
            header = _text(raw)
            if not header:
                continue
            if groups[c] and texts.count(header) > 1:  # a repeated header only
                header = f"{groups[c]} / {header}"
            value = rows[r][c] if c < len(rows[r]) else None
            number = isinstance(value, int | float) and not isinstance(value, bool)
            text = None if number or not _text(value) else _text(value)
            out.append(
                {
                    "co_no": co,
                    "data_year": year,
                    "file": file,
                    "measure": f"{file} | {name.strip()} | {header}",
                    "sheet": name.strip(),
                    "header": header,
                    "sheet_note": note,
                    "value": float(value) if number else None,
                    "value_text": text,
                    "source_cell": _cell(r, c),
                }
            )
    keys = [o["measure"] for o in out]
    if len(keys) != len(set(keys)) or not keys:
        repeated = sorted({k for k in keys if keys.count(k) > 1})
        raise ValueError(f"{year} {file}: no County sheet or repeated {repeated}")
    return out


def _one(
    year: int,
    file: str,
    item: portal.Entry,
    folder: str,
    tmp: str,
    counties: list[int] | None = None,
) -> dict[int, tuple[list[dict[str, Any]], VintageInput]]:
    """Download, read and tidy one workbook; return each county's records (each with
    its sheet's as-of) and catalogue entry (as-of the max over its sheets)."""
    counties = counties or [ALACHUA]
    input_id = f"{LAYER}-{year}-{file.replace('_', '-')}"
    suffix = ".xlsx" if item.name.lower().endswith(".xlsx") else ".xls"
    got = portal.download(
        item, f"{tmp}/{year}-{file}{suffix}", CAP, locked_sha(input_id)
    )
    try:
        sheets = _read_xlsx(got.path) if suffix == ".xlsx" else _read_xls(got.path)
    finally:
        got.path.unlink(missing_ok=True)
    tidy = _tidy(sheets, year, file, counties)
    return {co: _entry(year, file, item, folder, got, sheets, records, input_id, co)
            for co, records in tidy.items()}  # fmt: skip


def _entry(
    year: int, file: str, item: portal.Entry, folder: str, got: Any, sheets: Sheets,
    records: list[dict[str, Any]], input_id: str, co: int,
) -> tuple[list[dict[str, Any]], VintageInput]:  # fmt: skip
    counts: dict[str, int] = {}
    for rec in records:
        counts[rec["sheet"]] = counts.get(rec["sheet"], 0) + 1
    dated = {
        name.strip(): _sheet_asof(
            name.strip(), rows, item, folder, counts[name.strip()]
        )
        for name, rows in sheets.items()
        if name.strip() in counts
    }  # only the County sheets that gave rows; Report Index gives none
    for rec in records:
        sheet = dated[rec["sheet"]]
        rec["as_of"] = sheet.asof if isinstance(sheet.asof, dt.date) else None
        rec["as_of_source"] = sheet.asof_source
    known = [s.asof for s in dated.values() if isinstance(s.asof, dt.date)]
    asof: dt.date | str = max(known) if len(known) == len(dated) else "NOT FOUND"
    entry = VintageInput(
        input_id=input_id, layer=LAYER, kind="databook", vintage=str(year),
        roll_year=year, file=file, url=portal.public_url(item.url_path),
        bytes=got.bytes, sha256=got.sha256, asof=asof,
        asof_evidence="the max over the per-sheet as-of dates (sheets); NOT FOUND "
        "when a sheet has none", rows=len(records),
        distinct_ids=len(records), portal_modified=item.modified,
        http_last_modified=portal.http_date(got),
        details={"sheets": list(sheets), "name": item.name},
        sheets=list(dated.values()),
    )  # fmt: skip
    who = "Alachua" if co == ALACHUA else county_name(co)
    _warn(f"{year} {file}: {len(records)} {who} cells, as-of {asof}")
    return records, entry


def _check_counties(counties: list[int] | None) -> list[int]:
    return fetch_counties(LAYER, counties)


def fetch(out_dir: Path, counties: list[int] | None = None) -> Snapshot:
    """Write out_dir/co_no=<n>/part.parquet with every fetched workbook's rows of each
    county asked (Alachua only off the statewide server, b2p.fetch_scope)."""
    numbers = _check_counties(counties)
    folders = {e.name for e in portal.listing(FOLDER, "Folders", LAYER)}
    records: dict[int, list[dict[str, Any]]] = {co: [] for co in numbers}
    done: dict[int, list[VintageInput]] = {co: [] for co in numbers}
    skipped: list[SkippedVintage] = []
    for year in _years():
        name = f"{year}DataBookFiles"
        listed = []
        if name in folders:
            listed = portal.listing(f"{FOLDER}/{name}", "Files", LAYER)
        for file in DATABOOK_FILES:
            hits = [
                e
                for e in listed
                if _BOOK.fullmatch(e.name) and _MATCH[file].search(e.name)
            ]
            if len(hits) > 1:
                names = [h.name for h in hits]
                raise ValueError(f"{year} {file}: {len(hits)} workbooks {names}")
            if not hits:
                skipped.append(
                    SkippedVintage(
                        layer=LAYER,
                        vintage=str(year),
                        file=file,
                        url=None,
                        bytes=None,
                        reason=f"NOT FOUND: no {file} workbook in {name}",
                    )  # fmt: skip
                )
                continue
            got = _one(year, file, hits[0], f"{FOLDER}/{name}", LAYER, numbers)
            for co, (rows, entry) in got.items():
                records[co] += rows
                done[co].append(entry)
    if not any(done.values()):
        raise DownloadError(f"no Data Book workbook was fetched: {skipped}")
    dates = []
    for co in numbers:
        schema = with_catalogue(SCHEMA, Catalogue(inputs=done[co], skipped=skipped))
        part = out_dir / f"co_no={co}" / "part.parquet"
        part.parent.mkdir(parents=True)
        with atomic_path(part) as dest:
            pq.write_table(pa.Table.from_pylist(records[co], schema=schema), dest)
        dates += [v.asof for v in done[co] if isinstance(v.asof, dt.date)]
    if not dates:
        raise ValueError(f"no fetched {LAYER} workbook has an as-of date; refused")
    return snapshot_of(out_dir, max(dates))
