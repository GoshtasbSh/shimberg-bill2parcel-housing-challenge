"""This script fetches the ACS 5-year B25031 and B25111 Alachua lines of 2018 to 2020
(06-DESIGN D-1.38, rent ending t-2 for origins 2020 to 2022) from the keyless
sequence-based summary files on www2.census.gov, since the table-based files of those
years answer HTTP 404 (census-vintages, V15). Session V20 made it (STATUS "V20 ACS
2018-2020 (A2)"); b2p data fetch census-seq-vintages --counties 11 runs it. Step 2
session A (team lead 2026-11-28) made it take any county on the statewide server
(B2P_STATEWIDE=1, b2p.fetch_scope): each file is downloaded once and each county's row
goes to its own partition.

Per year: the sequence/table lookup gives each table's sequence and start position,
the Florida geography file gives the Alachua county row's LOGRECNO (SUMLEVEL 050,
COUNTY 001), and the e and m files of the sequence zip give the estimate and margin
cells. Only the Alachua row is kept; the lookup, geography file and zips are deleted
after parsing, each raw file's sha256 recorded in data.lock (the zip's on the entry,
the lookup's and geography file's as support rows, b2p.vintage.SupportFile). Each
(year, table) is one catalogue entry (kind acs-county-line) dated by its zip's HTTP
Last-Modified, with the same measure names as census-vintages (<table>_E001,
<table>_M001, ...). Every file stays under MAX_BYTES.
"""

import csv
import datetime as dt
import io
import os
import zipfile
from pathlib import Path
from typing import Any

import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.parquet as pq  # type: ignore[import-untyped]
from b2p.acs_summary import cell
from b2p.download import Downloaded, download, is_loopback_url, safe_child, snapshot_of
from b2p.fetch_scope import county_fips, fetch_counties
from b2p.io import atomic_path
from b2p.manifests import Snapshot
from b2p.registry import data_dir
from b2p.vintage import (
    NOT_FOUND,
    SEQ,
    AsOf,
    Catalogue,
    SupportFile,
    VintageInput,
    with_catalogue,
)

LAYER = SEQ
ALACHUA, STATE, COUNTY = 11, "12", "001"
YEARS = (2018, 2019, 2020)  # ACS 5-year ending t-2 of origins 2020 to 2022
BASE = "https://www2.census.gov/programs-surveys/acs/summary_file"
LOOKUP = "/{y}/documentation/user_tools/ACS_5yr_Seq_Table_Number_Lookup.txt"
FOLDER = "/{y}/data/5_year_seq_by_state/Florida/All_Geographies_Not_Tracts_Block_Groups"
TABLES = (("B25031", 7), ("B25111", 11))  # cell counts as in census-vintages
MAX_BYTES = 100_000_000  # lead: every file under 100 MB, else stop and ask
SCHEMA = pa.schema(
    [
        ("co_no", pa.int16()),
        ("input_id", pa.string()),
        ("file", pa.string()),
        ("vintage", pa.string()),
        ("measure", pa.string()),
        ("value", pa.float64()),
        ("value_text", pa.string()),
    ]
)
_EVIDENCE = (
    "HTTP Last-Modified of {url} read {today}: the date the server copy was last "
    "written; it can fall before or after the Census first-release date (a re-post "
    "moves it later), and the release date is not read"
)


def _base() -> str:
    return (
        os.environ.get("B2P_CENSUS_SEQ_VINTAGES_BASE_URL", "").strip().rstrip("/")
        or BASE
    )


def _get(path: str, name: str) -> tuple[bytes, Downloaded]:
    """Download base + path to the data tmp folder, read it, delete it."""
    base = _base()
    root = data_dir()
    dest = safe_child(root, f"tmp/{LAYER}/{name}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    got = download(base + path, dest, root=root, max_bytes=MAX_BYTES,
                   allow_local_http=is_loopback_url(base))  # fmt: skip
    try:
        return got.path.read_bytes(), got
    finally:
        got.path.unlink(missing_ok=True)


def positions(lookup: bytes) -> dict[str, tuple[int, int]]:
    """Return {table: (sequence, 1-based start position)} of the two tables; raise
    ValueError when one is missing or its cell count differs from TABLES."""
    out: dict[str, tuple[int, int]] = {}
    want = dict(TABLES)
    for r in csv.reader(io.StringIO(lookup.decode("latin-1"))):
        if len(r) > 5 and r[1] in want and r[4].strip():
            cells = int(r[5].split()[0])
            if cells != want[r[1]]:
                raise ValueError(f"{r[1]} has {cells} cells, not {want[r[1]]}")
            out[r[1]] = (int(r[2]), int(r[4]))
    lost = sorted(set(want) - set(out))
    if lost:
        raise ValueError(f"the lookup file lacks {', '.join(lost)}")
    return out


def county_logrecnos(geo: bytes, codes: list[str]) -> dict[str, str]:
    """Return {county code: LOGRECNO} of the county rows (SUMLEVEL 050, STATE 12,
    component 00) of the given 3-digit codes; raise ValueError unless each code has
    exactly one row."""
    want = set(codes)
    hits: dict[str, list[str]] = {c: [] for c in codes}
    for r in csv.reader(io.StringIO(geo.decode("latin-1"))):
        if (len(r) > 10 and r[2] == "050" and r[3] == "00" and r[9] == STATE
                and r[10] in want):  # fmt: skip
            hits[r[10]].append(r[4])
    for code, found in hits.items():
        if len(found) != 1:
            who = "Alachua" if code == COUNTY else f"county {code}"
            raise ValueError(f"{len(found)} {who} county rows in the geography file")
    return {c: v[0] for c, v in hits.items()}


