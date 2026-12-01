# These tests check the layer manifest, run manifest and results models.
# Session 01 made them; each test checks one behavior of b2p.manifests.
import copy
from pathlib import Path
from typing import Any

import pytest
import yaml
from b2p.manifests import (
    CountyResult,
    LayerManifest,
    ParcelResult,
    RunManifest,
    StateResult,
    footer_line,
    is_active,
    load_layer,
    load_run_manifest,
)
from b2p.registry import write_manifest
from pydantic import ValidationError

INSURANCE = (
    Path(__file__).parents[2] / "layers" / "property-insurance" / "manifest.yaml"
)
HASH_A = "a" * 64
HASH_B = "b" * 64


def connected_layer(**changes: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "id": "parcels",
        "name": "Statewide parcels",
        "source_url": "https://example.org/parcels",
        "license": "public record",
        "fetch_command": "make fetch",
        "join_key": "parcel_id",
        "fields": ["parcel_id"],
        "consumer_steps": ["scope"],
        "refresh_cadence": "yearly",
        "status": "connected",
        "coverage": "statewide",
        "snapshot": {"date": "2026-09-01", "sha256": HASH_A, "rows": 3},
        "known_limits": [],
    }
    data.update(changes)
    return data


def run_data(**changes: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "run_id": "run_001",
        "engine_version": "0.1.0",
        "git_commit": "317bf83",
        "rules": {"id": "sb-1234", "version": "1.0.0", "hash": HASH_A},
        "assumptions": {"id": "fl-2026q3", "version": "1.0.0", "hash": HASH_B},
        "layer_snapshots": [{"id": "parcels", "date": "2026-09-01", "sha256": HASH_A}],
        "data_snapshot_date": "2026-09-01",
        "scenarios": ["sb-1234"],
        "geography": "florida",
        "horizon_years": 10,
        "draws": 10000,
        "seed": 42,
        "outcome_metric": "net new units",
        "started_at": "2026-10-03T12:00:00Z",
        "duration_s": 1.5,
        "status": "unpublished",
    }
    data.update(changes)
    return data


def county(**changes: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "scenario": "sb-1234",
        "county_fips": "12001",
        "median": 10.0,
        "p10": 5.0,
        "p90": 20.0,
        "parcels_affected": 100,
        "newly_feasible": 7,
        "proxy_zoning": False,
        "no_estimate_reason": None,
        "residential_parcels": 120,
        "backtest_pass": None,
        "coverage_tier": "not_computed",
    }
    if changes.get("no_estimate_reason") is not None:
        data["coverage_tier"] = "excluded"
    data.update(changes)
    return data


STATE_GATE = {
    "pooled_gate_passed": False,
    "excluded_counties": [],
    "excluded_parcel_share": 0.0,
}


def test_proposed_insurance_layer_loads_and_is_inactive() -> None:
    layer = load_layer(INSURANCE)
    assert layer.status == "proposed"
    assert is_active(layer) is False


def test_the_insurance_placeholder_says_not_found_and_names_what_is_read() -> None:
    # Live test 2026-11-30 BUG-29 (J3): the pro forma never reads this layer; it
    # reads nfip-policies and oir-premiums (b2p.insurance), and a NOT FOUND part
    # leaves the option not computed, never priced at $0 insurance.
    layer = load_layer(INSURANCE)
    assert layer.consumer_steps == []
    text = " ".join(layer.known_limits)
    for words in ("NOT FOUND", "nfip-policies", "oir-premiums", "not computed"):
        assert words in text
    index = yaml.safe_load(
        (INSURANCE.parents[1] / "index.yaml").read_text(encoding="utf-8")
    )
    (row,) = [r for r in index["layers"] if r["id"] == "property-insurance"]
    assert row["consumer_steps"] == []


def test_connected_layer_without_snapshot_is_refused() -> None:
    with pytest.raises(ValidationError, match="snapshot"):
        LayerManifest.model_validate(connected_layer(snapshot=None))


def test_connected_layer_with_snapshot_is_active() -> None:
    assert is_active(LayerManifest.model_validate(connected_layer())) is True


def test_proposed_layer_with_fetch_command_is_refused() -> None:
    data = yaml.safe_load(INSURANCE.read_text(encoding="utf-8"))
    data["fetch_command"] = "make fetch"
    with pytest.raises(ValidationError, match="fetch_command"):
        LayerManifest.model_validate(data)


