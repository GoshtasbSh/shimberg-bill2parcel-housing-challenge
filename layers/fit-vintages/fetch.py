"""This script fetches the fit-year vintage inputs of the backtest origins 2020 to 2025
(06-DESIGN D-1.38, routed to V20 by STATUS "V19 WP1 lead decisions" W1-12) for
Alachua: the H.15 bank prime loan rate of t-1 and the NFIP policies in force at the end
of t-1. Session V20 made it; b2p data fetch fit-vintages --counties 11 runs it. Step 2
session A (team lead 2026-11-28) made it take any county on the statewide server
(B2P_STATEWIDE=1, b2p.fetch_scope): the national H.15 package is read once and copied
into each county's partition; the NFIP window is queried per county.

H.15: one Data Download Program package of the monthly series H15/H15/RIFSPBLP_N.M;
origin t reads the November t-1 monthly average (the last month published before
January 1 of t). NFIP: the nfip-policies query (V14b window rule) with the as-of day
December 31 of t-1, aggregated per occupancy group by b2p.insurance.nfip_stats. Each
(file, year) is one catalogue entry (b2p.vintage, kinds h15-month and nfip-window) whose
sha256 is of the values as read. Both sources serve their current revision (the DDP
Last-Modified is the time of the request, OpenFEMA keeps one current dataset), so the
as-of of every entry is the fetch date: each origin names them as later inputs in its
pseudo-out-of-sample label (D-1.8); nothing is back-dated.
"""

import csv
import datetime as dt
import hashlib
import importlib.util
import io
import json
import os
import time
import urllib.error
from pathlib import Path
from types import ModuleType
from typing import Any
from urllib.parse import quote, urlencode

import numpy as np
import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.parquet as pq  # type: ignore[import-untyped]
from b2p.download import (
    DownloadError,
    TooLarge,
    download,
    is_loopback_url,
    safe_child,
    snapshot_of,
)
from b2p.fetch_scope import county_fips, fetch_counties
from b2p.insurance import (
    GROUPS,
    MULTI_UNIT_CODES,
    SINGLE_FAMILY_CODES,
    nfip_stats,
)
from b2p.io import atomic_path
from b2p.manifests import Snapshot
from b2p.registry import data_dir
from b2p.vintage import FIT, Catalogue, VintageInput, with_catalogue

LAYER = FIT
ALACHUA, FIPS = 11, "12001"
ORIGINS = range(2020, 2026)
YEARS = tuple(t - 1 for t in ORIGINS)  # t-1: 2019 to 2024
H15_BASE = "https://www.federalreserve.gov"
H15_SERIES = "H15/H15/RIFSPBLP_N.M"
# The Monthly Averages package of the H.15 release (the one prime_rate_h15 of
# fl-2026q3.yaml cites), last 96 months: November 2019 to the latest month.
H15_PATH = (
    "/datadownload/Output.aspx?rel=H15&series=d7e27b7b09a3a7feae95b9c61781fcd8"
    "&lastobs=96&from=&to=&filetype=csv&label=include&layout=seriescolumn"
    "&type=package"
)
H15_MONTH = 11  # November of t-1
H15_MAX = 2_000_000
# The DDP builds the package on request and at times answers 200 with a page that is not
# the package (main's fetch of 2026-11-16 got a body without the series; the same
# request read the package minutes later). A body without the series is fetched again,
# H15_TRIES times in all, H15_WAIT_S seconds apart (doubled each time); estimate.
H15_TRIES = 3
H15_WAIT_S = 5.0
NFIP_TIMEOUT_S = 240.0  # an unsorted past window took 83 s (2026-11-15)
# A part that fails after all retries is split down to parts of this many days (a 365
# day window: at most 5 halvings on the way to the first such part); estimate.
FAIL_MIN_DAYS = 15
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
_LATER = (
    "{what} served on {today} (the source keeps its current revision only, so the "
    "as-of is the fetch date, after January 1 of the origin; the origin names this "
    "input as later, D-1.8)"
)


def _base(env: str, default: str) -> str:
    return os.environ.get(env, "").strip().rstrip("/") or default


