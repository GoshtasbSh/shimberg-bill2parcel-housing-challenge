"""This module writes the clearly synthetic three-county data folder of the Step 2
end-to-end readiness test (team lead 2026-11-28): the store sample of synth_store
(counties 11 and 12) plus county 14, a copy of county 11 under its own number,
FIPS and parcel ids, and the layers the fit chain reads for each county: Map Data PIN
rolls 2015F to 2017F, NAL build years and units, BPS permits 2012 to 2018, PEP
housing units, a data.lock and, for counties 12 and 14, a data collector zoning
table and its zoning map (the Step 2 E join). County 14 (Bradford, 12007) shares
Alachua's regional planning council, so the alpha shrinkage has an RPC with two
counties; county 12 (Baker) permits single-family homes only, the case a class
without fit-year buildings refuses. Every number is planted and illustrative, never
real. Session S2E made it.
"""

from __future__ import annotations

import datetime as dt
import shutil
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
import shapely
from b2p.datalock import DataLock, LockRow, write_lock
from b2p.download import snapshot_of
from b2p.manifests import classify_licence
from b2p.registry import scan
from b2p.vintage import PARCELS, Catalogue, VintageInput, lock_rows, with_catalogue
from synth_store import build_sample, parcel_point, parcels

COUNTIES = {11: "12001", 12: "12003", 14: "12007"}
VINTAGES = (2015, 2016, 2017)  # PIN rolls: fit years 2016-2017, rolling origin 2018
BPS_YEARS = range(2012, 2019)
WHEN = dt.datetime(2026, 11, 1, tzinfo=dt.UTC)
# Planted BPS units per year (1-unit, 2-units, 3-4 units, 5+ units) and units per
# building of the 5+ class; the three counties differ so their fits differ.
UNITS = {"12001": (1.0, 0.4, 0.3, 2.0), "12003": (0.4, 0.0, 0.0, 0.0),
         "12007": (0.8, 0.6, 0.3, 4.0)}  # fmt: skip
STRUCTURES = ("1-unit", "2-units", "3-4 units", "5+ units")
UPB = (1.0, 2.0, 3.0, 20.0)
# per county: parcel_id -> (act_yr_blt, units) of a planted new build. Counties 11
# and 14 build every class in each fit year (2016, 2017), so every class has a
# target and an s_exist share in both; county 12 builds one unit a year.
_EVERY = ((2016, 1), (2017, 1), (2016, 2), (2017, 2), (2016, 3), (2017, 4),
          (2016, 10), (2017, 20))  # fmt: skip
BUILT = {11: {"SYN-11011": (2015, 1), **{f"SYN-11{20 + i:03d}": b
                                          for i, b in enumerate(_EVERY)}},
         12: {"SYN-12005": (2016, 1), "SYN-12002": (2017, 1)},
         14: {"SYN-14011": (2015, 1), **{f"SYN-14{20 + i:03d}": b
                                          for i, b in enumerate(_EVERY)}}}  # fmt: skip
