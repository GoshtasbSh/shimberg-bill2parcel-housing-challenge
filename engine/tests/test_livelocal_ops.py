# These tests check the Live Local engine side of B11a: the rule ops of D-1.26
# (set, at_least, at_most, reference over two vintages, scale_of_reference), the
# jurisdiction_kind and unincorporated scope, and the D-1.27 parking cut. Session V19
# (WP1) made them; every number here is a synthetic fixture, never a real value.
from typing import Any

import numpy as np
import pyarrow as pa
import pytest
from b2p.reftables import RefRow, RefTable
from b2p.rules import Rule
from b2p.scenario import ZONING_CLASSES, resolve
from class_baseline import class_baseline
from pydantic import ValidationError

MF = ZONING_CLASSES.index("multifamily")
MIXED = ZONING_CLASSES.index("mixed")


def rule(**kw: Any) -> Rule:
    base: dict[str, Any] = {
        "id": "t1",
        "kind": "parameter",
        "field": "height_max_stories",
        "value": 3,
        "unit": "stories",
        "citation": {"clause": "166.04151(7)(d)1."},
        "confidence": 1.0,
        "status": "approved",
    }
    base.update(kw)
    return Rule.model_validate(base)


def rules_file(*rules: Rule) -> Any:
    from b2p.rules import RulesFile

    return RulesFile.model_validate(
        {
            "id": "t",
            "title": "t",
            "version": "0.0.1",
            "changelog": [{"version": "0.0.1", "date": "2026-11-15", "note": "t"}],
            "source": {"kind": "synthetic", "status": "synthetic"},
            "scope": {"applies_to": "state", "jurisdictions": ["12"]},
            "scenario_type": "bill",
            "baseline": "local_zoning",
            "rules": [r.model_dump() for r in rules],
        }
    )


def parcels(
    classes: list[str], places: list[str | None], **cols: list[Any]
) -> pa.Table:
    n = len(classes)
    data: dict[str, Any] = {
        "parcel_id": [f"P{i}" for i in range(n)],
        "use_code": ["001"] * n,
        "zoning_class": classes,
        "co_no": [11] * n,
        "place_geoid": pa.array(places, pa.string()),
    }
    data.update(cols)
    return pa.table(data)


# multifamily has 3.0 stories today, mixed 6.0 (class_baseline fixture values)
P4 = parcels(
    ["multifamily", "mixed", "multifamily", "mixed"], ["", "", "1225175", "1225175"]
)


def test_old_rules_default_to_op_set_and_no_scope() -> None:
    r = rule()
    assert (r.op, r.reference, r.jurisdiction_kind, r.unincorporated) == (
        "set",
        None,
        None,
        False,
    )


