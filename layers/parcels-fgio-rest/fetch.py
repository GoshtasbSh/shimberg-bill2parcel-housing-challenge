"""This script fetches FGIO parcel polygons for one county from the FGIO REST
FeatureServer layer CADASTRAL_DOR with f=pbf, paged by OBJECTID, into
co_no=NN/part.parquet (objectid, co_no, parcel_id, MultiPolygon WKB in EPSG:6439).
Session V11b made it (06-DESIGN D-2.2); b2p data fetch parcels-fgio-rest --counties 11
runs it, and a stopped fetch resumes from its checkpoint in data/tmp/arcgis-pbf.
"""

import os
import sys
from pathlib import Path

import pyarrow as pa  # type: ignore[import-untyped]
from b2p.arcgis_pbf import fetch_to_parquet
from b2p.download import data_dir, is_loopback_url, safe_child, snapshot_of
from b2p.manifests import Snapshot

LAYER_URL = (
    "https://services9.arcgis.com/Gh9awoU677aKree0/arcgis/rest/services/"
    "Florida_Statewide_Cadastral/FeatureServer/0"
)
FIELDS = {"CO_NO": pa.int16(), "PARCEL_ID": pa.string()}  # the outFields allowlist
WKID = 6439  # NAD83(2011) / Florida GDL Albers, the layer's own projection
ALACHUA = 11
ALL_COUNTIES = range(11, 78)  # DOR county numbers
# Chosen default from the V11b Alachua bench (2026-11-08): 4 streams.
STREAMS = 4


def _base() -> tuple[str, bool]:
    """Return the layer URL (B2P_FGIO_REST_URL overrides it for tests) and whether
    plain http to a loopback host is allowed (only for a loopback override)."""
    override = os.environ.get("B2P_FGIO_REST_URL", "").strip()
    if not override:
        return LAYER_URL, False
    return override.rstrip("/"), is_loopback_url(override)


def _streams() -> int:
    raw = os.environ.get("B2P_FGIO_REST_STREAMS", "").strip()
    if not raw:
        return STREAMS
    if not raw.isdigit() or not 1 <= int(raw) <= 8:
        raise ValueError(f"B2P_FGIO_REST_STREAMS is {raw!r}; give 1 to 8")
    return int(raw)


def _counties(counties: list[int] | None) -> list[int]:
    """Alachua only, unless B2P_STATEWIDE is 1 on the statewide server (rule A3)."""
    statewide = os.environ.get("B2P_STATEWIDE") == "1"
    numbers = sorted(set(counties)) if counties else []
    if not numbers:
        if not statewide:
            raise ValueError(
                "parcels-fgio-rest fetches Alachua only (--counties 11) here; "
                "statewide needs B2P_STATEWIDE=1 on the statewide server"
            )
        numbers = list(ALL_COUNTIES)
    for n in numbers:
        if type(n) is not int or n not in ALL_COUNTIES:
            raise ValueError(f"DOR county numbers run from 11 to 77, not {n!r}")
        if n != ALACHUA and not statewide:
            raise ValueError(
                f"county {n}: Alachua (11) only here; other counties need "
                "B2P_STATEWIDE=1 on the statewide server"
            )
    return numbers


def fetch(out_dir: Path, counties: list[int] | None = None) -> Snapshot:
    """Write out_dir/co_no=NN/part.parquet for each county asked for."""
    numbers = _counties(counties)
    url, local = _base()
    root = data_dir()
    checkpoint = safe_child(root, "tmp/arcgis-pbf/parcels-fgio-rest")
    dates = set()
    for n in numbers:
        part = out_dir / f"co_no={n}" / "part.parquet"
        part.parent.mkdir(parents=True, exist_ok=True)
        got = fetch_to_parquet(
            url, f"CO_NO={n}", FIELDS, part, checkpoint=checkpoint, fmt="pbf",
            streams=_streams(), out_wkid=WKID, allow_local_http=local,
        )  # fmt: skip
        _check_county(part, n)
        dates.add(got.last_edit_date)
        print(
            f"parcels-fgio-rest: CO_NO {n}: {got.rows:,} rows, {got.stats.pages} "
            f"pages, {got.stats.wire_bytes:,} bytes, {got.stats.seconds:.1f} s",
            file=sys.stderr,
        )
    if len(dates) != 1 or None in dates:
        raise ValueError(
            f"the layer gave no single lastEditDate: {sorted(map(str, dates))}"
        )
    return snapshot_of(out_dir, dates.pop())


def _check_county(part: Path, n: int) -> None:
    """Refuse a file holding a row of another county or no row at all."""
    import pyarrow.compute as pc  # type: ignore[import-untyped]
    import pyarrow.parquet as pq  # type: ignore[import-untyped]

    co = pq.read_table(part, columns=["co_no"])["co_no"]
    if len(co) == 0:
        raise ValueError(f"no parcels for CO_NO {n}")
    if pc.any(pc.not_equal(co, n)).as_py() or co.null_count:
        raise ValueError(f"the CO_NO={n} answer holds rows of another county")
