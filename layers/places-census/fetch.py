"""This script fetches Florida municipal boundaries from Census TIGER/Line 2025.

It downloads the Florida place zip, keeps incorporated places only, writes one Parquet
file and deletes the zip. Session 02 made it; b2p data fetch places-census runs it.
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
ZIP_NAME = "tl_2025_12_place.zip"
MAX_ZIP_BYTES = 50_000_000
MAX_UNZIPPED_BYTES = 500_000_000
# Census class codes: C-series are incorporated places, C9 is an inactive or
# nonfunctioning one; U-series are census designated places and M2 is a military area.
INCORPORATED = "STATEFP = '12' AND CLASSFP LIKE 'C%' AND CLASSFP <> 'C9'"


def fetch(out_dir: Path, counties: list[int] | None = None) -> Snapshot:
    """Write out_dir/places-census.parquet; counties is ignored (always statewide)."""
    base = os.environ.get("B2P_CENSUS_BASE_URL", "").strip() or DEFAULT_BASE
    root = data_dir()
    got = download(
        f"{base.rstrip('/')}/PLACE/{ZIP_NAME}",
        safe_child(root, f"tmp/{ZIP_NAME}"),
        root=root,
        max_bytes=MAX_ZIP_BYTES,
        allow_local_http=is_loopback_url(base),
    )
    try:
        check_zip(got.path, MAX_UNZIPPED_BYTES)
        meta, table = pyogrio.read_arrow(
            f"/vsizip/{got.path}",
            columns=["STATEFP", "GEOID", "NAME", "CLASSFP"],
            where=INCORPORATED,
        )
    finally:
        got.path.unlink(missing_ok=True)
    if meta["crs"] is None or pyproj.CRS.from_user_input(meta["crs"]).to_epsg() != 4269:
        raise ValueError(f"expected EPSG:4269 in {ZIP_NAME}, found {meta['crs']}")
    if table.num_rows == 0:
        raise ValueError(
            f"no incorporated places ({INCORPORATED}) in {ZIP_NAME}; "
            "the old data is kept"
        )
    geometry = table[meta["geometry_name"] or "wkb_geometry"]
    out = pa.table(
        {
            "place_geoid": table["GEOID"].cast(pa.string()),
            "name": table["NAME"].cast(pa.string()),
            "geometry": geometry.cast(pa.binary()),
        }
    ).sort_by("place_geoid")
    pq.write_table(out, out_dir / "places-census.parquet")
    return snapshot_of(out_dir, got.last_modified or dt.date.today())
