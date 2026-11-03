"""Source-derived synthetic checks; no engine import or real parcel data."""

import json
import math
import subprocess
import sys
from decimal import Decimal, localcontext
from pathlib import Path

import pytest
import yaml

from oracle import model

ROOT = Path(__file__).resolve().parents[2]


def test_import_independent_in_fresh_interpreter():
    subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys, oracle; assert 'b2p' not in sys.modules, "
            "sorted(m for m in sys.modules if m.split('.')[0]=='b2p')",
        ],
        cwd=Path(__file__).resolve().parents[2],
        check=True,
    )


@pytest.mark.parametrize(
    "units,expected", [(1, "1"), (2, "2"), (3, "3-4"), (4, "3-4"), (5, "5+"), (6, "5+")]
)
def test_bps_class(units, expected):
    assert model.bps_class(units) == expected


def test_max_g_tie_order_and_class_alpha():
    options = [model.Option(0, 1, -2), model.Option(0, 6, 2)]
    result = model.evaluate(options, beta=1, adu_probability=0)
    assert result["max_g_option_index"] == 0
    assert result["max_g_option_class"] == "1"
    assert result["annual_hazard"] == model.sigmoid(-2)
    assert result["max_g_option_probability"][1] == 0
    changed = model.evaluate([options[0], model.Option(1, 6, 2)], beta=1)
    assert changed["max_g_option_class"] == "5+"
    assert changed["annual_hazard"] == model.sigmoid(3)


@pytest.mark.parametrize("p", [0, 1e-30, 0.25, 0.5, 1 - 1e-12, 1])
def test_five_year_and_adu_against_decimal(p):
    with localcontext() as ctx:
        ctx.prec = 80
        expected = float(1 - (1 - Decimal.from_float(float(p))) ** 5)
    assert model.five_year_probability(p) == pytest.approx(expected, rel=1e-14, abs=0)
    assert model.adu_units(p, 1) == 0
    assert model.adu_units(p, 0) == model.five_year_probability(p)
    assert 0 <= model.adu_units(p, 0.4) <= 1


def test_sigmoid_extremes_and_decimal():
    assert model.sigmoid(-1000) == 0
    assert model.sigmoid(1000) == 1
    for z in [-40, -4, 0, 4, 40]:
        with localcontext() as ctx:
            ctx.prec = 80
            expected = float(1 / (1 + (-Decimal(z)).exp()))
        assert model.sigmoid(z) == pytest.approx(expected, rel=1e-14)


def test_mnl_binary_limit_and_large_logits():
    for z in [-1000, -2, 0, 2, 1000]:
        probs, outside = model.mnl_probabilities([z])
        assert probs[0] == pytest.approx(model.sigmoid(z), rel=1e-14)
        assert outside == pytest.approx(model.sigmoid(-z), rel=1e-14)
    probs, outside = model.mnl_probabilities([1000, 1000])
    assert probs == (0.5, 0.5)
    assert outside == 0
    assert model.mnl_probabilities([]) == ((), 1.0)
    probs, outside = model.mnl_probabilities([-1000, -1000])
    assert probs == (0, 0)
    assert outside == 1


def test_mnl_nonuniform_units_and_retention():
    result = model.evaluate(
        [model.Option(0, 1, 0), model.Option(0, 4, math.log(2))],
        beta=0,
        method="mnl",
        adu_probability=0.5,
    )
    assert result["mnl_option_probabilities"] == pytest.approx([0.25, 0.5])
    assert result["mnl_five_year_redevelopment_units"] == 3069 / 1024
    assert result["mnl_five_year_house_retention_probability"] == 1 / 1024
    assert result["mnl_five_year_adu_units"] == 31 / 32768


def test_demand_vintage_and_vacancy_variants():
    counts = {"002": 5, "003": 5, "004": 5, "005": 5, "008": 20}
    assert model.vacancy_rate(80, counts) == 0.2
    assert model.vacancy_rate(80, counts, categories=("002", "004")) == 1 / 9
    assert (
        model.vacancy_rate(80, counts, categories=("002", "003", "004", "005", "008"))
        == 1 / 3
    )
    result = model.demand(
        1000,
        10,
        0.2,
        2,
        0.2,
        {2019: 300, 2020: 99999},
        origin_year=2020,
        proposed_units=400,
    )
    assert result == {
        "annual_demand_ceiling": 50,
        "five_year_demand_ceiling": 250,
        "demand_ceiling_with_observed_floor": 300,
        "demand_capped_units": 300,
    }


def test_cost_margin_and_for_sale():
    assert model.for_sale_value(100, 20) == 2000
    assert model.capitalized_value(100, 0.05) == 2000
    result = model.pro_forma(
        2000,
        hard_cost=800,
        soft_share=0.25,
        cost_multiplier=1.1,
        fees=100,
        parking=50,
        review=20,
        carry=30,
        loan_closing_taxes=0,
        builder_margin=0.1,
        acquisition=200,
    )
    # Hard+soft scaled = 1100; margin-bearing base = 1270.
    # Base * 1.1 + carry 30 + taxes 0 = 1427; residual 573; g=373/1427.
    assert result["total_cost"] == pytest.approx(1427)
    assert result["residual_land_value"] == pytest.approx(573)
    assert result["margin_g"] == pytest.approx(373 / 1427)