def _nfip() -> ModuleType:
    """The nfip-policies fetch module (its query and page reader, V14b)."""
    path = Path(__file__).resolve().parents[1] / "nfip-policies" / "fetch.py"
    spec = importlib.util.spec_from_file_location("_nfip_fetch", path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _series_column(rows: list[list[str]]) -> int | None:
    """Return the prime column: the full id in the Unique Identifier row; only when the
    package has no such row, the short id (after the last slash) in the Time Period row.
    None when the series is not found (an identifier row without it refuses)."""
    short = H15_SERIES.rsplit("/", 1)[1]
    for label, want in (("Unique Identifier", H15_SERIES), ("Time Period", short)):
        row = next((r for r in rows if r and r[0].strip().startswith(label)), None)
        if row is None:
            continue
        cells = [c.strip() for c in row]
        return cells.index(want) if want in cells else None
    return None


def h15_months(body: bytes) -> dict[str, float]:
    """Return {YYYY-MM: percent} of the prime series in a DDP package CSV. Raise
    ValueError when the series column is missing or a value is not a number; ND (no
    data) months are left out."""
    text = body.decode("utf-8-sig", errors="replace")
    rows = list(csv.reader(io.StringIO(text)))
    col = _series_column(rows)
    if col is None:
        got = " ".join(text[:120].split())
        raise ValueError(f"the H.15 package has no {H15_SERIES} column (got: {got})")
    out: dict[str, float] = {}
    for r in rows:
        if len(r) > col and len(r[0]) == 7 and r[0][4] == "-" and r[0][:4].isdigit():
            text = r[col].strip()
            if text == "ND":
                continue
            out[r[0]] = float(text)
    return out


def _h15(today: str) -> tuple[list[dict[str, Any]], list[VintageInput]]:
    base = _base("B2P_FIT_VINTAGES_H15_BASE_URL", H15_BASE)
    url = base + H15_PATH
    root = data_dir()
    dest = safe_child(root, f"tmp/{LAYER}/h15.csv")
    dest.parent.mkdir(parents=True, exist_ok=True)
    local = is_loopback_url(base)
    wait = H15_WAIT_S
    for attempt in range(1, H15_TRIES + 1):
        got = download(url, dest, root=root, max_bytes=H15_MAX,
                       allow_local_http=local, accept="text/csv")  # fmt: skip
        try:
            months = h15_months(got.path.read_bytes())
            break
        except ValueError:
            if attempt == H15_TRIES:
                raise
        finally:
            got.path.unlink(missing_ok=True)
        time.sleep(wait)
        wait *= 2
    official = H15_BASE + H15_PATH
    rows: list[dict[str, Any]] = []
    items: list[VintageInput] = []
    for year in YEARS:
        month = f"{year}-{H15_MONTH:02d}"
        if month not in months:
            raise ValueError(f"the H.15 package has no {month} prime rate")
        pct = months[month]
        iid = f"{LAYER}-h15-prime-{year}"
        rows += [
            {"co_no": ALACHUA, "input_id": iid, "file": "h15-prime",
             "vintage": str(year), "measure": "prime_rate", "value": pct / 100.0,
             "value_text": f"{month} {pct} percent per year"},
        ]  # fmt: skip
        items.append(
            VintageInput(
                input_id=iid, layer=LAYER, kind="h15-month", vintage=str(year),
                roll_year=year, file="h15-prime", url=official, bytes=got.bytes,
                sha256=_sha(f"{H15_SERIES}\n{month},{pct}\n"), asof=dt.date.today(),
                asof_evidence=_LATER.format(what=f"H.15 {H15_SERIES} {month}",
                                            today=today),
                rows=1, distinct_ids=1,
                http_last_modified="" if got.last_modified is None
                else got.last_modified.isoformat(),
                details={"month": month, "package_sha256": got.sha256,
                         "sha256_of": "the series id and the month line as read"},
            )
        )  # fmt: skip
    return rows, items


def _columns(rows: list[dict[str, object]]) -> dict[str, Any]:
    def col(name: str, kind: Any) -> Any:
        return np.array([np.nan if r[name] is None else r[name] for r in rows], kind)

    def day(name: str) -> Any:
        return np.array([r[name] for r in rows], dtype="datetime64[D]")

    return {
        "census_geoid": np.array([r["census_geoid"] for r in rows], dtype=object),
        "occupancy_type": col("occupancy_type", np.float64),
        "policy_cost": col("policy_cost", np.float64),
        "policy_count": col("policy_count", np.float64),
        "policy_effective_date": day("policy_effective_date"),
        "policy_termination_date": day("policy_termination_date"),
    }


def window_query(mod: ModuleType, day: dt.date, fips: str = FIPS) -> str:
    """The query of one window: the nfip-policies filter and fields, one page and no
    $orderby (the id sort of a past window runs past the server's 60 s limit, HTTP
    503, 2026-11-15; unsorted, 2,781 rows came back in 83 s)."""
    return _query(mod, mod.county_filter(fips, day))


def range_filter(mod: ModuleType, fips: str, start: dt.date, end: dt.date) -> str:
    """The window filter of mod.county_filter with its effective-date range set to
    (start, end]: one part of a window too big for one page (2026-12-06)."""
    whole: str = mod.county_filter(fips, end)
    first = end - dt.timedelta(days=mod.WINDOW_DAYS)
    old = f"policyEffectiveDate gt '{first.isoformat()}'"
    if old not in whole:
        raise ValueError(f"the NFIP filter has no effective-date start: {whole!r}")
    return whole.replace(old, f"policyEffectiveDate gt '{start.isoformat()}'")


def _query(mod: ModuleType, where: str) -> str:
    params = {
        "$filter": where,
        "$select": ",".join(mod.SELECT),
        "$top": str(mod.PAGE),
        "$skip": "0",
        "$metadata": "false",
    }
    return urlencode(params, quote_via=quote, safe=",")


def window_rows(
    mod: ModuleType, base: str, day: dt.date, fips: str = FIPS
) -> list[dict[str, object]]:
    """Every row of the county's window ending at day (default Alachua). One unsorted
    page is asked first; a full page (a big county: Broward 12011 filled 10,000 rows,
    2026-12-06) is never paged, since unsorted pages are not a stable order, but asked
    again as two halves of its effective-date range, split until each part fits one
    page. The parts do not overlap (gt start, le end), so their rows are the window's
    rows; a single day that still fills a page is refused."""
    start = day - dt.timedelta(days=mod.WINDOW_DAYS)
    return _part_rows(mod, base, fips, day, start, day, whole=True)


def _part_rows(
    mod: ModuleType,
    base: str,
    fips: str,
    day: dt.date,
    start: dt.date,
    end: dt.date,
    whole: bool = False,
) -> list[dict[str, object]]:
    root = data_dir()
    name = (
        f"nfip-{day.isoformat()}.json"
        if fips == FIPS
        else (f"nfip-{fips}-{day.isoformat()}.json")
    )
    if not whole:
        name = name.replace(".json", f"-{start.isoformat()}-{end.isoformat()}.json")
    query = (
        window_query(mod, day, fips)
        if whole
        else _query(mod, range_filter(mod, fips, start, end))
    )
    dest = safe_child(root, f"tmp/{LAYER}/{name}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        got = download(f"{base}{mod.PATH}?{query}", dest, root=root,
                       max_bytes=mod.MAX_PAGE_BYTES,
                       allow_local_http=is_loopback_url(base),
                       accept="application/json", timeout_s=NFIP_TIMEOUT_S)  # fmt: skip
        try:
            rows: list[dict[str, object]] = mod.read_page(got.path.read_bytes(), fips)
        finally:
            got.path.unlink(missing_ok=True)
    except DownloadError as err:
        # 2026-12-20: OpenFEMA ends a query at its 60 s limit with HTTP 503, and the
        # time of one 10,000-row page of the same county swings from 4 s to over 60 s
        # (Brevard 12009, 2019 window). The statewide run gave up on a Brevard
        # quarter after all retries. Such a part is asked again as two halves (less
        # work per query, the same (gt start, le end] cut as a full page), down to
        # FAIL_MIN_DAYS; a client error, a too-large body or a part that small fails.
        if not _transient(err) or (end - start).days <= FAIL_MIN_DAYS:
            raise
        mid = start + dt.timedelta(days=(end - start).days // 2)
        return _part_rows(mod, base, fips, day, start, mid) + _part_rows(
            mod, base, fips, day, mid, end
        )
    if len(rows) < mod.PAGE:
        return rows
    if (end - start).days <= 1:
        raise ValueError(
            f"the NFIP window of {fips} ending {day} filled a whole page "
            f"({mod.PAGE} rows) on the single day {end}; "
            "an unsorted query cannot page, refused"
        )
    mid = start + dt.timedelta(days=(end - start).days // 2)
    return _part_rows(mod, base, fips, day, start, mid) + _part_rows(
        mod, base, fips, day, mid, end
    )


def _transient(err: DownloadError) -> bool:
    """True when a failed NFIP part may pass as smaller parts: retries spent on server
    errors, network errors or the deadline, or a body that is not a page (an error
    page). False for a client error (4xx other than 408 and 429) or a too-large body."""
    if isinstance(err, TooLarge):
        return False
    cause = err.__cause__
    if isinstance(cause, urllib.error.HTTPError):
        return cause.code >= 500 or cause.code in (408, 429)
    return True


def _negative(row: dict[str, object]) -> bool:
    cost, count = row.get("policy_cost"), row.get("policy_count")
    return (isinstance(cost, int) and cost < 0) or (
        isinstance(count, int) and count < 0
    )


def _group(row: dict[str, object]) -> str | None:
    code = row.get("occupancy_type")
    for group, codes in zip(GROUPS, (SINGLE_FAMILY_CODES, MULTI_UNIT_CODES),
                            strict=True):  # fmt: skip
        if code in codes:
            return group
    return None


def _nfip_year(
    mod: ModuleType, year: int, today: str, co_no: int = ALACHUA
) -> tuple[list[dict[str, Any]], VintageInput]:
    base = _base("B2P_FIT_VINTAGES_NFIP_BASE_URL", mod.DEFAULT_BASE)
    day = dt.date(year, 12, 31)
    fips = county_fips(co_no)
    got = window_rows(mod, base, day, fips)
    # A negative policyCost or policyCount (a refund-like row; 1 of 2,781 in the 2019
    # window, read 2026-11-15) is left out and counted, never summed: nfip_stats
    # refuses such rows (V14b), and the current-window layer has none. Builder
    # choice, `estimate`, for the lead to confirm.
    neg = [r for r in got if _negative(r)]
    kept = [r for r in got if not _negative(r)]
    stats = nfip_stats(_columns(kept), day).get(fips, {}) if kept else {}
    iid = f"{LAYER}-nfip-{year}"
    rows: list[dict[str, Any]] = []
    for group in GROUPS:
        s = stats.get(group)
        for measure, value in (
            ("rows", None if s is None else float(s.rows)),
            ("cost", None if s is None else s.cost),
            ("units", None if s is None else s.units),
            ("per_unit", None if s is None or not s.units > 0 else s.per_unit),
            ("negative_rows", float(sum(1 for r in neg if _group(r) == group))),
        ):
            rows.append(
                {"co_no": co_no, "input_id": iid, "file": "nfip-flood",
                 "vintage": str(year), "measure": f"{group}_{measure}",
                 "value": value,
                 "value_text": "" if value is not None
                 else "NOT FOUND: no policy of this group in the window"}
            )  # fmt: skip
    canon = json.dumps(
        sorted(got, key=lambda r: json.dumps(r, sort_keys=True, default=str)),
        sort_keys=True, default=str, separators=(",", ":"),
    )  # fmt: skip
    official = f"{mod.DEFAULT_BASE}{mod.PATH}?{window_query(mod, day, fips)}"
    item = VintageInput(
        input_id=iid, layer=LAYER, kind="nfip-window", vintage=str(year),
        roll_year=year, file="nfip-flood", url=official, bytes=len(canon),
        sha256=_sha(canon), asof=dt.date.today(),
        asof_evidence=_LATER.format(
            what=f"OpenFEMA NfipPolicies v3, window ending {day.isoformat()},",
            today=today),
        rows=len(got), distinct_ids=len({str(r["census_geoid"]) for r in got}),
        details={"window_end": day.isoformat(), "window_days": mod.WINDOW_DAYS,
                 "negative_rows_left_out": len(neg),
                 "sha256_of": "the policy rows as read, sorted, canonical JSON"},
    )  # fmt: skip
    return rows, item


def fetch(out_dir: Path, counties: list[int] | None = None) -> Snapshot:
    """Write out_dir/co_no=<n>/part.parquet with every fit-year vintage's rows of each
    county asked (Alachua only off the statewide server, b2p.fetch_scope)."""
    numbers = fetch_counties(LAYER, counties)
    today = dt.date.today().isoformat()
    h15_rows, h15_items = _h15(today)
    mod = _nfip()
    for co in numbers:
        records = [r | {"co_no": co} for r in h15_rows]  # national: one per county
        done = list(h15_items)
        for year in YEARS:
            rows, item = _nfip_year(mod, year, today, co)
            records += rows
            done.append(item)
        schema = with_catalogue(SCHEMA, Catalogue(inputs=done, skipped=[]))
        part = out_dir / f"co_no={co}" / "part.parquet"
        part.parent.mkdir(parents=True)
        with atomic_path(part) as dest:
            pq.write_table(pa.Table.from_pylist(records, schema=schema), dest)
    folder = data_dir() / "tmp" / LAYER
    if folder.is_dir() and not any(folder.iterdir()):
        folder.rmdir()
    return snapshot_of(out_dir, dt.date.today())
