"""This script fetches BEBR county population projections and household sizes.

It downloads Bulletin 203 (projections 2030 to 2050 with 2025 estimates) and Bulletin
202 (2025 households and average household size), keeps the 67 county rows, adds a
demand ceiling in housing units per year, writes bebr-projections.parquet and deletes
the workbooks. Session 03 made it; b2p data fetch bebr-projections runs it.
"""

import math
import os
import re
from pathlib import Path
from typing import Any

import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.parquet as pq  # type: ignore[import-untyped]
from b2p.download import (
    Downloaded,
    check_zip,
    download,
    is_loopback_url,
    safe_child,
    snapshot_of,
    source_date,
)
from b2p.manifests import Snapshot
from b2p.registry import data_dir
from b2p.store import COUNTY_FIPS
from b2p.xlsx_rows import read_rows

DEFAULT_BASE = "https://bebr.ufl.edu/wp-content/uploads"
PROJECTIONS = "2026/02/projections_2026.xlsx"  # Bulletin 203, February 2026
PROJECTION_SHEET = "2030-2050 County L-M-H Project"
HOUSEHOLDS = "2025/12/households_2025.xlsx"  # Bulletin 202, December 2025
HOUSEHOLD_SHEET = "Table 1"
ESTIMATE_LABEL = "April 1, 2025"
HOUSEHOLD_HEADER = ["and County", "Households", "Size"]
MAX_XLSX_BYTES = 5_000_000  # the files were 22,680 and 26,957 bytes on 2026-10-04
# Chosen, far above the real workbooks: they unpacked to 117,622 and 116,578 bytes
# (2026-10-05). The byte cap alone does not bound openpyxl, which parses every cell of
# a row (about 330 bytes per empty <c/> cell, review 2026-10-05) and keeps the styles
# and other elements it reads, so read_rows counts every element first (check_cells;
# at most 200,000 elements outside cells and shared strings, the real ones 752 and
# 847, counted 2026-10-05).
MAX_UNZIPPED_BYTES = 5_000_000
# Chosen caps, not BEBR figures: measured 2026-10-05, the projection sheet holds 342
# rows of 8 columns and the household sheet 76 rows of 9 columns. read_rows also
# refuses a row of any sheet with more than MAX_COLS cells, or more than MAX_ROWS *
# MAX_COLS (60,000) cells and shared strings in all; the real workbooks hold 1,452 and
# 1,619, at most 12 cells in a row (counted 2026-10-05).
MAX_ROWS = 2_000
MAX_COLS = 30
HEADER_ROWS = 10
YEARS = [2030, 2035, 2040, 2045, 2050]
SERIES = ["low", "medium", "high"]
CEILING_YEARS = 5  # April 1, 2025 estimate to April 1, 2030 projection
# DOR county names in county number order 11 to 77 (2026 NAL users guide, field 1).
_NAMES = (
    "Alachua,Baker,Bay,Bradford,Brevard,Broward,Calhoun,Charlotte,Citrus,Clay,Collier,"
    "Columbia,Miami-Dade,DeSoto,Dixie,Duval,Escambia,Flagler,Franklin,Gadsden,"
    "Gilchrist,Glades,Gulf,Hamilton,Hardee,Hendry,Hernando,Highlands,Hillsborough,"
    "Holmes,Indian River,Jackson,Jefferson,Lafayette,Lake,Lee,Leon,Levy,Liberty,"
    "Madison,Manatee,Marion,Martin,Monroe,Nassau,Okaloosa,Okeechobee,Orange,Osceola,"
    "Palm Beach,Pasco,Pinellas,Polk,Putnam,Saint Johns,Saint Lucie,Santa Rosa,"
    "Sarasota,Seminole,Sumter,Suwannee,Taylor,Union,Volusia,Wakulla,Walton,Washington"
)
COUNTY_NAME = dict(zip(range(11, 78), _NAMES.split(","), strict=True))
_CO_NO = {name.upper(): n for n, name in COUNTY_NAME.items()}
_STATE = "FLORIDA"
SCHEMA = pa.schema(
    [("county_fips", pa.string()), ("co_no", pa.int8()), ("county", pa.string())]
    + [("est_2025", pa.int64())]
    + [(f"{s}_{y}", pa.int64()) for s in SERIES for y in YEARS]
    + [("households_2025", pa.int64()), ("avg_household_size_2025", pa.float64())]
    + [("ceiling_units_per_year", pa.float64())]
)


