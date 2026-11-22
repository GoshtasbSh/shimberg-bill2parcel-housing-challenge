"""Tests of the Figure schema (b2p.figure, ARCH-17, D-3.5): required gate fields, the
level and difference rules, methods_ref, the answers wrapper and the A2-2 line naming
approved rules the engine records but does not simulate. Session V09 made them;
every number here is synthetic."""

from typing import Any

import pydantic
import pytest
from b2p import figure
from b2p.runhash import methods_ref

RUN = "a" * 64
METHODS = {"demand_ceiling": "bebr_identity@0.1.0", "option_rule": "max_g@0.1.0"}
REF = methods_ref(METHODS)


def county(**over: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "schema_version": figure.SCHEMA_VERSION,
        "level": "county",
        "scenario": "adu-benchmark",
        "county_fips": "12001",
        "stamp_scope": "difference",
        "side": None,
        "median": 12.0,
        "p10": 3.0,
        "p90": 40.0,
        "n_draws": 200,
        "units_basis": figure.UNITS_BASIS,
        "band_basis": "parameter_uncertainty_only",
        "stamp": "builder_response_not_backtested",
        "source_status": "simulated",
        "coverage_tier": "not_computed",
        "backtest_pass": None,
        "cannot_say": ["synthetic line"],
        "run_hash": RUN,
        "methods_ref": REF,
    }
    base.update(over)
    return base


def state(**over: Any) -> dict[str, Any]:
    base = county(level="state", pooled_gate_passed=False)
    for key in ("county_fips", "backtest_pass"):
        base.pop(key)
    base.update(excluded_counties=[], estimated_counties=["12001"])
    base.update(over)
    return base


def test_schema_version_is_semver_major_one() -> None:
    assert figure.SCHEMA_VERSION == "1.1.0"  # V30 added two optional fields (minor)
    figure.FIGURE.validate_python(county(schema_version="1.4.2"))
    with pytest.raises(pydantic.ValidationError):
        figure.FIGURE.validate_python(county(schema_version="2.0.0"))


@pytest.mark.parametrize("key", ["backtest_pass", "coverage_tier", "source_status"])
def test_a_county_figure_without_a_gate_key_is_refused(key: str) -> None:
    data = county()
    data.pop(key)
    with pytest.raises(pydantic.ValidationError):
        figure.FIGURE.validate_python(data)


def test_backtest_pass_null_means_not_yet_backtested() -> None:
    f = figure.FIGURE.validate_python(county(backtest_pass=None))
    assert isinstance(f, figure.CountyFigure)
    assert f.backtest_pass is None


@pytest.mark.parametrize("key", ["pooled_gate_passed", "coverage_tier"])
def test_a_state_figure_without_a_gate_key_is_refused(key: str) -> None:
    data = state()
    data.pop(key)
    with pytest.raises(pydantic.ValidationError):
        figure.FIGURE.validate_python(data)


def test_a_status_outside_the_vocab_is_refused() -> None:
    with pytest.raises(pydantic.ValidationError):
        figure.FIGURE.validate_python(county(coverage_tier="tier 9"))
    with pytest.raises(pydantic.ValidationError):
        figure.FIGURE.validate_python(county(source_status="guessed"))


def test_cannot_say_is_never_empty() -> None:
    with pytest.raises(pydantic.ValidationError):
        figure.FIGURE.validate_python(county(cannot_say=[]))


def test_a_level_figure_carries_no_difference_probability() -> None:
    level = county(stamp_scope="level", side="today", stamp=None)
    figure.FIGURE.validate_python(level)
    with pytest.raises(pydantic.ValidationError, match="difference"):
        figure.FIGURE.validate_python({**level, "p_gt0": 0.9})
    with pytest.raises(pydantic.ValidationError, match="side"):
        figure.FIGURE.validate_python({**level, "side": None})


def test_a_difference_figure_carries_no_backtest_stamp() -> None:
    with pytest.raises(pydantic.ValidationError, match="backtest stamp"):
        figure.FIGURE.validate_python(county(stamp="backtest_passed"))


def test_passed_never_sits_on_a_parameter_uncertainty_band() -> None:
    data = county(stamp_scope="level", side="today", stamp="backtest_passed")
    with pytest.raises(pydantic.ValidationError, match="passed"):
        figure.FIGURE.validate_python(data)
    figure.FIGURE.validate_python({**data, "band_basis": "count_predictive"})


def test_p_meaningful_needs_its_threshold() -> None:
    with pytest.raises(pydantic.ValidationError, match="threshold"):
        figure.FIGURE.validate_python(county(p_meaningful=0.7))
    figure.FIGURE.validate_python(county(p_meaningful=0.7, threshold=10.0))


