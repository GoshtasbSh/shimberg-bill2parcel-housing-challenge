"""This script fetches the Census vintage inputs of the backtest origins 2020 to 2025
(06-DESIGN D-1.38) for Alachua: the ACS 5-year county line of B25031 and B25111 ending
t-2 (Range requests on the table-based summary files) and the BPS county file of t-1
year to date through November (co<yy>11y.txt, "11-month", team lead 2026-11-09);
for origins 2020 to 2022 also the annual t-1 file (co<yyyy>a.txt, round 3, team lead
2026-11-09), since the 2019 to 2021 11-month files have no Alachua line.
Session V15 made it; b2p data fetch census-vintages --counties 11 runs it. Step 2
session A (team lead 2026-11-28) made it take any county on the statewide server
(B2P_STATEWIDE=1, b2p.fetch_scope): each file is read once for all the counties asked,
and each county gets its own partition and catalogue.

Each vintage object is one catalogue entry (b2p.vintage, kind acs-county-line,
bps-11month or bps-annual) with its URL, sha256, bytes, http_last_modified and as-of
(the file's HTTP Last-Modified: the date the server copy was last written, which can
fall before or after the Census first-release date, since a re-post moves it later; the
release date is not read), so the registry writes one data.lock row per object. A
vintage the server does not have (HTTP 404), or an 11-month file with no Alachua line,
is listed as skipped with the reason and never replaced by another vintage. Raw BPS
files are deleted after parsing; the ACS files are never downloaded whole.
"""

import datetime as dt
import hashlib
import importlib.util
import os
import urllib.error
from pathlib import Path
from typing import Any

import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.parquet as pq  # type: ignore[import-untyped]
from b2p.acs_summary import RangeStats, cell, read_lines
from b2p.download import download, is_loopback_url, safe_child, snapshot_of
from b2p.fetch_scope import county_fips, county_name, fetch_counties
from b2p.io import atomic_path
from b2p.manifests import Snapshot
from b2p.registry import data_dir
from b2p.vintage import (
    ANNUAL_BPS_ORIGINS,
    CENSUS,
    NOT_FOUND,
    AsOf,
    Catalogue,
    SkippedVintage,
    VintageInput,
    with_catalogue,
)

LAYER = CENSUS
ALACHUA, FIPS, GEO = 11, "12001", "0500000US12001"


def geo_id(co_no: int) -> str:
    """The ACS county GEO_ID of a DOR county number (0500000US + its FIPS)."""
    return "0500000US" + county_fips(co_no)


ORIGINS = range(2020, 2026)
ACS_YEARS = tuple(t - 2 for t in ORIGINS)  # 5-year ending t-2: 2018 to 2023
BPS_YEARS = tuple(t - 1 for t in ORIGINS)  # 11-month t-1: 2019 to 2024
ANNUAL_YEARS = tuple(sorted(t - 1 for t in ANNUAL_BPS_ORIGINS))  # annual: 2019-2021
ACS_BASE = "https://www2.census.gov/programs-surveys/acs/summary_file"
BPS_BASE = "https://www2.census.gov/econ/bps"
# Cell counts per table, as in rents-acs (ACS20245YR_Table_Shells.txt, read
# 2026-11-07); a vintage whose header row has other cells is refused by read_lines.
TABLES = (("B25031", 7), ("B25111", 11))
BPS_MAX = 2_000_000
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


