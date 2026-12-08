"""This script fetches the walkable roads of each requested county from TIGER/Line 2025.

It downloads the county roads zip and the zips of the counties within 805 m of its
line, drops MTFCC S1100 (primary roads) and S1630 (ramps), keeps neighbour segments
within 805 m of the county line only (FI-10), writes co_no=NN/part.parquet and deletes
every zip. Session V22 made it; b2p data fetch roads-tiger runs it.
"""

import datetime as dt
import os
import sys
from collections import Counter
from pathlib import Path

import numpy as np
import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.parquet as pq  # type: ignore[import-untyped]
import pyogrio  # type: ignore[import-untyped]
import pyproj
import shapely  # type: ignore[import-untyped]
from b2p.download import (
    check_zip,
    download,
    is_loopback_url,
    safe_child,
    snapshot_of,
    source_date,
)
from b2p.manifests import Snapshot
from b2p.registry import data_dir
from b2p.walknet import BUFFER_M, CountyReach, county_reach, tiger_to_metric

DEFAULT_BASE = "https://www2.census.gov/geo/tiger/TIGER2025"
# Chosen caps far above the largest zip of the team lead's approval (Decisions row "V22
# roads (A3 exception)", 2026-11-08: Alachua 2,512,695 bytes, neighbours 0.3 to 3.6 MB).
MAX_ZIP_BYTES = 20_000_000
MAX_UNZIPPED_BYTES = 200_000_000
# MAF/TIGER Feature Class Codes (Census, TIGER/Line technical documentation, Appendix
# MTFCC): S1100 Primary Road (limited access) and S1630 Ramp are not walkable (D-1.29).
NOT_WALKABLE = frozenset({"S1100", "S1630"})
COLUMNS = ["LINEARID", "FULLNAME", "RTTYP", "MTFCC"]
SCHEMA = pa.schema(
    [
        ("linearid", pa.string()),
        ("fullname", pa.string()),
        ("rttyp", pa.string()),
        ("mtfcc", pa.string()),
        ("source_fips", pa.string()),
        ("geometry", pa.binary()),
    ]
)


def _read(
    fips: str, root: Path, reach: CountyReach | None
) -> tuple[pa.Table, dt.date, Counter[str]]:
    """Return one county file's walkable segments (all of them, or with reach only
    those within BUFFER_M of the reach county line), its date and dropped MTFCCs."""
    base = os.environ.get("B2P_CENSUS_BASE_URL", "").strip() or DEFAULT_BASE
    name = f"tl_2025_{fips}_roads.zip"
    dest = safe_child(root, f"tmp/{name}")
    try:
        got = download(
            f"{base.rstrip('/')}/ROADS/{name}",
            dest,
            root=root,
            max_bytes=MAX_ZIP_BYTES,
            allow_local_http=is_loopback_url(base),
        )
        date = source_date(got, name)
        check_zip(got.path, MAX_UNZIPPED_BYTES)
        meta, table = pyogrio.read_arrow(
            f"/vsizip/{got.path}",
            columns=COLUMNS,
            bbox=None if reach is None else reach.box_tiger,
        )
    finally:
        dest.unlink(missing_ok=True)
        dest.with_suffix(".zip.part").unlink(missing_ok=True)
    if meta["crs"] is None or pyproj.CRS.from_user_input(meta["crs"]).to_epsg() != 4269:
        raise ValueError(f"expected EPSG:4269 in {name}, found {meta['crs']}")
    geometry = table[meta["geometry_name"] or "wkb_geometry"].cast(pa.binary())
    mtfcc = [str(m or "") for m in table["MTFCC"].to_pylist()]
    dropped = Counter(m for m in mtfcc if m in NOT_WALKABLE)
    keep = np.array([m not in NOT_WALKABLE for m in mtfcc], bool)
    if reach is not None and keep.any():
        shapes = shapely.from_wkb(geometry.to_numpy(zero_copy_only=False))
        project = tiger_to_metric()
        metric = shapely.transform(
            shapes, lambda c: np.column_stack(project.transform(c[:, 0], c[:, 1]))
        )
        shapely.prepare(reach.polygon)
        keep &= shapely.dwithin(metric, reach.polygon, BUFFER_M)
    rows = np.flatnonzero(keep)
    out = pa.table(
        {
            "linearid": table["LINEARID"].take(rows).cast(pa.string()),
            "fullname": table["FULLNAME"].take(rows).cast(pa.string()),
            "rttyp": table["RTTYP"].take(rows).cast(pa.string()),
            "mtfcc": table["MTFCC"].take(rows).cast(pa.string()),
            "source_fips": pa.array([fips] * rows.size, pa.string()),
            "geometry": geometry.take(rows),
        },
        schema=SCHEMA,
    )
    return out, date, dropped


def county_roads(co_no: int, root: Path) -> tuple[pa.Table, dt.date]:
    """Return county co_no's walkable segments plus its neighbours' within BUFFER_M,
    one row per LINEARID (the county's own file first, then neighbours by FIPS)."""
    reach = county_reach(co_no, root)
    parts, dates = [], []
    for fips in (reach.fips, *reach.neighbours):
        table, date, dropped = _read(fips, root, None if fips == reach.fips else reach)
        parts.append(table)
        dates.append(date)
        print(
            f"roads-tiger county {co_no} file {fips}: kept {table.num_rows:,}; "
            f"dropped {dict(sorted(dropped.items()))}",
            file=sys.stderr,
        )
    table = pa.concat_tables(parts)
    ids = table["linearid"].to_pylist()
    first = sorted({i: n for n, i in reversed(list(enumerate(ids)))}.values())
    table = table.take(first)
    if table.num_rows == 0:
        raise ValueError(
            f"county {co_no}: no walkable road segments; the old data is kept"
        )
    return table, max(dates)


def _wanted(counties: list[int] | None) -> list[int]:
    """The counties to fetch: the given list; when None, Alachua off the statewide
    server (A3) and every county of the state pack on it."""
    from b2p import fetch_scope

    if counties is None and not fetch_scope.statewide():
        return [11]
    return fetch_scope.fetch_counties("roads-tiger", counties)


def fetch(out_dir: Path, counties: list[int] | None = None) -> Snapshot:
    """Write out_dir/co_no=NN/part.parquet per requested county. None means Alachua
    on this machine (A3) and every county of the state on the statewide server
    (B2P_STATEWIDE=1): the statewide notebook fetches with no county list (2026-12-08
    fix; before it, a statewide run got Alachua's roads only)."""
    root, dates = data_dir(), []
    for co_no in _wanted(counties):
        table, date = county_roads(co_no, root)
        part = out_dir / f"co_no={co_no:02d}" / "part.parquet"
        part.parent.mkdir(parents=True, exist_ok=True)
        pq.write_table(table, part)
        dates.append(date)
    return snapshot_of(out_dir, max(dates))