def test_layer_manifest_naming_calibration_as_a_consumer_step_validates() -> None:
    data = connected_layer(consumer_steps=["calibration"])
    assert LayerManifest.model_validate(data).consumer_steps == ["calibration"]


def test_layer_manifest_with_an_unknown_consumer_step_is_refused() -> None:
    with pytest.raises(ValidationError, match="consumer_steps"):
        LayerManifest.model_validate(connected_layer(consumer_steps=["guesswork"]))


def test_bad_snapshot_hash_is_refused() -> None:
    bad = {"date": "2026-09-01", "sha256": "XYZ", "rows": 3}
    with pytest.raises(ValidationError, match="sha256"):
        LayerManifest.model_validate(connected_layer(snapshot=bad))


def test_footer_contains_seed_draws_with_thousands_separator_and_run_id() -> None:
    line = footer_line(RunManifest.model_validate(run_data()))
    assert "seed 42 · 10,000 draws · run run_001" in line


def test_footer_contains_engine_rules_assumptions_and_data_date() -> None:
    line = footer_line(RunManifest.model_validate(run_data()))
    assert line.startswith(
        "engine 0.1.0 · rules sb-1234 1.0.0 (aaaaaaa) · "
        "assumptions fl-2026q3 1.0.0 (bbbbbbb) · data 2026-09-01 · "
    )


def test_run_manifest_rejects_zero_draws() -> None:
    with pytest.raises(ValidationError, match="draws"):
        RunManifest.model_validate(run_data(draws=0))


def test_run_manifest_rejects_horizon_other_than_five_or_ten(tmp_path: Path) -> None:
    path = tmp_path / "run.yaml"
    path.write_text(yaml.safe_dump(run_data(horizon_years=7)), encoding="utf-8")
    with pytest.raises(ValidationError, match="horizon_years"):
        load_run_manifest(path)


def test_county_result_with_no_estimate_reason_has_no_numbers() -> None:
    data = county(no_estimate_reason="no zoning data")
    with pytest.raises(ValidationError, match="no_estimate_reason"):
        CountyResult.model_validate(data)
    blank = county(no_estimate_reason="no zoning data", median=None, p10=None, p90=None)
    assert CountyResult.model_validate(blank).median is None


def test_county_result_without_reason_needs_ordered_interval() -> None:
    with pytest.raises(ValidationError, match="p10 <= median <= p90"):
        CountyResult.model_validate(county(p10=15.0))


def test_county_result_with_no_estimate_reason_has_no_bill_or_today_level() -> None:
    data = county(
        no_estimate_reason="no zoning data",
        median=None,
        p10=None,
        p90=None,
        bill={"median": 3.0, "p10": 1.0, "p90": 5.0},
    )
    with pytest.raises(ValidationError, match="bill and today"):
        CountyResult.model_validate(data)


def test_county_result_keeps_ordered_bill_and_today_levels() -> None:
    data = county(
        bill={"median": 12.0, "p10": 6.0, "p90": 22.0},
        today={"median": 2.0, "p10": 1.0, "p90": 2.0},
    )
    got = CountyResult.model_validate(data)
    assert got.bill is not None and got.bill.median == 12.0
    assert got.today is not None and got.today.p90 == 2.0
    with pytest.raises(ValidationError, match="p10 <= median <= p90"):
        CountyResult.model_validate(
            county(bill={"median": 1.0, "p10": 2.0, "p90": 3.0})
        )


@pytest.mark.parametrize(
    "key", ["backtest_pass", "coverage_tier", "residential_parcels"]
)
def test_county_result_without_a_gate_key_is_refused(key: str) -> None:
    data = county()
    data.pop(key)
    with pytest.raises(ValidationError, match=key):
        CountyResult.model_validate(data)


def test_county_result_tier_excluded_goes_with_its_reason() -> None:
    with pytest.raises(ValidationError, match="excluded"):
        CountyResult.model_validate(county(coverage_tier="excluded"))
    with pytest.raises(ValidationError, match="coverage_tier is excluded"):
        CountyResult.model_validate(
            county(
                no_estimate_reason="no zoning data",
                median=None,
                p10=None,
                p90=None,
                coverage_tier="not_computed",
            )
        )


def test_county_result_rejects_an_unknown_field_in_a_level() -> None:
    data = county(bill={"median": 1.0, "p10": 0.0, "p90": 2.0, "mean": 1.0})
    with pytest.raises(ValidationError, match="mean"):
        CountyResult.model_validate(data)


