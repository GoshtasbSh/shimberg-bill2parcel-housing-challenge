# These tests check the zoning-rules hand table (today's zoning, ADU and parking rules
# per Alachua jurisdiction x district, D-1.40, D-1.22, D-1.28) and its Parquet. Session
# V11a made them; refusal tests write a small synthetic rules.yaml into a copy of the
# layers folder, and the real-table tests read the committed table only.
import copy
import datetime as dt
from pathlib import Path
from types import ModuleType
from typing import Any

import pyarrow.parquet as pq
import pytest
import yaml
from b2p.registry import fetch_function, fetch_layer
from synth import copy_real_layers, layer_path
from synth_script import load_script

LAYER = "zoning-rules"
zr: ModuleType = load_script(LAYER)
URL = "https://example.org/synthetic-code"


@pytest.fixture(autouse=True)
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path / "data"
    monkeypatch.setenv("B2P_DATA_DIR", str(folder))
    return folder


@pytest.fixture
def layers(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = copy_real_layers(tmp_path / "layers")
    monkeypatch.setenv("B2P_LAYERS_DIR", str(folder))
    return folder


def cited(value: str = "12345", **changes: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "status": "cited",
        "value": value,
        "section": "Sec. 1 (synthetic)",
        "url": URL,
        "access_date": dt.date(2026, 11, 7),
    }
    return body | changes


def missing(**changes: Any) -> dict[str, Any]:
    return {"status": "NOT FOUND", "reason": "synthetic: section not found"} | changes


def district(**changes: Any) -> dict[str, Any]:
    fields = {name: missing() for name in zr.FIELDS}
    fields["max_height"] = cited("35", unit="ft", number=35.0)
    fields["adu_status"] = cited("allowed with limits")
    body: dict[str, Any] = {
        "jurisdiction": "0103",
        "district": "SF",
        "name": "Synthetic single family",
        "zone_codes": ["SF"],
        "code_version": "synthetic code version",
        "fields": fields,
    }
    return body | changes


def table(districts: list[dict[str, Any]], **changes: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "researched_on": dt.date(2026, 11, 5),
        "checked_on": dt.date(2026, 11, 7),
        "jurisdictions": [],
        "districts": districts,
    }
    return body | changes


def write(layers: Path, body: dict[str, Any]) -> Path:
    path = layers / LAYER / "rules.yaml"
    path.write_text(
        "# Synthetic rules table.\n" + yaml.safe_dump(body), encoding="utf-8"
    )
    return path


def read(layers: Path, body: dict[str, Any]) -> Any:
    return zr.read_table(
        write(layers, body), layers / "zoning-verified" / "classes.yaml"
    )


def with_field(name: str, value: dict[str, Any]) -> dict[str, Any]:
    d = district()
    d["fields"] = copy.deepcopy(d["fields"]) | {name: value}
    return d


def test_a_valid_synthetic_district_reads(layers: Path) -> None:
    got = read(layers, table([district()]))
    assert got.districts[0].fields["max_height"].number == 35.0


@pytest.mark.parametrize("drop", ["section", "url", "access_date", "value"])
def test_a_cited_value_without_section_url_or_date_is_refused(
    layers: Path, drop: str
) -> None:
    rule = cited()
    del rule[drop]
    with pytest.raises(ValueError, match="cited value needs"):
        read(layers, table([with_field("min_lot_size", rule)]))


def test_an_adu_status_outside_the_four_words_is_refused(layers: Path) -> None:
    with pytest.raises(ValueError, match="adu_status"):
        read(layers, table([with_field("adu_status", cited("permitted"))]))


def test_a_not_found_field_with_a_value_is_refused(layers: Path) -> None:
    with pytest.raises(ValueError, match="NOT FOUND field has no value"):
        read(layers, table([with_field("parking_sf", missing(value="2"))]))


def test_a_not_found_field_needs_a_reason(layers: Path) -> None:
    with pytest.raises(ValueError, match="needs a reason"):
        read(layers, table([with_field("parking_sf", {"status": "NOT FOUND"})]))


def test_a_number_that_differs_from_the_value_is_refused(layers: Path) -> None:
    with pytest.raises(ValueError, match="is not value"):
        read(layers, table([with_field("max_height", cited("35", number=40.0))]))


def test_an_unknown_jurisdiction_is_refused(layers: Path) -> None:
    with pytest.raises(ValueError, match="unknown jurisdiction"):
        read(layers, table([district(jurisdiction="0199")]))


def test_a_duplicate_district_is_refused(layers: Path) -> None:
    with pytest.raises(ValueError, match="appears twice"):
        read(layers, table([district(), district(zone_codes=[])]))


def test_a_zone_code_joined_by_two_districts_is_refused(layers: Path) -> None:
    with pytest.raises(ValueError, match="joined by two districts"):
        read(layers, table([district(), district(district="SF2")]))


def test_a_zone_code_missing_from_zoning_verified_is_refused(layers: Path) -> None:
    with pytest.raises(ValueError, match="not in zoning-verified"):
        read(layers, table([district(zone_codes=["NOPE"])]))


def test_a_missing_field_is_refused(layers: Path) -> None:
    d = district()
    del d["fields"]["parking_mf"]
    with pytest.raises(ValueError, match="missing"):
        read(layers, table([d]))


def test_an_unknown_field_is_refused(layers: Path) -> None:
    with pytest.raises(ValueError):
        read(layers, table([with_field("max_lot_coverage", cited())]))


def test_fetch_writes_one_row_per_zone_code_and_field(
    layers: Path, tmp_path: Path
) -> None:
    write(layers, table([district(), district(district="U1", zone_codes=[])]))
    out = tmp_path / "out"
    out.mkdir()
    snap = fetch_function(LAYER, layers)(out, [11])
    got = pq.read_table(out / "co_no=11" / "part.parquet")
    assert snap.date == dt.date(2026, 11, 7)
    assert got.num_rows == 2 * len(zr.FIELDS)
    codes = set(got["zone_code"].to_pylist())
    assert codes == {"0103SF", None}


def test_fetch_refuses_any_county_but_alachua(layers: Path, tmp_path: Path) -> None:
    write(layers, table([district()]))
    with pytest.raises(ValueError, match="county 11 only"):
        fetch_function(LAYER, layers)(tmp_path, [11, 13])


def test_registry_fetch_writes_the_partition(layers: Path, data: Path) -> None:
    write(layers, table([district()]))
    fetch_layer(LAYER, [11], layers)
    part = layer_path(data, LAYER) / "co_no=11" / "part.parquet"
    assert pq.read_table(part).num_rows == len(zr.FIELDS)


# The committed table.
REAL = zr.read_table()


def _rules(jurisdiction: str, field: str) -> dict[str, Any]:
    return {
        d.district: d.fields[field]
        for d in REAL.districts
        if d.jurisdiction == jurisdiction
    }


def test_the_real_table_has_every_jurisdiction_and_thirteen_fields() -> None:
    assert {j.key for j in REAL.jurisdictions} == set(zr.JURISDICTIONS)
    assert len(REAL.districts) == 124
    assert all(len(d.fields) == 13 for d in REAL.districts)


def test_the_real_table_joins_104_of_169_zoning_verified_codes() -> None:
    assert zr.join_coverage(REAL) == (104, 169)


def test_gainesville_u5_to_u7_keep_one_space_per_three_bedrooms() -> None:
    gnv = _rules("0103", "parking_sf")
    for transect in ("U5", "U6", "U7"):
        assert gnv[transect].value == "1 per 3 bedrooms (min, residential)"
        assert gnv[transect].section == "Sec. 30-4.15 A"
    assert gnv["SF"].value.startswith("0 minimum")


def test_a_zero_parking_minimum_appears_only_in_gainesville() -> None:
    for d in REAL.districts:
        for name in ("parking_sf", "parking_mf"):
            rule = d.fields[name]
            if rule.status == "cited" and (
                rule.value.startswith("0 ") or rule.value.startswith("none")
            ):
                assert d.jurisdiction == "0103", (d.jurisdiction, d.district)


def test_every_real_adu_status_is_one_of_the_four_words_or_not_found() -> None:
    for d in REAL.districts:
        rule = d.fields["adu_status"]
        assert rule.status == "NOT FOUND" or rule.value in zr.ADU_WORDS


def test_the_lead_corrected_rows_keep_their_corrected_status() -> None:
    assert _rules("0105", "adu_status")["IND"].value == "unknown"
    assert _rules("0105", "adu_status")["P/SP"].value == "unknown"
    newberry = _rules("0108", "adu_status")
    for name in ("RMH-P", "RMF-1", "RMF-2", "RO"):
        assert newberry[name].value == "not allowed"
        assert newberry[name].rechecked.startswith("not re-opened 2026-11-07")


def test_every_candidate_row_stays_not_found() -> None:
    rows = [
        r
        for d in REAL.districts
        for r in d.fields.values()
        if r.status == "NOT FOUND" and "CANDIDATE" in r.reason
    ]
    assert len(rows) == 18
    assert all(r.rechecked for r in rows)