# per county: parcels vacant in every roll (vacant residential 000, never built),
# the land the fit's options build on
VACANT = {
    11: [
        "SYN-11007",
        "SYN-11009",
        "SYN-11010",
        *(f"SYN-11{i:03d}" for i in range(14, 20)),
    ],
    12: ["SYN-12006", "SYN-12007", "SYN-12008", "SYN-12009"],
    14: [
        "SYN-14007",
        "SYN-14009",
        "SYN-14010",
        *(f"SYN-14{i:03d}" for i in range(14, 20)),
    ],
}
# The planted new-build rent premium of counties 12 and 14 (county 12's store row
# has none, so its options would be missing an input); Alachua's sample value.
PREMIUM = 0.2
# Switches the chain changes in the assumption set: none. Counties 12 and 14 take
# their own zoning through the zoning-map join (Step 2 E), so the default
# not_found_as_missing_input true runs as in Alachua (session-S2E.md finding 1).
SWITCH: dict[str, Any] = {}
# The collector-style zoning table of counties 12 and 14 (tools/zoning_csv.py input):
# one unincorporated jurisdiction, its map and two residential districts with every
# field of the collector's form. Planted values, synthetic URLs, never real.
SYN_URL = "https://library.municode.com/fl/synthetic/codes/code_of_ordinances"
MAP_URL = "https://gis.example.org/arcgis/rest/services/SynZoning/FeatureServer/0"
DISTRICTS = {
    "RSF-1": ("Residential Single Family", {
        "min_lot_size": ("7500", "sq ft"), "front_setback": ("25", "ft"),
        "side_setback": ("7.5", "ft"), "rear_setback": ("20", "ft"),
        "max_height": ("2", "stories"), "max_density": ("5", "units/acre"),
        "lot_coverage_max": ("0.4", "share of lot"),
        "max_units_by_right": ("2", "units"), "adu_status": ("allowed", ""),
        "adu_limits": ("one per lot, 800 sq ft", ""),
        "parking_sf": ("2", "spaces per unit"), "parking_adu": ("1", "spaces per unit"),
        "parking_mf": ("1.5", "spaces per unit"),
        "permitted_options": ("single_family_detached,duplex,adu", "")}),
    "RMF-12": ("Residential Multi Family", {
        "min_lot_size": ("5000", "sq ft"), "front_setback": ("20", "ft"),
        "side_setback": ("10", "ft"), "rear_setback": ("15", "ft"),
        "max_height": ("3", "stories"), "max_density": ("12", "units/acre"),
        "max_units_by_right": ("8", "units"),
        "lot_coverage_max": ("0.5", "share of lot"), "adu_status": ("not allowed", ""),
        "parking_sf": ("2", "spaces per unit"),
        "parking_mf": ("1.5", "spaces per unit"),
        "permitted_options": (
            "duplex,triplex_fourplex,townhouse,small_apartments", "")}),
}  # fmt: skip
# each county's map: (district, lon west, lon east) boxes over 29.55-29.75 N (county
# 14, the copy of 11) or 30.45-30.55 N (county 12). County 14's vacant lots 7, 9 and
# 10 lie in RSF-1, lots 14 to 19 in RMF-12 (synth_store.parcel_point).
MAPS = {12: [("RSF-1", -82.06, -81.86, 30.45, 30.55)],
        14: [("RSF-1", -82.65, -82.34, 29.55, 29.75),
             ("RMF-12", -82.34, -82.15, 29.55, 29.75)]}  # fmt: skip
TO = 14  # the copied county
FROM = 11


def _rename(v: Any) -> Any:
    if isinstance(v, str):
        return (
            v.replace(f"SYN-{FROM}", f"SYN-{TO}")
            .replace(COUNTIES[FROM], COUNTIES[TO])
            .replace(f"C{FROM}-", f"C{TO}-")
        )
    return v


def _copy_table(t: pa.Table) -> pa.Table:
    cols = {}
    for name in t.column_names:
        col = t.column(name)
        if name == "co_no":
            cols[name] = pa.array([TO] * t.num_rows, col.type)
        elif pa.types.is_string(col.type):
            cols[name] = pa.array([_rename(v) for v in col.to_pylist()], col.type)
        else:
            cols[name] = col
    return pa.table(cols, schema=t.schema)


def clone_county(data: Path) -> None:
    """County 14: every co_no=12 partition and every row of county 12 in a
    statewide table, under number 14, FIPS 12007 and SYN-14 parcel ids."""
    for part in sorted(data.glob(f"*/co_no={FROM}/part.parquet")):
        if part.parent.parent.name == "store":
            continue
        dst = part.parent.parent / f"co_no={TO}" / "part.parquet"
        dst.parent.mkdir(parents=True, exist_ok=True)
        pq.write_table(_copy_table(pq.read_table(part)), dst)
    for path in sorted(data.glob("*/*.parquet")):
        if path.parent.name == "store" or "co_no=" in path.parent.name:
            continue
        t = pq.read_table(path)
        key = ("county_fips" if "county_fips" in t.column_names else
               "co_no" if "co_no" in t.column_names else None)  # fmt: skip
        if key is None:
            continue
        want = COUNTIES[FROM] if key == "county_fips" else FROM
        rows = t.filter(pc.equal(t[key], pa.scalar(want, t.schema.field(key).type)))
        if rows.num_rows:
            pq.write_table(pa.concat_tables([t, _copy_table(rows)]), path)


def _ids(co: int) -> list[tuple[int, str]]:
    out = [(i, p) for c, i, p in parcels() if c == (FROM if co == TO else co)]
    return [(i, _rename(p)) if co == TO else (i, p) for i, p in out]


def _box(lon: float, lat: float) -> Any:
    import pyproj

    x, y = pyproj.Transformer.from_crs("EPSG:4269", "EPSG:2238",
                                       always_xy=True).transform(lon, lat)  # fmt: skip
    return shapely.box(x - 100, y - 50, x + 100, y + 50)  # 200 ft x 100 ft lots