def test_a_figure_with_no_value_reason_has_no_numbers() -> None:
    data = county(median=None, p10=None, p90=None, no_value_reason="excluded (ACSC)")
    figure.FIGURE.validate_python({**data, "coverage_tier": "excluded"})
    with pytest.raises(pydantic.ValidationError):
        figure.FIGURE.validate_python({**data, "median": 1.0})
    with pytest.raises(pydantic.ValidationError, match="excluded"):
        figure.FIGURE.validate_python(county(coverage_tier="excluded"))


def test_the_difference_median_may_be_negative() -> None:
    f = figure.FIGURE.validate_python(
        county(median=-5.0, p10=-9.0, p90=-1.0, bill_direction="restricting")
    )
    assert f.median == -5.0


def test_a_figure_holds_the_d35_fields() -> None:
    fields = set(figure.CountyFigure.model_fields)
    for name in (
        "schema_version",
        "median",
        "mean",
        "p10",
        "p90",
        "band_basis",
        "p_gt0",
        "p_meaningful",
        "threshold",
        "floor_share",
        "stamp_scope",
        "new_plat",
        "se",
        "n_draws",
        "units_basis",
        "flip_input",
        "oos_status",
        "beta_source",
        "ceiling_binding",
        "clause_ids",
        "labels",
        "source_status",
        "coverage_tier",
        "baseline_status",
        "backtest_pass",
        "proxy_variance_share",
        "cannot_say",
        "run_hash",
        "defaults_ref",
        "district_ids",
        "methods_ref",
        "bill_direction",
    ):
        assert name in fields, name
    state_fields = set(figure.StateFigure.model_fields)
    for name in (
        "pooled_gate_passed",
        "excluded_counties",
        "estimated_counties",
        "excluded_parcel_share",
    ):
        assert name in state_fields, name


def test_answers_carry_the_methods_map_once_and_figures_its_ref() -> None:
    answers = figure.AnswersFile.model_validate(
        {
            "schema_version": figure.SCHEMA_VERSION,
            "run_hash": RUN,
            "methods": METHODS,
            "methods_ref": REF,
            "figures": [county(), state()],
        }
    )
    assert [f.root.level for f in answers.figures] == ["county", "state"]
    with pytest.raises(pydantic.ValidationError, match="methods_ref"):
        figure.AnswersFile.model_validate(
            {
                "schema_version": figure.SCHEMA_VERSION,
                "run_hash": RUN,
                "methods": METHODS,
                "methods_ref": "b" * 64,
                "figures": [],
            }
        )
    with pytest.raises(pydantic.ValidationError, match="methods_ref"):
        figure.AnswersFile.model_validate(
            {
                "schema_version": figure.SCHEMA_VERSION,
                "run_hash": RUN,
                "methods": METHODS,
                "methods_ref": REF,
                "figures": [county(methods_ref="c" * 64)],
            }
        )


def test_methods_ref_is_the_sha_of_the_sorted_map() -> None:
    swapped = dict(reversed(list(METHODS.items())))
    assert methods_ref(swapped) == REF
    assert methods_ref({**METHODS, "option_rule": "max_units@0.1.0"}) != REF
    with pytest.raises(ValueError, match="refused"):
        methods_ref({})


def test_figure_schema_has_figure_state_and_county_defs() -> None:
    schema = figure.figure_schema()
    defs = schema["$defs"]
    for name in ("Figure", "StateFigure", "CountyFigure", "AnswersFile"):
        assert name in defs, name
    county_def = defs["CountyFigure"]
    for key in ("backtest_pass", "coverage_tier", "source_status", "stamp_scope"):
        assert key in county_def["required"], key
    assert "pooled_gate_passed" in defs["StateFigure"]["required"]
    assert schema["$ref"] == "#/$defs/AnswersFile"


# A2-2: approved rules the engine records but does not simulate.


def test_not_simulated_line_names_rule_field_and_clause() -> None:
    line = figure.not_simulated_line(
        approved=["r1", "r2", "r3"],
        not_simulated=[
            figure.RecordedRule(id="r2", field="garage_color", clause="Sec. 9(b)"),
        ],
    )
    assert line == (
        "2 of 3 approved rules change the simulation; 1 is recorded but not "
        "simulated: r2, garage_color, Sec. 9(b)"
    )
    assert "no effect" not in line


def test_not_simulated_line_is_none_when_every_rule_is_simulated() -> None:
    assert figure.not_simulated_line(approved=["r1"], not_simulated=[]) is None
