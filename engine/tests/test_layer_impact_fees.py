# These tests check the impact-fees layer: the hand table, its checks and its Parquet.
# Session 03 made them; each test writes a small synthetic fees.yaml into a copy of
# the layers folder, so no network and no committed data file are used.
import datetime as dt
import importlib.util
from pathlib import Path
from types import ModuleType
from typing import Any

import pyarrow.parquet as pq
import pytest
import yaml
from b2p.manifests import load_layer
from b2p.registry import fetch_function, fetch_layer
from synth import REAL_LAYERS, copy_real_layers

LAYER = "impact-fees"
ALACHUA_CALCULATOR = "https://growth-management.alachuacounty.us/ImpactFeeCalculator"
TYPES = ("sf", "mf_low", "mf_mid", "mf_high")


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


def group(**changes: Any) -> dict[str, Any]:
    """Return one valid synthetic fee group (Synthetic County, fire, found)."""
    data: dict[str, Any] = {
        "jurisdiction": "Synthetic County (unincorporated)",
        "county_fips": "12001",
        "place_geoid": None,
        "place_name": None,
        "applies_in": "unincorporated",
        "category": "fire",
        "status": "found",
        "basis": "per_unit",
        "amounts": {t: 100.5 for t in TYPES},
        "null_reason": None,
        "effective_date": dt.date(2026, 3, 1),
        "date_note": None,
        "tiers": None,
        "source_url": "https://example.org/synthetic-ordinance.pdf",
        "page": "Sec. 1 (synthetic)",
        "quote": "All buildings $100.50 per unit (synthetic)",
        "note": None,
        "verify_votes": "2/2",
    }
    return data | changes


def write_table(layers: Path, groups: list[dict[str, Any]]) -> Path:
    path = layers / LAYER / "fees.yaml"
    body = {"researched_on": dt.date(2026, 10, 4), "groups": groups}
    path.write_text("# Synthetic fee table.\n" + yaml.safe_dump(body), encoding="utf-8")
    return path


def fetch_module() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "impact_fees", REAL_LAYERS / LAYER / "fetch.py"
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run(layers: Path, out: Path, counties: list[int] | None = None) -> Any:
    """Run the layer fetch into out; counties None means Alachua (11) only."""
    out.mkdir(parents=True, exist_ok=True)
    return fetch_function(LAYER, layers)(out, counties or [11])


def _made(folder: Path) -> Path:
    folder.mkdir(parents=True)
    return folder


def rows(out: Path, co_no: int = 11) -> list[dict[str, Any]]:
    return pq.read_table(out / f"co_no={co_no:02d}" / "part.parquet").to_pylist()


def test_a_group_becomes_one_row_per_housing_type(layers: Path, tmp_path: Path) -> None:
    write_table(layers, [group()])
    run(layers, tmp_path / "out")
    assert sorted(r["housing_type"] for r in rows(tmp_path / "out")) == sorted(TYPES)


def test_a_found_amount_is_kept_as_written(layers: Path, tmp_path: Path) -> None:
    write_table(layers, [group()])
    run(layers, tmp_path / "out")
    assert {r["amount"] for r in rows(tmp_path / "out")} == {100.5}


def test_a_not_found_amount_stays_null_with_its_reason(
    layers: Path, tmp_path: Path
) -> None:
    lost = group(
        status="not_found", amounts={"sf": None}, null_reason="no schedule found"
    )
    write_table(layers, [lost])
    run(layers, tmp_path / "out")
    (row,) = rows(tmp_path / "out")
    assert (row["amount"], row["null_reason"]) == (None, "no schedule found")


def test_a_none_levied_row_keeps_zero(layers: Path, tmp_path: Path) -> None:
    write_table(layers, [group(status="none_levied", amounts={"sf": 0})])
    run(layers, tmp_path / "out")
    assert rows(tmp_path / "out")[0]["amount"] == 0


def test_a_none_levied_row_without_a_quote_is_refused(
    layers: Path, tmp_path: Path
) -> None:
    write_table(layers, [group(status="none_levied", amounts={"sf": 0}, quote=None)])
    with pytest.raises(ValueError, match="quote"):
        run(layers, tmp_path / "out")