def write_pins(data: Path, co: int) -> None:
    """The Map Data PIN rolls 2015F to 2017F of county co: every parcel in each."""
    rows: list[tuple[str, str, bytes]] = []
    src = FROM if co == TO else co
    for v in VINTAGES:
        for i, pid in _ids(co):
            rows.append((f"{v}F", pid, shapely.to_wkb(_box(*parcel_point(src, i)))))
    table = pa.table({
        "co_no": pa.array([co] * len(rows), pa.int16()),
        "vintage": [r[0] for r in rows],
        "fid": list(range(len(rows))),
        "parcel_id": [r[1] for r in rows],
        "geometry": pa.array([r[2] for r in rows], pa.binary()),
    })  # fmt: skip
    n = len(_ids(co))
    items = [
        VintageInput(
            input_id=f"parcels-mapdata-dor-{v}f", layer=PARCELS, kind="mapdata-pin",
            vintage=f"{v}F", roll_year=v, file="pin",
            url=f"https://floridarevenue.com/syn/{v}F/county{co}_pin.zip", bytes=10,
            sha256=f"{co:02d}{v}".ljust(64, "e"), asof=dt.date(v, 3, 18),
            asof_evidence="synthetic", rows=n, distinct_ids=n,
            details={"crs": "EPSG:2238"},
        )
        for v in VINTAGES
    ]  # fmt: skip
    path = data / PARCELS / f"co_no={co}" / "part.parquet"
    path.parent.mkdir(parents=True, exist_ok=True)
    cat = Catalogue(inputs=items, skipped=[])
    pq.write_table(table.cast(with_catalogue(table.schema, cat)), path)


def write_built(data: Path, co: int) -> None:
    """Set county co's planted builds (BUILT: year and units) and vacant lots
    (VACANT: use code 000, no build year, no building); every other row stays as
    built 1990."""
    path = data / "nal-dor" / f"co_no={co}" / "part.parquet"
    t = pq.read_table(path)
    ids = t["parcel_id"].to_pylist()
    vac = set(VACANT[co])
    built = BUILT[co]
    old_y = t["act_yr_blt"].to_pylist()
    old_u = t["no_res_unts"].to_pylist()
    years = [None if p in vac else built.get(p, (y, 0))[0]
             for p, y in zip(ids, old_y, strict=True)]  # fmt: skip
    units = [built[p][1] if p in built else u
             for p, u in zip(ids, old_u, strict=True)]  # fmt: skip
    utype = t.schema.field("no_res_unts").type
    new = {"act_yr_blt": pa.array(years, pa.int64()),
           "no_res_unts": pa.array(units, utype)}  # fmt: skip
    for name, value in (("dor_uc", "000"), ("tot_lvg_area", 0), ("no_res_unts", 0),
                        ("no_buldng", 0)):  # fmt: skip
        old = new[name].to_pylist() if name in new else t[name].to_pylist()
        new[name] = pa.array([value if p in vac else v for p, v in zip(ids, old,
                              strict=True)], t.schema.field(name).type)  # fmt: skip
    for name, col in new.items():
        t = t.set_column(t.column_names.index(name), name, col)
    pq.write_table(t, path)


def write_premium(data: Path, co: int) -> None:
    """Give county co's rents-acs row the planted new-build premium."""
    path = data / "rents-acs" / f"co_no={co}" / "part.parquet"
    t = pq.read_table(path)
    i = t.column_names.index("premium_new_build")
    t = t.set_column(i, "premium_new_build", pa.array([PREMIUM] * t.num_rows,
                                                       pa.float64()))  # fmt: skip
    j = t.column_names.index("premium_reason")
    pq.write_table(
        t.set_column(j, "premium_reason", pa.nulls(t.num_rows, pa.string())), path
    )


def write_assumptions(path: Path) -> Path:
    """The assumption set of the chain: fl-2026q3.yaml (the fit's and the
    deterministic runs' set, b2p.pipeline.ASSUMPTIONS) with SWITCH applied."""
    import yaml

    src = Path(__file__).resolve().parents[2] / "assumptions" / "fl-2026q3.yaml"
    content = yaml.safe_load(src.read_text(encoding="utf-8"))
    for item in content["assumptions"]:
        if item["key"] in SWITCH:
            item["value"] = SWITCH[item["key"]]
    path.write_text(yaml.safe_dump(content, sort_keys=False), encoding="utf-8")
    return path


