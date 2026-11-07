"""This script fetches HUD FY2027 Fair Market Rents for Florida counties and ZIP codes.

It downloads the HUD county and Small Area workbooks, keeps the 67 Florida county rows
and the ZIP rows of Florida HUD areas, writes rents-hud.parquet and deletes the
workbooks. Session 03 made it; b2p data fetch rents-hud runs it.
"""

import datetime as dt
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
from b2p.xlsx_rows import read_rows

DEFAULT_BASE = "https://www.huduser.gov/portal/datasets/fmr/fmr2027"
COUNTY_FILE, COUNTY_SHEET = "FY27_FMRs.xlsx", "FY27_FMRs"
SAFMR_FILE, SAFMR_SHEET = "FY27_safmrs.xlsx", "SAFMRs"
# huduser.gov answers a non-browser agent with an empty HTTP 202 (a bot challenge).
USER_AGENT = "Mozilla/5.0 (compatible; bill2parcel-b2p)"
MAX_XLSX_BYTES = 10_000_000  # the files were 375,708 and 4,388,722 bytes on 2026-10-04
# Chosen, about twice the real Small Area file, which unpacked to 38,891,600 bytes (the
# county file to 2,884,282; 2026-10-05). The byte cap alone does not bound openpyxl: a
# review on 2026-10-05 found empty <c/> cells cost about 330 bytes each while parsed, so
# 20M of them would fit this cap and take about 6.6 GB, and 19M loose <x/> elements in
# sheetData took 1.7 GB. read_rows therefore counts every element first (check_cells:
# cells, shared strings, the elements inside each, and all others such as styles) and
# refuses a DTD, whose entities would grow past any byte cap.
MAX_UNZIPPED_BYTES = 80_000_000
# Chosen caps, not HUD figures: measured 2026-10-05, the Small Area sheet holds 51,872
# rows of 18 columns and the county sheet 4,765 rows of 14 columns. A row of any sheet
# may hold at most MAX_COLS cells.
MAX_ROWS = 100_000
MAX_COLS = 30
# Chosen, about twice the real Small Area workbook: 933,696 cells and 43,818 shared
# strings (977,514; the county workbook 80,072), counted 2026-10-05. Measured that day
# on throwaway files just under this cap: 66,101 rows of 30 full cells read in 7.8 s and
# 93 MB, 1,919,000 shared strings in 9.1 s and 281 MB; the real Small Area file read in
# 3.1 s and 122 MB. A 1,000,000-cell row is refused before openpyxl opens the file.
# The other elements are capped at 200,000 (the real file holds 96,122): 199,000 <xf/>
# read in 1.5 s and 163 MB; 6,400 rows of 30 cells of 100 elements each (78 MB
# unpacked) in 11.3 s and 42 MB (2026-10-05).
MAX_CELLS = 2_000_000
HEADER_ROWS = 10  # the header must be in the first rows; a title row above is skipped
FISCAL_YEAR = 2027
EFFECTIVE = dt.date(2026, 10, 1)  # 91 FR 56156
FL_COUNTIES = 67
RENTS = [f"fmr_{n}" for n in range(5)]
COUNTY_COLS = ["stusps", "hud_area_code", "hud_area_name", "fips", *RENTS]
SAFMR_COLS = ["ZIP Code", "HUD Area Code", "HUD Fair Market Rent Area Name"]
SAFMR_RENTS = [f"SAFMR {n}BR" for n in range(5)]
_FL_FIPS = re.compile(r"12\d{8}")
_ZIP = re.compile(r"\d{5}")
SCHEMA = pa.schema(
    [("kind", pa.string()), ("county_fips", pa.string()), ("zip", pa.string())]
    + [("hud_area_code", pa.string()), ("hud_area_name", pa.string())]
    + [(name, pa.int32()) for name in RENTS]
    + [("fiscal_year", pa.int16()), ("effective_date", pa.date32())]
)


def _get(base: str, name: str) -> Downloaded:
    """Download base/name to tmp/<name> in the data folder; refuse an empty answer."""
    root = data_dir()
    dest = safe_child(root, f"tmp/{name}")
    dest.with_name(dest.name + ".part").unlink(missing_ok=True)  # no stale resume
    got = download(
        f"{base.rstrip('/')}/{name}",
        dest,
        root=root,
        max_bytes=MAX_XLSX_BYTES,
        allow_local_http=is_loopback_url(base),
        user_agent=USER_AGENT,
    )
    if got.bytes == 0:
        got.path.unlink(missing_ok=True)
        raise ValueError(
            f"HUD sent an empty answer for {name} (huduser.gov answers a bot "
            "challenge with HTTP 202 and no body); the old data is kept"
        )
    return got


def _cells(path: Path, sheet: str) -> list[tuple[Any, ...]]:
    """Return the rows of one sheet within the row and column caps; refuse an
    unreadable or oversize workbook."""
    check_zip(path, MAX_UNZIPPED_BYTES)
    return read_rows(path, sheet, MAX_ROWS, MAX_COLS, MAX_CELLS)


