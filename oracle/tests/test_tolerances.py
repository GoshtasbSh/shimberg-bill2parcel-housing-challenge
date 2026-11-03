"""WP1 preregistration checks; no model implementation or oracle outputs."""

# ruff: noqa: S101 -- pytest contract checks intentionally use assertions.

import math
from copy import deepcopy
from pathlib import Path

import pytest
import yaml

TOLERANCES = Path(__file__).resolve().parents[1] / "tolerances.yaml"
EXPECTED_OUTPUTS = {
    "fit_county_class_units",
    "state_county_sum_units",
    "margin_g",
    "annual_hazard",
    "max_g_option_index",
    "max_g_option_class",
    "max_g_option_units",
    "max_g_option_probability",
    "five_year_redevelopment_units",
    "five_year_adu_units",
    "bill_minus_today_units",
    "vacancy_rate",
    "annual_demand_ceiling",
    "five_year_demand_ceiling",
    "demand_ceiling_with_observed_floor",
    "demand_capped_units",
    "settle_g_min",
    "settle_g_max",
    "settle_z_min",
    "settle_z_max",
    "settle_z_threshold",
    "settle_same_option",
    "settle_mask",
    "settled_five_year_units",
    "mnl_option_probabilities",
    "mnl_no_development_probability",
    "mnl_redevelopment_probability",
    "mnl_five_year_redevelopment_units",
    "mnl_five_year_house_retention_probability",
    "mnl_five_year_adu_units",
}
EXACT_OUTPUTS = {
    "state_county_sum_units",
    "max_g_option_index",
    "max_g_option_class",
    "max_g_option_units",
    "settle_same_option",
    "settle_mask",
}
SOURCES = {
    "model-five-steps",
    "D-1.1",
    "D-1.2",
    "D-1.13",
    "D-1.14",
    "D-1.41",
    "A2-M7",
    "A2-M10",
    "A1-5a-row-3",
}


class UniqueKeyLoader(yaml.SafeLoader):
    """Reject duplicate YAML keys instead of silently replacing declarations."""

    def construct_mapping(self, node, deep=False):
        result = {}
        for key_node, value_node in node.value:
            key = self.construct_object(key_node, deep=deep)
            if key in result:
                raise ValueError(f"Duplicate key: {key}")
            result[key] = self.construct_object(value_node, deep=deep)
        return result


def validate_contract(contract):
    """Assert complete, finite preregistration with explicit source and reason."""
    assert isinstance(contract, dict)
    assert set(contract) == {"schema_version", "comparison", "reference", "outputs"}
    assert type(contract["schema_version"]) is int
    assert contract["schema_version"] == 1
    assert contract["comparison"] == "abs(a - b) <= atol + rtol * abs(b)"
    assert contract["reference"] == "b = independent oracle"
    assert isinstance(contract["outputs"], dict)
    assert set(contract["outputs"]) == EXPECTED_OUTPUTS
    for name, entry in contract["outputs"].items():
        assert isinstance(entry, dict)
        assert set(entry) == {"atol", "rtol", "basis", "sources", "reason"}
        for key in ("atol", "rtol"):
            value = entry[key]
            assert type(value) in (int, float)
            assert math.isfinite(value) and value >= 0
        assert isinstance(entry["reason"], str) and entry["reason"].strip()
        assert isinstance(entry["sources"], list) and entry["sources"]
        assert all(isinstance(source, str) for source in entry["sources"])
        assert set(entry["sources"]) <= SOURCES
        assert len(entry["sources"]) == len(set(entry["sources"]))
        if name in EXACT_OUTPUTS:
            assert entry["basis"] == "exact"
            assert entry["atol"] == entry["rtol"] == 0
        elif name == "fit_county_class_units":
            assert entry["basis"] == "design"
            assert entry["atol"] == 0
            assert entry["rtol"] == 1e-9
        else:
            assert entry["basis"] == "estimate"
            if name == "settled_five_year_units":
                assert entry["atol"] == entry["rtol"] == 5e-13
            else:
                assert entry["atol"] == entry["rtol"] == 1e-12


def load_contract(document):
    loader = UniqueKeyLoader(document)
    try:
        return loader.get_single_data()
    finally:
        loader.dispose()