def _bps_parser() -> Any:
    """Return parse_bps of the construction-cost-bps fetch (one BPS layout check)."""
    path = Path(__file__).resolve().parent.parent / "construction-cost-bps" / "fetch.py"
    spec = importlib.util.spec_from_file_location("_bps_fetch", path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.parse_bps


def _base(env: str, default: str) -> str:
    """Return the base read: the env override (a loopback test server) or default.
    The catalogue and data.lock always record the official URL (default base)."""
    return (os.environ.get(env, "").strip() or default).rstrip("/")


def _acs_path(year: int, table: str) -> str:
    return f"/{year}/table-based-SF/data/5YRData/acsdt5y{year}-{table.lower()}.dat"


def _asof(modified: dt.date | None) -> AsOf:
    return modified if modified is not None else NOT_FOUND


def _http(modified: dt.date | None) -> str:
    """Return the Last-Modified date as text for the catalogue, '' when none came."""
    return "" if modified is None else modified.isoformat()


def bps_name(year: int) -> str:
    """Return the BPS county file of a year to date through November: co<yy>11y.txt
    (names checked on https://www2.census.gov/econ/bps/County/, read 2026-11-09)."""
    return f"co{year % 100:02d}11y.txt"


def annual_name(year: int) -> str:
    """Return the BPS annual county file of a year: co<yyyy>a.txt (as the
    construction-cost-bps layer reads; https://www2.census.gov/econ/bps/County/)."""
    return f"co{year}a.txt"


def annual_layout(text: str, year: int) -> str:
    """Return an 11-month file with its survey date <year>11 written as <year>, the
    layout parse_bps checks; any other survey date is refused (not that file)."""
    lines = text.splitlines()
    out = lines[:2]
    for number, line in enumerate(lines[2:], start=3):
        if not line.strip():
            out.append(line)
            continue
        head, sep, rest = line.partition(",")
        if head.strip() != f"{year}11":
            raise ValueError(
                f"{bps_name(year)} line {number} has survey date {head.strip()!r}, "
                f"not {year}11 (January to November {year})"
            )
        out.append(f"{year}{sep}{rest}")
    return "\n".join(out) + "\n"


def _acs(
    year: int, table: str, n: int, today: str, counties: list[int]
) -> dict[int, tuple[list[dict[str, Any]], VintageInput] | SkippedVintage]:
    """Read the county lines of one ACS table and year in one pass (Range requests)
    and return each county's rows and catalogue entry, or its skip when the file has
    no line for it (NOT FOUND, nothing stands in)."""
    path = _acs_path(year, table)
    url = _base("B2P_CENSUS_VINTAGES_ACS_BASE_URL", ACS_BASE) + path
    official = ACS_BASE + path
    header = ["GEO_ID"] + [f"{table}_{k}{i:03d}" for i in range(1, n + 1) for k in "EM"]
    stats = RangeStats()
    geos = {co: geo_id(co) for co in counties}
    found = read_lines(
        url, header, list(geos.values()), allow_local=is_loopback_url(url),
        stats=stats,
    )  # fmt: skip
    file, iid = f"acs5-{table.lower()}", f"{LAYER}-acs5-{table.lower()}-{year}"
    out: dict[int, tuple[list[dict[str, Any]], VintageInput] | SkippedVintage] = {}
    for co, geo in geos.items():
        fields = found.lines[geo]
        if fields is None:
            if counties == [ALACHUA]:
                raise ValueError(f"{url}: no Alachua line {GEO}")
            out[co] = SkippedVintage(
                layer=LAYER, vintage=str(year), file=file, url=official, bytes=None,
                reason=f"NOT FOUND: {official} has no line {geo} "
                f"({county_name(co)}); no other vintage stands in",
            )  # fmt: skip
            continue
        body = ("|".join(header) + "\n" + "|".join(fields) + "\n").encode("ascii")
        rows = []
        for name, text in zip(header[1:], fields[1:], strict=True):
            value, why = cell(text)
            rows.append(
                {"co_no": co, "input_id": iid, "file": file, "vintage": str(year),
                 "measure": name, "value": None if value is None else float(value),
                 "value_text": why}
            )  # fmt: skip
        what = (
            "the header row and the Alachua line as read"
            if co == ALACHUA
            else f"the header row and the {county_name(co)} line as read"
        )
        details: dict[str, str | int | list[str]] = {
            "geo_id": geo,
            "file_bytes": found.size,
            "requests": stats.requests,
            "sha256_of": what,
        }
        if len(geos) > 1:
            details["read_with"] = len(geos)  # bytes and requests of one shared read
        item = VintageInput(
            input_id=iid, layer=LAYER, kind="acs-county-line", vintage=str(year),
            roll_year=year, file=file, url=official, bytes=stats.bytes,
            sha256=hashlib.sha256(body).hexdigest(), asof=_asof(found.modified),
            asof_evidence=_EVIDENCE.format(url=official, today=today),
            rows=len(rows), distinct_ids=1, http_last_modified=_http(found.modified),
            details=details,
        )  # fmt: skip
        out[co] = (rows, item)
    return out


def florida_counties(text: str) -> list[str]:
    """Return the Florida county codes the data lines of a BPS county file list."""
    found = []
    for line in text.splitlines()[2:]:
        cells = [c.strip() for c in line.split(",")]
        if len(cells) > 2 and cells[1] == "12":
            found.append(cells[2])
    return found


def _bps(
    year: int, root: Path, today: str, counties: list[int], annual: bool = False
) -> dict[int, tuple[list[dict[str, Any]], VintageInput] | SkippedVintage]:
    """Download one BPS county file once and return each county's rows and catalogue
    entry, or its skip when an 11-month file has no line for it."""
    name = annual_name(year) if annual else bps_name(year)
    file = "bps-annual" if annual else "bps-11month"
    url = _base("B2P_CENSUS_VINTAGES_BPS_BASE_URL", BPS_BASE) + f"/County/{name}"
    official = f"{BPS_BASE}/County/{name}"
    dest = safe_child(root, f"tmp/{LAYER}/{name}")
    dest.with_name(dest.name + ".part").unlink(missing_ok=True)
    got = download(
        url, dest, root=root, max_bytes=BPS_MAX, allow_local_http=is_loopback_url(url)
    )
    try:
        text = got.path.read_bytes().decode("ascii")
    finally:
        got.path.unlink(missing_ok=True)
    listed = florida_counties(text)
    parsed_all: list[Any] | None = None
    out: dict[int, tuple[list[dict[str, Any]], VintageInput] | SkippedVintage] = {}
    for co in counties:
        fips = county_fips(co)
        place = "Alachua" if co == ALACHUA else county_name(co)
        partial = year + 1 in ANNUAL_BPS_ORIGINS  # 26 of 67 counties (round 3)
        if not annual and partial and fips[2:] in listed:
            # one rule for every county: origins 2020 to 2022 read the annual file
            # (team lead 2026-11-09), so a county the partial file lists is skipped too
            out[co] = SkippedVintage(
                layer=LAYER, vintage=str(year), file=file, url=official,
                bytes=got.bytes,
                reason=(
                    f"not used: {name} (sha256 {got.sha256}) lists {place} but only "
                    f"{len(set(listed))} of 67 Florida counties; origin {year + 1} "
                    f"reads the annual {annual_name(year)} for every county (team "
                    "lead 2026-11-09, one rule statewide)"
                ),
            )  # fmt: skip
            continue
        if not annual and fips[2:] not in listed:
            # co1911y.txt to co2111y.txt (read 2026-11-09) list 26 of the 67 Florida
            # counties and no Alachua line; origins 2020 to 2022 read the annual file
            # instead (round 3, team lead 2026-11-09), so this entry stays skipped.
            out[co] = SkippedVintage(
                layer=LAYER, vintage=str(year), file=file, url=official,
                bytes=got.bytes,
                reason=(
                    f"NOT FOUND: {name} (sha256 {got.sha256}, Last-Modified "
                    f"{_http(got.last_modified) or 'none'}) has no {place} line; it "
                    f"lists {len(set(listed))} of 67 Florida counties; origin "
                    f"{year + 1} reads the annual {annual_name(year)} (team lead "
                    "2026-11-09)"
                    if year + 1 in ANNUAL_BPS_ORIGINS
                    else f"NOT FOUND: {name} (sha256 {got.sha256}, Last-Modified "
                    f"{_http(got.last_modified) or 'none'}) has no {place} line; it "
                    f"lists {len(set(listed))} of 67 Florida counties; nothing stands "
                    "in"
                ),
            )  # fmt: skip
            continue
        if parsed_all is None:
            body = text if annual else annual_layout(text, year)
            parsed_all = list(_bps_parser()(body, year))
        parsed = [r for r in parsed_all if r[1] == fips]
        iid = f"{LAYER}-{file}-{year}"
        rows = []
        for _, _, structure, bldgs, units, value in parsed:
            per = {"bldgs": bldgs, "units": units, "value_usd": value,
                   "value_per_unit": value / units if units else None}  # fmt: skip
            for measure, v in per.items():
                rows.append(
                    {"co_no": co, "input_id": iid, "file": file,
                     "vintage": str(year), "measure": f"{structure} {measure}",
                     "value": None if v is None else float(v),
                     "value_text": None if v is not None else "no units permitted"}
                )  # fmt: skip
        details: dict[str, str | int | list[str]]
        if annual:
            details = {"county_fips": fips, "label": "annual",
                       "months": f"January to December {year}",
                       "survey_date": str(year), "used_by_origin": year + 1,
                       "decision": "STATUS V15 BPS 2020-2022"}  # fmt: skip
        else:
            details = {"county_fips": fips, "label": "11-month",
                       "months": f"January to November {year} (year to date)",
                       "survey_date": f"{year}11"}  # fmt: skip
        out[co] = (rows, VintageInput(
            input_id=iid, layer=LAYER, kind="bps-annual" if annual else "bps-11month",
            vintage=str(year),
            roll_year=year, file=file, url=official, bytes=got.bytes,
            sha256=got.sha256, asof=_asof(got.last_modified),
            asof_evidence=_EVIDENCE.format(url=official, today=today), rows=len(rows),
            distinct_ids=1, http_last_modified=_http(got.last_modified),
            details=details,
        ))  # fmt: skip
    return out


def _missing(
    year: int, file: str, url: str, err: urllib.error.HTTPError
) -> SkippedVintage:
    return SkippedVintage(
        layer=LAYER, vintage=str(year), file=file, url=url, bytes=None,
        reason=f"NOT FOUND: HTTP {err.code} for {url}; no other vintage stands in",
    )  # fmt: skip


def fetch(out_dir: Path, counties: list[int] | None = None) -> Snapshot:
    """Write out_dir/co_no=<n>/part.parquet with every fetched vintage's rows of each
    county asked (Alachua only off the statewide server, b2p.fetch_scope)."""
    numbers = fetch_counties(LAYER, counties)
    root = data_dir()
    today = dt.date.today().isoformat()
    records: dict[int, list[dict[str, Any]]] = {co: [] for co in numbers}
    done: dict[int, list[VintageInput]] = {co: [] for co in numbers}
    skipped: dict[int, list[SkippedVintage]] = {co: [] for co in numbers}

    def take(got: dict[int, Any]) -> None:
        for co, one in got.items():
            if isinstance(one, SkippedVintage):
                skipped[co].append(one)
            else:
                records[co] += one[0]
                done[co].append(one[1])

    for year in ACS_YEARS:
        for table, n in TABLES:
            try:
                take(_acs(year, table, n, today, numbers))
            except urllib.error.HTTPError as err:
                if err.code != 404:
                    raise
                miss = _missing(year, f"acs5-{table.lower()}",
                                ACS_BASE + _acs_path(year, table), err)  # fmt: skip
                for co in numbers:
                    skipped[co].append(miss)
    # 11-month files of 2019 to 2024, then the annual files of 2019 to 2021 (round 3)
    jobs = [(y, "11-month") for y in BPS_YEARS] + [(y, "annual") for y in ANNUAL_YEARS]
    for year, label in jobs:
        take(_bps(year, root, today, numbers, annual=label == "annual"))
    folder = root / "tmp" / LAYER
    if folder.is_dir() and not any(folder.iterdir()):
        folder.rmdir()
    dates = []
    for co in numbers:
        cat = Catalogue(inputs=done[co], skipped=skipped[co])
        schema = with_catalogue(SCHEMA, cat)
        part = out_dir / f"co_no={co}" / "part.parquet"
        part.parent.mkdir(parents=True)
        with atomic_path(part) as dest:
            pq.write_table(pa.Table.from_pylist(records[co], schema=schema), dest)
        dates += [v.asof for v in done[co] if isinstance(v.asof, dt.date)]
    if not dates:
        raise ValueError(f"no fetched {LAYER} vintage has an as-of date; refused")
    return snapshot_of(out_dir, max(dates))
