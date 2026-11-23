"""This script fetches Florida county boundaries from the Census TIGER/Line 2025 file.

It downloads the national county zip, keeps rows with STATEFP 12, refuses anything
but 67 of them, writes one Parquet file and deletes the zip. Session 02 made it;
b2p data fetch counties-census runs it.
"""

import datetime as dt
import os
from pathlib import Path

import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.parquet as pq  # type: ignore[import-untyped]
import pyogrio  # type: ignore[import-untyped]
import pyproj
from b2p.download import check_zip, download, is_loopback_url, safe_child, snapshot_of
from b2p.manifests import Snapshot
from b2p.registry import data_dir

DEFAULT_BASE = "https://www2.census.gov/geo/tiger/TIGER2025"
ZIP_NAME = "tl_2025_us_county.zip"
# V20-alachua: no single download over 100 MB without asking (CLAUDE.md); the
# listed national zip is 83,989,800 bytes (manifest download entry).
MAX_ZIP_BYTES = 100_000_000
MAX_UNZIPPED_BYTES = 1_000_000_000
FLORIDA_COUNTIES = 67


def fetch(out_dir: Path, counties: list[int] | None = None) -> Snapshot:
    """Write out_dir/counties-census.parquet; counties is ignored (always statewide)."""
    base = os.environ.get("B2P_CENSUS_BASE_URL", "").strip() or DEFAULT_BASE
    root = data_dir()
    got = download(
        f"{base.rstrip('/')}/COUNTY/{ZIP_NAME}",
        safe_child(root, f"tmp/{ZIP_NAME}"),
        root=root,
        max_bytes=MAX_ZIP_BYTES,
        allow_local_http=is_loopback_url(base),
    )
    try:
        check_zip(got.path, MAX_UNZIPPED_BYTES)
        meta, table = pyogrio.read_arrow(
            f"/vsizip/{got.path}",
            columns=["STATEFP", "GEOID", "NAME"],
            where="STATEFP = '12'",
        )
    finally:
        got.path.unlink(missing_ok=True)
    if meta["crs"] is None or pyproj.CRS.from_user_input(meta["crs"]).to_epsg() != 4269:
        raise ValueError(f"expected EPSG:4269 in {ZIP_NAME}, found {meta['crs']}")
    if table.num_rows == 0:
        raise ValueError(f"no STATEFP 12 rows in {ZIP_NAME}; the old data is kept")
    if table.num_rows != FLORIDA_COUNTIES:
        raise ValueError(
            f"expected {FLORIDA_COUNTIES} Florida counties, found {table.num_rows} "
            f"in {ZIP_NAME}; the old data is kept"
        )
    geometry = table[meta["geometry_name"] or "wkb_geometry"]
    out = pa.table(
        {
            "county_fips": table["GEOID"].cast(pa.string()),
            "name": table["NAME"].cast(pa.string()),
            "geometry": geometry.cast(pa.binary()),
        }
    ).sort_by("county_fips")
    pq.write_table(out, out_dir / "counties-census.parquet")
    return snapshot_of(out_dir, got.last_modified or dt.date.today())