def test_a_none_levied_row_with_a_nonzero_amount_is_refused(
    layers: Path, tmp_path: Path
) -> None:
    write_table(layers, [group(status="none_levied", amounts={"sf": 5})])
    with pytest.raises(ValueError, match="none_levied"):
        run(layers, tmp_path / "out")


def test_a_not_found_row_with_an_amount_is_refused(
    layers: Path, tmp_path: Path
) -> None:
    bad = group(status="not_found", amounts={"sf": 0}, null_reason="none found")
    write_table(layers, [bad])
    with pytest.raises(ValueError, match="not_found"):
        run(layers, tmp_path / "out")


def test_a_null_amount_without_a_reason_is_refused(
    layers: Path, tmp_path: Path
) -> None:
    write_table(layers, [group(amounts={"sf": None})])
    with pytest.raises(ValueError, match="null_reason"):
        run(layers, tmp_path / "out")


def test_a_found_row_with_a_zero_amount_is_refused(
    layers: Path, tmp_path: Path
) -> None:
    write_table(layers, [group(amounts={"sf": 0.0})])
    with pytest.raises(ValueError, match="none_levied"):
        run(layers, tmp_path / "out")


def test_a_found_row_with_no_amount_is_refused(layers: Path, tmp_path: Path) -> None:
    bad = group(amounts={t: None for t in TYPES}, null_reason="compound fee")
    write_table(layers, [bad])
    with pytest.raises(ValueError, match="found group needs at least one amount"):
        run(layers, tmp_path / "out")


def test_a_negative_amount_is_refused(layers: Path, tmp_path: Path) -> None:
    write_table(layers, [group(amounts={"sf": -5.0})])
    with pytest.raises(ValueError, match="negative"):
        run(layers, tmp_path / "out")


def test_a_found_row_without_a_date_or_a_date_note_is_refused(
    layers: Path, tmp_path: Path
) -> None:
    write_table(layers, [group(effective_date=None)])
    with pytest.raises(ValueError, match="date_note"):
        run(layers, tmp_path / "out")


def test_a_repeated_county_in_the_request_is_written_once(
    layers: Path, tmp_path: Path
) -> None:
    write_table(layers, [group()])
    run(layers, tmp_path / "out", [11, 11])
    assert len(rows(tmp_path / "out")) == len(TYPES)


def test_an_unknown_housing_type_is_refused(layers: Path, tmp_path: Path) -> None:
    write_table(layers, [group(amounts={"villa": 1.0})])
    with pytest.raises(ValueError, match="villa"):
        run(layers, tmp_path / "out")


def test_a_repeated_jurisdiction_category_and_type_is_refused(
    layers: Path, tmp_path: Path
) -> None:
    write_table(layers, [group(), group(amounts={"sf": 3.0})])
    with pytest.raises(ValueError, match="twice"):
        run(layers, tmp_path / "out")


def test_a_city_row_without_a_place_code_is_refused(
    layers: Path, tmp_path: Path
) -> None:
    write_table(layers, [group(applies_in="city", jurisdiction="City of Synthetic")])
    with pytest.raises(ValueError, match="place_geoid"):
        run(layers, tmp_path / "out")


def test_a_county_row_with_a_place_code_is_refused(
    layers: Path, tmp_path: Path
) -> None:
    write_table(layers, [group(place_geoid="1299999", place_name="Synthetic")])
    with pytest.raises(ValueError, match="place_geoid"):
        run(layers, tmp_path / "out")


def test_a_plain_http_source_is_refused(layers: Path, tmp_path: Path) -> None:
    write_table(layers, [group(source_url="http://example.org/fees.pdf")])
    with pytest.raises(ValueError, match="source_url"):
        run(layers, tmp_path / "out")


def test_a_place_code_outside_its_county_fips_state_is_refused(
    layers: Path, tmp_path: Path
) -> None:
    city = group(applies_in="city", place_geoid="1399999", place_name="Synthetic")
    write_table(layers, [city])
    with pytest.raises(ValueError, match="place_geoid"):
        run(layers, tmp_path / "out")


