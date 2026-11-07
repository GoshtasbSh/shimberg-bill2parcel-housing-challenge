"""This script fetches Census Building Permits Survey valuation per unit by county.

It downloads the annual county files 2015 to 2025, keeps the 67 Florida counties and
the imputed estimates for four structure types, writes one Parquet file and deletes
the raw files. Session 03 made it; b2p data fetch construction-cost-bps runs it.
"""

import datetime as dt
import os
from pathlib import Path

import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.parquet as pq  # type: ignore[import-untyped]
from b2p.download import download, is_loopback_url, safe_child, snapshot_of, source_date
from b2p.manifests import Snapshot
from b2p.registry import data_dir

LAYER = "construction-cost-bps"
# Census BPS annual county files, https://www2.census.gov/econ/bps/County/co{YYYY}a.txt
# (opened 2026-10-04; each about 369 to 375 KB).
DEFAULT_BASE = "https://www2.census.gov/econ/bps"
YEARS = range(2015, 2026)
MAX_BYTES = 2_000_000
FLORIDA = "12"
COUNTY_COUNT = 67
# The two header rows of every annual file 2015 to 2025, as read on 2026-10-04.
HEADER = (
    "Survey,FIPS,FIPS,Region,Division,County,,1-unit,,,2-units,,,3-4 units,,,"
    "5+ units,,,1-unit rep,,,2-units rep,,,3-4 units rep,,, 5+units rep",
    "Date,State,County,Code,Code,Name," + ",".join(["Bldgs,Units,Value"] * 8),
)
# Layout https://www2.census.gov/econ/bps/Documentation/cntyasc.pdf: fields 7 to 18
# are "Estimates with Imputation" (Bldgs, Units, Valuation for 101, 103, 104, 105).
STRUCTURES = ("1-unit", "2-units", "3-4 units", "5+ units")
FIELD_COUNT = 30
Row = tuple[int, str, str, int, int, int]


def _number(text: str, year: int, line: int) -> int:
    if not text.isdigit():
        raise ValueError(f"co{year}a.txt line {line}: {text!r} is not a whole number")
    return int(text)


def parse_bps(text: str, year: int) -> list[Row]:
    """Return (year, county_fips, structure, bldgs, units, value) Florida rows.

    The two header rows must match HEADER exactly, so an HTML error page is refused;
    blank lines are skipped. Raise ValueError unless every row has 30 fields, the
    file's survey year, whole numbers, and each of the 67 Florida counties once.
    """
    lines = text.splitlines()
    if tuple(ln.rstrip() for ln in lines[:2]) != HEADER:
        raise ValueError(f"co{year}a.txt does not start with the BPS county header")
    rows: list[Row] = []
    seen: set[str] = set()
    for number, line in enumerate(lines[2:], start=3):
        if not line.strip():
            continue
        cells = [c.strip() for c in line.split(",")]
        if len(cells) != FIELD_COUNT:
            raise ValueError(
                f"co{year}a.txt line {number} has {len(cells)} fields, not 30"
            )
        if cells[0] != str(year):
            raise ValueError(
                f"co{year}a.txt line {number} has survey year {cells[0]!r}"
            )
        if cells[1] != FLORIDA:
            continue
        fips = FLORIDA + cells[2]
        if fips in seen:
            raise ValueError(f"co{year}a.txt lists county {fips} twice")
        seen.add(fips)
        values = [_number(c, year, number) for c in cells[6:18]]
        for i, structure in enumerate(STRUCTURES):
            bldgs, units, value = values[3 * i : 3 * i + 3]
            rows.append((year, fips, structure, bldgs, units, value))
    if len(seen) != COUNTY_COUNT:
        raise ValueError(
            f"co{year}a.txt holds {len(seen)} Florida counties, not {COUNTY_COUNT}"
        )
    return rows


def _read(base: str, year: int, root: Path) -> tuple[list[Row], dt.date]:
    """Download one annual file, parse it and delete it (and any part file) whatever
    happens."""
    name = f"co{year}a.txt"
    dest = safe_child(root, f"tmp/{LAYER}/{name}")
    part = dest.with_name(dest.name + ".part")
    part.unlink(missing_ok=True)  # never resume a part file from an earlier run
    try:
        got = download(
            f"{base.rstrip('/')}/County/{name}",
            dest,
            root=root,
            max_bytes=MAX_BYTES,
            allow_local_http=is_loopback_url(base),
        )
    finally:
        part.unlink(missing_ok=True)
    try:
        date = source_date(got, name)
        raw = got.path.read_bytes()
    finally:
        got.path.unlink(missing_ok=True)
    try:
        text = raw.decode("ascii")
    except UnicodeDecodeError as exc:
        raise ValueError(
            f"{name} is not plain ASCII text; the old data is kept"
        ) from exc
    return parse_bps(text, year), date


def fetch(out_dir: Path, counties: list[int] | None = None) -> Snapshot:
    """Write out_dir/construction-cost-bps.parquet; counties is ignored (statewide)."""
    base = os.environ.get("B2P_CONSTRUCTION_COST_BPS_BASE_URL", "").strip()
    base = base or DEFAULT_BASE
    root = data_dir()
    rows: list[Row] = []
    dates: list[dt.date] = []
    try:
        for year in YEARS:
            got, modified = _read(base, year, root)
            rows += got
            dates.append(modified)
    finally:
        _remove_empty(root / "tmp" / LAYER, root)
    years, fips, structure, bldgs, units, value = (
        list(c) for c in zip(*rows, strict=True)
    )
    per_unit = [v / u if u else None for v, u in zip(value, units, strict=True)]
    table = pa.table(
        {
            "year": pa.array(years, pa.int16()),
            "county_fips": pa.array(fips, pa.string()),
            "structure": pa.array(structure, pa.string()),
            "bldgs": pa.array(bldgs, pa.int64()),
            "units": pa.array(units, pa.int64()),
            "value_usd": pa.array(value, pa.int64()),
            "value_per_unit": pa.array(per_unit, pa.float64()),
        }
    ).sort_by(
        [
            ("year", "ascending"),
            ("county_fips", "ascending"),
            ("structure", "ascending"),
        ]
    )
    pq.write_table(table, out_dir / f"{LAYER}.parquet")
    return snapshot_of(out_dir, max(dates))


def _remove_empty(folder: Path, root: Path) -> None:
    """Remove the download folder and an empty tmp folder above it, nothing else."""
    for path in (folder, folder.parent):
        if path != root and path.is_dir() and not any(path.iterdir()):
            path.rmdir()
