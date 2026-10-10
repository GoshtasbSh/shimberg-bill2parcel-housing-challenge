# These tests check scenario resolution: the baseline zoning lookup, the pro forma
# parameters and how approved rules change per-parcel field values on the bill side.
# Session 04 made them; each test checks one behavior of b2p.scenario.
from pathlib import Path

import numpy as np
import pyarrow as pa
import pytest
from b2p.assumptions import AssumptionSet, load_assumptions
from b2p.rules import RulesFile, load_rules
from b2p.scenario import (
    BASELINE_KEYS,
    PRO_FORMA_KEYS,
    ZONING_CLASSES,
    BaselineTable,
    load_baseline,
    pro_forma_params,
    resolve,
)

ROOT = Path(__file__).resolve().parents[2]
BASELINE = ROOT / "assumptions" / "baseline-zoning.yaml"
DEFAULT_SET = ROOT / "assumptions" / "fl-2026q3.yaml"
PROVISIONAL = "provisional default, user to review (S04)"


def parcels() -> pa.Table:
    """One synthetic parcel per zoning class, then one with no class."""
    classes: list[str | None] = [*ZONING_CLASSES, None]
    return pa.table(
        {
            "parcel_id": [f"P{i}" for i in range(len(classes))],
            "use_code": ["001"] * len(classes),
            "zoning_class": classes,
        }
    )


def adu_benchmark() -> RulesFile:
    return load_rules(ROOT / "rules" / "adu-benchmark.yaml")


def baseline() -> BaselineTable:
    return load_baseline(BASELINE)


def with_status(rf: RulesFile, status: str) -> RulesFile:
    rules = [r.model_copy(update={"status": status}) for r in rf.rules]
    return rf.model_copy(update={"rules": rules})


def row_of(cls: str) -> int:
    return ZONING_CLASSES.index(cls)


def test_adu_benchmark_allows_adu_by_right_only_on_single_family_parcels() -> None:
    r = resolve(adu_benchmark(), baseline(), parcels())
    by_right = r.bill["adu_allowed_by_right"]
    commercial, industrial = row_of("commercial"), row_of("industrial")
    assert by_right[row_of("single_family")]
    assert not by_right[commercial] and not by_right[industrial]
    assert r.causing_rules["adu_allowed_by_right"] == ["adu-allowed-by-right"]


def test_adu_benchmark_leaves_other_classes_at_their_baseline_value() -> None:
    r = resolve(adu_benchmark(), baseline(), parcels())
    others = np.array(
        [c != "single_family" for c in parcels()["zoning_class"].to_pylist()]
    )
    for name in ("adu_allowed_by_right", "adu_allowed"):
        assert np.array_equal(r.bill[name][others], r.today[name][others])


def test_unknown_fields_are_listed_as_not_consumed() -> None:
    rf = adu_benchmark()
    odd = rf.rules[0].model_copy(update={"id": "odd", "field": "garage_color"})
    r = resolve(
        rf.model_copy(update={"rules": [*rf.rules, odd]}), baseline(), parcels()
    )
    assert r.unknown_fields == ["garage_color"]
    assert "garage_color" not in r.bill


def test_baseline_values_come_from_the_lookup_table() -> None:
    table = baseline()
    r = resolve(None, table, parcels())
    ag = row_of("agricultural")
    row = table.rows["agricultural"]
    assert r.today["lot_coverage_max"][ag] == row.lot_coverage_max.value
    assert r.today["parking_min_per_unit"][ag] == row.parking_min_per_unit.value
    assert r.today["min_lot_per_unit_sqft"][ag] == row.min_lot_per_unit_sqft.value
    assert np.array_equal(
        r.bill["lot_coverage_max"], r.today["lot_coverage_max"], equal_nan=True
    )


def test_every_baseline_value_names_its_source_or_says_not_found() -> None:
    table = baseline()
    assert sorted(table.rows) == sorted(ZONING_CLASSES)
    for row in table.rows.values():
        for key in BASELINE_KEYS:
            item = getattr(row, key)
            if item.source.kind == "not_found":
                assert item.value is None and "NOT FOUND" in (item.source.note or "")
            else:
                assert item.source.url and item.source.quote and item.source.read_date


