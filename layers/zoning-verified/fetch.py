"""This script fetches verified zoning polygons for Alachua and gives each a class.

It pages the Alachua ZoningCountyWide ArcGIS layer, names each jurisdiction from the
layer's coded domain, maps every zone code through classes.yaml and writes one county
partition. Session 03 made it; b2p data fetch zoning-verified --counties 11 runs it.
"""

import os
from pathlib import Path
from typing import Any

import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.parquet as pq  # type: ignore[import-untyped]
from b2p.arcgis import _get_json, features_to_table, layer_info, query_features
from b2p.download import data_dir, snapshot_of
from b2p.manifests import Snapshot
from b2p.rules import read_yaml

# Endpoints and counts from docs/plans/detailed/S03-sources.md (opened 2026-10-04).
ALACHUA_URL = (
    "https://services1.arcgis.com/MiBZ4u97DWldovjI/arcgis/rest/services/"
    "ZoningCountyWide/FeatureServer/0"
)
ALACHUA = 11  # DOR CO_NO; 2026 NAL/SDF/NAP Users Guide, Field 1 county numbers
MAX_FEATURES = 50_000  # 7,948 polygons on 2026-10-04
FIELDS = ["JURIS", "ZONECODE", "ZONEDISTRICT", "ZONEDEFIN"]
CLASSES = Path(__file__).with_name("classes.yaml")
KEPT = "; the old data is kept"
# Recorded, not fetched under the data rule (user decision 2026-10-04).
DOCUMENTED: dict[int, tuple[str, list[str]]] = {
    23: (
        "Miami-Dade",
        [
            "https://services.arcgis.com/8Pc9XBTAsYuxx9Ny/arcgis/rest/services/ZonepolyU_gdb/FeatureServer/0",
            "https://services.arcgis.com/8Pc9XBTAsYuxx9Ny/arcgis/rest/services/MunicipalZone_gdb/FeatureServer/0",
        ],
    ),
    16: (
        "Broward",
        [
            "https://services.arcgis.com/JMAJrTsHNLrSsWf5/arcgis/rest/services/Broward_Municipal_Service_District_Zoning/FeatureServer/2"
        ],
    ),
    58: (
        "Orange",
        [
            "https://ocgis4.ocfl.net/arcgis/rest/services/AGOL_Open_Data/MapServer/51",
            "https://services5.arcgis.com/mMuoPCaIYD4wEgDl/arcgis/rest/services/OrlandoLUZoning/FeatureServer/0",
        ],
    ),
    39: (
        "Hillsborough",
        [
            "https://services.arcgis.com/apTfC6SUmnNfnxuF/arcgis/rest/services/Zoning/FeatureServer/0",
            "https://arcgis.tampagov.net/arcgis/rest/services/OpenData/Planning/MapServer/28",
        ],
    ),
    62: ("Pinellas", []),  # one endpoint URL NOT FOUND in S03-sources.md
    47: (
        "Leon",
        [
            "https://intervector.leoncountyfl.gov/intervector/rest/services/MapServices/TLC_OverlayZoning_D_WM/MapServer/0"
        ],
    ),
}
SCHEMA = pa.schema(
    [
        ("objectid", pa.int64()),
        ("juris_code", pa.int64()),
        ("juris_name", pa.string()),
        ("zone_code", pa.string()),
        ("zone_district", pa.string()),
        ("zone_desc", pa.string()),
        ("zclass", pa.string()),
        ("geometry", pa.binary()),
    ]
)


def _check_counties(counties: list[int] | None) -> None:
    """Refuse statewide, documented-but-unfetched and source-less county requests."""
    if counties is None:
        raise ValueError(
            "zoning-verified is not fetched statewide under the data rule (user "
            "decision 2026-10-04); run it with --counties 11"
        )
    for number in counties:
        if number in DOCUMENTED:
            name = DOCUMENTED[number][0]
            raise ValueError(
                f"{name} (county {number}) has documented zoning endpoints in fetch.py "
                "but is not fetched under the data rule (user decision 2026-10-04)"
            )
    if ALACHUA not in counties:
        raise ValueError(
            f"no verified zoning source is fetched for counties {counties}; "
            "the zoning-proxy layer covers them"
        )


def load_classes(path: Path = CLASSES) -> dict[str, str]:
    """Return zone code -> class from classes.yaml, refusing a class or evidence gap."""
    table: dict[str, Any] = read_yaml(path)
    allowed, evidence = set(table["classes"]), table["evidence"]
    out = {}
    for code, (zclass, ref) in table["codes"].items():
        if zclass not in allowed or ref not in evidence:
            raise ValueError(f"classes.yaml: {code} has class {zclass!r}, ref {ref!r}")
        out[str(code)] = zclass
    return out