def test_settle_strict_threshold_option_switch_and_corners():
    threshold = model.settle_threshold(1)
    assert threshold == 37
    args = {
        "g_corners": [0, 0],
        "beta_bounds": (0, 1),
        "shock_bounds": (0, 0),
        "corner_picks": [(0, "1", 1), (0, "1", 1)],
        "county_units": 1,
    }
    assert model.settle_bounds(alpha_bounds=(37, 38), **args)["settle_mask"] == 0
    assert model.settle_bounds(alpha_bounds=(38, 39), **args)["settle_mask"] == 1
    assert model.settle_bounds(alpha_bounds=(-39, -38), **args)["settle_mask"] == -1
    assert model.settle_bounds(alpha_bounds=(-38, -37), **args)["settle_mask"] == 0
    args["corner_picks"] = [(0, "1", 1), (1, "5+", 6)]
    assert model.settle_bounds(alpha_bounds=(100, 101), **args)["settle_mask"] == 0
    corners = list(
        model.box_corners(
            {"g": (-0.5, 0.5), "beta": (0, 2), "alpha": (-1, 1), "shock": (-2, 2)}
        )
    )
    result = model.settle_bounds([-0.5, 0.5], (-1, 1), (-2, 2), (0, 2), [0, 0], 2)
    logits = [c["alpha"] + c["shock"] + c["beta"] * c["g"] for c in corners]
    assert result["settle_z_min"] == min(logits) == -4
    assert result["settle_z_max"] == max(logits) == 4


def test_fit_bps_excludes_adu_and_new_plats_and_recovers_alpha():
    atoms = [
        model.FitAtom(0, 1, 10),
        model.FitAtom(1, 1, 20),
        model.FitAtom(9, 1, 999, is_adu=True),
        model.FitAtom(9, 1, 999, existing=False),
    ]
    target = 10 * model.sigmoid(-0.7) + 20 * model.sigmoid(-0.7 + 1.2)
    alpha = model.fit_alpha(atoms, target, beta=1.2)
    assert alpha == pytest.approx(-0.7, abs=1e-12)
    assert model.fit_units(atoms, alpha, 1.2) == pytest.approx(target, rel=1e-12)
    assert model.fit_alpha(atoms, 0, beta=1.2) == -math.inf
    assert model.fit_alpha(atoms, 30, beta=1.2) == math.inf
    assert model.fit_units(atoms, -math.inf, 1.2) == 0


def test_state_draw_order_and_bill_pairing():
    assert model.state_sum({"b": [0.1, 4], "a": [0.2, 3]}) == [0.30000000000000004, 7]
    assert model.state_sum({"a": [0.2, 3], "b": [0.1, 4]}) == model.state_sum(
        {"b": [0.1, 4], "a": [0.2, 3]}
    )
    assert model.bill_minus_today([3, 8], [1, 2]) == [2, 6]
    with pytest.raises(ValueError):
        model.bill_minus_today([1], [1, 2])


@pytest.mark.parametrize("filename", ["golden_synthetic.json", "golden_mnl.json"])
def test_goldens_use_frozen_tolerances(filename):
    fixture = json.loads((ROOT / "oracle" / "fixtures" / filename).read_text())
    policies = yaml.safe_load((ROOT / "oracle" / "tolerances.yaml").read_text())[
        "outputs"
    ]
    actual = model.synthetic_outputs(fixture["inputs"])
    assert set(actual) == set(fixture["expected"])
    for name, expected in fixture["expected"].items():
        policy = policies[name]
        values = actual[name] if isinstance(expected, list) else [actual[name]]
        refs = expected if isinstance(expected, list) else [expected]
        assert len(values) == len(refs)
        for value, ref in zip(values, refs, strict=True):
            if isinstance(ref, (str, bool)):
                assert value == ref
            else:
                assert abs(value - ref) <= policy["atol"] + policy["rtol"] * abs(ref), (
                    name
                )


def test_golden_coverage_equals_preregistration():
    policies = yaml.safe_load((ROOT / "oracle" / "tolerances.yaml").read_text())[
        "outputs"
    ]
    names = set()
    for name in ["golden_synthetic.json", "golden_mnl.json"]:
        names.update(
            json.loads((ROOT / "oracle" / "fixtures" / name).read_text())["expected"]
        )
    assert names == set(policies)