@pytest.mark.parametrize(
    "kw",
    [
        {"op": "reference"},
        {"op": "scale_of_reference", "reference": "x", "value": None},
        {"op": "at_least", "value": "three"},
        {"reference": "x"},
        {"unincorporated": True},
        {"unincorporated": True, "jurisdiction_kind": "municipality"},
        {"distance_column": "walk_dist_m"},
        {"field": "parking_cut_transit_m", "value": 402.336, "unit": "m"},
    ],
)
def test_inconsistent_op_fields_are_refused(kw: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        rule(**kw)


def test_set_writes_the_value_as_before() -> None:
    r = resolve(rules_file(rule()), class_baseline(), P4)
    assert r.bill["height_max_stories"].tolist() == [3.0, 3.0, 3.0, 3.0]


def test_at_least_raises_a_lower_cap_and_keeps_a_higher_one() -> None:
    # D-1.27: the 3-story floor never lowers a 6-story district (floors-as-caps fix)
    r = resolve(rules_file(rule(op="at_least", value=4)), class_baseline(), P4)
    assert r.bill["height_max_stories"].tolist() == [4.0, 6.0, 4.0, 6.0]
    assert r.causing_rules["height_max_stories"] == ["t1"]


def test_at_least_keeps_no_limit_and_fills_not_found() -> None:
    p = parcels(["single_family", "commercial"], ["", ""])
    rf = rules_file(
        rule(op="at_least", value=4),
        rule(id="t2", field="max_units_by_right", value=5, unit="units", op="at_least"),
    )
    r = resolve(rf, class_baseline(), p)
    # commercial height is NOT FOUND today: the statutory floor is the known value
    assert r.bill["height_max_stories"].tolist() == [4.0, 4.0]
    assert not r.bill_not_found["height_max_stories"][1]
    assert r.today_not_found["height_max_stories"][1]
    # commercial max units has no limit today (None): no limit stays no limit
    got = r.bill["max_units_by_right"]
    assert got[0] == 5.0 and np.isnan(got[1])


def test_at_most_lowers_only_higher_values() -> None:
    r = resolve(rules_file(rule(op="at_most", value=4)), class_baseline(), P4)
    assert r.bill["height_max_stories"].tolist() == [3.0, 4.0, 3.0, 4.0]


def test_municipality_rule_skips_unincorporated_parcels() -> None:
    rf = rules_file(rule(op="at_least", value=8, jurisdiction_kind="municipality"))
    r = resolve(rf, class_baseline(), P4)
    assert r.bill["height_max_stories"].tolist() == [3.0, 6.0, 8.0, 8.0]


def test_unincorporated_county_rule_skips_municipal_parcels() -> None:
    rf = rules_file(
        rule(op="at_least", value=8, jurisdiction_kind="county", unincorporated=True)
    )
    r = resolve(rf, class_baseline(), P4)
    assert r.bill["height_max_stories"].tolist() == [8.0, 8.0, 3.0, 6.0]


def test_kind_rule_skips_parcels_with_no_point() -> None:
    p = parcels(["multifamily"], [None])
    rf = rules_file(rule(op="at_least", value=8, jurisdiction_kind="municipality"))
    rf2 = rules_file(rule(op="at_least", value=8, jurisdiction_kind="county"))
    for f in (rf, rf2):
        assert resolve(f, class_baseline(), p).bill["height_max_stories"][0] == 3.0


def density_table(
    current: dict[str, float | None], v2023: dict[str, float | None]
) -> RefTable:
    rows = tuple(
        RefRow(jurisdiction=j, value=current[j], value_2023_07_01=v2023.get(j))
        for j in current
    )
    return RefTable(
        id="dens", unit="du per acre", field="max_density_du_per_acre", rows=rows
    )


def ref_rule(**kw: Any) -> Rule:
    base = {
        "kind": "principle",
        "field": "max_density_du_per_acre",
        "value": None,
        "unit": "du per acre",
        "op": "reference",
        "reference": "dens",
        "citation": {"clause": "125.01055(7)(b)"},
    }
    base.update(kw)
    return rule(**base)


def test_reference_takes_the_higher_of_two_vintages() -> None:
    # D-1.26 DM4: the 2023 value wins when it is higher, the current value otherwise
    t = density_table(
        {"12001": 24.0, "1225175": 100.0}, {"12001": 30.0, "1225175": 80.0}
    )
    r = resolve(rules_file(ref_rule()), class_baseline(), P4, references={"dens": t})
    got = r.bill["max_density_du_per_acre"]
    # today: 43560 / 2178 = 20 (multifamily), 43560 / 435.6 = 100 (mixed)
    assert got.tolist() == [30.0, 100.0, 100.0, 100.0]
    assert r.reference_flags == {}


def test_reference_without_a_2023_value_uses_current_and_flags_it() -> None:
    t = density_table({"12001": 24.0, "1225175": 120.0}, {"12001": None})
    r = resolve(rules_file(ref_rule()), class_baseline(), P4, references={"dens": t})
    assert r.bill["max_density_du_per_acre"].tolist() == [24.0, 100.0, 120.0, 120.0]
    assert r.reference_flags["t1"] == [
        "12001: 2023 local maximum NOT FOUND",
        "1225175: 2023 local maximum NOT FOUND",
    ]


def test_reference_row_missing_leaves_today_and_flags_not_found() -> None:
    t = density_table({"12001": 24.0}, {"12001": 24.0})
    r = resolve(rules_file(ref_rule()), class_baseline(), P4, references={"dens": t})
    assert r.bill["max_density_du_per_acre"].tolist() == [24.0, 100.0, 20.0, 100.0]
    assert r.reference_flags["t1"] == ["1225175: local maximum NOT FOUND"]


def test_reference_value_is_a_floor_whichever_is_higher() -> None:
    t = density_table({"12001": 2.0, "1225175": 2.0}, {"12001": 2.0, "1225175": 2.0})
    rr = ref_rule(field="height_max_stories", value=5, unit="stories")
    r = resolve(rules_file(rr), class_baseline(), P4, references={"dens": t})
    assert r.bill["height_max_stories"].tolist() == [5.0, 6.0, 5.0, 6.0]


def test_scale_of_reference_floors_at_the_multiple() -> None:
    t = density_table({"12001": 0.4, "1225175": 0.6}, {"12001": 0.2, "1225175": 0.6})
    rr = ref_rule(
        field="lot_coverage_max", value=1.5, unit="ratio", op="scale_of_reference"
    )
    r = resolve(rules_file(rr), class_baseline(), P4, references={"dens": t})
    got = r.bill["lot_coverage_max"]
    # today multifamily 0.5, mixed NOT FOUND
    np.testing.assert_allclose(got, [0.6, 0.6, 0.9, 0.9])


def test_reference_rule_without_its_table_is_listed_not_applied() -> None:
    r = resolve(rules_file(ref_rule()), class_baseline(), P4)
    assert r.lookup_rules == ["t1"]
    assert r.bill["max_density_du_per_acre"] is r.today["max_density_du_per_acre"]


def parking_rules(*extra: Rule) -> Any:
    share = rule(
        id="cut",
        field="parking_reduction_share",
        value=0.15,
        unit="ratio",
        citation={"clause": "166.04151(7)(f)1."},
    )
    return rules_file(share, *extra)


def stop_rule(**kw: Any) -> Rule:
    base = {
        "id": "stop",
        "field": "parking_cut_transit_m",
        "value": 402.336,
        "unit": "m",
        "distance_column": "walk_dist_m",
        "citation": {"clause": "166.04151(7)(f)1.a."},
    }
    base.update(kw)
    return rule(**base)


PK = parcels(
    ["commercial", "commercial", "commercial", "commercial"],
    ["", "", "", ""],
    walk_dist_m=[100.0, 500.0, None, 900.0],
    hub_dist_m=[None, 700.0, None, 900.0],
)


def test_parking_cut_is_exactly_15_percent_within_the_stop_distance() -> None:
    r = resolve(parking_rules(stop_rule()), class_baseline(), PK)
    # commercial needs 1.5 spaces per unit today
    np.testing.assert_allclose(r.bill["parking_min_per_unit"], [1.275, 1.5, 1.5, 1.5])
    assert r.causing_rules["parking_min_per_unit"] == ["cut", "stop"]


def test_parking_cut_any_condition_qualifies() -> None:
    hub = stop_rule(id="hub", value=804.672, distance_column="hub_dist_m")
    r = resolve(parking_rules(stop_rule(), hub), class_baseline(), PK)
    np.testing.assert_allclose(r.bill["parking_min_per_unit"], [1.275, 1.275, 1.5, 1.5])


def test_parking_condition_without_the_share_rule_cuts_nothing() -> None:
    r = resolve(rules_file(stop_rule()), class_baseline(), PK)
    assert r.bill["parking_min_per_unit"] is r.today["parking_min_per_unit"]


def test_available_parking_rule_reads_its_column_and_flags_when_missing() -> None:
    avail = rule(
        id="avail",
        field="parking_reduction_available_parking_distance_ft",
        value=600,
        unit="ft",
        citation={"clause": "166.04151(7)(f)1.c."},
    )
    r = resolve(parking_rules(avail), class_baseline(), PK)
    assert r.bill["parking_min_per_unit"].tolist() == [1.5] * 4
    assert r.missing_columns == {"avail": "available_parking_dist_m"}
    p = PK.append_column(
        "available_parking_dist_m", pa.array([None, 150.0, 190.0, 0.0])
    )
    r = resolve(parking_rules(avail), class_baseline(), p)
    # 600 ft = 182.88 m exactly (international foot)
    np.testing.assert_allclose(r.bill["parking_min_per_unit"], [1.5, 1.275, 1.5, 1.275])


def tod_rules(*which: str) -> Any:
    out = []
    if "elim" in which:
        out.append(
            rule(
                id="elim",
                kind="scope",
                field="parking_eliminated_tod_mixed_use",
                value=True,
                unit="none",
                citation={"clause": "166.04151(7)(f)2."},
            )
        )
    if "mixed" in which:
        out.append(
            rule(
                id="mixed",
                kind="scope",
                field="tod_requires_mixed_use",
                value=True,
                unit="none",
                citation={"clause": "166.04151(7)(h)"},
            )
        )
    return rules_file(*out)


def test_tod_elimination_needs_both_rules_and_the_area_column() -> None:
    p = PK.append_column("in_tod_area", pa.array([True, False, None, True]))
    full = resolve(tod_rules("elim", "mixed"), class_baseline(), p)
    assert full.bill["parking_min_per_unit"].tolist() == [0.0, 1.5, 1.5, 0.0]
    for half in ("elim", "mixed"):
        r = resolve(tod_rules(half), class_baseline(), p)
        assert r.bill["parking_min_per_unit"].tolist() == [1.5] * 4
    r = resolve(tod_rules("elim", "mixed"), class_baseline(), PK)
    # V26-sobol (lead decision B, D-1.27): every rule the column blocks is named
    assert r.missing_columns == {"elim": "in_tod_area", "mixed": "in_tod_area"}


def test_tod_elimination_beats_the_15_percent_cut() -> None:
    p = PK.append_column("in_tod_area", pa.array([True, False, False, False]))
    rf = rules_file(
        *parking_rules(stop_rule()).rules, *tod_rules("elim", "mixed").rules
    )
    r = resolve(rf, class_baseline(), p)
    assert r.bill["parking_min_per_unit"].tolist() == [0.0, 1.5, 1.5, 1.5]


def test_parking_rules_respect_jurisdiction_kind() -> None:
    p = parcels(["commercial", "commercial"], ["", "1225175"], walk_dist_m=[10.0, 10.0])
    rf = parking_rules(stop_rule(jurisdiction_kind="municipality"))
    r = resolve(rf, class_baseline(), p)
    np.testing.assert_allclose(r.bill["parking_min_per_unit"], [1.5, 1.275])


def test_non_live_local_outputs_equal_the_base_commit_byte_for_byte() -> None:
    # The fixture holds the hashes v19_golden.outputs computes (resolve sides,
    # causing and lookup rules, every pro forma array of each option, five benchmark
    # files; checker LOW L2). V19 pinned them on cd27610; V11d regenerated them at
    # its head, after tools/v11d_golden_proof.py showed the V11d engine on the
    # pre-V11d baseline still gives the cd27610 hashes.
    import json
    from pathlib import Path

    from v19_golden import outputs

    root = Path(__file__).resolve().parents[2]
    # V11d regenerated the fixture at its own head (the real baseline now cites
    # per-lot caps): its "_meta" names the base sha and the command. The pre-V11d
    # fixture base-cd27610-outputs.json stays for tools/v11d_golden_proof.py.
    stored = root / "engine" / "tests" / "fixtures" / "v19" / "base-v11d-outputs.json"
    want = json.loads(stored.read_text())
    meta = want.pop("_meta")
    assert meta["base"] and meta["command"]
    got = json.loads(json.dumps(outputs(root), sort_keys=True))
    assert sorted(got) == sorted(want)
    bad = [k for k in want if got[k] != want[k]]
    assert bad == []


def test_benchmark_files_raise_no_v19_flags() -> None:
    from pathlib import Path

    from b2p.rules import load_rules

    root = Path(__file__).resolve().parents[2]
    for name in (
        "adu-benchmark",
        "missing-middle-benchmark",
        "parking-benchmark",
        "transit-benchmark",
        "fees-benchmark",
    ):
        rf = load_rules(root / "rules" / f"{name}.yaml")
        approved = [r.model_copy(update={"status": "approved"}) for r in rf.rules]
        a = resolve(rf.model_copy(update={"rules": approved}), class_baseline(), P4)
        assert a.reference_flags == {} and a.missing_columns == {}
        assert a.rule_conflicts == {}


def test_a_second_share_rule_is_flagged_never_silent() -> None:
    second = rule(
        id="cut2",
        field="parking_reduction_share",
        value=0.2,
        unit="ratio",
        citation={"clause": "166.04151(7)(f)1."},
    )
    r = resolve(parking_rules(stop_rule(), second), class_baseline(), PK)
    np.testing.assert_allclose(r.bill["parking_min_per_unit"], [1.275, 1.5, 1.5, 1.5])
    assert r.rule_conflicts == {
        "parking_reduction_share": [
            "share rule cut2 overlaps cut on 4 parcels; cut applies there"
        ]
    }


@pytest.mark.parametrize("order", [(0, 1), (1, 0)])
def test_crossing_bounds_on_one_field_are_a_named_conflict(
    order: tuple[int, int],
) -> None:
    rules = [
        rule(id="lo", op="at_least", value=8),
        rule(id="hi", op="at_most", value=4),
    ]
    r = resolve(rules_file(*(rules[i] for i in order)), class_baseline(), P4)
    assert r.rule_conflicts == {
        "height_max_stories": [
            "at_least lo (8) above at_most hi (4) on 4 parcels; the later rule wins"
        ]
    }


def test_bounds_that_do_not_cross_raise_no_conflict() -> None:
    rf = rules_file(
        rule(id="lo", op="at_least", value=3), rule(id="hi", op="at_most", value=8)
    )
    assert resolve(rf, class_baseline(), P4).rule_conflicts == {}


def test_distance_limits_are_inclusive_at_the_exact_boundary() -> None:
    # 600 ft = 182.88 m and 1/4 mi = 402.336 m exactly (international foot); <= holds
    avail = rule(
        id="avail",
        field="parking_reduction_available_parking_distance_ft",
        value=600,
        unit="ft",
        citation={"clause": "166.04151(7)(f)1.c."},
    )
    p = parcels(
        ["commercial"] * 4,
        [""] * 4,
        available_parking_dist_m=[182.88, 182.8801, 182.87, 183.0],
        walk_dist_m=[402.336, 402.3361, None, 1e9],
    )
    r = resolve(parking_rules(avail), class_baseline(), p)
    np.testing.assert_allclose(r.bill["parking_min_per_unit"], [1.275, 1.5, 1.275, 1.5])
    r = resolve(parking_rules(stop_rule()), class_baseline(), p)
    np.testing.assert_allclose(r.bill["parking_min_per_unit"], [1.275, 1.5, 1.5, 1.5])


def test_the_alachua_density_table_loads_with_its_2023_vintage_not_found() -> None:
    from pathlib import Path

    from b2p.reftables import NOT_FOUND_2023, load_reftable

    root = Path(__file__).resolve().parents[2]
    t = load_reftable(root / "rules" / "livelocal-max-density.yaml")
    assert len(t.rows) == 10 and t.field == "max_density_du_per_acre"
    assert t.lookup()["12001"] == (24.0, NOT_FOUND_2023)


def test_a_reference_table_refuses_unverified_and_twice_listed_rows(
    tmp_path: Any,
) -> None:
    from b2p.reftables import load_reftable

    head = "id: t\nunit: du per acre\nfield: d\nrows:\n"
    row = "- {jurisdiction: '12001', d: 4, verified: %s}\n"
    for body in (row % "false", row % "true" + row % "true"):
        path = tmp_path / "t.yaml"
        path.write_text(head + body)
        with pytest.raises(ValueError):
            load_reftable(path)


def test_references_for_loads_only_tables_of_applied_reference_rules(
    tmp_path: Any,
) -> None:
    from b2p.reftables import references_for

    (tmp_path / "dens.yaml").write_text(
        "id: dens\nunit: du per acre\nfield: d\n"
        "rows:\n- {jurisdiction: '12001', d: 4}\n"
    )
    applied = rules_file(ref_rule(), ref_rule(id="t2", reference="gone"))
    assert set(references_for(applied, tmp_path)) == {"dens"}
    pending = rules_file(ref_rule(status="pending"))
    assert references_for(pending, tmp_path) == {}
    assert references_for(None, tmp_path) == {}


def test_the_run_builds_a_set_aside_only_for_a_share() -> None:
    from b2p.pipeline import set_aside_of

    fips = np.array(["12001", "12003"], dtype=object)
    assert set_aside_of({"affordability_share": np.full(2, np.nan)}, fips) is None
    assert set_aside_of({}, fips) is None
    sa = set_aside_of({"affordability_share": np.array([0.4, np.nan])}, fips)
    assert sa is not None and sa.cap[0, 2] == 2676 and np.isnan(sa.cap[1]).all()


def test_a_reference_rule_without_a_value_is_runnable() -> None:
    from b2p.rules import value_problems

    assert value_problems(ref_rule()) == []
    assert value_problems(rule(value=None)) == [
        "rule t1 has no value for height_max_stories"
    ]


def test_all_conditions_needs_every_condition_rule() -> None:
    # 2024 (7)(f)2.a. and b. (ch. 2024-188; county text "; and"): hub and parking
    share = rule(
        id="cut",
        field="parking_reduction_share",
        value=0.2,
        unit="ratio",
        conditions="all",
        citation={"clause": "125.01055(7)(f)2."},
    )
    hub = stop_rule(id="hub", value=804.672, distance_column="hub_dist_m")
    avail = rule(
        id="avail",
        field="parking_reduction_available_parking_distance_ft",
        value=600,
        unit="ft",
        citation={"clause": "125.01055(7)(f)2.b."},
    )
    p = PK.append_column("available_parking_dist_m", pa.array([0.0, 0.0, 0.0, None]))
    r = resolve(rules_file(share, hub, avail), class_baseline(), p)
    # hub_dist_m = [None, 700, None, 900]: only parcel 1 has both
    np.testing.assert_allclose(r.bill["parking_min_per_unit"], [1.5, 1.2, 1.5, 1.5])
    # a missing condition column under "all" cuts nothing
    r = resolve(rules_file(share, hub, avail), class_baseline(), PK)
    assert r.bill["parking_min_per_unit"].tolist() == [1.5] * 4
    assert r.missing_columns == {"avail": "available_parking_dist_m"}


def test_conditions_goes_with_the_share_rule_only() -> None:
    with pytest.raises(ValidationError):
        rule(conditions="all")


def test_reference_as_of_2023_reads_the_2023_vintage_and_flags_its_absence() -> None:
    # pre-2025 law ("highest currently allowed" at the time of a 2023-2024 project)
    t = density_table({"12001": 24.0, "1225175": 120.0}, {"12001": 30.0})
    rr = ref_rule(reference_vintage="as_of_2023_07_01")
    r = resolve(rules_file(rr), class_baseline(), P4, references={"dens": t})
    # 12001: 30 (2023 value, though lower than nothing else); 1225175: 2023 NOT
    # FOUND, current 120 used and flagged
    assert r.bill["max_density_du_per_acre"].tolist() == [30.0, 100.0, 120.0, 120.0]
    assert r.reference_flags["t1"] == ["1225175: 2023 local maximum NOT FOUND"]
    t2 = density_table({"12001": 40.0}, {"12001": 30.0})
    r = resolve(rules_file(rr), class_baseline(), P4, references={"dens": t2})
    assert r.bill["max_density_du_per_acre"][0] == 30.0  # not the later 40


def test_city_and_county_twin_parking_rules_each_cover_their_own_land() -> None:
    # disjoint twins: no conflict, each share rule and its conditions on its land
    p = parcels(
        ["commercial"] * 4,
        ["", "1225175", "", "1225175"],
        walk_dist_m=[10.0, 10.0, 900.0, 900.0],
        in_tod_area=[False, False, True, True],
    )
    city, county = (
        {"jurisdiction_kind": "municipality"},
        {"jurisdiction_kind": "county", "unincorporated": True},
    )
    rs = []
    for kw, sfx in ((city, "m"), (county, "c")):
        rs += [
            rule(
                id=f"cut{sfx}",
                field="parking_reduction_share",
                value=0.15,
                unit="ratio",
                citation={"clause": "x"},
                **kw,
            ),
            stop_rule(id=f"stop{sfx}", **kw),
            rule(
                id=f"elim{sfx}",
                kind="scope",
                field="parking_eliminated_tod_mixed_use",
                value=True,
                unit="none",
                citation={"clause": "x"},
                **kw,
            ),
            rule(
                id=f"mix{sfx}",
                kind="scope",
                field="tod_requires_mixed_use",
                value=True,
                unit="none",
                citation={"clause": "x"},
                **kw,
            ),
        ]
    r = resolve(rules_file(*rs), class_baseline(), p)
    np.testing.assert_allclose(r.bill["parking_min_per_unit"], [1.275, 1.275, 0.0, 0.0])
    assert r.rule_conflicts == {}


def test_all_conditions_read_only_the_conditions_on_the_parcels_land() -> None:
    p = parcels(
        ["commercial"] * 2,
        ["", "1225175"],
        hub_dist_m=[10.0, 10.0],
        available_parking_dist_m=[0.0, 0.0],
    )
    rs = []
    for kind, sfx in (("municipality", "m"), ("county", "c")):
        kw: dict[str, Any] = {"jurisdiction_kind": kind}
        if kind == "county":
            kw["unincorporated"] = True
        rs += [
            rule(
                id=f"cut{sfx}",
                field="parking_reduction_share",
                value=0.2,
                unit="ratio",
                conditions="all",
                citation={"clause": "x"},
                **kw,
            ),
            stop_rule(
                id=f"hub{sfx}", value=804.672, distance_column="hub_dist_m", **kw
            ),
            rule(
                id=f"av{sfx}",
                field="parking_reduction_available_parking_distance_ft",
                value=600,
                unit="ft",
                citation={"clause": "x"},
                **kw,
            ),
        ]
    r = resolve(rules_file(*rs), class_baseline(), p)
    np.testing.assert_allclose(r.bill["parking_min_per_unit"], [1.2, 1.2])


def test_the_unbuilt_parcel_columns_are_not_in_the_parcel_schema() -> None:
    # rule_data_gaps reports these as data NOT FOUND; when a session builds one,
    # this test fails and the set must shrink
    from b2p import parcels
    from b2p.scenario import UNBUILT_COLUMNS

    built = set(parcels._TYPES)
    assert UNBUILT_COLUMNS and not (UNBUILT_COLUMNS & built)
    from typing import get_args

    from b2p.rules import Rule

    # V27a (V19 LOW): the old last line asserted only that the annotation existed
    cols = Rule.model_fields["distance_column"].annotation
    literal = next(a for a in get_args(cols) if a is not type(None))
    allowed = set(get_args(literal))
    assert allowed == {
        "walk_dist_m",
        "hub_dist_m",
        "hub_listed_dist_m",
        "tod_major_dist_m",
    }
    assert allowed <= built
