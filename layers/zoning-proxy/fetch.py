"""This script fetches 2020 future land use polygons and holds the proxy zoning rule.

It reads FLU_L2_2020 features of each requested county through the ArcGIS paging helper,
labels each polygon with its class from lookup.yaml and writes co_no=NN/part.parquet.
Session 03 made it; b2p data fetch zoning-proxy runs it. V05b moved the lookup read onto
the guarded YAML loader of b2p.rules. V11a (A1-4) moved the source to the keyless UF
GeoPlan MapServer, since the FLU_L2_2020 FeatureServer now answers 499 Token Required.
"""

import datetime as dt
import os
from pathlib import Path
from typing import Any

import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.parquet as pq  # type: ignore[import-untyped]
from b2p.arcgis import (
    KEPT,
    MAX_TOTAL_BYTES,
    MAX_WKB_BYTES,
    count,
    features_to_table,
    layer_info,
    query_features,
)
from b2p.download import DownloadError, data_dir, is_loopback_url, snapshot_of
from b2p.fetch_scope import file_cap, statewide
from b2p.manifests import Snapshot
from b2p.rules import read_yaml
from b2p.transport import DeadlinePassed, TooLarge

DEFAULT_LAYER = (
    "https://cancer.at.geoplan.ufl.edu/arcgis/rest/services/est/"
    "Future_Land_Use/MapServer/0"
)
# The MapServer states no editingInfo.lastEditDate. Its features are the FGDL release
# "Florida Level 2 Future Land Use 2020 - April 2022" (flu_l2_2020_apr22.xml, pubdate
# 20220427, ptvctcnt 322596; read 2026-11-07), so a layer without an edit date is
# dated by that pubdate, and only while its statewide count still equals ptvctcnt:
# a silent change of release is refused, not stored under the old date.
RELEASE_DATE = dt.date(2022, 4, 27)
RELEASE_COUNT = 322_596
LOOKUP = Path(__file__).with_name("lookup.yaml")
CLASSES = frozenset(
    {
        "single_family",
        "two_family",
        "multifamily",
        "mixed",
        "commercial",
        "industrial",
        "agricultural",
        "other",
    }
)
FIELDS = ["FLU_ID", "JURISDICT", "COUNTY", "FLU_L2", "FLU_L2_DESC", "RES", "FLUHORIZON"]
# On the statewide server only (B2P_STATEWIDE=1). Measured 2026-12-19 before the first
# statewide run: Orange County's 18,713 polygons are about 475 MB of GeoJSON (Clay's
# 3,451 are 70 MB, with 27 MB of shapes), and one 2,000-feature page of Orange passes
# the 100 MB page cap, so the one-county caps of b2p.arcgis (250 MB of pages, 100 MB
# of shapes, 600 s) refuse the largest counties and, with them, the whole layer.
# There a county is read in 250-feature pages with no total cap (file_cap, the team
# lead's 2026-12-06 rule for a per-county file) and these time and repair limits.
# The same polygons are stored either way; off the server nothing changes.
SERVER_PAGE = 250
SERVER_SECONDS = 6 * 3600.0  # one county, all pages
SERVER_REPAIR_SECONDS = 1800.0
SERVER_REPAIR_BYTES = 16_000_000_000
SERVER_TRIES = 3  # reads of one county before the layer fails
# DOR county numbers 11 to 77 in the order of the 2026 NAL Users Guide (Field 1, p. 2),
# spelled as the FLU_L2_2020 COUNTY field spells them (read 2026-10-04).
COUNTY_NAMES = dict(
    enumerate(
        [
            "ALACHUA",
            "BAKER",
            "BAY",
            "BRADFORD",
            "BREVARD",
            "BROWARD",
            "CALHOUN",
            "CHARLOTTE",
            "CITRUS",
            "CLAY",
            "COLLIER",
            "COLUMBIA",
            "MIAMI-DADE",
            "DESOTO",
            "DIXIE",
            "DUVAL",
            "ESCAMBIA",
            "FLAGLER",
            "FRANKLIN",
            "GADSDEN",
            "GILCHRIST",
            "GLADES",
            "GULF",
            "HAMILTON",
            "HARDEE",
            "HENDRY",
            "HERNANDO",
            "HIGHLANDS",
            "HILLSBOROUGH",
            "HOLMES",
            "INDIAN RIVER",
            "JACKSON",
            "JEFFERSON",
            "LAFAYETTE",
            "LAKE",
            "LEE",
            "LEON",
            "LEVY",
            "LIBERTY",
            "MADISON",
            "MANATEE",
            "MARION",
            "MARTIN",
            "MONROE",
            "NASSAU",
            "OKALOOSA",
            "OKEECHOBEE",
            "ORANGE",
            "OSCEOLA",
            "PALM BEACH",
            "PASCO",
            "PINELLAS",
            "POLK",
            "PUTNAM",
            "ST JOHNS",
            "ST LUCIE",
            "SANTA ROSA",
            "SARASOTA",
            "SEMINOLE",
            "SUMTER",
            "SUWANNEE",
            "TAYLOR",
            "UNION",
            "VOLUSIA",
            "WAKULLA",
            "WALTON",
            "WASHINGTON",
        ],  # fmt: skip
        start=11,
    )
)