@pytest.fixture
def contract():
    return load_contract(TOLERANCES.read_text(encoding="utf-8"))


def test_tolerance_file_contract(contract):
    validate_contract(contract)


@pytest.mark.parametrize("bad", [-1, float("nan"), float("inf"), True, "1e-12", None])
@pytest.mark.parametrize("field", ["atol", "rtol"])
def test_reject_invalid_tolerance(contract, field, bad):
    changed = deepcopy(contract)
    changed["outputs"]["annual_hazard"][field] = bad
    with pytest.raises(AssertionError):
        validate_contract(changed)


@pytest.mark.parametrize(
    "mutation",
    [
        "missing_output",
        "unknown_output",
        "missing_atol",
        "missing_rtol",
        "empty_reason",
        "missing_source",
        "unknown_source",
        "unlabelled_estimate",
        "relaxed_exact",
        "relaxed_numeric",
        "wrong_rule",
        "wrong_reference",
    ],
)
def test_reject_incomplete_or_relaxed_contract(contract, mutation):
    changed = deepcopy(contract)
    entry = changed["outputs"]["annual_hazard"]
    if mutation == "missing_output":
        del changed["outputs"]["mnl_five_year_adu_units"]
    elif mutation == "unknown_output":
        changed["outputs"]["unregistered"] = entry.copy()
    elif mutation.startswith("missing_a"):
        del entry["atol"]
    elif mutation.startswith("missing_r"):
        del entry["rtol"]
    elif mutation == "empty_reason":
        entry["reason"] = " "
    elif mutation == "missing_source":
        entry["sources"] = []
    elif mutation == "unknown_source":
        entry["sources"] = ["unapproved"]
    elif mutation == "unlabelled_estimate":
        entry["basis"] = "sourced"
    elif mutation == "relaxed_exact":
        changed["outputs"]["settle_mask"]["atol"] = 1e-12
    elif mutation == "relaxed_numeric":
        entry["rtol"] = 1e-9
    elif mutation == "wrong_rule":
        changed["comparison"] = "abs(a - b) < atol + rtol * abs(a)"
    elif mutation == "wrong_reference":
        changed["reference"] = "a = independent oracle"
    with pytest.raises(AssertionError):
        validate_contract(changed)


@pytest.mark.parametrize(
    "document", ["outputs: {}\noutputs: {}", "outputs:\n  p:\n    atol: 0\n    atol: 1"]
)
def test_duplicate_keys_rejected(document):
    with pytest.raises(ValueError, match="Duplicate key"):
        load_contract(document)


def test_comparison_is_inclusive_and_reference_scaled(contract):
    # Binary-exact synthetic values isolate boundary semantics from rounding.
    rule = contract["comparison"]
    assert rule == "abs(a - b) <= atol + rtol * abs(b)"
    atol, rtol, b = 0.25, 0.125, -2.0
    boundary = atol + rtol * abs(b)
    assert abs((b + boundary) - b) <= boundary
    assert abs((b - boundary) - b) <= boundary
    assert abs(math.nextafter(b - boundary, -math.inf) - b) > boundary
    assert abs(atol - 0.0) <= atol + rtol * abs(0.0)


def test_settle_budget_implies_design_bound(contract):
    entry = contract["outputs"]["settled_five_year_units"]
    for reference in (0.0, 0.125, 1.0, 1e4, 1e9):
        budget = entry["atol"] + entry["rtol"] * abs(reference)
        assert budget <= 1e-12 * max(1.0, abs(reference))


def test_python_object_tags_rejected():
    with pytest.raises(yaml.constructor.ConstructorError):
        load_contract("!!python/object:builtins.object {}")


@pytest.mark.parametrize("name", ["fit_county_class_units", "state_county_sum_units"])
def test_required_design_aggregate_cannot_be_omitted(contract, name):
    changed = deepcopy(contract)
    del changed["outputs"][name]
    with pytest.raises(AssertionError):
        validate_contract(changed)


@pytest.mark.parametrize("name", ["fit_county_class_units", "state_county_sum_units"])
def test_required_design_aggregate_budget_cannot_be_relaxed(contract, name):
    changed = deepcopy(contract)
    changed["outputs"][name]["atol"] = 1e-12
    with pytest.raises(AssertionError):
        validate_contract(changed)