def _key(cell: Any) -> str:
    """Return a county cell as a DOR upper-case name: St. is Saint, * marks dropped."""
    text = " ".join(str(cell or "").replace("*", " ").split()).upper()
    return re.sub(r"^ST\. ", "SAINT ", text)


def _get(base: str, name: str) -> Downloaded:
    """Download base/name to tmp/ in the data folder and check it is a safe xlsx zip."""
    root = data_dir()
    dest = safe_child(root, f"tmp/bebr-{name.rsplit('/', 1)[-1]}")
    dest.with_name(dest.name + ".part").unlink(missing_ok=True)  # no stale resume
    got = download(
        f"{base.rstrip('/')}/{name}",
        dest,
        root=root,
        max_bytes=MAX_XLSX_BYTES,
        allow_local_http=is_loopback_url(base),
    )
    try:
        check_zip(got.path, MAX_UNZIPPED_BYTES)
    except Exception:
        got.path.unlink(missing_ok=True)
        raise
    return got


def _cells(path: Path, sheet: str) -> list[tuple[Any, ...]]:
    """Return the rows of one sheet within the row and column caps; refuse an
    unreadable or oversize workbook."""
    return read_rows(path, sheet, MAX_ROWS, MAX_COLS)


def _count(value: Any, where: str) -> int | None:
    """Return a whole number of people or households, 0 or more; blank is None,
    never 0."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise ValueError(f"{where}: {value!r} is not a number; the old data is kept")
    if not math.isfinite(value):
        raise ValueError(
            f"{where}: {value!r} is not a finite number; the old data is kept"
        )
    if value != int(value):
        raise ValueError(f"{where}: {value!r} is not whole; the old data is kept")
    if value < 0:
        raise ValueError(f"{where}: {value!r} is below 0; the old data is kept")
    return int(value)


def _number(value: Any) -> bool:
    return isinstance(value, int | float)


def _check_counties(found: dict[int, Any], file: str) -> None:
    """Raise unless all 67 counties were read from the file, naming the missing ones."""
    missing = [COUNTY_NAME[n].upper() for n in COUNTY_NAME if n not in found]
    if missing:
        raise ValueError(
            f"{file} has {len(found)} of 67 counties; missing: {', '.join(missing)}; "
            "the old data is kept"
        )


def _county(cell: Any, file: str, seen: dict[int, Any]) -> int:
    """Return the DOR county number of a name cell; refuse unknown or repeated names."""
    co_no = _CO_NO.get(_key(cell))
    if co_no is None:
        raise ValueError(f"{file}: unknown county name {cell!r}; the old data is kept")
    if co_no in seen:
        raise ValueError(f"{file}: county {cell!r} appears twice; the old data is kept")
    return co_no


def parse_projections(path: Path) -> dict[int, dict[str, int | None]]:
    """Return est_2025 and low, medium, high per year for each county number."""
    rows = _cells(path, PROJECTION_SHEET)
    head = next(
        (i for i, r in enumerate(rows[:HEADER_ROWS]) if list(r[3:8]) == YEARS), None
    )
    if head is None or ESTIMATE_LABEL not in " ".join(str(rows[head][1] or "").split()):
        raise ValueError(
            f"{path.name}: no header row with {ESTIMATE_LABEL!r} and the years {YEARS} "
            f"in the first {HEADER_ROWS} rows; the old data is kept"
        )
    out: dict[int, dict[str, int | None]] = {}
    current: dict[str, int | None] | None = None
    in_state = False
    for i, row in enumerate(rows[head + 1 :], start=head + 2):
        label = str(row[0] or "").strip() if row else ""
        if not label:
            continue
        where = f"{path.name} row {i}"
        if label.lower() in SERIES:
            if in_state:
                continue  # the series of the Florida total
            if current is None:
                raise ValueError(f"{where}: {label} row before any county row")
            values = [*row[3:8], *[None] * (8 - max(len(row), 3))][:5]
            for year, value in zip(YEARS, values, strict=True):
                current[f"{label.lower()}_{year}"] = _count(value, where)
        elif _key(label) == _STATE:
            current, in_state = None, True
        else:
            co_no = _county(label, path.name, out)
            in_state = False
            est = _count(row[1] if len(row) > 1 else None, where)
            current = out[co_no] = {"est_2025": est}
    incomplete = [n for n, v in out.items() if len(v) != 1 + len(SERIES) * len(YEARS)]
    if incomplete:
        names = ", ".join(COUNTY_NAME[n] for n in incomplete)
        raise ValueError(f"{path.name}: missing Low, Medium or High rows for {names}")
    _check_counties(out, path.name)
    return out


def parse_households(path: Path) -> dict[int, tuple[int | None, float | None]]:
    """Return (households, average household size) on April 1, 2025 per county."""
    rows = _cells(path, HOUSEHOLD_SHEET)
    title = " ".join(str(rows[0][1] if rows and len(rows[0]) > 1 else "").split())
    head = next(
        (
            i
            for i, r in enumerate(rows[:HEADER_ROWS])
            if [str(c or "").strip() for c in r[:3]] == HOUSEHOLD_HEADER
        ),
        None,
    )
    if head is None or title != f"Estimates, {ESTIMATE_LABEL}":
        raise ValueError(
            f"{path.name}: expected 'Estimates, {ESTIMATE_LABEL}' over the Households "
            f"and Size columns of {HOUSEHOLD_SHEET!r}, found {title!r}; "
            "the old data is kept"
        )
    out: dict[int, tuple[int | None, float | None]] = {}
    for i, row in enumerate(rows[head + 1 :], start=head + 2):
        label = str(row[0] or "").strip() if row else ""
        row = (*row, None, None)
        if not label or _key(label) == _STATE or row[1] is None and row[2] is None:
            continue  # blank row, the state total or the footnote line
        where = f"{path.name} row {i}"
        size = row[2]
        if size is not None and (isinstance(size, bool) or not _number(size)):
            raise ValueError(f"{where}: household size {size!r} is not a number")
        if size is not None and not (math.isfinite(size) and size > 0):
            raise ValueError(
                f"{where}: household size {size!r} is not a finite size above 0; "
                "the old data is kept"
            )
        out[_county(label, path.name, out)] = (
            _count(row[1], where),
            None if size is None else float(size),
        )
    _check_counties(out, path.name)
    return out


def ceiling(
    est: int | None, medium_2030: int | None, size: float | None
) -> float | None:
    """Return (medium_2030 - est_2025) / 5 / household size; None if any is missing."""
    if est is None or medium_2030 is None or not size:
        return None
    return (medium_2030 - est) / CEILING_YEARS / size


def fetch(out_dir: Path, counties: list[int] | None = None) -> Snapshot:
    """Write out_dir/bebr-projections.parquet; counties is ignored (always all 67)."""
    base = os.environ.get("B2P_BEBR_BASE_URL", "").strip() or DEFAULT_BASE
    got: list[Downloaded] = []
    try:
        got.append(_get(base, PROJECTIONS))
        got.append(_get(base, HOUSEHOLDS))
        dates = [source_date(got[0], PROJECTIONS), source_date(got[1], HOUSEHOLDS)]
        projections = parse_projections(got[0].path)
        households = parse_households(got[1].path)
    finally:
        for item in got:
            item.path.unlink(missing_ok=True)
    rows = []
    for co_no in COUNTY_NAME:
        p = projections[co_no]
        count, size = households[co_no]
        rows.append(
            {"county_fips": COUNTY_FIPS[co_no], "co_no": co_no}
            | {"county": COUNTY_NAME[co_no], **p}
            | {"households_2025": count, "avg_household_size_2025": size}
            | {"ceiling_units_per_year": ceiling(p["est_2025"], p["medium_2030"], size)}
        )
    table = pa.Table.from_pylist(rows, schema=SCHEMA)
    pq.write_table(table, out_dir / "bebr-projections.parquet")
    return snapshot_of(out_dir, max(dates))
