# These tests check the clause levers of a bill file (D-3.1, B10b; V25 WP3): every
# approved or edited numeric parameter rule is a lever with 3 to 5 levels (its value
# times the registered multipliers, an int rule rounded, a level the rule would refuse
# dropped), the edited rules file at one level changes that one rule only and tags it
# edited, and the affected counties follow the file's scope. Session V25 wrote them
# before the code; the bill file is the repo's own, the levels are planted estimates.
from pathlib import Path

import pytest
from b2p import clauses
from b2p.rules import RulesFile, load_rules, rules_hash, runnable_problems
from test_v21_run_v2 import (  # noqa: F401 (pytest fixtures)
    _class_baseline,
    _fitted_paths,
    assumptions,
    data,
    reg,
    run,
    sha,
)

BILL = Path(__file__).resolve().parents[2] / "rules" / "livelocal-sb1730-2025.yaml"


def test_every_numeric_parameter_rule_is_a_lever_with_3_to_5_levels() -> None:
    rf = load_rules(BILL)
    levers = {lv.rule_id: lv for lv in clauses.clause_levers(rf)}
    numeric = {
        r.id
        for r in rf.rules
        if r.kind == "parameter"
        and r.status in ("approved", "edited")
        and isinstance(r.value, int | float)
        and not isinstance(r.value, bool)
    }
    assert set(levers) <= numeric and levers, levers
    for lever in levers.values():
        assert 3 <= len(lever.levels) <= 5, lever
        assert list(lever.levels) == sorted(set(lever.levels)), lever
        assert lever.default in lever.levels, "the run's own value is a level"
    assert "d013" not in levers, "a bool rule is no lever"
    stories = levers["d009"]  # 3 stories (int): rounded, no repeats
    assert all(float(x).is_integer() for x in stories.levels)


def test_a_level_the_rule_would_refuse_is_dropped() -> None:
    rf = load_rules(BILL)
    share = next(lv for lv in clauses.clause_levers(rf) if lv.rule_id == "d003")
    assert all(0.0 <= x <= 1.0 for x in share.levels), share


def test_the_edited_file_changes_one_rule_and_tags_it_edited() -> None:
    rf = load_rules(BILL)
    lever = next(lv for lv in clauses.clause_levers(rf) if lv.rule_id == "d019")
    level = lever.levels[-1]
    edited = clauses.edited_rules(rf, "d019", level)
    rule = next(r for r in edited.rules if r.id == "d019")
    assert rule.value == level and rule.status == "edited"
    assert rule.reviewer == clauses.REVIEWER and rule.reviewed_at is not None
    others = [r for r in edited.rules if r.id != "d019"]
    assert others == [r for r in rf.rules if r.id != "d019"]
    assert runnable_problems(edited) == []
    assert rules_hash(edited) != rules_hash(rf)
    again = clauses.edited_rules(rf, "d019", level)
    assert rules_hash(again) == rules_hash(edited), "the same level, the same file"
    with pytest.raises(ValueError, match="not a level"):
        clauses.edited_rules(rf, "d019", 0.123)
    with pytest.raises(ValueError, match="no clause lever"):
        clauses.edited_rules(rf, "d013", 1.0)


def test_affected_counties_follow_the_scope() -> None:
    rf = load_rules(BILL)
    assert clauses.affected_counties(rf, ["12001", "12003"]) == ["12001", "12003"]
    county = rf.model_copy(
        update={"scope": rf.scope.model_copy(
            update={"applies_to": "county", "jurisdictions": ["12001"]})}
    )  # fmt: skip
    assert clauses.affected_counties(county, ["12001", "12003"]) == ["12001"]
    town = rf.model_copy(
        update={"scope": rf.scope.model_copy(
            update={"applies_to": "municipality", "jurisdictions": ["1225175"]})}
    )  # fmt: skip
    places = {"1225175": {"12001"}}
    assert clauses.affected_counties(town, ["12001", "12003"], places) == ["12001"]
    with pytest.raises(ValueError, match="place"):
        clauses.affected_counties(town, ["12001"])


def _with_value(rule_id: str, value: float) -> RulesFile:
    rf = load_rules(BILL)
    rules = [r.model_copy(update={"value": value}) if r.id == rule_id else r
             for r in rf.rules]  # fmt: skip
    return rf.model_copy(update={"rules": rules})


def test_levels_are_clamped_to_the_fields_bounds() -> None:
    """Lead Q1 (2026-11-22): a level never passes a bound (a share lies in [0, 1]);
    the clamped repeats are dropped; fewer than 3 left means no lever."""
    rf = _with_value("d003", 0.8)  # affordability_share
    lever = next(lv for lv in clauses.clause_levers(rf) if lv.rule_id == "d003")
    assert lever.levels == (0.4, 0.6, 0.8, 1.0)
    nothing = _with_value("d003", 0.0)
    assert "d003" not in {lv.rule_id for lv in clauses.clause_levers(nothing)}
    bounds = clauses.load_bounds()
    assert bounds.of("affordability_share") == (0.0, 1.0)
    assert bounds.of("height_max_stories") == (0.0, None)


def test_the_bounds_file_cites_a_source_for_every_bound() -> None:
    for entry in clauses.load_bounds().entries:
        assert entry.source.strip(), entry