def write_bps(data: Path) -> None:
    """Planted BPS rows of the three counties, 2012 to 2018 (annual files)."""
    cols: dict[str, list[Any]] = {k: [] for k in (
        "year", "county_fips", "county_name", "structure", "bldgs", "units",
        "bldgs_reported", "units_reported", "period")}  # fmt: skip
    for fips, units in UNITS.items():
        for y in BPS_YEARS:
            wobble = 1.0 + 0.1 * ((y + int(fips[-2:])) % 3 - 1)
            for s, u, upb in zip(STRUCTURES, units, UPB, strict=True):
                n = round(u * wobble, 3)
                cols["year"].append(y)
                cols["county_fips"].append(fips)
                cols["county_name"].append(f"Synthetic {fips}")
                cols["structure"].append(s)
                cols["units"].append(n)
                cols["bldgs"].append(round(n / upb, 3))
                cols["units_reported"].append(n)
                cols["bldgs_reported"].append(round(n / upb, 3))
                cols["period"].append("annual")
    folder = data / "permits-bps"
    folder.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.table(cols), folder / "permits-bps.parquet")


def write_pep(data: Path, co: int) -> None:
    """Planted PEP July 1 housing units of county co, 2014 to 2019."""
    years = list(range(2014, 2020))
    base = {11: 120_000.0, 12: 11_000.0, 14: 12_000.0}[co]
    t = pa.table({
        "co_no": pa.array([co] * len(years), pa.int16()),
        "input_id": ["housing-units-pep-2019"] * len(years),
        "file": ["CO-EST2019-ANNHU-12.xlsx"] * len(years),
        "vintage": ["2019"] * len(years),
        "year": pa.array(years, pa.int16()),
        "measure": ["housing_units_july_1"] * len(years),
        "value": [base + 100.0 * (y - 2014) for y in years],
    })  # fmt: skip
    path = data / "housing-units-pep" / f"co_no={co}" / "part.parquet"
    path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(t, path)


def _licence(layer: str) -> str:
    states = {s.id: s for s in scan()}
    manifest = states[layer].manifest
    assert manifest is not None
    return manifest.license


def _row(layer: str, scope: Path, fips: str) -> LockRow:
    snap = snapshot_of(scope, WHEN.date())
    text = _licence(layer)
    return LockRow(
        source=layer, county_fips=fips, url=f"https://example.org/syn/{layer}",
        last_edit_date=WHEN.date(), rows=snap.rows, distinct_ids=snap.rows,
        sha256=snap.sha256, licence_text=text, licence_class=classify_licence(text),
        fetched_at=WHEN,
    )  # fmt: skip


def write_data_lock(data: Path, path: Path) -> str:
    """The data.lock of the fit chain's layers (per county NAL, parcels and PIN);
    returns its sha."""
    rows = [_row(layer, data / layer / f"co_no={co}", fips)
            for layer in ("nal-dor", "parcels-fgio", PARCELS)
            for co, fips in COUNTIES.items()]  # fmt: skip
    extra = lock_rows(data / PARCELS, PARCELS, _licence(PARCELS))
    rows += [r.model_copy(update={"fetched_at": WHEN}) for r in extra]
    return write_lock(path, DataLock(schema_version=1, entries=rows))


def collector_csv(path: Path, fips: str) -> Path:
    """The synthetic collector CSV of one county (DISTRICTS)."""
    import csv

    cols = ("county_fips", "jurisdiction", "district_code", "district_name", "field",
            "value", "unit", "ordinance_section", "url", "access_date",
            "code_version", "status", "notes")  # fmt: skip
    jur = f"Synthetic {fips} County (unincorporated)"
    base = {"county_fips": fips, "jurisdiction": jur, "url": SYN_URL,
            "access_date": "2026-11-20", "code_version": "synthetic",
            "status": "cited"}  # fmt: skip
    rows = [base | {"district_code": "MAP", "district_name": "", "field": "zoning_map",
                    "value": MAP_URL, "unit": "", "ordinance_section": "",
                    "notes": "district code in ZONING"}]  # fmt: skip
    for code, (name, fields) in DISTRICTS.items():
        for field, (value, unit) in fields.items():
            rows.append(base | {"district_code": code, "district_name": name,
                                "field": field, "value": value, "unit": unit,
                                "ordinance_section": "Sec. 9.9 (synthetic)",
                                "notes": "planted"})  # fmt: skip
    with open(path, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, quoting=csv.QUOTE_ALL)
        w.writeheader()
        w.writerows(rows)
    return path