def test_pending_and_rejected_rules_are_not_applied() -> None:
    for status in ("pending", "rejected"):
        r = resolve(with_status(adu_benchmark(), status), baseline(), parcels())
        for name, today in r.today.items():
            assert np.array_equal(r.bill[name], today, equal_nan=True), name
        assert r.causing_rules == {}


def test_assumption_set_holds_every_pro_forma_key_with_a_source() -> None:
    s = load_assumptions(DEFAULT_SET)
    params = pro_forma_params(s)
    assert set(params) == set(PRO_FORMA_KEYS)
    by_key = {a.key: a for a in s.assumptions}
    for key in PRO_FORMA_KEYS:
        source = by_key[key].source
        assert source.kind in ("citation", "estimate", "layer")
        assert source.kind == "estimate" or (source.ref or "").strip()
    assert params["fee_per_unit_default_usd"] == 50000
    assert PROVISIONAL in (by_key["vacancy_rate"].note or "")


def test_missing_pro_forma_key_is_named_in_the_error() -> None:
    s = load_assumptions(DEFAULT_SET)
    kept = [a for a in s.assumptions if a.key not in ("vacancy_rate", "cap_rate")]
    short = AssumptionSet.model_validate(s.model_dump() | {"assumptions": kept})
    with pytest.raises(ValueError, match="cap_rate") as caught:
        pro_forma_params(short)
    assert "vacancy_rate" in str(caught.value)


def test_not_found_baseline_value_is_flagged_per_parcel() -> None:
    r = resolve(None, baseline(), parcels())
    other, sf = row_of("other"), row_of("single_family")
    assert r.today_not_found["lot_coverage_max"][other]
    assert np.isnan(r.today["lot_coverage_max"][other])
    assert not r.today_not_found["lot_coverage_max"][sf]


def test_parcel_without_a_zoning_class_is_not_found_for_every_baseline_field() -> None:
    r = resolve(None, baseline(), parcels())
    last = len(ZONING_CLASSES)
    assert all(r.today_not_found[f][last] for f in r.today_not_found)
    assert not r.today["adu_allowed_by_right"][last]


def test_rule_value_clears_the_not_found_flag_on_the_bill_side() -> None:
    rf = load_rules(ROOT / "rules" / "missing-middle-benchmark.yaml")
    stories = rf.rules[1].model_copy(
        update={
            "id": "cov",
            "field": "lot_coverage_max",
            "value": 0.6,
            "unit": "ratio",
            "narrowing": None,
        }
    )
    r = resolve(rf.model_copy(update={"rules": [stories]}), baseline(), parcels())
    other = row_of("other")
    assert r.bill["lot_coverage_max"][other] == 0.6
    assert not r.bill_not_found["lot_coverage_max"][other]
    assert r.today_not_found["lot_coverage_max"][other]


def test_residential_narrowing_covers_the_four_residential_classes() -> None:
    rf = load_rules(ROOT / "rules" / "transit-benchmark.yaml")
    r = resolve(rf, baseline(), parcels())
    hit = r.bill["transit_max_units"] == 6
    expected = [
        c in ("single_family", "two_family", "multifamily", "mixed")
        for c in [*ZONING_CLASSES, None]
    ]
    assert hit.tolist() == expected


def test_use_code_narrowing_restricts_the_rule_to_listed_codes() -> None:
    rf = adu_benchmark()
    narrowed = rf.rules[0].model_copy(
        update={
            "narrowing": rf.rules[0].narrowing.model_copy(  # type: ignore[union-attr]
                update={"use_codes": ["002"], "zoning_classes": []}
            )
        }
    )
    table = parcels().set_column(1, "use_code", pa.array(["002"] + ["001"] * 8))
    r = resolve(rf.model_copy(update={"rules": [narrowed]}), baseline(), table)
    assert r.bill["adu_allowed_by_right"].tolist()[:1] == [True]
    assert not r.bill["adu_allowed_by_right"][row_of("industrial")]


def test_user_override_replaces_one_baseline_value_and_marks_it_user_set() -> None:
    table = baseline().with_overrides({"single_family": {"lot_coverage_max": 0.4}})
    item = table.rows["single_family"].lot_coverage_max
    assert item.value == 0.4 and item.source.kind == "user"
    r = resolve(None, table, parcels())
    assert r.today["lot_coverage_max"][row_of("single_family")] == 0.4


