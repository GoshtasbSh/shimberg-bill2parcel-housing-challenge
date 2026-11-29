"""This script fetches transit stops from the GTFS feed zips listed per county below.

It downloads each feed zip, reads stops.txt row by row within a row and size cap,
keeps stops and platforms (location_type 0 or empty), writes co_no=NN/part.parquet
and deletes the zip. Session 03 made it; b2p data fetch transit-gtfs runs it.
"""

import csv
import datetime as dt
import io
import math
import os
import sys
import zipfile
import zlib
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import urlsplit

import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.parquet as pq  # type: ignore[import-untyped]
from b2p.download import (
    DownloadError,
    check_zip,
    download,
    is_loopback_url,
    safe_child,
    snapshot_of,
    source_date,
)
from b2p.manifests import Snapshot
from b2p.registry import data_dir

# RTS Fall 2026 feed, linked from https://go-rts.com/rts-data/ (opened 2026-10-04):
# 845,201 bytes, Last-Modified 2026-08-24, feed 20260817 to 20270502, 972 stops.
DEFAULT_RTS = "https://go-rts.com/wp-content/uploads/2026/08/RTSGTFS_Fall2026-1.zip"
# DOR county number -> (feed name, zip URL). Only Alachua is listed under the data rule.
FEEDS: dict[int, list[tuple[str, str]]] = {11: [("rts-fall-2026", DEFAULT_RTS)]}
BASE_ENV = "B2P_TRANSIT_GTFS_BASE_URL"
MAX_ZIP_BYTES = 50_000_000
# Chosen limits, far above the RTS Fall 2026 feed (measured 2026-10-05): it unpacks to
# 7,477,081 bytes, and its stops.txt is 106,795 bytes holding 972 stops.
MAX_UNZIPPED_BYTES = 100_000_000
MAX_STOPS_BYTES = 20_000_000
MAX_INFO_BYTES = 1_000_000
MAX_STOPS = 100_000
# Chosen, far above the RTS Fall 2026 feed (measured 2026-10-05: stops.txt has 14
# columns, feed_info.txt 8). csv.DictReader builds a dict over every header name for
# every row, so a hostile header of a million names made each row cost 0.3 s.
MAX_COLUMNS = 100
# GTFS Schedule reference (https://gtfs.org/documentation/schedule/reference/, read
# 2026-10-04): location_type 0 or empty is a stop or platform; 1 station, 2 entrance
# or exit, 3 generic node, 4 boarding area. Only 0 and empty are boarding points.
STOP_TYPES = frozenset({"", "0"})
KNOWN_TYPES = frozenset({"", "0", "1", "2", "3", "4"})
REQUIRED = ("stop_id", "stop_name", "stop_lat", "stop_lon")
SCHEMA = pa.schema(
    [
        ("stop_id", pa.string()),
        ("stop_name", pa.string()),
        ("lat", pa.float64()),
        ("lon", pa.float64()),
        ("feed", pa.string()),
        ("feed_start", pa.date32()),
        ("feed_end", pa.date32()),
    ]
)


def _rows(archive: zipfile.ZipFile, name: str, cap: int) -> Iterator[dict[str, str]]:
    """Yield the rows of one GTFS text file (UTF-8, byte-order mark allowed) in turn.

    A member that unpacks to more than cap bytes is refused before it is read, and
    one whose header names more than MAX_COLUMNS columns before any row is read.
    """
    if (size := archive.getinfo(name).file_size) > cap:
        raise ValueError(f"{name} unpacks to more than {cap:,} bytes ({size:,})")
    with archive.open(name) as raw:
        text = io.TextIOWrapper(raw, encoding="utf-8-sig", newline="")
        reader = csv.DictReader(text)
        header = [f.strip() for f in reader.fieldnames or []]
        if len(header) > MAX_COLUMNS:
            raise ValueError(
                f"{name} has {len(header):,} columns, more than the cap of "
                f"{MAX_COLUMNS}"
            )
        reader.fieldnames = header
        for r in reader:
            yield {k: (v or "").strip() for k, v in r.items() if k}


def _date(value: str, what: str) -> dt.date | None:
    """Return a GTFS YYYYMMDD date, None when empty; raise when unreadable."""
    if not value:
        return None
    try:
        return dt.datetime.strptime(value, "%Y%m%d").date()
    except ValueError as exc:
        raise ValueError(f"feed_info.txt {what} {value!r} is not YYYYMMDD") from exc


def _coord(value: str, limit: float) -> float | None:
    try:
        number = float(value)
    except ValueError:
        return None
    return number if math.isfinite(number) and -limit <= number <= limit else None


def _stops(
    rows: Iterator[dict[str, str]],
    feed: str,
    start: dt.date | None,
    end: dt.date | None,
) -> list[dict[str, object]]:
    """Return the boarding stops of stops.txt, checking each row as it is read."""
    out: list[dict[str, object]] = []
    seen: set[str] = set()
    for n, row in enumerate(rows):
        if n == 0 and (missing := [c for c in REQUIRED if c not in row]):
            raise ValueError(f"stops.txt lacks {', '.join(missing)}")
        if n >= MAX_STOPS:
            raise ValueError(f"stops.txt has more than {MAX_STOPS:,} rows in {feed}")
        stop_id, kind = row["stop_id"], row.get("location_type", "")
        if stop_id in seen:
            raise ValueError(f"duplicate stop_id {stop_id} in {feed}")
        seen.add(stop_id)
        if kind not in KNOWN_TYPES:
            raise ValueError(f"stop {stop_id} has unknown location_type {kind!r}")
        if kind not in STOP_TYPES:
            continue
        lat, lon = _coord(row["stop_lat"], 90.0), _coord(row["stop_lon"], 180.0)
        if not stop_id or lat is None or lon is None:
            raise ValueError(f"stop {stop_id} has no valid coordinates in {feed}")
        if not row["stop_name"]:
            raise ValueError(f"stop {stop_id} has no stop_name in {feed}")
        out.append(
            {"stop_id": stop_id, "stop_name": row["stop_name"], "lat": lat, "lon": lon}
            | {"feed": feed, "feed_start": start, "feed_end": end}
        )
    return out