@pytest.mark.parametrize(
    "call",
    [
        lambda: model.margin_g(1, 1, 0),
        lambda: model.five_year_probability(-0.1),
        lambda: model.five_year_probability(math.nan),
        lambda: model.Option(0, 0, 0),
        lambda: model.Option(0, 1.5, 0),
        lambda: model.evaluate([model.Option(0, 1, 0)], beta=-1),
        lambda: model.mnl_probabilities([math.nan]),
        lambda: model.annual_ceiling(1, 0, 0, 2, 0.1),
        lambda: model.annual_ceiling(1, 5, 0, 2, 1),
        lambda: model.fit_alpha([model.FitAtom(0, 1, 1)], 2, 1),
        lambda: model.state_sum({"a": [1], "b": [1, 2]}),
        lambda: model.settle_bounds([0], (1, -1), (0, 0), (0, 1), [0], 1),
    ],
)
def test_invalid_inputs_rejected(call):
    with pytest.raises(ValueError):
        call()


def test_mnl_against_high_precision_grid():
    for utilities in [(-40, -1), (-2, 3), (0, 0), (2, 1), (50, 49)]:
        with localcontext() as ctx:
            ctx.prec = 90
            weights = [Decimal(value).exp() for value in utilities]
            denominator = 1 + sum(weights)
            expected = [float(weight / denominator) for weight in weights]
            expected_outside = float(1 / denominator)
        actual, outside = model.mnl_probabilities(utilities)
        assert actual == pytest.approx(expected, rel=1e-14)
        assert outside == pytest.approx(expected_outside, rel=1e-14)
        assert math.fsum([*actual, outside]) == pytest.approx(1, abs=2e-16)


def test_no_redevelopment_options_and_adu_separation():
    result = model.evaluate([], 0, adu_probability=0.5)
    assert result["five_year_redevelopment_units"] == 0
    assert result["max_g_option_probability"] == []
    assert result["five_year_adu_units"] == 31 / 32
    mnl = model.evaluate([], 0, adu_probability=0.5, method="mnl")
    assert mnl["mnl_option_probabilities"] == []
    assert mnl["mnl_five_year_redevelopment_units"] == 0
    assert mnl["mnl_five_year_adu_units"] == 31 / 32


def test_settlement_error_budget_against_exact_arithmetic():
    # Numeric error bound checked independently of the float sigmoid/power path.
    units = 10**9
    threshold = model.settle_threshold(units)
    args = {
        "g_corners": [0, 0],
        "beta_bounds": (0, 1),
        "shock_bounds": (0, 0),
        "corner_picks": [0, 0],
        "county_units": units,
    }
    for sign in [-1, 1]:
        z = sign * (threshold + 1)
        bounds = model.settle_bounds(alpha_bounds=(z, z), **args)
        assert bounds["settle_mask"] == sign
        with localcontext() as ctx:
            ctx.prec = 100
            p = 1 / (1 + (-Decimal.from_float(z)).exp())
            exact = Decimal(units) * (1 - (1 - p) ** 5)
            settled = Decimal(units if sign == 1 else 0)
            assert abs(exact - settled) <= Decimal("1e-13")
        assert model.settled_units(model.sigmoid(z), units, sign) == (
            units if sign == 1 else 0
        )


def test_frozen_tolerances_and_config_contract():
    import tomllib

    settings = tomllib.loads((ROOT / "pyproject.toml").read_text())
    pytest_config = settings["tool"]["pytest"]["ini_options"]
    assert {"engine/tests", "api/tests", "oracle/tests"} <= set(
        pytest_config["testpaths"]
    )
    assert {"engine/tests", "."} <= set(pytest_config["pythonpath"])
    assert "oracle" not in settings["tool"]["uv"]["workspace"]["members"]


@pytest.mark.parametrize(
    "carry,taxes,expected", [(0, 0, 200), (30, 20, 250), (70, 20, 290), (30, 60, 290)]
)
def test_carry_and_loan_closing_taxes_outside_margin(carry, taxes, expected):
    # Margin-bearing base 160 * 1.25 = 200. Each post-k dollar adds one dollar.
    result = model.pro_forma(
        1000,
        hard_cost=100,
        soft_share=0,
        cost_multiplier=1,
        fees=10,
        parking=20,
        review=30,
        carry=carry,
        loan_closing_taxes=taxes,
        builder_margin=0.25,
        acquisition=100,
    )
    assert result["total_cost"] == expected
    assert result["residual_land_value"] == 1000 - expected
    assert result["margin_g"] == (900 - expected) / expected


@pytest.mark.parametrize("field", ["carry", "loan_closing_taxes"])
@pytest.mark.parametrize("bad", [-1, math.nan, math.inf])
def test_post_margin_inputs_nonnegative_and_finite(field, bad):
    inputs = {
        "hard_cost": 100,
        "soft_share": 0,
        "cost_multiplier": 1,
        "fees": 0,
        "parking": 0,
        "review": 0,
        "carry": 0,
        "loan_closing_taxes": 0,
        "builder_margin": 0.25,
        "acquisition": 0,
    }
    inputs[field] = bad
    with pytest.raises(ValueError):
        model.pro_forma(1000, **inputs)