def code_confidence(path: Path = CLASSES) -> dict[str, tuple[float | None, str | None]]:
    """Return zone code -> (confidence, reason) for the parcels view.

    1.0 only where classes.yaml maps the code to a class other than other with a
    passage quoted from a source flagged adopting_code: true (an adopted zoning code);
    NULL with the reason for class other and for a class whose evidence comes from a
    source that is not an adopting code (the Waldo plan file, the layer's names).
    """
    table: dict[str, Any] = read_yaml(path)
    for name, source in table["sources"].items():
        flag = source.get("adopting_code")
        if type(flag) is not bool or (not flag and not source.get("reason")):
            raise ValueError(
                f"classes.yaml: source {name!r} needs adopting_code true or false, "
                "and a reason when false"
            )
    out: dict[str, tuple[float | None, str | None]] = {}
    for code, (zclass, ref) in table["codes"].items():
        ev = table["evidence"][ref]
        source = table["sources"][ev["source"]]
        if zclass == "other":
            why = ev.get("why") or f'{ev["at"]}: "{ev["text"]}"'
            out[str(code)] = (None, f"verified class other: {why}")
        elif not source["adopting_code"]:
            out[str(code)] = (None, f'{source["reason"]}: {ev["at"]} "{ev["text"]}"')
        else:
            out[str(code)] = (1.0, None)
    return out


def _juris_domain(url: str, root: Path, local: bool) -> dict[int, str]:
    """Return the JURIS coded domain (code -> name) read from the layer description."""
    body = _get_json(url, {"f": "json"}, root, local)[0]
    for field in body.get("fields") or []:
        if isinstance(field, dict) and field.get("name") == "JURIS":
            values = (field.get("domain") or {}).get("codedValues") or []
            return dict(_coded_value(url, v) for v in values)
    raise ValueError(f"{url} has no JURIS coded domain{KEPT}")


def _is_int(value: object) -> bool:
    """Return whether value is a plain integer (not a bool, float or string)."""
    return isinstance(value, int) and not isinstance(value, bool)


def _coded_value(url: str, entry: object) -> tuple[int, str]:
    """Return (code, name) of one JURIS codedValues entry; refuse anything else."""
    if isinstance(entry, dict):
        code, name = entry.get("code"), entry.get("name")
        if _is_int(code) and isinstance(name, str) and name.strip():
            return code, name.strip()  # type: ignore[return-value]
    raise ValueError(
        f"{url}: a JURIS codedValues entry needs an integer code and a name, "
        f"got {entry!r:.100}{KEPT}"
    )


def _text(value: object) -> str | None:
    """Return a stripped string, or None for a missing or blank value."""
    return None if value is None or not str(value).strip() else str(value).strip()


def _rows(
    features: list[dict[str, Any]], domain: dict[int, str], classes: dict[str, str]
) -> list[dict[str, Any]]:
    """Return features with the output columns as properties; refuse unknown codes."""
    out, bad_juris, unmapped = [], set(), set()
    for feature in features:
        props = feature.get("properties") or {}
        juris, code = props.get("JURIS"), _text(props.get("ZONECODE"))
        if not _is_int(juris) or juris not in domain:
            bad_juris.add(repr(juris))
        if code is not None and code not in classes:
            unmapped.add(code)
        new = {
            "objectid": props.get("OBJECTID"),
            "juris_code": juris,
            "juris_name": domain.get(juris) if _is_int(juris) else None,
            "zone_code": code,
            "zone_district": _text(props.get("ZONEDISTRICT")),
            "zone_desc": _text(props.get("ZONEDEFIN")),
            "zclass": classes.get(code) if code else None,
        }
        out.append({"properties": new, "geometry": feature.get("geometry")})
    if bad_juris:
        raise ValueError(f"JURIS codes outside the domain: {sorted(bad_juris)}{KEPT}")
    if unmapped:
        raise ValueError(
            f"zone codes missing from classes.yaml: {sorted(unmapped)}; add each "
            f"with its class and cited code text{KEPT}"
        )
    return out


def fetch(out_dir: Path, counties: list[int] | None = None) -> Snapshot:
    """Write out_dir/co_no=11/part.parquet for a request that includes Alachua."""
    _check_counties(counties)
    url = os.environ.get("B2P_ZONING_VERIFIED_BASE_URL", "").strip() or ALACHUA_URL
    local, root = url != ALACHUA_URL, data_dir()
    classes = load_classes()
    info = layer_info(url, root=root, allow_local_http=local)
    if info["lastEditDate"] is None:
        raise ValueError(f"{url} states no last edit date to date the snapshot{KEPT}")
    domain = _juris_domain(url, root, local)
    features = query_features(
        url, "1=1", FIELDS, root=root, max_features=MAX_FEATURES, allow_local_http=local
    )
    if not features:
        raise ValueError(f"{url} returned no zoning polygons{KEPT}")
    rows = _rows(features, domain, classes)
    table = features_to_table(rows, SCHEMA.names[:-1]).cast(SCHEMA)
    part = out_dir / f"co_no={ALACHUA:02d}" / "part.parquet"
    part.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(table.sort_by("objectid"), part)
    return snapshot_of(out_dir, info["lastEditDate"])
