"""This script fetches the Census Population Estimates Program (PEP) county housing-unit
estimates for Florida, keeps the Alachua July 1 estimates of 2014 to 2025 (06-DESIGN
D-1.4: H0, the housing stock of a stock-row numerator match) and deletes the workbooks.
Session V20 made it (WP3, STATUS "V20 WP3 decisions" Q-W3-3); b2p data fetch
housing-units-pep --counties 11 runs it. Step 2 session A (team lead 2026-11-28)
made it take any county on the statewide server (B2P_STATEWIDE=1, b2p.fetch_scope):
each workbook is read once and each county's line goes to its own partition.

Two keyless workbooks on www2.census.gov: CO-EST2019-ANNHU-12.xlsx (vintage 2019,
July 1 2010 to 2019) and CO-EST2025-HU-12.xlsx (vintage 2025, July 1 2020 to 2025;
it replaced vintage 2024 on 2026-12-06, when the statewide fit moved to the years
2021-2025: one vintage per decade, the latest, as Census advises, since each new
vintage revises the earlier years).
Each is one catalogue entry (kind pep-housing-units) dated by its HTTP Last-Modified,
with the sha256 of the workbook as downloaded; a workbook over MAX_BYTES is refused,
and one without exactly one Alachua line is refused.
"""

import datetime as dt
import os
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
)
from b2p.fetch_scope import county_name, fetch_counties
from b2p.io import atomic_path
from b2p.manifests import Snapshot
from b2p.registry import data_dir
from b2p.vintage import NOT_FOUND, PEP, AsOf, Catalogue, VintageInput, with_catalogue
from b2p.xlsx_rows import read_rows

LAYER = PEP
ALACHUA = 11
LINE = ".Alachua County, Florida"
BASE = "https://www2.census.gov"
# (vintage, path): the two Florida county tables (folder listing read 2026-11-15:
# 17,857 bytes, Last-Modified 2020-05-21; HTTP HEAD read 2026-12-06: 17,037 bytes,
# Last-Modified 2026-05-14)
FILES = (
    ("2019", "/programs-surveys/popest/tables/2010-2019/housing/totals/"
             "CO-EST2019-ANNHU-12.xlsx"),
    ("2025", "/programs-surveys/popest/tables/2020-2025/housing/totals/"
             "CO-EST2025-HU-12.xlsx"),
)  # fmt: skip
YEARS = range(2014, 2026)  # fit years 2015-2025 (the forward fit 2021-2025), 2014 start
MAX_BYTES = 100_000_000  # lead: every file under 100 MB, else stop and ask
MAX_UNZIPPED_BYTES = 5_000_000  # chosen, far above the real workbooks
MAX_ROWS, MAX_COLS = 200, 20  # the real sheets: 77 rows, at most 13 used columns
HEADER_ROW = 4  # 1-based: the row of the year headers in both workbooks
SCHEMA = pa.schema(
    [
        ("co_no", pa.int16()),
        ("input_id", pa.string()),
        ("file", pa.string()),
        ("vintage", pa.string()),
        ("year", pa.int16()),
        ("measure", pa.string()),
        ("value", pa.float64()),
    ]
)
_EVIDENCE = (
    "HTTP Last-Modified of {url} read {today}: the date the server copy was last "
    "written; the release date printed in the workbook is not read"
)


def _base() -> str:
    return (
        os.environ.get("B2P_HOUSING_UNITS_PEP_BASE_URL", "").strip().rstrip("/") or BASE
    )