def test_state_result_rejects_p10_above_median() -> None:
    data = {
        "scenario": "sb-1234",
        "median": 10.0,
        "p10": 11.0,
        "p90": 20.0,
        "funnel": [{"name": "in scope", "count": 5}],
        "buildout": [{"year": 1, "median": 1.0, "p10": 0.0, "p90": 2.0}],
        "tornado": [{"assumption_key": "cap_rate", "low": 8.0, "high": 12.0}],
        "top_driver": "cap_rate",
        **STATE_GATE,
    }
    with pytest.raises(ValidationError, match="p10 <= median <= p90"):
        StateResult.model_validate(copy.deepcopy(data))


def test_state_result_keeps_bill_and_today_levels_and_checks_their_order() -> None:
    data = {
        "scenario": "sb-1234",
        "median": 10.0,
        "p10": 5.0,
        "p90": 20.0,
        "bill": {"median": 14.0, "p10": 8.0, "p90": 25.0},
        "today": {"median": 4.0, "p10": 3.0, "p90": 5.0},
        "funnel": [{"name": "in scope", "count": 5}],
        "buildout": [{"year": 1, "median": 1.0, "p10": 0.0, "p90": 2.0}],
        "tornado": [],
        "top_driver": None,
        **STATE_GATE,
    }
    got = StateResult.model_validate(copy.deepcopy(data))
    assert got.bill is not None and got.bill.median == 14.0
    assert got.today is not None and got.today.median == 4.0
    data["today"] = {"median": 4.0, "p10": 5.0, "p90": 6.0}
    with pytest.raises(ValidationError, match="p10 <= median <= p90"):
        StateResult.model_validate(data)


def test_parcel_result_rejects_probability_above_one() -> None:
    data = {
        "parcel_id": "12001-0001",
        "option": "adu",
        "allowed_today": False,
        "allowed_under_bill": True,
        "feasible_today": False,
        "feasible_under_bill": True,
        "p_profit": 1.2,
        "breakeven_rent_multiplier": 1.1,
        "breakeven_cost_multiplier": 0.9,
        "causing_rules": ["adu_allowed"],
    }
    with pytest.raises(ValidationError, match="p_profit"):
        ParcelResult.model_validate(data)


def test_every_committed_manifest_is_byte_identical_to_write_manifest_output(
    tmp_path: Path,
) -> None:
    layers = Path(__file__).parents[2] / "layers"
    paths = sorted(layers.glob("*/manifest.yaml"))
    # V22: roads-tiger, transit-ntad; V11b: parcels-fgio-rest and the vintage layers;
    # V14a: sdf-dor; V14b: nfip-policies, oir-premiums; V15: census-vintages and
    # nal-prior-dor; V20: fit-vintages, census-seq-vintages, housing-units-pep
    assert len(paths) == 31
    for path in paths:
        copy_path = tmp_path / f"{path.parent.name}.yaml"
        copy_path.write_bytes(path.read_bytes())
        write_manifest(copy_path, load_layer(path))
        assert copy_path.read_bytes() == path.read_bytes(), path.parent.name


# Session V09: the run manifest's methods_ref and the state gate field.


def test_run_manifest_methods_ref_must_be_the_sha_of_its_map() -> None:
    from b2p.runhash import methods_ref

    methods = {"demand_ceiling": "none@0.1.0", "option_rule": "max_g@0.1.0"}
    ok = run_data(methods=methods, methods_ref=methods_ref(methods))
    assert RunManifest.model_validate(ok).methods_ref == methods_ref(methods)
    with pytest.raises(ValidationError, match="methods_ref"):
        RunManifest.model_validate(run_data(methods=methods, methods_ref=HASH_A))
    with pytest.raises(ValidationError, match="methods_ref"):
        RunManifest.model_validate(run_data(methods_ref=HASH_A))


def test_state_result_without_pooled_gate_passed_is_refused() -> None:
    data = {
        "scenario": "sb-1234",
        "median": 10.0,
        "p10": 5.0,
        "p90": 20.0,
        "funnel": [],
        "buildout": [],
        "tornado": [],
        "top_driver": None,
        **STATE_GATE,
    }
    StateResult.model_validate(copy.deepcopy(data))
    data.pop("pooled_gate_passed")
    with pytest.raises(ValidationError, match="pooled_gate_passed"):
        StateResult.model_validate(data)
