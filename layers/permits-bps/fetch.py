"""This script fetches Census Building Permits Survey annual county files, 2015-2025.

It downloads co{YYYY}a.txt for each year, keeps the 67 Florida county rows, writes the
permitted buildings and units by structure type to one Parquet file and deletes the
downloads. Session 03 made it; b2p data fetch permits-bps runs it. V20-vac adds the
period column ('annual') so the demand ceiling knows each year is complete.
"""

import csv
import datetime as dt
import io
import os
from pathlib import Path

import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.parquet as pq  # type: ignore[import-untyped]
from b2p.download import (
    data_dir,
    download,
    is_loopback_url,
    safe_child,
    snapshot_of,
    source_date,
)
from b2p.manifests import Snapshot

DEFAULT_BASE = "https://www2.census.gov/econ/bps/County"
YEARS = range(2015, 2026)
MAX_FILE_BYTES = 2_000_000  # the real files were 366,773 to 375,314 bytes on 2026-10-04
FLORIDA = "12"
FLORIDA_COUNTIES = 67
FIELDS = 30
# Layout from https://www2.census.gov/econ/bps/Documentation/cntyasc.pdf (2022-02-09):
# fields 7-18 are Estimates with Imputation and 19-30 Reported Only, each as Bldgs,
# Units, Value for 1-unit (101), 2-units (103), 3-4 units (104) and 5+ units (105).
STRUCTURES = ("1-unit", "2-units", "3-4 units", "5+ units")
IMPUTED, REPORTED = 6, 18
HEADER_1 = [
    "Survey", "FIPS", "FIPS", "Region", "Division", "County", "",
    "1-unit", "", "", "2-units", "", "", "3-4 units", "", "", "5+ units", "", "",
    "1-unit rep", "", "", "2-units rep", "", "", "3-4 units rep", "", "", "5+units rep",
]  # fmt: skip
HEADER_2 = ["Date", "State", "County", "Code", "Code", "Name"]
HEADER_2 += ["Bldgs", "Units", "Value"] * 8
COLUMNS = [
    "year", "county_fips", "county_name", "structure",
    "bldgs", "units", "bldgs_reported", "units_reported",
]  # fmt: skip
# V20-vac: every row says the kind of file it came from. Only annual county files
# (co{YYYY}a.txt, a whole calendar year) are read, so every row is 'annual'; the
# demand ceiling's floor counts a year only when all its rows are (b2p.ceiling).
PERIOD = "annual"


def _whole(value: str, where: str) -> int:
    if not value.isdigit():
        raise ValueError(
            f"{where}: {value!r} is not a whole number; the old data is kept"
        )
    return int(value)


def _rows(text: str, year: int, name: str) -> list[list[str]]:
    """Return the Florida rows of one annual file after checking its two header rows."""
    lines = list(csv.reader(io.StringIO(text, newline="")))
    head = [[cell.strip() for cell in row] for row in lines[:2]]
    if head != [HEADER_1, HEADER_2]:
        raise ValueError(
            f"{name} does not start with the two BPS county header rows; "
            "the old data is kept"
        )
    florida = [row for row in lines[2:] if len(row) > 1 and row[1] == FLORIDA]
    seen: set[str] = set()
    for row in florida:
        fips = FLORIDA + (row[2] if len(row) > 2 else "?")
        if len(row) != FIELDS:
            raise ValueError(
                f"{name}: row for {fips} has {len(row)} fields, expected {FIELDS}; "
                "the old data is kept"
            )
        if row[0] != str(year):
            raise ValueError(
                f"{name}: row for {fips} has survey date {row[0]}, expected {year}; "
                "the old data is kept"
            )
        if fips in seen or len(row[2]) != 3 or not row[2].isdigit():
            raise ValueError(
                f"{name}: county {fips} more than once or not a 3-digit code; "
                "the old data is kept"
            )
        seen.add(fips)
    if len(seen) != FLORIDA_COUNTIES:
        raise ValueError(
            f"{name} has {len(seen)} Florida counties, expected {FLORIDA_COUNTIES}; "
            "the old data is kept"
        )
    return sorted(florida, key=lambda row: row[2])


def _records(rows: list[list[str]], year: int, name: str) -> list[dict[str, object]]:
    """Return one record per county and structure with imputed and reported counts."""
    out: list[dict[str, object]] = []
    for row in rows:
        where = f"{name} county {FLORIDA}{row[2]}"
        for i, structure in enumerate(STRUCTURES):
            imp, rep = IMPUTED + 3 * i, REPORTED + 3 * i
            values = [_whole(row[c], where) for c in (imp, imp + 1, rep, rep + 1)]
            head = [year, FLORIDA + row[2], row[5].strip(), structure]
            record = dict(zip(COLUMNS, head + values, strict=True))
            out.append(record | {"period": PERIOD})
    return out


def _read(base: str, name: str, root: Path) -> tuple[str, dt.date]:
    """Download one annual file, return its text and Last-Modified date, delete it."""
    dest = safe_child(root, f"tmp/permits-bps/{name}")
    try:
        got = download(
            f"{base.rstrip('/')}/{name}",
            dest,
            root=root,
            max_bytes=MAX_FILE_BYTES,
            allow_local_http=is_loopback_url(base),
        )
        date = source_date(got, name)
        return got.path.read_text(encoding="ascii"), date
    except UnicodeDecodeError as exc:
        raise ValueError(f"{name} is not ASCII text; the old data is kept") from exc
    finally:
        dest.unlink(missing_ok=True)
        dest.with_name(name + ".part").unlink(missing_ok=True)


def fetch(out_dir: Path, counties: list[int] | None = None) -> Snapshot:
    """Write out_dir/permits-bps.parquet; counties is ignored (always all Florida)."""
    base = os.environ.get("B2P_PERMITS_BPS_BASE_URL", "").strip() or DEFAULT_BASE
    root = data_dir()
    records: list[dict[str, object]] = []
    modified: list[dt.date] = []
    try:
        for year in YEARS:
            name = f"co{year}a.txt"
            text, last = _read(base, name, root)
            records += _records(_rows(text, year, name), year, name)
            modified.append(last)
    finally:
        _remove_empty(root / "tmp" / "permits-bps", root)
    table = pa.Table.from_pylist(records, schema=_schema())
    pq.write_table(table, out_dir / "permits-bps.parquet")
    return snapshot_of(out_dir, max(modified))


def _schema() -> pa.Schema:
    counts = [(c, pa.int64()) for c in COLUMNS[4:]]
    text = [(c, pa.string()) for c in COLUMNS[1:4]]
    return pa.schema([("year", pa.int16()), *text, *counts, ("period", pa.string())])


def _remove_empty(folder: Path, root: Path) -> None:
    """Remove the download folder and an empty tmp folder above it, nothing else."""
    for path in (folder, folder.parent):
        if path != root and path.is_dir() and not any(path.iterdir()):
            path.rmdir()