def make_layers(root: Path) -> Path:
    """A layers folder for B2P_LAYERS_DIR: a copy of the repo's layers (1.8 MB; the
    registry refuses linked layer folders) whose zoning-rules holds
    counties/<fips>.yaml of counties 12 and 14 (made by the real converter,
    tools/zoning_csv.py)."""
    import importlib.util

    repo = Path(__file__).resolve().parents[2]
    layers = root / "layers"
    shutil.copytree(repo / "layers", layers,
                    ignore=shutil.ignore_patterns("__pycache__"))  # fmt: skip
    rules = layers / "zoning-rules"
    spec = importlib.util.spec_from_file_location(
        "zoning_csv_chain", repo / "tools" / "zoning_csv.py"
    )
    assert spec is not None and spec.loader is not None
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    for co in (12, 14):
        fips = COUNTIES[co]
        src = collector_csv(root / f"collector-{fips}.csv", fips)
        tool.convert(src, fips, rules / "counties" / f"{fips}.yaml")
    return layers


def write_zoning_map(data: Path, co: int) -> None:
    """County co's fetched zoning map (zoning-verified co_no=co, the layer's schema):
    the MAPS boxes, zone code = jurisdiction key + district code (Step 2 E)."""
    from synth_store import write_part

    boxes = MAPS[co]
    n = len(boxes)
    write_part(data, "zoning-verified", co, {
        "objectid": pa.array(range(1, n + 1), pa.int64()),
        "juris_code": pa.array([1] * n, pa.int64()),
        "juris_name": [f"Synthetic {COUNTIES[co]} County (unincorporated)"] * n,
        "zone_code": [f"{COUNTIES[co]}:01{b[0]}" for b in boxes],
        "zone_district": [b[0] for b in boxes], "zone_desc": pa.nulls(n, pa.string()),
        "zclass": pa.nulls(n, pa.string()),
        "geometry": pa.array([shapely.to_wkb(shapely.box(b[1], b[3], b[2], b[4]))
                              for b in boxes], pa.binary())})  # fmt: skip


def plant_baseline(data: Path, layers: Path) -> Path:
    """The baseline of the chain (b2p.baseline_build): Alachua's real table (its
    place GEOIDs from the repo's places-census layer, read only) plus the other
    counties' tables under layers, at layers/zoning-rules/baseline-zoning.yaml (the
    planted file b2p.pipeline.baseline_file reads)."""
    from b2p import baseline_build as bb
    from b2p.parcels import verified_code_counts

    repo = Path(__file__).resolve().parents[2]
    names = {j.key: j.name for j in bb.layer_rule("zoning-rules").read_table(
        bb.RULES).jurisdictions}  # fmt: skip
    real = repo / "data" / "current" / "places-census" / "places-census.parquet"
    places = bb.place_geoids(real, names)
    parts = [
        bb.county_part(
            t,
            verified_code_counts(data, bb.fetch_scope.county_no(t.county_fips)),
            {},
            "synthetic",
        )
        for t in bb.county_tables(layers / "zoning-rules" / "counties")
    ]
    out = layers / "zoning-rules" / "baseline-zoning.yaml"
    bb.write(bb.build(verified_code_counts(data, 11), places, "synthetic",
                      others=parts), out)  # fmt: skip
    return out


def build_chain(root: Path) -> tuple[Path, Path]:
    """Write the three-county layers under root/stage, publish them as the data
    generation of root/data (data/current -> gen/<lock sha>, as the real data
    folder) and build its store; return (data, data.lock)."""
    from b2p.datalock import publish_generation
    from b2p.store import build_store

    stage = build_sample(root / "stage")
    clone_county(stage)
    for co in (12, TO):  # county 14's copy of the Alachua polygons is replaced
        write_zoning_map(stage, co)
    for co in COUNTIES:
        write_pins(stage, co)
        write_built(stage, co)
        write_pep(stage, co)
        if co != 11:
            write_premium(stage, co)
    write_bps(stage)
    lock = root / "data.lock"
    sha = write_data_lock(stage, lock)
    folders = {d.name: (d, snapshot_of(d, dt.date(2000, 1, 1)).sha256)
               for d in sorted(stage.iterdir())
               if d.is_dir() and d.name not in ("store", "tmp")}  # fmt: skip
    data = root / "data"
    data.mkdir()
    publish_generation(data, sha, folders)
    shutil.rmtree(stage, ignore_errors=True)
    build_store(data)
    return data, lock
