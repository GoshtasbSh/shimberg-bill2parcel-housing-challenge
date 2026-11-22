# These tests check the switch not_found_as_missing_input: a baseline zoning value that
# is NOT FOUND, with no rule giving a value, makes the option a missing input instead
# of a permissive fallback. Session 04 follow-up made them; parcels are synthetic.
import hashlib
import json
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import pyarrow as pa
import pytest
from b2p.assumptions import AssumptionSet, load_assumptions
from b2p.eligibility import (
    OPTIONS,
    EligibilitySettings,
    apply_scope,
    eligibility,
    in_scope,
    settings_for,
)
from b2p.pipeline import _missing_column
from b2p.rules import Rule, RulesFile, load_rules
from b2p.scenario import ZONING_CLASSES, pro_forma_params, resolve
from test_eligibility import DEFAULT_SET, baseline, missing_middle, parcels

ROOT = Path(__file__).resolve().parents[2]
SNAPSHOT = (
    ROOT / "engine" / "tests" / "fixtures" / "eligibility-not-found-fallbacks.json"
)
SWITCH = "not_found_as_missing_input"


def params() -> dict[str, float]:
    return pro_forma_params(load_assumptions(DEFAULT_SET))


def switched(on: bool, rf: RulesFile | None = None) -> EligibilitySettings:
    """The default settings of a side with the switch set (rf None is today)."""
    made = settings_for(rf, params())
    return replace(made, not_found_as_missing_input=on)


def with_coverage_rule(rf: RulesFile, value: float, cls: str) -> RulesFile:
    rule = Rule.model_validate(
        rf.rules[0].model_dump()
        | {
            "id": "cov",
            "field": "lot_coverage_max",
            "value": value,
            "unit": "share of lot area",
            "narrowing": {"use_codes": [], "zoning_classes": [cls]},
            "status": "approved",
        }
    )
    return rf.model_copy(update={"rules": [*rf.rules, rule]})


def snapshot_table() -> pa.Table:
    """Every zoning class (plus unknown and NULL) by use code, house and lot size."""
    rows: list[dict[str, Any]] = []
    for cls in (*ZONING_CLASSES, "planet", None):
        for code in ("000", "001", "002", "008", "100"):
            for living in (1480, None):
                for lot in (9600.0, None):
                    rows.append(
                        {
                            "zoning_class": cls,
                            "use_code": code,
                            "living_area": living,
                            "lot_sqft": lot,
                        }
                    )
    rows.append({"rent_2br": None, "transit_dist_m": None})
    return parcels(*rows)


def snapshot(
    make: Callable[[RulesFile | None], EligibilitySettings],
    options: tuple[str, ...] | None = None,
) -> str:
    """Status, reason and missing list of every option (or these) and side, as
    canonical JSON."""
    table = snapshot_table()
    base = baseline()
    out: dict[str, Any] = {}
    sides: list[tuple[str, RulesFile | None]] = [
        ("today", None),
        ("missing-middle", missing_middle()),
        ("transit", load_rules(ROOT / "rules" / "transit-benchmark.yaml")),
    ]
    for name, rf in sides:
        resolved = resolve(rf, base, table)
        side = "today" if rf is None else "bill"
        if rf is not None:
            resolved = apply_scope(resolved, in_scope(rf, table))
        result = eligibility(resolved, table, side, make(rf))  # type: ignore[arg-type]
        out[name] = {
            o: {
                "status": [str(s) for s in result[o].status],
                "reason": [str(r) for r in result[o].reason],
                "missing": [list(m) for m in result[o].missing],
                "bits": [int(b) for b in result[o].missing_bits],
            }
            for o in (OPTIONS if options is None else options)
        }
    return json.dumps(out, sort_keys=True, separators=(",", ":")) + "\n"


def test_not_found_baseline_value_makes_the_option_a_missing_input() -> None:
    # Mixed (U9) lot coverage is NOT FOUND; every other value it needs is found.
    table = parcels({"zoning_class": "mixed"})
    result = eligibility(
        resolve(None, baseline(), table), table, "today", switched(True)
    )
    for option in OPTIONS[1:]:
        if option == "single_family_detached":  # V11e WP2b: vacant land (000) only
            continue
        assert result[option].status[0] == "missing_inputs", option
        assert not result[option].eligible[0], option
    assert result["keep"].status[0] == "eligible"


def test_not_found_allowance_is_a_missing_input_not_a_refusal() -> None:
    # Class other (PD) has max units NOT FOUND.
    table = parcels({"zoning_class": "other"})
    result = eligibility(
        resolve(None, baseline(), table), table, "today", switched(True)
    )
    # V12 (D-1.40): ADUs with no ordinance found run as the first arm (not allowed),
    # not as NOT FOUND.
    assert result["adu"].status[0] == "not_allowed"
    assert result["duplex"].status[0] == "missing_inputs"
    assert (
        "baseline max_units_by_right NOT FOUND (other)" in result["duplex"].missing[0]
    )


