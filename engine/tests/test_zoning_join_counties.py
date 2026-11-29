"""These tests check the zoning-map join of the other counties (Step 2 session E,
team lead 2026-11-28, option a): a district's class from the collector's cited
use-table fields, the map field named in the note, the polygons of each map, the
other counties' baseline jurisdictions and rows (by-right approval derived from the
use table for collector tables only) and a parcel taking its own district's row.
The county table is a synthetic Baker (12003) made by the real converter; nothing
is fetched and every number is planted.
"""

import csv
import datetime as dt
import importlib.util
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import numpy as np
import pyarrow as pa
import pytest
import shapely
from b2p import baseline_build as bb
from b2p import scenario

REPO = Path(__file__).resolve().parents[2]
URL = "https://library.municode.com/fl/syn/codes/syn"  # synthetic citation
MAP_URL = "https://gis.example.org/arcgis/rest/services/SynZoning/FeatureServer/0"
COLUMNS = ("county_fips", "jurisdiction", "district_code", "district_name", "field",
           "value", "unit", "ordinance_section", "url", "access_date",
           "code_version", "status", "notes")  # fmt: skip
UNINC = "Baker County (unincorporated)"
CITY = "City of Macclenny"
GHOST = "City of Nowhere Synthetic"


def _load(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def verified() -> ModuleType:
    return _load("zv_join_t", REPO / "layers" / "zoning-verified" / "fetch.py")


@pytest.fixture(scope="module")
def tool() -> ModuleType:
    return _load("zoning_csv_join_t", REPO / "tools" / "zoning_csv.py")


def _row(jur: str, code: str, name: str, field: str, value: str, unit: str = "",
         notes: str = "") -> dict[str, str]:  # fmt: skip
    return {"county_fips": "12003", "jurisdiction": jur, "district_code": code,
            "district_name": name, "field": field, "value": value, "unit": unit,
            "ordinance_section": "Sec. 1.1" if code != "MAP" else "",
            "url": URL, "access_date": "2026-11-20",
            "code_version": "synthetic", "status": "cited", "notes": notes}  # fmt: skip


def rows() -> list[dict[str, str]]:
    return [
        _row(UNINC, "MAP", "", "zoning_map", MAP_URL, notes="district code in ZONING"),
        _row(UNINC, "RSF-1", "Residential Single Family", "max_density", "4",
             "units/acre"),
        _row(UNINC, "RSF-1", "Residential Single Family", "permitted_options",
             "single_family_detached,duplex,adu"),
        _row(UNINC, "RMF", "Residential Multi Family", "permitted_options",
             "small_apartments"),
        _row(UNINC, "RMF", "Residential Multi Family", "max_density", "12",
             "units/acre"),
        _row(UNINC, "RMF2", "Residential Multi Family 2", "permitted_options",
             "triplex_fourplex"),
        _row(UNINC, "AG", "Agriculture", "max_density", "0.2", "units/acre"),
        _row(UNINC, "PUD", "Planned Unit Development", "max_height", "35", "ft"),
        _row(CITY, "MAP", "", "zoning_map", MAP_URL + "?city", notes="ZONE_CODE"),
        _row(CITY, "R-1", "Residential", "sf_detached_by_right", "true"),
        _row(CITY, "R-1", "Residential", "max_density", "5", "units/acre"),
        _row(GHOST, "R-1", "Residential", "sf_detached_by_right", "true"),
    ]  # fmt: skip


@pytest.fixture
def counties(tmp_path: Path, tool: ModuleType) -> Path:
    src = tmp_path / "zoning-adu-parking.csv"
    with open(src, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS, quoting=csv.QUOTE_ALL)
        w.writeheader()
        w.writerows(rows())
    folder = tmp_path / "counties"
    tool.convert(src, "12003", folder / "12003.yaml")
    return folder


def _table(verified: ModuleType, folder: Path) -> Any:
    return verified._rules_layer().read_table(folder / "12003.yaml")


def test_district_class_follows_the_cited_use_table_then_the_name(
    verified: ModuleType, counties: Path
) -> None:
    got = {d.district: verified.district_class(d)[0]
           for d in _table(verified, counties).districts}  # fmt: skip
    # duplex is the most intensive option named (the ADU names no class)
    assert got == {"RSF-1": "two_family", "RMF": "multifamily",
                   "RMF2": "multifamily", "AG": "agricultural",
                   "PUD": "other", "R-1": "single_family"}  # fmt: skip


def test_county_classes_key_by_the_full_code_with_null_confidence(
    verified: ModuleType, counties: Path
) -> None:
    found = verified.county_classes(_table(verified, counties))
    assert found["12003:01RMF"][0] == "multifamily"
    assert all(v[1] is None and v[2].startswith(verified.COUNTY_REASON)
               for v in found.values())  # fmt: skip
    classes, coded = verified.class_tables(12, counties)
    assert classes["12003:02R-1"] == "single_family"
    assert coded["12003:02R-1"][0] is None
    assert verified.class_tables(16, counties) == ({}, {})


def test_alachua_class_tables_are_classes_yaml(verified: ModuleType) -> None:
    assert verified.class_tables(11) == (verified.load_classes(),
                                         verified.code_confidence())  # fmt: skip


@pytest.mark.parametrize(
    "note, want",
    [
        ("district code in ZONING", "ZONING"),
        ("field: ZONE_CODE; no licence", "ZONE_CODE"),
    ],
)
def test_map_field_takes_the_one_named_layer_field(
    verified: ModuleType, note: str, want: str
) -> None:
    assert verified.map_field(note, ["OBJECTID", "ZONING", "ZONE_CODE"]) == want


@pytest.mark.parametrize("note", ["no field named", "ZONING or ZONE_CODE"])
def test_map_field_refuses_none_or_two(verified: ModuleType, note: str) -> None:
    with pytest.raises(ValueError, match="exactly one"):
        verified.map_field(note, ["ZONING", "ZONE_CODE"])


def _feature(oid: int, code: str | None, x: float) -> dict[str, Any]:
    box = shapely.box(x, 30.0, x + 0.01, 30.01)
    return {"properties": {"OBJECTID": oid, "CODE": code},
            "geometry": shapely.to_wkb(box)}  # fmt: skip


def fake_query(url: str, note: str) -> tuple[list[dict[str, Any]], dt.date | None]:
    if url.endswith("?city"):
        raise ValueError("the map note names 0 layer fields")
    return ([_feature(1, "RSF-1", -82.2), _feature(2, "RMF", -82.1),
             _feature(3, "XYZ", -82.0), _feature(4, None, -81.9)],
            dt.date(2026, 10, 1))  # fmt: skip


def test_county_rows_join_codes_and_skip_an_unreadable_map(
    verified: ModuleType, counties: Path
) -> None:
    out, dates, skipped = verified.county_rows(_table(verified, counties), fake_query)
    props = [r["properties"] for r in out]
    assert [(p["zone_code"], p["zclass"]) for p in props] == [
        ("12003:01RSF-1", "two_family"), ("12003:01RMF", "multifamily"),
        ("12003:01XYZ", None), (None, None)]  # fmt: skip
    assert dates == [dt.date(2026, 10, 1)]
    assert set(skipped) == {"12003:02", "12003:03"}
    assert "0 layer fields" in skipped["12003:02"]
    assert skipped["12003:03"] == "no cited zoning map"


def test_fetch_other_writes_the_county_partition(
    verified: ModuleType, counties: Path, tmp_path: Path
) -> None:
    import pyarrow.parquet as pq

    out = tmp_path / "out"
    snap = verified.fetch_other(out, [12, 16], counties, fake_query)
    assert snap is not None and snap.date == dt.date(2026, 10, 1)
    t = pq.read_table(out / "co_no=12" / "part.parquet")
    assert t.schema == verified.SCHEMA and t.num_rows == 4
    assert not (out / "co_no=16").exists()


def test_fetch_off_the_server_still_refuses_other_counties(
    verified: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("B2P_STATEWIDE", raising=False)
    with pytest.raises(ValueError, match="no verified zoning source"):
        verified.fetch(tmp_path / "o", [12])


PLACES = {"Macclenny": "1299901"}  # synthetic GEOID in the state prefix


def _part(verified: ModuleType, counties: Path) -> Any:
    return bb.county_part(_table(verified, counties), None, PLACES, "2026-11-01")


def test_county_part_names_jurisdictions_and_leaves_out_an_unknown_place(
    verified: ModuleType, counties: Path
) -> None:
    p = _part(verified, counties)
    assert p.co_no == 12
    kinds = {j["key"]: (j["kind"], j.get("place_geoid")) for j in p.jurisdictions}
    assert kinds == {"12003:01": ("unincorporated", None),
                     "12003:02": ("municipality", "1299901")}  # fmt: skip
    assert "Nowhere Synthetic" in p.skipped["12003:03"]
    assert all(r["jurisdiction"].startswith("12-12003:0") for r in p.rows)
    assert not any(r["jurisdiction"] == "12-12003:03" for r in p.rows)


def test_collector_rows_derive_by_right_approval_from_the_use_table(
    verified: ModuleType, counties: Path
) -> None:
    p = _part(verified, counties)
    by = {r["district"]: r for r in [*p.rows, *p.code_rows]}
    a = by["RSF-1"]["approval_by_right"]
    assert a["value"] is True and a["source"]["kind"] == "derived"
    assert "permitted_options" in a["source"]["note"]
    assert by["R-1"]["approval_by_right"]["value"] is True
    # no use-table field: never derived, never false
    assert by["AG"]["approval_by_right"]["value"] is None
    assert by["AG"]["approval_by_right"]["source"]["kind"] == "not_found"


def test_alachua_districts_never_derive_approval() -> None:
    table = bb.layer_rule("zoning-rules").read_table(bb.RULES)
    u1 = next(
        d for d in table.districts if (d.jurisdiction, d.district) == ("0103", "U1")
    )
    assert u1.fields["approval_by_right"].status != "cited"
    cls = "single_family"
    assert bb.district_values(u1, cls)["approval_by_right"]["value"] is None
    assert bb.district_values(u1, cls, derive_approval=True)["approval_by_right"][
        "value"] is True  # fmt: skip


def test_every_other_district_gets_its_own_code_row(
    verified: ModuleType, counties: Path
) -> None:
    p = _part(verified, counties)
    picked = {(r["jurisdiction"], r["zoning_class"]): r["district"] for r in p.rows}
    # RMF and RMF2 are both multifamily: one is the pick, the other its own row
    assert picked[("12-12003:01", "multifamily")] in ("RMF", "RMF2")
    own = {r["zone_code"] for r in p.code_rows}
    assert own == {"12003:01RMF", "12003:01RMF2"} - {
        "12003:01" + picked[("12-12003:01", "multifamily")]}  # fmt: skip
    assert all(r["pick"] == bb.OWN_COUNTY for r in p.code_rows)


def _alachua_build(others: Any = ()) -> dict[str, Any]:
    names = {j.key: j.name for j in bb.layer_rule("zoning-rules").read_table(
        bb.RULES).jurisdictions}  # fmt: skip
    places = bb.place_geoids(REPO / "data" / "current" / "places-census" /
                             "places-census.parquet", names)  # fmt: skip
    return bb.build(None, places, "2026-11-01", others=others)


needs_places = pytest.mark.skipif(
    not (
        REPO / "data" / "current" / "places-census" / "places-census.parquet"
    ).is_file(),
    reason="the places-census layer is not in this data folder",
)


@needs_places
def test_build_with_another_county_keeps_alachua_and_validates(
    verified: ModuleType, counties: Path
) -> None:
    alone = _alachua_build()
    both = _alachua_build([_part(verified, counties)])
    table = scenario.BaselineTable.model_validate(both)
    n = len(alone["jurisdictions"])
    assert both["jurisdictions"][:n] == alone["jurisdictions"]
    assert both["rows"][: len(alone["rows"])] == alone["rows"]
    assert both["proxy"] == alone["proxy"]
    assert "1 other counties" in both["title"]
    assert {j.id for j in table.jurisdictions} >= {"12-12003:01", "12-12003:02"}


@needs_places
def test_a_parcel_takes_its_own_districts_row(
    verified: ModuleType, counties: Path
) -> None:
    table = scenario.BaselineTable.model_validate(
        _alachua_build([_part(verified, counties)]))  # fmt: skip
    p = _part(verified, counties)
    cell = ("12-12003:01", "multifamily")
    pick = next(r for r in p.rows if (r["jurisdiction"], r["zoning_class"]) == cell)
    own = next(iter({"RMF", "RMF2"} - {pick["district"]}))
    parcels = pa.table({
        "co_no": pa.array([12, 12, 12], pa.int16()),
        "place_geoid": ["", "", "1299901"],
        "zoning_code": [f"12003:01{own}", f"12003:01{pick['district']}", None],
        "zoning_class": ["multifamily", "multifamily", "single_family"],
    })  # fmt: skip
    idx = scenario.index_parcels(table, parcels)
    ids = [idx.ids[j] for j in idx.jurisdiction]
    assert ids == ["12-12003:01", "12-12003:01", "12-12003:02"]
    g = table.grids
    assert g.cell_district[idx.cell[0]] == own
    assert g.cell_district[idx.cell[1]] == pick["district"]
    assert not idx.fallback[:2].any()
    assert np.all(idx.cell < len(g.cell_district))


def test_switch_off_gives_a_not_found_permission_its_reason() -> None:
    """Session S2E finding 3: not_found_as_missing_input false refused a
    single-family option with an empty reason when the by-right permission was NOT
    FOUND; it now says so. Switch on: unchanged (a missing-input bit, no text)."""
    from b2p import eligibility as el

    n = 3
    nf = np.array([True, False, False])
    sf = np.array([False, True, False])
    args = dict(values={el.SF_PERMISSION: sf}, not_found={el.SF_PERMISSION: nf},
                allowed=np.ones(n, bool), why=np.full(n, "", dtype=object),
                zoning_nf=np.zeros(n, bool), bits=np.zeros(n, np.uint32),
                known=np.ones(n, bool), class_bits=np.zeros(n, np.uint32),
                class_text=np.array(["other"] * n, dtype=object),
                when="today")  # fmt: skip
    allowed, why, _, bits = el._sf_permission(**args, flag=False)
    assert allowed.tolist() == [False, True, False]
    assert "is NOT FOUND today" in why[0] and why[1] == ""
    assert "does not permit a single-family dwelling by right" in why[2]
    allowed, why, _, bits = el._sf_permission(**args, flag=True)
    assert why[0] == "" and bits[0] != 0


def test_collector_sf_permission_follows_the_full_by_right_list(
    verified: ModuleType, counties: Path
) -> None:
    p = _part(verified, counties)
    by = {r["district"]: r for r in [*p.rows, *p.code_rows]}
    assert by["RSF-1"]["sf_detached_by_right"]["value"] is True
    rmf = by["RMF"]["sf_detached_by_right"]
    assert rmf["value"] is False and rmf["source"]["kind"] == "derived"
    # its own cited field wins
    assert by["R-1"]["sf_detached_by_right"]["source"]["kind"] == "citation"
