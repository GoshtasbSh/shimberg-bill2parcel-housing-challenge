"""This script fetches FEMA flood hazard zones from the National Flood Hazard Layer.

For each requested county it pages NFHL layer 28 by DFIRM_ID '<county fips>C', turns
FEMA's -9999 null BFE into NULL and writes co_no=NN/part.parquet; the snapshot date is
the latest of the FIRM panel effective dates (layer 3) and the effective LOMR dates
(layer 1), since the zone polygons already include those map revisions. Session 03
made it.
"""

import datetime as dt
import os
from pathlib import Path
from typing import Any

import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.parquet as pq  # type: ignore[import-untyped]
from b2p.arcgis import features_to_table, query_features
from b2p.download import data_dir, is_loopback_url, snapshot_of
from b2p.manifests import Snapshot
from b2p.store import COUNTY_FIPS

DEFAULT_BASE = "https://hazards.fema.gov/arcgis/rest/services/public/NFHL/MapServer"
ZONES_LAYER, PANELS_LAYER, LOMRS_LAYER = 28, 3, 1
# NFHL layer 1 "LOMRs" (read 2026-10-05): STATUS is 'Effective' or 'Superseded'; only an
# effective revision is part of the current map.
EFFECTIVE = "Effective"
SOURCE_FIELDS = ["DFIRM_ID", "FLD_ZONE", "ZONE_SUBTY", "SFHA_TF", "STATIC_BFE"]
COLUMNS = ["fld_zone", "zone_subty", "sfha_tf", "static_bfe", "dfirm_id"]
# FIRM Database Technical Reference, Nov 2024, PDF page 21: the "Null" value is -9999
# for numeric fields and 9/9/9999 for dates.
NULL_NUMBER = -9999
NULL_YEAR = 9999
# Order the parcel join (Session 03 Task 13) uses when a point falls in several zones,
# after preferring SFHA_TF 'T'; this is the project's stated rule from the S03 plan.
ZONE_ORDER = ("V", "VE", "A", "AE", "AH", "AO", "AR", "A99", "X", "D")
# On 2026-10-04 a 2,000-feature page at offset 2000 of 12001C answered HTTP 500 "Error
# performing query operation" four times running, while 500-feature pages answered 200.
PAGE_SIZE = 500
MAX_FEATURES = 200_000  # per county; Alachua held 3,391 on 2026-10-04
KEPT = "; the old data is kept"
SCHEMA = pa.schema(
    [(c, pa.float64() if c == "static_bfe" else pa.string()) for c in COLUMNS]
    + [("geometry", pa.binary())]
)


def _base() -> tuple[str, bool]:
    """Return the map service URL and whether local http is allowed (tests only)."""
    override = os.environ.get("B2P_FLOOD_NFHL_BASE_URL", "").strip()
    if not override:
        return DEFAULT_BASE, False
    return override.rstrip("/"), is_loopback_url(override)


def _bfe(value: Any) -> float | None:
    """Return a static BFE in feet, or None for FEMA's -9999 null or no value."""
    if value is None or value == NULL_NUMBER:
        return None
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise ValueError(f"STATIC_BFE {value!r} is not a number{KEPT}")
    return float(value)


def _zones(base: str, local: bool, dfirm: str) -> list[dict[str, Any]]:
    """Return one county's zone features with lowercase properties, checked."""
    got = query_features(
        f"{base}/{ZONES_LAYER}",
        f"DFIRM_ID='{dfirm}'",
        SOURCE_FIELDS,
        root=data_dir(),
        page_size=PAGE_SIZE,
        max_features=MAX_FEATURES,
        allow_local_http=local,
    )
    if not got:
        raise ValueError(f"NFHL holds no flood zones with DFIRM_ID {dfirm}{KEPT}")
    rows = []
    for f in got:
        p = f.get("properties") or {}
        if p.get("DFIRM_ID") != dfirm:
            raise ValueError(
                f"a feature has DFIRM_ID {p.get('DFIRM_ID')!r}, not {dfirm}"
            )
        if not f.get("geometry"):
            raise ValueError(f"a {dfirm} flood zone has no geometry{KEPT}")
        props = {c: p.get(c.upper()) for c in COLUMNS}
        rows.append(
            {**f, "properties": props | {"static_bfe": _bfe(props["static_bfe"])}}
        )
    return rows


def _days(features: list[dict[str, Any]], dfirms: list[str]) -> list[dt.date]:
    """Return the EFF_DATE days of features of the DFIRM ids, skipping 9/9/9999."""
    days = []
    for f in features:
        props = f.get("properties") or {}
        ms = props.get("EFF_DATE")
        if props.get("DFIRM_ID") not in dfirms:
            continue
        if isinstance(ms, int) and not isinstance(ms, bool):
            day = dt.datetime.fromtimestamp(ms / 1000, dt.UTC).date()
            if day.year != NULL_YEAR:
                days.append(day)
    return days


def _latest_date(base: str, local: bool, dfirms: list[str]) -> dt.date:
    """Return the latest FIRM panel or effective LOMR date over the DFIRM ids.

    A county must have a dated panel; LOMRs are optional (many counties have none).
    """
    where = " OR ".join(f"DFIRM_ID='{d}'" for d in dfirms)
    fields, root = ["DFIRM_ID", "EFF_DATE"], data_dir()
    panels = query_features(
        f"{base}/{PANELS_LAYER}",
        where,
        fields,
        root=root,
        allow_local_http=local,
        geometry=False,  # only the dates are read
    )
    days = _days(panels, dfirms)
    if not days:
        raise ValueError(f"no FIRM panel of {', '.join(dfirms)} has an effective date")
    lomrs = query_features(
        f"{base}/{LOMRS_LAYER}",
        f"({where}) AND STATUS='{EFFECTIVE}'",
        [*fields, "STATUS"],
        root=root,
        allow_local_http=local,
        geometry=False,
    )
    effective = [
        f for f in lomrs if (f.get("properties") or {}).get("STATUS") == EFFECTIVE
    ]
    return max(days + _days(effective, dfirms))


def fetch(out_dir: Path, counties: list[int] | None = None) -> Snapshot:
    """Write out_dir/co_no=NN/part.parquet per county (all 67 when counties is None)."""
    base, local = _base()
    numbers = sorted(set(counties)) if counties else sorted(COUNTY_FIPS)
    unknown = [n for n in numbers if n not in COUNTY_FIPS]
    if unknown:
        raise ValueError(f"not DOR county numbers (11 to 77): {unknown}")
    dfirms = {n: f"{COUNTY_FIPS[n]}C" for n in numbers}
    for n, dfirm in dfirms.items():  # a failure leaves out_dir for the registry to drop
        table = features_to_table(_zones(base, local, dfirm), COLUMNS).cast(SCHEMA)
        part = out_dir / f"co_no={n:02d}" / "part.parquet"
        part.parent.mkdir(parents=True)
        pq.write_table(table, part)
    day = _latest_date(base, local, list(dfirms.values()))
    return snapshot_of(out_dir, day)