def read_feed(path: Path, feed: str) -> list[dict[str, object]]:
    """Return the stop rows of one GTFS zip; raise ValueError on a broken feed."""
    try:
        names = check_zip(path, MAX_UNZIPPED_BYTES)
    except DownloadError as exc:
        raise ValueError(str(exc)) from exc
    if "stops.txt" not in names:
        raise ValueError(f"{path.name} has no stops.txt")
    try:
        with zipfile.ZipFile(path) as archive:
            info: dict[str, str] = {}
            if "feed_info.txt" in names:
                info = next(_rows(archive, "feed_info.txt", MAX_INFO_BYTES), {})
            start = _date(info.get("feed_start_date", ""), "start")
            end = _date(info.get("feed_end_date", ""), "end")
            out = _stops(_rows(archive, "stops.txt", MAX_STOPS_BYTES), feed, start, end)
    except (
        csv.Error,
        zipfile.BadZipFile,
        zlib.error,
        EOFError,
        UnicodeDecodeError,
    ) as exc:
        raise ValueError(f"cannot read {path.name} of {feed}: {exc}") from exc
    if not out:
        raise ValueError(f"{feed} has no stops with location_type 0 or empty")
    return out


def _source(url: str) -> tuple[str, bool]:
    """Return the URL to download (base override keeps the path) and local http."""
    base = os.environ.get(BASE_ENV, "").strip()
    if not base:
        return url, False
    return base.rstrip("/") + urlsplit(url).path, is_loopback_url(base)


def _one_feed(
    feed: str, url: str, root: Path
) -> tuple[list[dict[str, object]], dt.date]:
    """Download one feed zip, read its stops and delete the zip whatever happens;
    a zip sent without a Last-Modified date fails like any other bad feed."""
    src, local = _source(url)
    dest = safe_child(root, f"tmp/transit-gtfs-{feed}.zip")
    try:
        got = download(
            src, dest, root=root, max_bytes=MAX_ZIP_BYTES, allow_local_http=local
        )
        date = source_date(got, f"feed {feed} ({urlsplit(src).path})")
        return read_feed(got.path, feed), date
    finally:
        dest.unlink(missing_ok=True)
        dest.with_suffix(".zip.part").unlink(missing_ok=True)


def fetch_feeds(
    out_dir: Path, feeds: dict[int, list[tuple[str, str]]], counties: list[int] | None
) -> Snapshot:
    """Write one partition per county from its feeds; a failed feed is reported.

    The fetch raises (so the registry keeps the old data) when a requested county has
    no listed feed or when every feed of a county failed; otherwise failures go to
    stderr. A county left without stops would lose its old partition on a full fetch.
    """
    wanted = sorted(feeds) if counties is None else sorted(set(counties))
    if unlisted := [n for n in wanted if n not in feeds]:
        raise ValueError(
            f"no GTFS feed is listed for county {', '.join(map(str, unlisted))}; "
            "add it to FEEDS in layers/transit-gtfs/fetch.py"
        )
    root, failures, dates = data_dir(), [], []
    for co_no in wanted:
        rows: list[dict[str, object]] = []
        for feed, url in feeds[co_no]:
            try:
                stops, modified = _one_feed(feed, url, root)
            except (DownloadError, ValueError, OSError) as exc:
                failures.append(f"feed {feed} failed: {exc}")
                print(failures[-1], file=sys.stderr)
                continue
            rows += stops
            dates.append(modified)
        if not rows:
            raise ValueError(
                f"county {co_no}: every GTFS feed failed; the old data is kept: "
                + "; ".join(failures)
            )
        rows.sort(key=lambda r: (str(r["feed"]), str(r["stop_id"])))
        target = out_dir / f"co_no={co_no:02d}" / "part.parquet"
        target.parent.mkdir(parents=True, exist_ok=True)
        pq.write_table(pa.Table.from_pylist(rows, schema=SCHEMA), target)
    return snapshot_of(out_dir, max(dates))


def register_feeds(counties: list[int]) -> dict[int, list[tuple[str, str]]]:
    """Step 2 C: the feeds of other counties, from the GTFS licence register (the
    collector's entries, tools/gtfs_csv.py): only feeds whose licence allows derived
    use (derived_use_allowed true, D-1.37); Alachua keeps FEEDS."""
    from b2p import fetch_scope, gtfs_licences

    reg = gtfs_licences.load_register()
    out: dict[int, list[tuple[str, str]]] = {}
    for co in counties:
        if co in FEEDS:
            continue
        fips = fetch_scope.county_fips(co)
        feeds = [(a.feed_id, a.feed_url) for a in reg.agencies
                 if a.county_fips == fips and a.feed_id
                 and a.derived_use_allowed is True]  # fmt: skip
        if feeds:
            out[co] = feeds
    return out


def fetch(out_dir: Path, counties: list[int] | None = None) -> Snapshot:
    """Write out_dir/co_no=NN/part.parquet for the requested counties' feeds; other
    counties than Alachua only on the statewide server (A3), from the register."""
    if counties is None or set(counties) <= set(FEEDS):
        return fetch_feeds(out_dir, FEEDS, counties)
    from b2p import fetch_scope

    wanted = fetch_scope.fetch_counties("transit-gtfs", counties)
    return fetch_feeds(out_dir, FEEDS | register_feeds(wanted), wanted)
