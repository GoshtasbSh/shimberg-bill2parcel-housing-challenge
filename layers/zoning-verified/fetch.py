"""This script fetches verified zoning polygons for Alachua and gives each a class.

It pages the Alachua ZoningCountyWide ArcGIS layer, names each jurisdiction from the
layer's coded domain, maps every zone code through classes.yaml and writes one county
partition. Session 03 made it; b2p data fetch zoning-verified --counties 11 runs it.
Step 2 session E (team lead 2026-11-28) added the other counties, on the statewide
server only (A3): each jurisdiction's zoning map named in its county's zoning-rules
table (layers/zoning-rules/counties/<fips>.yaml) is paged, and each district takes its
class from that table's cited use-table fields (county_classes).
"""

import datetime as dt
import importlib.util
import logging
import os
import re
from collections.abc import Callable
from pathlib import Path
from types import ModuleType
from typing import Any

import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.parquet as pq  # type: ignore[import-untyped]
from b2p.arcgis import features_to_table, layer_info, query_features
from b2p.download import data_dir, is_loopback_url, snapshot_of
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


# --- Step 2 session E: the other counties (statewide server only, A3) ---------------

log = logging.getLogger(__name__)
COUNTY_TABLES = Path(__file__).parent.parent / "zoning-rules" / "counties"
# A district's class from the options a cited use table permits by right: the Census
# BPS structure class each option builds (b2p.options), so a townhouse is a 1-unit
# (single-family attached) dwelling as BPS counts it; rule 2 of classes.yaml takes the
# most intensive type named. The ADU builds no principal dwelling and names no class.
BPS_TO_CLASS = {"1-unit": "single_family", "2-units": "two_family",
                "3-4 units": "multifamily", "5+ units": "multifamily"}  # fmt: skip
INTENSITY = ("single_family", "two_family", "multifamily")
# Rule 5 of classes.yaml: a district name decides only agriculture, commercial and
# industrial; word stems matched on whole words, case-insensitive.
NAME_CLASS = (
    (re.compile(r"\bagricultur", re.I), "agricultural"),
    (re.compile(r"\b(?:commercial|business)\b", re.I), "commercial"),
    (re.compile(r"\bindustri", re.I), "industrial"),
)
COUNTY_REASON = (
    "class from the data collector's cited use-table fields or the district name "
    "(classes.yaml rules 2 and 5), not from a quoted district purpose statement"
)


