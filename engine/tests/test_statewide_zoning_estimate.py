"""These tests check the statewide zoning estimate (team lead 2026-12-03, decision
D1): a county with no zoning table of its own reads labelled estimates built from
Alachua's rows of each class, only where the class PROXY is NOT FOUND, and Alachua
parcels never read them. The table is the committed assumptions/baseline-zoning.yaml;
the parcels are planted (a Leon county number, no Leon data is read).
"""

from pathlib import Path
from typing import Any

import numpy as np
import pyarrow as pa
import pytest
from b2p import baseline_build as bb
from b2p import scenario
from b2p.rules import read_yaml

REPO = Path(__file__).resolve().parents[2]
TABLE = REPO / "assumptions" / "baseline-zoning.yaml"
BUILT = ("single_family", "two_family", "multifamily", "mixed", "agricultural")


def _data(with_estimate: bool) -> dict[str, Any]:
    data = dict(read_yaml(TABLE))
    data.pop("estimate", None)
    if with_estimate:
        data["estimate"] = bb.estimates(data)
    return data


def _table(with_estimate: bool) -> scenario.BaselineTable:
    return scenario.BaselineTable.model_validate(_data(with_estimate))


def test_the_estimate_fills_only_keys_the_class_proxy_leaves_not_found() -> None:
    data = _data(True)
    est = data["estimate"]
    for cls, values in est.items():
        for key, item in values.items():
            proxy = data["proxy"][cls].get(key)
            assert proxy is None or proxy["source"]["kind"] == "not_found", (cls, key)
            assert item["source"]["kind"] == "estimate"
            assert "no zoning table for this county" in item["source"]["note"]
            assert key not in ("adu_allowed", "adu_by_right", "parking_min_per_unit")
    for cls in BUILT:
        assert est[cls]["approval_by_right"]["value"] is True
    assert "approval_by_right" not in est.get("other", {})
    for cls in ("commercial", "industrial"):  # not by right in most Florida codes
        assert "approval_by_right" not in est[cls]
    for cls in ("single_family", "agricultural", "mixed"):
        assert est[cls]["sf_detached_by_right"]["value"] is True
    assert est["two_family"]["max_units_by_right"]["value"] == 2.0
    for cls in ("multifamily", "mixed", "commercial", "agricultural"):
        assert est[cls]["max_units_by_right"]["value"] is None  # no per-lot cap
    h = est["multifamily"]["height_max_stories"]
    assert h["source"]["low"] <= h["value"] <= h["source"]["high"]


def test_the_committed_table_holds_this_estimate() -> None:
    assert dict(read_yaml(TABLE)).get("estimate") == bb.estimates(_data(False))


def test_estimate_only_changes_nothing_else(tmp_path: Path) -> None:
    out = tmp_path / "baseline-zoning.yaml"
    plain = _data(False)
    bb.write(plain, out)
    bb.main(["--estimate-only", "--out", str(out)])
    got = dict(read_yaml(out))
    est = got.pop("estimate")
    assert got == plain
    assert est == bb.estimates(plain)
    again = out.read_bytes()
    bb.main(["--estimate-only", "--out", str(out)])
    assert out.read_bytes() == again  # idempotent


def _parcels() -> pa.Table:
    # 0-3 Alachua (own county, an unlisted place, no point, an unknown class);
    # 4-8 Leon (47, no zoning table): single family, multifamily, an unknown class,
    # a municipality, two_family; 9 a parcel with no county.
    return pa.table({
        "co_no": pa.array([11, 11, 11, 11, 47, 47, 47, 47, 47, 0], pa.int16()),
        "place_geoid": ["", "1299999", None, "", "", "", "", "1270600", "", None],
        "zoning_code": [None] * 10,
        "zoning_class": ["single_family", "multifamily", "single_family", "zz",
                         "single_family", "multifamily", "zz", "mixed",
                         "two_family", "single_family"],
    })  # fmt: skip


def test_alachua_parcels_never_read_the_estimate() -> None:
    parcels = _parcels()
    plain, est = _table(False), _table(True)
    a = scenario.index_parcels(plain, parcels)
    b = scenario.index_parcels(est, parcels)
    alachua = np.array([0, 1, 2, 3, 6, 9])  # Alachua, an unknown class, no county
    assert np.array_equal(a.cell[alachua], b.cell[alachua])
    assert np.array_equal(a.fallback, b.fallback)
    ra = scenario.resolve(None, plain, parcels)
    rb = scenario.resolve(None, est, parcels)
    for name, values in ra.today.items():
        assert np.array_equal(
            values[alachua], rb.today[name][alachua], equal_nan=True
        ), name
    assert ra.today_not_found.keys() == rb.today_not_found.keys()
    for name, flags in ra.today_not_found.items():
        assert np.array_equal(flags[alachua], rb.today_not_found[name][alachua]), name


def test_a_county_with_no_zoning_table_reads_the_estimate() -> None:
    parcels = _parcels()
    table = _table(True)
    g = table.grids
    idx = scenario.index_parcels(table, parcels)
    leon = np.array([4, 5, 7, 8])
    assert np.all(idx.cell[leon] >= g.est_start)
    r = scenario.resolve(None, table, parcels)
    t, nf = r.today, r.today_not_found
    assert t["approval_by_right"][leon].all()
    assert not nf["approval_by_right"][leon].any()
    assert t["sf_detached_by_right"][4] and not nf["sf_detached_by_right"][4]
    assert np.isnan(t["max_units_by_right"][5]) and not nf["max_units_by_right"][5]
    assert t["max_units_by_right"][8] == 2.0
    assert (
        t["min_lot_per_unit_sqft"][4]
        == table.proxy["single_family"]["min_lot_per_unit_sqft"].value
    )  # a key the PROXY gives keeps the PROXY
    assert nf["approval_by_right"][6]  # unknown class: NOT FOUND
    assert r.sources is not None
    assert "no zoning table for this county" in r.sources.label("approval_by_right", 4)
    assert (
        "PROXY" in r.sources.label("approval_by_right", 1) or nf["approval_by_right"][1]
    )


def test_a_class_wide_override_reaches_the_estimate() -> None:
    table = _table(True).with_overrides({"single_family": {"approval_by_right": False}})
    item = table.estimate["single_family"]["approval_by_right"]
    assert item.value is False and item.source.kind == "user"


@pytest.mark.parametrize(
    ("change", "match"),
    [
        ({"zz": {}}, "unknown zoning class"),
        ({"single_family": {"nope": None}}, "unknown key"),
        ({"single_family": {"approval_by_right": 1.0}}, "wrong type"),
    ],
)
def test_a_bad_estimate_block_is_refused(change: dict[str, Any], match: str) -> None:
    data = _data(False)
    note = {"kind": "estimate", "note": "planted"}
    data["estimate"] = {
        cls: {k: {"value": v, "source": note} for k, v in values.items()}
        for cls, values in change.items()
    }
    with pytest.raises(ValueError, match=match):
        scenario.BaselineTable.model_validate(data)