def test_rows_land_in_the_partition_of_their_county(
    layers: Path, tmp_path: Path
) -> None:
    write_table(layers, [group(county_fips="12086", jurisdiction="Synthetic Dade")])
    fetch_function(LAYER, layers)(_made(tmp_path / "out"), None)
    assert rows(tmp_path / "out", 23)[0]["county_fips"] == "12086"


def test_only_requested_counties_are_written(layers: Path, tmp_path: Path) -> None:
    other = group(county_fips="12086", jurisdiction="Synthetic Dade")
    write_table(layers, [group(), other])
    run(layers, tmp_path / "out", [11])
    assert [p.name for p in (tmp_path / "out").iterdir()] == ["co_no=11"]


def test_a_request_for_a_county_without_rows_is_refused(
    layers: Path, tmp_path: Path
) -> None:
    write_table(layers, [group()])
    with pytest.raises(ValueError, match="no impact fee rows"):
        run(layers, tmp_path / "out", [12])


def test_the_snapshot_date_is_the_research_date(layers: Path, tmp_path: Path) -> None:
    write_table(layers, [group()])
    assert run(layers, tmp_path / "out").date == dt.date(2026, 10, 4)


def test_a_fetch_of_alachua_reports_partial_coverage(layers: Path) -> None:
    write_table(layers, [group()])
    state = fetch_layer(LAYER, [11], layers)
    assert state.manifest is not None
    assert (state.status, state.manifest.coverage) == (
        "partial",
        "1 of 67 counties (11)",
    )


def test_a_broken_table_keeps_the_old_data(layers: Path, data: Path) -> None:
    write_table(layers, [group()])
    fetch_layer(LAYER, [11], layers)
    write_table(layers, [group(status="maybe")])
    with pytest.raises(ValueError):
        fetch_layer(LAYER, [11], layers)
    assert pq.read_table(data / LAYER / "co_no=11" / "part.parquet").num_rows == 4


def test_the_committed_table_passes_every_check() -> None:
    groups = fetch_module().read_table(REAL_LAYERS / LAYER / "fees.yaml")[1]
    assert len(groups) > 0


def test_the_committed_table_keeps_the_alachua_county_fire_rate() -> None:
    table = fetch_module().fee_rows(REAL_LAYERS / LAYER / "fees.yaml").to_pylist()
    fire = [r for r in table if r["county_fips"] == "12001" and r["category"] == "fire"]
    assert {r["amount"] for r in fire} == {0.1045}


def test_the_committed_table_keeps_zero_only_where_a_source_says_none_is_levied() -> (
    None
):
    groups = fetch_module().read_table(REAL_LAYERS / LAYER / "fees.yaml")[1]
    zeros = {g.jurisdiction for g in groups if g.status == "none_levied"}
    assert zeros == {"City of Gainesville", "City of St. Petersburg", "Leon County"}


def test_the_committed_table_holds_no_amount_on_a_not_found_row() -> None:
    table = fetch_module().fee_rows(REAL_LAYERS / LAYER / "fees.yaml").to_pylist()
    assert all(r["amount"] is None for r in table if r["status"] == "not_found")


def test_the_committed_table_has_an_amount_in_every_found_group() -> None:
    table = fetch_module().fee_rows(REAL_LAYERS / LAYER / "fees.yaml").to_pylist()
    found = {
        r["jurisdiction"] + " " + r["category"] for r in table if r["status"] == "found"
    }
    priced = {
        r["jurisdiction"] + " " + r["category"]
        for r in table
        if r["status"] == "found" and r["amount"] is not None
    }
    assert found - priced == set()


def test_manifest_source_url_is_the_alachua_county_impact_fee_page_in_the_table() -> (
    None
):
    manifest = load_layer(REAL_LAYERS / LAYER / "manifest.yaml")
    table = yaml.safe_load((REAL_LAYERS / LAYER / "fees.yaml").read_text("utf-8"))
    alachua = {g["source_url"] for g in table["groups"] if g["county_fips"] == "12001"}
    assert manifest.source_url == ALACHUA_CALCULATOR
    assert ALACHUA_CALCULATOR in alachua


def test_manifest_says_each_fee_row_carries_its_own_source_url() -> None:
    manifest = load_layer(REAL_LAYERS / LAYER / "manifest.yaml")
    assert any("own source_url" in limit for limit in manifest.known_limits)
