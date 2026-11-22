# These tests check the five handbook benchmark rules files in the rules folder.
# Session 01 made them; each test checks one behavior of the benchmark scenarios.
from pathlib import Path

from b2p.rules import RulesFile, is_runnable, load_rules, unconsumed_fields

RULES_DIR = Path(__file__).resolve().parents[2] / "rules"
HANDBOOK = Path(__file__).parent / "fixtures" / "handbook-benchmarks.txt"
NAMES = {
    1: "adu-benchmark",
    2: "missing-middle-benchmark",
    3: "transit-benchmark",
    4: "parking-benchmark",
    5: "fees-benchmark",
}
HEADINGS = {
    1: "Accessory Dwelling Units (ADUs)",
    2: "Missing Middle/Gentle Density",
    3: "Transit-Oriented Density",
    4: "Parking Requirement Reduction",
    5: "Development Fee Reduction",
}


def load(name: str) -> RulesFile:
    return load_rules(RULES_DIR / f"{name}.yaml")


def values(name: str) -> dict[str, object]:
    return {rule.field: rule.value for rule in load(name).rules}


def test_all_five_benchmarks_validate() -> None:
    loaded = [load(name) for name in NAMES.values()]
    assert [rf.scenario_type for rf in loaded] == ["benchmark"] * 5


def test_all_five_benchmarks_are_runnable() -> None:
    assert all(is_runnable(load(name)) for name in NAMES.values())


def test_all_five_benchmarks_have_state_scope_with_jurisdiction_12() -> None:
    for name in NAMES.values():
        scope = load(name).scope
        assert (scope.applies_to, scope.jurisdictions) == ("state", ["12"])


def test_all_five_benchmark_fields_are_consumed_by_engine() -> None:
    assert all(unconsumed_fields(load(name)) == [] for name in NAMES.values())


def test_adu_benchmark_allows_at_least_600_sqft_with_zero_added_parking() -> None:
    adu = values("adu-benchmark")
    assert adu["adu_allowed_by_right"] is True
    assert adu["adu_min_size_sqft"] == 600
    assert adu["adu_parking_spaces"] == 0


def test_missing_middle_allows_up_to_6_units_and_3_stories() -> None:
    mm = values("missing-middle-benchmark")
    assert (mm["mm_max_units"], mm["mm_max_stories"]) == (6, 3)


def test_parking_benchmark_sets_minimum_to_zero() -> None:
    assert values("parking-benchmark") == {"parking_min_per_unit": 0}


def test_fee_benchmark_halves_a_50000_dollar_per_unit_reference() -> None:
    fees = values("fees-benchmark")
    assert (fees["fee_per_unit_usd"], fees["fee_multiplier"]) == (50000, 0.5)


def test_transit_distance_is_800_meters_and_labeled_an_assumption() -> None:
    rule = next(
        r for r in load("transit-benchmark").rules if r.field == "transit_distance_m"
    )
    assert (rule.value, rule.unit, rule.basis) == (800, "m", "assumption")


def test_only_transit_rules_are_labeled_assumptions() -> None:
    labeled = {
        name
        for name in NAMES.values()
        for rule in load(name).rules
        if rule.basis == "assumption"
    }
    assert labeled == {"transit-benchmark"}
    assert all(r.basis == "assumption" for r in load("transit-benchmark").rules)


def test_every_benchmark_rule_cites_the_handbook() -> None:
    for number, name in NAMES.items():
        expected = (
            "Housing Challenge handbook, Benchmark Policy Scenarios,"
            f" {number}. {HEADINGS[number]}"
        )
        rules = load(name).rules
        assert [r.citation.clause for r in rules] == [expected] * len(rules)


def test_every_benchmark_rule_quote_appears_verbatim_in_the_handbook_excerpt() -> None:
    handbook = HANDBOOK.read_text(encoding="utf-8")
    for name in NAMES.values():
        for rule in load(name).rules:
            assert rule.evidence_quote, f"{name} {rule.id} has no evidence_quote"
            assert rule.evidence_quote in handbook, f"{name} {rule.id}"


def test_benchmarks_are_version_1_0_1_with_changelog() -> None:
    # V14a (D-1.43): benchmark 4 added its developer parking block as 1.1.0.
    for name in NAMES.values():
        rf = load(name)
        want = ["1.0.0", "1.0.1"] + (["1.1.0"] if name == "parking-benchmark" else [])
        assert rf.version == want[-1]
        assert [entry.version for entry in rf.changelog] == want