def _check_row(key: str, row: Any, extra: tuple[str, ...]) -> None:
    """Raise unless row has a known class (or None), a 0..1 confidence and a reason."""
    if not isinstance(row, dict) or not all(k in row for k in extra):
        raise ValueError(f"lookup row {key} lacks one of {extra}")
    cls, conf = row.get("class"), row.get("confidence")
    if cls is not None and cls not in CLASSES:
        raise ValueError(f"lookup row {key}: class {cls!r} is not one of the eight")
    ok = isinstance(conf, int | float) and not isinstance(conf, bool) and 0 <= conf <= 1
    if (cls is None) != (conf is None) or (cls is not None and not ok):
        raise ValueError(f"lookup row {key}: confidence {conf!r} must be 0..1")
    if not str(row.get("reason") or "").strip():
        raise ValueError(f"lookup row {key} has no reason")
    if not set(row.get("exclude") or []) <= CLASSES:
        raise ValueError(f"lookup row {key}: exclude names an unknown class")


def load_lookup(path: Path = LOOKUP) -> dict[str, Any]:
    """Read lookup.yaml; raise ValueError on a missing use code or a bad row."""
    data = read_yaml(path)  # the one guarded loader: size, alias, depth, mapping
    uses, flu = data.get("use_codes") or {}, data.get("flu_l2") or {}
    missing = sorted({f"{n:03d}" for n in range(100)} - set(uses))
    if missing or len(uses) != 100:
        raise ValueError(
            f"lookup.yaml must list use codes 000 to 099; missing {missing}"
        )
    for key, row in uses.items():
        _check_row(key, row, ("description", "page", "decides", "class", "reason"))
        if row["decides"] not in ("use_code", "flu") or row["class"] is None:
            raise ValueError(f"lookup row {key}: decides use_code or flu, with a class")
    for key, row in flu.items():
        _check_row(key, row, ("definition", "class", "reason"))
    return {"use_codes": uses, "flu_l2": flu}


def proxy_class(
    dor_uc: str | None, flu: list[tuple[int, str]], lookup: dict[str, Any]
) -> dict[str, Any]:
    """Return zclass, confidence and basis for one parcel.

    flu holds (objectid, FLU_L2) of every FLU polygon holding the parcel point. A use
    code that decides keeps its class; else the lowest objectid polygon with a class
    not excluded by the use code wins; else the use code class is the fallback. With
    no use code in the lookup and no classed polygon, class and confidence are None
    (basis none): no information is not a class.
    """
    codes = lookup["flu_l2"]
    unknown = sorted({code for _, code in flu if code not in codes})
    if unknown:
        raise ValueError(f"FLU_L2 codes {unknown} are not in lookup.yaml")
    row = lookup["use_codes"].get(dor_uc) if dor_uc else None
    if row and row["decides"] == "use_code":
        return {
            "zclass": row["class"],
            "confidence": row["confidence"],
            "basis": "use_code",
        }
    skip = set(row.get("exclude") or []) if row else set()
    for _, code in sorted(flu):
        cls = codes[code]["class"]
        if cls is not None and cls not in skip:
            return {
                "zclass": cls,
                "confidence": codes[code]["confidence"],
                "basis": "flu",
            }
    if row:
        conf = row["confidence"]
        return {
            "zclass": row["class"],
            "confidence": conf,
            "basis": "use_code_fallback",
        }
    return {"zclass": None, "confidence": None, "basis": "none"}


