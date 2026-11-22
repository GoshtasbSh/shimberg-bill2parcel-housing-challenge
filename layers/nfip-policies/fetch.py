"""This script fetches NFIP flood policy rows per county from the OpenFEMA API (v3).

It pages the NfipPolicies entity with $top and $skip (b2p.download, so every exchange
runs through b2p.transport.open_url under its Guard), keeps only the fields the engine
reads, and writes co_no=NN/part.parquet. Session V14b made it (D-1.18); b2p data fetch
nfip-policies runs it. A failed page fails the whole fetch: no data, no lock row.
"""

import datetime as dt
import json
import os
import sys
from pathlib import Path
from urllib.parse import quote, urlencode

import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.parquet as pq  # type: ignore[import-untyped]
from b2p import download as dl
from b2p import states
from b2p.download import DownloadError, is_loopback_url, safe_child
from b2p.io import atomic_path
from b2p.manifests import Snapshot
from b2p.registry import data_dir

DEFAULT_BASE = "https://www.fema.gov"
PATH = "/api/open/v3/NfipPolicies"
ENTITY = "NfipPolicies"
# OpenFEMA API page maximum: "The maximum value is 10,000 records." (API
# documentation, https://www.fema.gov/about/openfema/api, last updated 2025-10-03,
# read 2026-11-09).
PAGE = 10_000
# A guard, not an assumption: far above one page of six small fields (an Alachua page
# of 2,358 rows was 433,043 bytes on 2026-11-09), far below the 100 MB ask rule.
MAX_PAGE_BYTES = 50_000_000
MAX_PAGES = 500
# V14b window rule: the as-of date (B2P_NFIP_AS_OF overrides). 2026-09-01 lies before
# the dataset's "Last Data Refresh" 09-09-2026 (data page, read 2026-11-09), so the
# year before it is fully loaded.
DEFAULT_AS_OF = dt.date(2026, 9, 1)
WINDOW_DAYS = 365
SELECT = (
    "censusGeoid",
    "occupancyType",
    "policyCost",
    "policyCount",
    "policyEffectiveDate",
    "policyTerminationDate",
)
SCHEMA = pa.schema(
    [
        ("census_geoid", pa.string()),
        ("occupancy_type", pa.int16()),
        ("policy_cost", pa.int64()),
        ("policy_count", pa.int64()),
        ("policy_effective_date", pa.date32()),
        ("policy_termination_date", pa.date32()),
        ("as_of", pa.date32()),
    ]
)


def _warn(text: str) -> None:
    print(f"nfip-policies: {text}", file=sys.stderr)


def as_of() -> dt.date:
    """Return the as-of date of the window rule (B2P_NFIP_AS_OF, else the default)."""
    text = os.environ.get("B2P_NFIP_AS_OF", "").strip()
    return dt.date.fromisoformat(text) if text else DEFAULT_AS_OF


def county_filter(fips: str, day: dt.date) -> str:
    """Return the $filter of one county (a censusGeoid range: there is no county
    field, and startswith timed out) and the effective-date window ending at day."""
    if len(fips) != 5 or not fips.isdigit():
        raise ValueError(f"a county FIPS code has five digits: {fips!r}")
    upper = f"{int(fips) + 1:05d}"
    start = day - dt.timedelta(days=WINDOW_DAYS)
    return (
        f"censusGeoid ge '{fips}' and censusGeoid lt '{upper}' and "
        f"policyEffectiveDate gt '{start.isoformat()}' and "
        f"policyEffectiveDate le '{day.isoformat()}'"
    )


def page_query(fips: str, day: dt.date, skip: int) -> str:
    """Return the query string of one page."""
    params = {
        "$filter": county_filter(fips, day),
        "$select": ",".join(SELECT),
        "$orderby": "id",
        "$top": str(PAGE),
        "$skip": str(skip),
        "$metadata": "false",
    }
    return urlencode(params, quote_via=quote, safe=",")


def _date(text: object) -> dt.date | None:
    if text is None or text == "":
        return None
    return dt.date.fromisoformat(str(text)[:10])


def _int(value: object, name: str) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise ValueError(f"{name} is not a number: {value!r}")
    if not float(value).is_integer():
        raise ValueError(f"{name} is not a whole number: {value!r}")
    return int(value)


def read_page(body: bytes, fips: str) -> list[dict[str, object]]:
    """Return the rows of one JSON page, checked: every censusGeoid lies in fips."""
    try:
        rows = json.loads(body)[ENTITY]
    except (ValueError, KeyError, TypeError) as exc:
        raise DownloadError(f"not an OpenFEMA {ENTITY} page: {exc}") from exc
    if not isinstance(rows, list):
        raise DownloadError(f"the {ENTITY} page holds no row list")
    out = []
    for row in rows:
        geoid = str(row.get("censusGeoid") or "")
        if not geoid.startswith(fips):
            raise ValueError(f"row censusGeoid {geoid!r} lies outside county {fips}")
        out.append(
            {
                "census_geoid": geoid,
                "occupancy_type": _int(row.get("occupancyType"), "occupancyType"),
                "policy_cost": _int(row.get("policyCost"), "policyCost"),
                "policy_count": _int(row.get("policyCount"), "policyCount"),
                "policy_effective_date": _date(row.get("policyEffectiveDate")),
                "policy_termination_date": _date(row.get("policyTerminationDate")),
            }
        )
    return out


def _get(base: str, query: str, name: str) -> bytes:
    root = data_dir()
    dest = safe_child(root, f"tmp/{name}")
    got = dl.download(
        f"{base}{PATH}?{query}",
        dest,
        root=root,
        max_bytes=MAX_PAGE_BYTES,
        allow_local_http=is_loopback_url(base),
        accept="application/json",
    )
    try:
        return got.path.read_bytes()
    finally:
        got.path.unlink(missing_ok=True)


def county_rows(base: str, fips: str, day: dt.date) -> list[dict[str, object]]:
    """Return every row of one county, page by page until a short page."""
    rows: list[dict[str, object]] = []
    for page in range(MAX_PAGES):
        got = read_page(
            _get(base, page_query(fips, day, page * PAGE), f"nfip-{fips}-{page}.json"),
            fips,
        )
        rows += got
        if len(got) < PAGE:
            return rows
    raise DownloadError(f"county {fips} has more than {MAX_PAGES} pages")


def fetch(out_dir: Path, counties: list[int] | None = None) -> Snapshot:
    """Write out_dir/co_no=NN/part.parquet for each asked county (None: all).

    Every county must answer; any failure raises (no partial data, no lock row)."""
    fips_of = states.active().county_fips
    wanted = sorted(fips_of) if counties is None else sorted(set(counties))
    bad = [n for n in wanted if n not in fips_of]
    if bad:
        raise ValueError(f"unknown county numbers {bad}")
    base = os.environ.get("B2P_NFIP_BASE_URL", "").strip().rstrip("/") or DEFAULT_BASE
    day = as_of()
    for co_no in wanted:
        rows = county_rows(base, fips_of[co_no], day)
        for row in rows:
            row["as_of"] = day
        table = pa.Table.from_pylist(rows, schema=SCHEMA)
        part = out_dir / f"co_no={co_no:02d}" / "part.parquet"
        part.parent.mkdir(parents=True)
        with atomic_path(part) as temp:
            pq.write_table(table, temp, compression="zstd")
        _warn(f"CO_NO {co_no}, {table.num_rows:,} policy rows, as of {day}")
    return dl.snapshot_of(out_dir, day)