def test_override_with_an_unknown_key_is_refused() -> None:
    with pytest.raises(ValueError, match="garage_color"):
        baseline().with_overrides({"single_family": {"garage_color": 1.0}})


def baseline_data() -> dict[str, object]:
    return baseline().model_dump(mode="json")


def with_row_value(key: str, item: dict[str, object]) -> dict[str, object]:
    data = baseline_data()
    rows = data["rows"]
    assert isinstance(rows, dict)
    rows["single_family"][key] = item
    return data


@pytest.mark.parametrize(
    "source",
    [
        {"kind": "citation", "url": None, "quote": "q", "read_date": "2026-10-10"},
        {"kind": "citation", "url": "https://x.example", "quote": "q"},
        {"kind": "not_found", "note": "missing"},
        {"kind": "user", "note": " "},
    ],
)
def test_baseline_value_without_a_complete_source_is_refused(
    source: dict[str, object],
) -> None:
    data = with_row_value("height_max_stories", {"value": None, "source": source})
    with pytest.raises(ValueError, match="source"):
        BaselineTable.model_validate(data)


def test_not_found_baseline_value_with_a_number_is_refused() -> None:
    source = {"kind": "not_found", "note": "NOT FOUND, unread"}
    data = with_row_value("height_max_stories", {"value": 3, "source": source})
    with pytest.raises(ValueError, match="null"):
        BaselineTable.model_validate(data)


@pytest.mark.parametrize(
    ("key", "value"),
    [("adu_allowed", 1.0), ("height_max_stories", True), ("height_max_stories", -1)],
)
def test_baseline_value_of_the_wrong_type_or_sign_is_refused(
    key: str, value: object
) -> None:
    rows = baseline_data()["rows"]
    assert isinstance(rows, dict)
    item = dict(rows["single_family"][key], value=value)
    with pytest.raises(ValueError, match=key):
        BaselineTable.model_validate(with_row_value(key, item))


def test_baseline_without_every_zoning_class_is_refused() -> None:
    data = baseline_data()
    rows = data["rows"]
    assert isinstance(rows, dict)
    del rows["other"]
    with pytest.raises(ValueError, match="other"):
        BaselineTable.model_validate(data)


def test_override_of_an_unknown_zoning_class_is_refused() -> None:
    with pytest.raises(ValueError, match="castle"):
        baseline().with_overrides({"castle": {"lot_coverage_max": 0.5}})


def test_pro_forma_key_with_a_list_value_is_refused() -> None:
    s = load_assumptions(DEFAULT_SET)
    items = [
        a.model_copy(update={"value": [1.0, 2.0]}) if a.key == "vacancy_rate" else a
        for a in s.assumptions
    ]
    with pytest.raises(ValueError, match="vacancy_rate"):
        pro_forma_params(s.model_copy(update={"assumptions": items}))


def test_lookup_table_rule_without_a_value_is_listed_not_applied() -> None:
    rf = adu_benchmark()
    lookup = rf.rules[1].model_copy(update={"id": "lk", "value": None})
    r = resolve(rf.model_copy(update={"rules": [lookup]}), baseline(), parcels())
    assert r.lookup_rules == ["lk"]
    assert "adu_min_size_sqft" not in r.causing_rules


def test_unknown_narrowing_class_matches_no_parcel_and_is_listed() -> None:
    rf = adu_benchmark()
    rule = rf.rules[0]
    odd = rule.model_copy(
        update={
            "narrowing": rule.narrowing.model_copy(  # type: ignore[union-attr]
                update={"zoning_classes": ["castle", "castle"]}
            )
        }
    )
    r = resolve(rf.model_copy(update={"rules": [odd]}), baseline(), parcels())
    assert r.unknown_classes == ["castle"]
    assert np.array_equal(
        r.bill["adu_allowed_by_right"], r.today["adu_allowed_by_right"]
    )


def test_adu_by_right_rule_also_allows_an_adu_where_today_forbids_it() -> None:
    table = baseline().with_overrides(
        {"single_family": {"adu_allowed": False, "adu_by_right": False}}
    )
    r = resolve(adu_benchmark(), table, parcels())
    sf = row_of("single_family")
    assert not r.today["adu_allowed"][sf] and r.bill["adu_allowed"][sf]
    assert r.causing_rules["adu_allowed"] == ["adu-allowed-by-right"]