def _county_table(layer: str, co_no: int, lookup: dict[str, Any], local: bool) -> Any:
    """Return one county's FLU polygons with their lookup class and confidence."""
    name = COUNTY_NAMES[co_no]
    where = f"COUNTY LIKE '%{name}%'"  # also matches shared rows like 'GILCHRIST, LEVY'
    feats = query_features(
        layer, where, FIELDS, root=data_dir(), allow_local_http=local, **_server_caps()
    )
    if not feats:
        raise ValueError(f"no FLU polygons match {where} for {name}{KEPT}")
    table = features_to_table(feats, ["OBJECTID", *FIELDS])
    codes = table.column("FLU_L2").to_pylist()
    unknown = sorted({str(c) for c in codes if c not in lookup["flu_l2"]})
    if unknown:
        raise ValueError(f"FLU_L2 codes {unknown} are not in lookup.yaml{KEPT}")
    rows = [lookup["flu_l2"][c] for c in codes]
    columns = {n.lower(): table.column(n) for n in ["OBJECTID", *FIELDS]}
    columns["zclass"] = pa.array([r["class"] for r in rows], pa.string())
    columns["confidence"] = pa.array([r["confidence"] for r in rows], pa.float64())
    columns["geometry"] = table.column("geometry")
    return pa.table(columns).sort_by("objectid")


def _county_read(layer: str, co_no: int, lookup: dict[str, Any], local: bool) -> Any:
    """_county_table; on the statewide server a county whose download failed is read
    again (SERVER_TRIES in all) before the layer fails, because a failed layer starts
    again at its first county. Off the server: one try, as before."""
    tries = SERVER_TRIES if statewide() else 1
    for left in range(tries - 1, -1, -1):
        try:
            return _county_table(layer, co_no, lookup, local)
        except DownloadError as err:
            # too large or out of time is not a passing fault: no second read
            if not left or isinstance(err, TooLarge | DeadlinePassed):
                raise
    raise AssertionError("unreachable")


def _server_caps() -> dict[str, Any]:
    """The query limits of one county: none here (the b2p.arcgis caps), the larger
    ones above on the statewide server."""
    if not statewide():
        return {}
    return {
        "page_size": SERVER_PAGE,
        "max_seconds": SERVER_SECONDS,
        "max_total_bytes": file_cap(MAX_TOTAL_BYTES),
        "max_wkb_bytes": file_cap(MAX_WKB_BYTES),
        "repair_seconds": SERVER_REPAIR_SECONDS,
        "max_repair_bytes": SERVER_REPAIR_BYTES,
        "shrink_pages": True,
    }


def _release_date(layer: str, local: bool) -> dt.date:
    """Return RELEASE_DATE when the layer still holds the FGDL April 2022 release."""
    total = count(layer, "1=1", root=data_dir(), allow_local_http=local)
    if total != RELEASE_COUNT:
        raise ValueError(
            f"{layer} states no last edit date and holds {total:,} features, not the "
            f"{RELEASE_COUNT:,} of the FGDL April 2022 release, so the snapshot cannot "
            f"be dated{KEPT}"
        )
    return RELEASE_DATE


def fetch(out_dir: Path, counties: list[int] | None = None) -> Snapshot:
    """Write out_dir/co_no=NN/part.parquet per county (all 67 when counties is None)."""
    numbers = sorted(set(counties)) if counties else sorted(COUNTY_NAMES)
    bad = [n for n in numbers if n not in COUNTY_NAMES]
    if bad:
        raise ValueError(f"county numbers {bad} are not DOR numbers 11 to 77")
    override = os.environ.get("B2P_ZONING_PROXY_BASE_URL", "").strip()
    layer = override or DEFAULT_LAYER
    local = is_loopback_url(layer)
    lookup = load_lookup()
    info = layer_info(layer, root=data_dir(), allow_local_http=local)
    date = info["lastEditDate"] or _release_date(layer, local)
    for n in numbers:  # one county in memory; a failure leaves out_dir for the registry
        part = out_dir / f"co_no={n:02d}" / "part.parquet"
        table = _county_read(layer, n, lookup, local)
        part.parent.mkdir(parents=True, exist_ok=True)
        pq.write_table(table, part)
    return snapshot_of(out_dir, date)