def _name(value: Any) -> str:
    """Return a header cell with line breaks and repeated spaces made single spaces."""
    return " ".join(str(value).split()) if value is not None else ""


def _records(path: Path, sheet: str, wanted: list[str]) -> list[dict[str, Any]]:
    """Return the data rows under the header row as dicts of the wanted columns."""
    rows = _cells(path, sheet)
    best: list[str] = wanted
    for i, row in enumerate(rows[:HEADER_ROWS]):
        names = [_name(v) for v in row]
        missing = [w for w in wanted if w not in names]
        if not missing:
            at = {w: names.index(w) for w in wanted}
            body = (r for r in rows[i + 1 :] if any(v not in (None, "") for v in r))
            return [
                {w: r[j] if j < len(r) else None for w, j in at.items()} for r in body
            ]
        best = min(best, missing, key=len)
    raise ValueError(
        f"{path.name} sheet {sheet!r}: no header row in the first {HEADER_ROWS} rows "
        f"has the columns {best}; the old data is kept"
    )


def _rent(value: Any, where: str) -> int | None:
    """Return a whole-dollar rent; a blank cell is None, never 0; else refuse."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    raise ValueError(
        f"{where}: rent {value!r} is not a whole number of dollars; old data is kept"
    )


def _text(value: Any) -> str:
    return "" if value is None else str(value).strip()


def _zip(value: Any, where: str) -> str:
    """Return a five-digit ZIP; a number lost its leading zeros in Excel, so pad it."""
    text = f"{value:05d}" if isinstance(value, int) else _text(value)
    if not _ZIP.fullmatch(text):
        raise ValueError(f"{where}: ZIP {value!r} is not five digits; old data is kept")
    return text


def _counties(path: Path) -> list[dict[str, Any]]:
    """Return the Florida county rows, checked to be the 67 counties once each."""
    out: dict[str, dict[str, Any]] = {}
    for rec in _records(path, COUNTY_SHEET, COUNTY_COLS):
        if _text(rec["stusps"]) != "FL":
            continue
        fips = _text(rec["fips"])
        if not _FL_FIPS.fullmatch(fips):
            raise ValueError(f"{path.name}: Florida fips {fips!r} is not 12 + 8 digits")
        if fips[:5] in out:
            raise ValueError(f"{path.name}: county {fips[:5]} appears more than once")
        rents = {r: _rent(rec[r], f"{path.name} {fips} {r}") for r in RENTS}
        out[fips[:5]] = {"kind": "county", "county_fips": fips[:5], "zip": None}
        out[fips[:5]] |= {"hud_area_code": _text(rec["hud_area_code"])}
        out[fips[:5]] |= {"hud_area_name": _text(rec["hud_area_name"]), **rents}
    if len(out) != FL_COUNTIES:
        raise ValueError(
            f"{path.name} has {len(out)} Florida counties, expected {FL_COUNTIES}; "
            "the old data is kept"
        )
    return [out[k] for k in sorted(out)]


def _zips(path: Path, areas: set[str]) -> list[dict[str, Any]]:
    """Return the Small Area rows of the given HUD areas, one per area and ZIP."""
    out: dict[tuple[str, str], dict[str, Any]] = {}
    for rec in _records(path, SAFMR_SHEET, SAFMR_COLS + SAFMR_RENTS):
        area = _text(rec["HUD Area Code"])
        if area not in areas:
            continue
        where = f"{path.name} {area}"
        code = _zip(rec["ZIP Code"], where)
        if (area, code) in out:
            raise ValueError(f"{where}: ZIP {code} appears more than once")
        rents = {
            r: _rent(rec[s], f"{where} {code} {s}")
            for r, s in zip(RENTS, SAFMR_RENTS, strict=True)
        }
        name = _text(rec["HUD Fair Market Rent Area Name"])
        out[area, code] = {"kind": "zip", "county_fips": None, "zip": code}
        out[area, code] |= {"hud_area_code": area, "hud_area_name": name, **rents}
    if not out:
        raise ValueError(f"{path.name} has no ZIP rows for Florida HUD areas")
    return [out[k] for k in sorted(out)]


def fetch(out_dir: Path, counties: list[int] | None = None) -> Snapshot:
    """Write out_dir/rents-hud.parquet; counties is ignored (always all of Florida)."""
    base = os.environ.get("B2P_RENTS_HUD_BASE_URL", "").strip() or DEFAULT_BASE
    got: list[Downloaded] = []
    try:
        for name in (COUNTY_FILE, SAFMR_FILE):
            got.append(_get(base, name))
        dates = [source_date(g, g.path.name) for g in got]
        rows = _counties(got[0].path)
        rows += _zips(got[1].path, {r["hud_area_code"] for r in rows})
    finally:
        for item in got:
            item.path.unlink(missing_ok=True)
    fixed = {"fiscal_year": FISCAL_YEAR, "effective_date": EFFECTIVE}
    table = pa.Table.from_pylist([r | fixed for r in rows], schema=SCHEMA)
    pq.write_table(table, out_dir / "rents-hud.parquet")
    return snapshot_of(out_dir, max(dates))