def test_a_rule_value_overrides_a_not_found_baseline_value() -> None:
    table = parcels({"zoning_class": "mixed"})
    rf = with_coverage_rule(missing_middle(), 0.6, "mixed")
    resolved = apply_scope(resolve(rf, baseline(), table), in_scope(rf, table))
    bill = eligibility(resolved, table, "bill", switched(True, rf))
    today = eligibility(resolved, table, "today", switched(True))
    assert bill["adu"].status[0] == "eligible"
    assert bill["duplex"].status[0] == "eligible"
    assert today["adu"].status[0] == "missing_inputs"


def test_a_rule_on_a_sibling_field_overrides_a_not_found_story_limit() -> None:
    # Commercial (CI) stories are NOT FOUND; a transit story rule gives the option one.
    table = parcels({"zoning_class": "commercial", "use_code": "000"})
    rf = load_rules(ROOT / "rules" / "transit-benchmark.yaml")
    stories = next(r for r in rf.rules if r.field == "transit_max_stories")
    rule = stories.model_copy(update={"narrowing": None})
    rf = rf.model_copy(
        update={"rules": [rule if r.id == stories.id else r for r in rf.rules]}
    )
    resolved = apply_scope(resolve(rf, baseline(), table), in_scope(rf, table))
    bill = eligibility(resolved, table, "bill", switched(True, rf))
    today = eligibility(resolved, table, "today", switched(True))
    names = "baseline height_max_stories NOT FOUND (commercial)"
    assert names not in bill["transit_multifamily"].missing[0]
    assert names in today["small_apartments"].missing[0]


def test_missing_input_entry_names_the_not_found_key_and_class() -> None:
    table = parcels(
        {"zoning_class": "mixed"}, {"zoning_class": "mixed", "lot_sqft": None}
    )
    result = eligibility(
        resolve(None, baseline(), table), table, "today", switched(True)
    )
    adu = result["adu"]
    assert adu.missing[0] == ("baseline lot_coverage_max NOT FOUND (mixed)",)
    assert "baseline lot_coverage_max NOT FOUND (mixed)" in adu.reason[0]
    assert adu.missing[1] == ("lot_sqft", "baseline lot_coverage_max NOT FOUND (mixed)")


def test_switch_off_restores_the_permissive_fallbacks_byte_for_byte() -> None:
    # The fixture was written by the engine before the switch (S04 HEAD d8c6f32).
    # The fixture holds the S04 options; options added later (V13: townhouse) are
    # checked by their own tests.
    s04 = tuple(json.loads(SNAPSHOT.read_text(encoding="utf-8"))["today"])
    made = snapshot(lambda rf: switched(False, rf), s04)
    assert (
        hashlib.sha256(made.encode()).hexdigest()
        == hashlib.sha256(v12_snapshot().encode()).hexdigest()
    )


def v12_snapshot() -> str:
    """The S04 bytes with the one V12 change (D-1.40): ADUs of a class without an
    ordinance row are `unknown` and run as the first arm (not allowed), so their
    reason is no longer "NOT FOUND"; status, missing and bits are unchanged."""
    data = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    was = "ADU allowed is NOT FOUND for zoning class other"
    for side, options in data.items():
        when = "today" if side == "today" else "under the bill"
        now = f"ADUs are not allowed in zoning class other {when}"
        options["adu"]["reason"] = [
            now if r == was else r for r in options["adu"]["reason"]
        ]
    return json.dumps(data, sort_keys=True, separators=(",", ":")) + "\n"


def test_switch_on_changes_only_options_that_need_a_not_found_value() -> None:
    off = json.loads(snapshot(lambda rf: switched(False, rf)))
    on = json.loads(snapshot(lambda rf: switched(True, rf)))
    for side in off:
        for option in OPTIONS:
            for before, after, miss in zip(
                off[side][option]["status"],
                on[side][option]["status"],
                on[side][option]["missing"],
                strict=True,
            ):
                if before != after:
                    assert after == "missing_inputs", (side, option)
                    assert any("NOT FOUND" in m for m in miss), (side, option)


def without(key: str) -> AssumptionSet:
    s = load_assumptions(DEFAULT_SET)
    return s.model_copy(
        update={"assumptions": [a for a in s.assumptions if a.key != key]}
    )


def test_engine_fails_loudly_when_the_switch_key_is_missing() -> None:
    with pytest.raises(ValueError, match=SWITCH):
        EligibilitySettings.from_assumptions(without(SWITCH))


def test_the_default_set_turns_the_switch_on() -> None:
    assert EligibilitySettings.from_assumptions(
        load_assumptions(DEFAULT_SET)
    ).not_found_as_missing_input


def test_the_options_file_missing_column_names_the_not_found_key_and_class() -> None:
    table = parcels({"zoning_class": "mixed"}, {"zoning_class": "single_family"})
    result = eligibility(
        resolve(None, baseline(), table), table, "today", switched(True)
    )
    column = _missing_column(result["adu"].missing_bits)
    assert column.to_pylist() == ["baseline lot_coverage_max NOT FOUND (mixed)", ""]