def _rules_layer() -> ModuleType:
    """The zoning-rules layer script (read_table, table_of)."""
    path = Path(__file__).parent.parent / "zoning-rules" / "fetch.py"
    spec = importlib.util.spec_from_file_location("zoning_rules_layer", path)
    if spec is None or spec.loader is None:
        raise ImportError(path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def district_class(district: Any) -> tuple[str, str]:
    """(class, basis) of one district of a county table: the most intensive class
    of the options its cited permitted_options names; else single_family where its
    cited sf_detached_by_right is true; else the district name (rule 5); else other."""
    from b2p.options import BY_NAME

    f = district.fields
    listed = f.get("permitted_options")
    if listed is not None and listed.status == "cited":
        found = {BPS_TO_CLASS[BY_NAME[n.strip()].bps_class]
                 for n in str(listed.value).split(",")
                 if BY_NAME[n.strip()].bps_class is not None}  # fmt: skip
        if found:
            top = max(found, key=INTENSITY.index)
            return top, f"permitted_options {listed.value!r} ({listed.section})"
    sf = f.get("sf_detached_by_right")
    if sf is not None and sf.status == "cited" and sf.value == "true":
        return "single_family", f"sf_detached_by_right true ({sf.section})"
    for pattern, cls in NAME_CLASS:
        if pattern.search(district.name):
            return cls, f"district name {district.name!r}"
    return "other", "no cited use-table field or class-deciding name"


def county_classes(table: Any) -> dict[str, tuple[str, None, str]]:
    """Full zone code (jurisdiction key + district code) -> (class, confidence,
    reason) of a county table. Confidence is always NULL: the class is this
    project's reading of the collector's fields, never a quoted purpose statement."""
    out: dict[str, tuple[str, None, str]] = {}
    for d in table.districts:
        cls, basis = district_class(d)
        for code in d.zone_codes:
            out[d.jurisdiction + code] = (cls, None, f"{COUNTY_REASON}: {basis}")
    return out


def class_tables(
    co_no: int, folder: Path = COUNTY_TABLES
) -> tuple[dict[str, str], dict[str, tuple[float | None, str | None]]]:
    """(zone code -> class, zone code -> (confidence, reason)) of one county:
    Alachua's classes.yaml, another county's table (county_classes), or empty."""
    if co_no == ALACHUA:
        return load_classes(), code_confidence()
    rules = _rules_layer()
    path = rules.table_of(co_no, folder)
    if path is None:
        return {}, {}
    found = county_classes(rules.read_table(path))
    return ({c: v[0] for c, v in found.items()},
            {c: (v[1], v[2]) for c, v in found.items()})  # fmt: skip


def map_field(note: str, fields: list[str]) -> str:
    """The layer field holding the district code: the one layer field the zoning map
    note names as a whole word (the collector writes it in notes). Refuse none or
    more than one, so a guess never joins a parcel."""
    named = [f for f in fields if re.search(rf"(?<![\w]){re.escape(f)}(?![\w])", note)]
    if len(named) != 1:
        raise ValueError(
            f"the map note names {len(named)} layer fields ({named}); it must name "
            f"exactly one of {fields}"
        )
    return named[0]


Query = Callable[[str, str], tuple[list[dict[str, Any]], dt.date | None]]


def _arcgis_query(root: Path) -> Query:
    """Page one map layer through b2p.arcgis: (features, last edit date)."""

    def query(url: str, note: str) -> tuple[list[dict[str, Any]], dt.date | None]:
        info = layer_info(url, root=root)
        field = map_field(note, [f for f in info["fields"] if isinstance(f, str)])
        feats = query_features(url, "1=1", [field], root=root,
                               max_features=MAX_FEATURES)  # fmt: skip
        for f in feats:
            props = f.get("properties") or {}
            f["properties"] = {"OBJECTID": props.get(info["objectIdField"]),
                               "CODE": props.get(field)}  # fmt: skip
        return feats, info["lastEditDate"]

    return query


def county_rows(
    table: Any, query: Query
) -> tuple[list[dict[str, Any]], list[dt.date], dict[str, str]]:
    """(rows, dates, skipped) of one county: every polygon of each jurisdiction's
    map with zone_code = key + its district code (class from county_classes, NULL
    for a code the table lacks); a jurisdiction whose map cannot be read is skipped
    with the reason, never guessed."""
    classes = {c: v[0] for c, v in county_classes(table).items()}
    rows: list[dict[str, Any]] = []
    dates: list[dt.date] = []
    skipped: dict[str, str] = {}
    unknown: dict[str, set[str]] = {}
    for order, j in enumerate(table.jurisdictions, start=1):
        if j.zoning_map is None:
            skipped[j.key] = "no cited zoning map"
            continue
        try:
            feats, edit = query(j.zoning_map.url, j.zoning_map.note)
        except ValueError as err:
            skipped[j.key] = str(err)
            continue
        if not feats:
            skipped[j.key] = f"{j.zoning_map.url} returned no polygons"
            continue
        dates.append(edit or j.zoning_map.access_date)
        for f in feats:
            props = f.get("properties") or {}
            raw = _text(props.get("CODE"))
            code = None if raw is None else j.key + raw
            if code is not None and code not in classes:
                unknown.setdefault(j.key, set()).add(raw)  # type: ignore[arg-type]
            new = {"objectid": order * 10_000_000 + int(props.get("OBJECTID") or 0),
                   "juris_code": order, "juris_name": j.name, "zone_code": code,
                   "zone_district": raw, "zone_desc": None,
                   "zclass": classes.get(code) if code else None}  # fmt: skip
            rows.append({"properties": new, "geometry": f.get("geometry")})
    for key, codes in sorted(unknown.items()):
        log.warning(
            "county %s %s: map codes without a rules district (no class, "
            "zoning-proxy): %s", table.county_fips, key, sorted(codes),
        )  # fmt: skip
    for key, why in sorted(skipped.items()):
        log.warning("county %s %s: zoning map skipped: %s", table.county_fips, key, why)
    return rows, dates, skipped


def fetch_other(
    out_dir: Path, counties: list[int], folder: Path = COUNTY_TABLES,
    query: Query | None = None,
) -> Snapshot | None:  # fmt: skip
    """Write co_no=NN/part.parquet for each listed county with a zoning-rules table
    and at least one readable map; None when no county was written."""
    rules = _rules_layer()
    ask = query or _arcgis_query(data_dir())
    dates: list[dt.date] = []
    for co in counties:
        path = rules.table_of(co, folder)
        if path is None:
            log.warning("county %02d: no zoning-rules table; zoning-proxy", co)
            continue
        rows, got, _ = county_rows(rules.read_table(path), ask)
        if not rows:
            continue
        table = features_to_table(rows, SCHEMA.names[:-1]).cast(SCHEMA)
        part = out_dir / f"co_no={co:02d}" / "part.parquet"
        part.parent.mkdir(parents=True, exist_ok=True)
        pq.write_table(table.sort_by("objectid"), part)
        dates += got
    return snapshot_of(out_dir, max(dates)) if dates else None


def _juris_domain(url: str, info: dict[str, Any]) -> dict[int, str]:
    """Return the JURIS coded domain (code -> name) from the layer description."""
    domain = info["domains"].get("JURIS")
    if domain is None:
        raise ValueError(f"{url} has no JURIS coded domain{KEPT}")
    return dict(_coded_value(url, v) for v in domain.get("codedValues") or [])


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
    """Write out_dir/co_no=11/part.parquet for a request that includes Alachua; on
    the statewide server (A3) also every other asked county with a zoning-rules
    table (fetch_other)."""
    from b2p import fetch_scope

    if not fetch_scope.statewide():
        _check_counties(counties)
        return _fetch_alachua(out_dir)
    wanted = fetch_scope.fetch_counties("zoning-verified", counties)
    other = fetch_other(out_dir, [c for c in wanted if c != ALACHUA])
    if ALACHUA not in wanted:
        if other is None:
            raise ValueError(f"no zoning map was written for counties {wanted}{KEPT}")
        return other
    alachua = _fetch_alachua(out_dir)
    if other is None:
        return alachua
    return snapshot_of(out_dir, max(alachua.date, other.date))


def _fetch_alachua(out_dir: Path) -> Snapshot:
    """Alachua's ZoningCountyWide layer (Session 03)."""
    url = os.environ.get("B2P_ZONING_VERIFIED_BASE_URL", "").strip() or ALACHUA_URL
    local, root = is_loopback_url(url), data_dir()
    classes = load_classes()
    info = layer_info(url, root=root, allow_local_http=local)
    if info["lastEditDate"] is None:
        raise ValueError(f"{url} states no last edit date to date the snapshot{KEPT}")
    domain = _juris_domain(url, info)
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