def alachua_logrecno(geo: bytes) -> str:
    """Return the LOGRECNO of the Alachua county row (SUMLEVEL 050, STATE 12, COUNTY
    001, component 00); raise ValueError unless exactly one row matches."""
    return county_logrecnos(geo, [COUNTY])[COUNTY]


def _rows(text: str, logrecs: set[str]) -> dict[str, list[str]]:
    """Return {LOGRECNO: row} of the given LOGRECNOs in one pass over a sequence
    file (component 000); ValueError unless each has exactly one row."""
    hits: dict[str, list[list[str]]] = {r: [] for r in logrecs}
    for line in text.splitlines():
        f = line.split(",")
        if len(f) > 5 and f[5] in hits and f[3] == "000":
            hits[f[5]].append(f)
    for logrec, found in hits.items():
        if len(found) != 1:
            raise ValueError(f"{len(found)} rows for LOGRECNO {logrec}")
    return {r: v[0] for r, v in hits.items()}


def _cell(text: str) -> tuple[float | None, str | None]:
    t = text.strip()
    if t in ("", "."):
        return None, f"NOT FOUND: {t or 'empty'!r} in the sequence file (suppressed)"
    value, why = cell(t)
    return (None if value is None else float(value)), why


def _dated(got: Downloaded) -> AsOf:
    return got.last_modified if got.last_modified is not None else NOT_FOUND


def _year(
    year: int, today: str, counties: list[int] | None = None
) -> dict[int, tuple[list[dict[str, Any]], list[VintageInput]]]:
    """Each county's rows and catalogue entries of one year (default Alachua)."""
    counties = counties or [ALACHUA]
    lookup, lk = _get(LOOKUP.format(y=year), f"lookup-{year}.txt")
    folder = FOLDER.format(y=year)
    geo, gf = _get(f"{folder}/g{year}5fl.csv", f"g{year}5fl.csv")
    support = [
        SupportFile(source=f"{LAYER}-lookup-{year}", url=BASE + LOOKUP.format(y=year),
                    bytes=lk.bytes, sha256=lk.sha256, asof=_dated(lk)),
        SupportFile(source=f"{LAYER}-geo-{year}",
                    url=BASE + f"{folder}/g{year}5fl.csv", bytes=gf.bytes,
                    sha256=gf.sha256, asof=_dated(gf)),
    ]  # fmt: skip
    where = positions(lookup)
    codes = {co: county_fips(co)[2:] for co in counties}
    logrecs = county_logrecnos(geo, list(codes.values()))
    out: dict[int, tuple[list[dict[str, Any]], list[VintageInput]]] = {
        co: ([], []) for co in counties
    }
    for table, n in TABLES:
        seq, start = where[table]
        name = f"{year}5fl{seq:04d}000.zip"
        body, got = _get(f"{folder}/{name}", name)
        with zipfile.ZipFile(io.BytesIO(body)) as z:
            text = {k: z.read(f"{k}{year}5fl{seq:04d}000.txt").decode("latin-1")
                    for k in "em"}  # fmt: skip
        file, iid = f"acs5-{table.lower()}", f"{LAYER}-acs5-{table.lower()}-{year}"
        official = BASE + f"{folder}/{name}"
        asof: AsOf = got.last_modified if got.last_modified is not None else NOT_FOUND
        want = set(logrecs.values())
        by = {k: _rows(text[k], want) for k in "em"}
        for co, code in codes.items():
            logrec = logrecs[code]
            rows, items = out[co]
            line = {k: by[k][logrec] for k in "em"}
            for i in range(1, n + 1):
                for k in "em":
                    value, why = _cell(line[k][start - 1 + i - 1])
                    rows.append(
                        {"co_no": co, "input_id": iid, "file": file,
                         "vintage": str(year),
                         "measure": f"{table}_{k.upper()}{i:03d}",
                         "value": value, "value_text": why}
                    )  # fmt: skip
            items.append(
                VintageInput(
                    input_id=iid, layer=LAYER, kind="acs-county-line",
                    vintage=str(year), roll_year=year, file=file, url=official,
                    bytes=got.bytes,
                    sha256=got.sha256, asof=asof,
                    asof_evidence=_EVIDENCE.format(url=official, today=today),
                    rows=2 * n, distinct_ids=1,
                    http_last_modified="" if got.last_modified is None
                    else got.last_modified.isoformat(),
                    details={"logrecno": logrec, "sequence": seq,
                             "start_position": start, "lookup_sha256": lk.sha256,
                             "geo_sha256": gf.sha256,
                             "geo_file": f"g{year}5fl.csv",
                             "sha256_of": "the sequence zip as downloaded"},
                    support=support,
                )
            )  # fmt: skip
    return out


def fetch(out_dir: Path, counties: list[int] | None = None) -> Snapshot:
    """Write out_dir/co_no=<n>/part.parquet with the 2018 to 2020 ACS lines of each
    county asked (Alachua only off the statewide server, b2p.fetch_scope)."""
    numbers = fetch_counties(LAYER, counties)
    today = dt.date.today().isoformat()
    records: dict[int, list[dict[str, Any]]] = {co: [] for co in numbers}
    done: dict[int, list[VintageInput]] = {co: [] for co in numbers}
    for year in YEARS:
        for co, (rows, items) in _year(year, today, numbers).items():
            records[co] += rows
            done[co] += items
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
        raise ValueError(f"no fetched {LAYER} vintage has an as-of date; refused")
    return snapshot_of(out_dir, max(dates))
