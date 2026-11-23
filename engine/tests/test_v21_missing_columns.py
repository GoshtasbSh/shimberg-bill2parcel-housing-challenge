# These tests check COMPLETENESS-WORKLIST row 1 (D-1.27, lead decision B 2026-11-23):
# the Live Local columns available_parking_dist_m and in_tod_area stay NOT FOUND, the
# run names every rule each one blocks with the reason, and every Figure of that
# scenario carries the reason as a cannot_say line. Session V26-sobol made them (tests
# first); parcels are synthetic.
from typing import Any

import pytest
from b2p import figure, scenario
from b2p.manifests import RecordedRule, ScenarioRules
from test_dated_rule_files import _resolve, parcels

TOD_IDS = {"d027", "d028", "d029", "d030"}
PARKING_IDS = {"d025", "d026"}


def test_every_rule_a_missing_column_blocks_is_named() -> None:
    r = _resolve("livelocal-sb1730-2025", parcels())
    assert r.missing_columns == {
        **{i: scenario.AVAILABLE_PARKING_COLUMN for i in PARKING_IDS},
        **{i: scenario.TOD_AREA_COLUMN for i in TOD_IDS},
    }


def test_a_built_column_blocks_nothing() -> None:
    p = parcels(available_parking_dist_m=[0.0] * 4, in_tod_area=[False] * 4)
    assert _resolve("livelocal-sb1730-2025", p).missing_columns == {}


def test_each_unbuilt_column_has_its_reason() -> None:
    reasons = scenario.MISSING_COLUMN_REASONS
    assert set(reasons) == set(scenario.UNBUILT_COLUMNS)
    tod = reasons[scenario.TOD_AREA_COLUMN]
    assert "no official map of the transit-oriented areas" in tod
    park = reasons[scenario.AVAILABLE_PARKING_COLUMN]
    for words in ("mobile home parks", "on-street", "OpenStreetMap", "D-2.4"):
        assert words in park, words


def _rules(missing: dict[str, str] | None) -> ScenarioRules:
    rec = [RecordedRule(id="d001", field="allowable_uses", clause="166.04151(7)(a)")]
    kw: dict[str, Any] = {} if missing is None else {"missing_columns": missing}
    return ScenarioRules(approved=["d001", *sorted(missing or {})],
                         not_simulated=rec, **kw)  # fmt: skip


def test_the_manifest_keeps_its_bytes_without_missing_columns() -> None:
    assert "missing_columns" not in _rules(None).model_dump(mode="json")
    got = _rules({"d025": scenario.AVAILABLE_PARKING_COLUMN}).model_dump(mode="json")
    assert got["missing_columns"] == {"d025": scenario.AVAILABLE_PARKING_COLUMN}


def test_a_missing_column_of_an_unapproved_rule_is_refused() -> None:
    with pytest.raises(ValueError, match="d099"):
        ScenarioRules(approved=["d001"], not_simulated=[],
                      missing_columns={"d099": scenario.TOD_AREA_COLUMN})  # fmt: skip


def test_the_cannot_say_line_names_the_rules_and_the_reason() -> None:
    missing = {
        **{i: scenario.AVAILABLE_PARKING_COLUMN for i in PARKING_IDS},
        **{i: scenario.TOD_AREA_COLUMN for i in TOD_IDS},
    }
    lines = figure.missing_column_lines(_rules(missing))
    assert len(lines) == 2
    park, tod = lines  # sorted by column name
    assert park.startswith("Rules d025 and d026 are not simulated")
    assert scenario.MISSING_COLUMN_REASONS[scenario.AVAILABLE_PARKING_COLUMN] in park
    assert tod.startswith("Rules d027, d028, d029 and d030 are not simulated")
    assert scenario.MISSING_COLUMN_REASONS[scenario.TOD_AREA_COLUMN] in tod
    assert figure.missing_column_lines(_rules(None)) == []


# Lead 2026-11-23: the count is true; a rule blocked by missing data is not in k.
def test_blocked_rules_are_not_counted_as_changing_the_simulation() -> None:
    rec = [RecordedRule(id="d001", field="allowable_uses", clause="166.04151(7)(a)")]
    line = figure.not_simulated_line(
        ["d001", "d002", "d025", "d026"], rec, blocked=["d025", "d026"]
    )
    assert line == (
        "1 of 4 approved rules change the simulation; 1 is recorded but not "
        "simulated: d001, allowable_uses, 166.04151(7)(a); 2 are blocked by missing "
        "data (see below)"
    )


def test_blocked_rules_alone_still_give_the_line() -> None:
    line = figure.not_simulated_line(["d002", "d025"], [], blocked=["d025"])
    assert line == (
        "1 of 2 approved rules change the simulation; 1 is blocked by missing data "
        "(see below)"
    )
    assert figure.not_simulated_line(["d002"], [], blocked=[]) is None


def test_the_figure_counts_blocked_rules_apart() -> None:
    rules = _rules({"d025": scenario.AVAILABLE_PARKING_COLUMN})
    line = figure.not_simulated_line(
        rules.approved, rules.not_simulated, blocked=sorted(rules.missing_columns)
    )
    assert line is not None and line.startswith("0 of 2 approved rules change")