def test_a_municipality_scope_reaches_the_counties_of_its_places_in_the_run(
    run: Path,  # noqa: F811
) -> None:
    """Lead Q2 (2026-11-22): a 2.x run's places.parquet maps each place_geoid to the
    run counties holding it (V23 place table); a 1.x run without it is refused."""
    places = clauses.place_counties_of(run)
    assert places, "the planted run has places"
    assert all(v and all(c.startswith("12") for c in v) for v in places.values())
    place, counties = next(iter(sorted(places.items())))
    rf = load_rules(BILL)
    town = rf.model_copy(
        update={"scope": rf.scope.model_copy(
            update={"applies_to": "municipality", "jurisdictions": [place]})}
    )  # fmt: skip
    assert clauses.affected_counties(town, ["12001"], places) == sorted(
        set(counties) & {"12001"}
    )
    with pytest.raises(ValueError, match="places"):
        clauses.place_counties_of(run.parent / "no-such-run")


def test_a_base_with_more_than_12_decimals_keeps_its_own_level() -> None:
    """Checker A2 (2026-11-22): the 1.0 level is the bill's exact value, so a value
    with more than 12 decimals is still a lever with its default among the levels."""
    base = 0.1234567890123456
    rf = _with_value("d003", base)
    lever = next(lv for lv in clauses.clause_levers(rf) if lv.rule_id == "d003")
    assert lever.default == base and base in lever.levels


@pytest.mark.parametrize(
    ("value", "want"),
    [(1, (0.0, 1.0, 2.0)), (3, (2.0, 3.0, 4.0)), (5, (2.0, 4.0, 5.0, 6.0, 8.0))],
)
def test_int_levels_round_half_to_even(value: int, want: tuple[float, ...]) -> None:
    """Checker M13 (2026-11-22): an int rule's levels are value x multiplier rounded
    half to even (Python round: 0.5 -> 0, 1.5 -> 2, 4.5 -> 4, 2.5 -> 2), repeats
    dropped; pinned so a change of rounding is a visible change of levels."""
    rf = _with_value("d009", value)
    lever = next(lv for lv in clauses.clause_levers(rf) if lv.rule_id == "d009")
    assert lever.levels == want


def test_a_field_the_engine_does_not_read_is_no_clause_lever() -> None:
    """V25 sb1730 trace (lead 2026-11-22): a slider on a field the 2.x path never
    reads cannot move a number, so it is no lever. floor_area_ratio is recorded, not
    simulated (its reference table livelocal-max-far is NOT FOUND, D-1.26), and
    affordability_term_years has no consumer (the set-aside is valued as a perpetual
    rent mix, D-1.21); the consumed fields stay levers."""
    rf = load_rules(BILL)
    ids = {lv.rule_id: lv.field for lv in clauses.clause_levers(rf)}
    assert "floor_area_ratio" not in ids.values()
    assert "affordability_term_years" not in ids.values()
    assert {
        "affordability_share",
        "height_max_stories",
        "parking_reduction_share",
    } <= set(ids.values())
    assert clauses.NOT_READ["affordability_term_years"].strip()


def test_edited_rules_folds_minus_zero_to_the_zero_level() -> None:
    """Re-check 915b61d (low): edited_rules folds -0.0 itself, so -0.0 and 0.0 give
    the same file and hash (a 0 multiplier makes 0.0 a level here)."""
    import math

    rf = load_rules(BILL)
    mults = (0.0, 1.0, 2.0)
    lever = next(lv for lv in clauses.clause_levers(rf, mults) if 0.0 in lv.levels)
    zero = clauses.edited_rules(rf, lever.rule_id, 0.0, mults)
    minus = clauses.edited_rules(rf, lever.rule_id, -0.0, mults)
    value = next(r.value for r in minus.rules if r.id == lever.rule_id)
    assert math.copysign(1.0, float(value)) == 1.0, value
    assert rules_hash(minus) == rules_hash(zero)


# J10 final round (2026-11-30): a clause lever on a rule approved by default at commit
# (approval default, no reviewer, no review time) must not crash; the edited rule
# drops the default mark, names REVIEWER and a review time taken from the file, so it
# is runnable and the same level gives the same hash.
def test_a_lever_on_a_default_approved_rule_is_edited_runnable_and_deterministic() -> (
    None
):
    raw = load_rules(BILL).model_dump(mode="python")
    for rule in raw["rules"]:
        if rule["id"] == "d019":
            rule.update(
                approval="default", reviewer=None, reviewed_at=None, status="approved"
            )
    rf = RulesFile.model_validate(raw)
    lever = next(lv for lv in clauses.clause_levers(rf) if lv.rule_id == "d019")
    edited = clauses.edited_rules(rf, "d019", lever.levels[-1])
    rule = next(r for r in edited.rules if r.id == "d019")
    assert (rule.status, rule.approval, rule.reviewer) == (
        "edited",
        None,
        clauses.REVIEWER,
    )
    assert rule.reviewed_at is not None
    assert not [p for p in runnable_problems(edited) if "d019" in p]
    again = clauses.edited_rules(rf, "d019", lever.levels[-1])
    assert rules_hash(again) == rules_hash(edited)