def _get(path: str) -> Downloaded:
    base = _base()
    root = data_dir()
    dest = safe_child(root, f"tmp/{LAYER}/{path.rsplit('/', 1)[-1]}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.with_name(dest.name + ".part").unlink(missing_ok=True)
    got = download(base + path, dest, root=root, max_bytes=MAX_BYTES,
                   allow_local_http=is_loopback_url(base))  # fmt: skip
    try:
        check_zip(got.path, MAX_UNZIPPED_BYTES)
    except Exception:
        got.path.unlink(missing_ok=True)
        raise
    return got


def line_of(co_no: int) -> str:
    """The workbook's line label of a county: "." + its Census name + ", Florida"."""
    return LINE if co_no == ALACHUA else f".{county_name(co_no, full=True)}, Florida"


def parse(path: Path) -> dict[int, float]:
    """Return {year: July 1 housing units} of the Alachua line; raise ValueError
    unless exactly one Alachua line and integer year headers exist."""
    return parse_lines(path, [LINE])[LINE]


def parse_lines(path: Path, lines: list[str]) -> dict[str, dict[int, float]]:
    """Return {line: {year: July 1 housing units}} of each county line; raise
    ValueError unless each line is there exactly once and integer year headers
    exist."""
    import openpyxl  # type: ignore[import-untyped]

    wb = openpyxl.load_workbook(path, read_only=True)
    try:
        sheet = wb.sheetnames[0]
    finally:
        wb.close()
    rows = read_rows(path, sheet, MAX_ROWS, MAX_COLS)
    head = rows[HEADER_ROW - 1]
    cols = {int(v): i for i, v in enumerate(head) if isinstance(v, int) and v > 1900}
    if not cols:
        raise ValueError(f"{path.name}: no year headers in row {HEADER_ROW}")
    result: dict[str, dict[int, float]] = {}
    for line in lines:
        who = "Alachua" if line == LINE else line[1:].removesuffix(", Florida")
        hits = [r for r in rows if r and isinstance(r[0], str) and r[0].strip() == line]
        if len(hits) != 1:
            raise ValueError(f"{path.name}: {len(hits)} {who} lines, not 1")
        out: dict[int, float] = {}
        for year, i in cols.items():
            v: Any = hits[0][i]
            if not isinstance(v, int | float) or v <= 0:
                raise ValueError(
                    f"{path.name}: {who} {year} is not a positive count: {v}"
                )
            out[year] = float(v)
        result[line] = out
    return result


def fetch(out_dir: Path, counties: list[int] | None = None) -> Snapshot:
    """Write out_dir/co_no=<n>/part.parquet with the July 1 estimates of each county
    asked (Alachua only off the statewide server, b2p.fetch_scope)."""
    numbers = fetch_counties(LAYER, counties)
    lines = {co: line_of(co) for co in numbers}
    today = dt.date.today().isoformat()
    records: dict[int, list[dict[str, Any]]] = {co: [] for co in numbers}
    done: dict[int, list[VintageInput]] = {co: [] for co in numbers}
    for vintage, path in FILES:
        got = _get(path)
        try:
            by_line = parse_lines(got.path, list(lines.values()))
        finally:
            got.path.unlink(missing_ok=True)
        name = path.rsplit("/", 1)[-1]
        stem = name.removesuffix(".xlsx").lower()
        iid = f"{LAYER}-{stem}"
        url = BASE + path
        asof: AsOf = got.last_modified if got.last_modified is not None else NOT_FOUND
        for co, line in lines.items():
            values = by_line[line]
            kept = {y: v for y, v in values.items() if y in YEARS}
            records[co] += [
                {"co_no": co, "input_id": iid, "file": stem, "vintage": vintage,
                 "year": y, "measure": "housing_units_july_1", "value": v}
                for y, v in sorted(kept.items())
            ]  # fmt: skip
            done[co].append(
                VintageInput(
                    input_id=iid, layer=LAYER, kind="pep-housing-units",
                    vintage=vintage, roll_year=int(vintage), file=stem, url=url,
                    bytes=got.bytes, sha256=got.sha256, asof=asof,
                    asof_evidence=_EVIDENCE.format(url=url, today=today),
                    rows=len(kept), distinct_ids=1,
                    http_last_modified="" if got.last_modified is None
                    else got.last_modified.isoformat(),
                    details={"line": line,
                             "years_in_file": [str(y) for y in sorted(values)],
                             "years_kept": [str(y) for y in sorted(kept)],
                             "sha256_of": "the workbook as downloaded"},
                )
            )  # fmt: skip
    folder = data_dir() / "tmp" / LAYER
    if folder.is_dir() and not any(folder.iterdir()):
        folder.rmdir()
    dates = []
    for co in numbers:
        schema = with_catalogue(SCHEMA, Catalogue(inputs=done[co], skipped=[]))
        part = out_dir / f"co_no={co}" / "part.parquet"
        part.parent.mkdir(parents=True)
        with atomic_path(part) as dest:
            pq.write_table(pa.Table.from_pylist(records[co], schema=schema), dest)
        dates += [v.asof for v in done[co] if isinstance(v.asof, dt.date)]
    if not dates:
        raise ValueError(f"no fetched {LAYER} workbook has an as-of date; refused")
    return snapshot_of(out_dir, max(dates))
