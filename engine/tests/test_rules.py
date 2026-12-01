# These tests check the rules file model, its YAML loader and its content hash.
# Session 01 made them; each test checks one behavior of b2p.rules.
import copy
from pathlib import Path
from typing import Any

import pytest
import yaml
from b2p.rules import (
    YamlError,
    is_runnable,
    load_rules,
    rules_hash,
    runnable_problems,
    unconsumed_fields,
)
from pydantic import ValidationError

FIXTURE = Path(__file__).parent / "fixtures" / "minimal-rules.yaml"
REPO = Path(__file__).resolve().parents[2]


def fixture_data() -> dict[str, Any]:
    data = yaml.safe_load(FIXTURE.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return copy.deepcopy(data)


def write_yaml(tmp_path: Path, data: object, name: str = "rules.yaml") -> Path:
    path = tmp_path / name
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return path


def write_text(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "rules.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def bill_source() -> dict[str, Any]:
    return {
        "kind": "bill",
        "bill_number": "SB 1",
        "session_year": 2026,
        "status": "filed",
        "effective_date": None,
        "sunset_date": None,
        "text_hash": None,
    }


def test_minimal_fixture_loads() -> None:
    rf = load_rules(FIXTURE)
    assert rf.id == "minimal-test-rules"
    assert rf.rules[0].field == "adu_allowed_by_right"
    assert is_runnable(rf)


def test_pending_rule_blocks_runnable(tmp_path: Path) -> None:
    data = fixture_data()
    data["rules"][0]["status"] = "pending"
    rf = load_rules(write_yaml(tmp_path, data))
    assert not is_runnable(rf)
    assert any("adu-by-right" in line for line in runnable_problems(rf))


def test_hypothetical_mandate_without_translation_table_blocks_runnable(
    tmp_path: Path,
) -> None:
    data = fixture_data()
    data["scenario_type"] = "hypothetical_mandate"
    rf = load_rules(write_yaml(tmp_path, data))
    assert not is_runnable(rf)
    assert len(runnable_problems(rf)) == 1


def test_hypothetical_mandate_with_translation_table_is_runnable(
    tmp_path: Path,
) -> None:
    data = fixture_data()
    data["scenario_type"] = "hypothetical_mandate"
    data["translation_table"] = [
        {"local_term": "ADU", "state_field": "adu_allowed_by_right", "note": None}
    ]
    rf = load_rules(write_yaml(tmp_path, data))
    assert is_runnable(rf)


def test_unknown_field_is_reported_not_rejected(tmp_path: Path) -> None:
    data = fixture_data()
    extra = copy.deepcopy(data["rules"][0])
    extra["id"] = "garage-rule"
    extra["field"] = "garage_color"
    data["rules"].append(extra)
    rf = load_rules(write_yaml(tmp_path, data))
    assert unconsumed_fields(rf) == ["garage_color"]


def test_bill_source_without_evidence_quote_is_rejected(tmp_path: Path) -> None:
    data = fixture_data()
    data["source"] = bill_source()
    with pytest.raises(ValidationError, match=r"rules\[0\]\.evidence_quote"):
        load_rules(write_yaml(tmp_path, data))


def test_whitespace_only_evidence_quote_is_rejected_for_bill_source(
    tmp_path: Path,
) -> None:
    data = fixture_data()
    data["source"] = bill_source()
    data["rules"][0]["evidence_quote"] = "   \n\t "
    with pytest.raises(ValidationError, match=r"rules\[0\]\.evidence_quote"):
        load_rules(write_yaml(tmp_path, data))


def test_synthetic_source_may_omit_evidence_quote(tmp_path: Path) -> None:
    data = fixture_data()
    del data["rules"][0]["evidence_quote"]
    rf = load_rules(write_yaml(tmp_path, data))
    assert rf.rules[0].evidence_quote is None


def test_hash_is_64_hex_characters() -> None:
    digest = rules_hash(load_rules(FIXTURE))
    assert len(digest) == 64
    assert all(ch in "0123456789abcdef" for ch in digest)


def test_hash_is_identical_when_file_loaded_twice() -> None:
    assert rules_hash(load_rules(FIXTURE)) == rules_hash(load_rules(FIXTURE))


def test_hash_ignores_key_order_and_comments(tmp_path: Path) -> None:
    reordered = yaml.safe_dump(fixture_data(), sort_keys=True)
    path = write_text(tmp_path, "# a different comment\n" + reordered)
    assert rules_hash(load_rules(path)) == rules_hash(load_rules(FIXTURE))


def test_hash_changes_when_a_value_changes(tmp_path: Path) -> None:
    data = fixture_data()
    data["rules"][0]["value"] = False
    changed = load_rules(write_yaml(tmp_path, data))
    assert rules_hash(changed) != rules_hash(load_rules(FIXTURE))


def test_confidence_above_one_is_rejected_naming_the_field(tmp_path: Path) -> None:
    data = fixture_data()
    data["rules"][0]["confidence"] = 1.5
    with pytest.raises(ValidationError, match="confidence"):
        load_rules(write_yaml(tmp_path, data))


def test_nan_confidence_is_rejected(tmp_path: Path) -> None:
    data = fixture_data()
    data["rules"][0]["confidence"] = float("nan")
    with pytest.raises(ValidationError, match="confidence"):
        load_rules(write_yaml(tmp_path, data))


def test_nonsense_applies_to_is_rejected(tmp_path: Path) -> None:
    data = fixture_data()
    data["scope"]["applies_to"] = "galaxy"
    with pytest.raises(ValidationError, match="applies_to"):
        load_rules(write_yaml(tmp_path, data))


def test_missing_jurisdictions_is_rejected(tmp_path: Path) -> None:
    data = fixture_data()
    del data["scope"]["jurisdictions"]
    with pytest.raises(ValidationError, match="jurisdictions"):
        load_rules(write_yaml(tmp_path, data))


def test_state_scope_with_county_code_is_rejected(tmp_path: Path) -> None:
    data = fixture_data()
    data["scope"]["jurisdictions"] = ["12001"]
    with pytest.raises(ValidationError, match=r"scope\.jurisdictions"):
        load_rules(write_yaml(tmp_path, data))


def test_non_florida_county_code_is_rejected(tmp_path: Path) -> None:
    data = fixture_data()
    data["scope"] = {"applies_to": "county", "jurisdictions": ["13001"]}
    with pytest.raises(ValidationError, match=r"scope\.jurisdictions"):
        load_rules(write_yaml(tmp_path, data))


def test_duplicate_rule_ids_are_rejected(tmp_path: Path) -> None:
    data = fixture_data()
    data["rules"].append(copy.deepcopy(data["rules"][0]))
    with pytest.raises(ValidationError, match="adu-by-right"):
        load_rules(write_yaml(tmp_path, data))


def test_unexpected_top_level_key_is_rejected(tmp_path: Path) -> None:
    data = fixture_data()
    data["surprise"] = "not allowed"
    with pytest.raises(ValidationError, match="surprise"):
        load_rules(write_yaml(tmp_path, data))


def test_yaml_alias_is_refused(tmp_path: Path) -> None:
    path = write_text(tmp_path, "first: &shared 1\nsecond: *shared\n")
    with pytest.raises(YamlError, match="alias"):
        load_rules(path)


def test_duplicate_top_level_key_is_refused(tmp_path: Path) -> None:
    path = write_text(tmp_path, "id: one\ntitle: t\nid: two\n")
    with pytest.raises(YamlError, match="duplicate key 'id'"):
        load_rules(path)


def test_duplicate_nested_key_is_refused(tmp_path: Path) -> None:
    path = write_text(tmp_path, "rules:\n  - value: 1\n    value: 2\n")
    with pytest.raises(YamlError, match="duplicate key 'value'"):
        load_rules(path)


def test_deeply_nested_yaml_is_refused_without_traceback(tmp_path: Path) -> None:
    path = write_text(tmp_path, "a: " + "[" * 5000 + "]" * 5000 + "\n")
    with pytest.raises(YamlError, match="nested too deeply"):
        load_rules(path)


def test_top_level_list_is_refused(tmp_path: Path) -> None:
    path = write_text(tmp_path, "- one\n- two\n")
    with pytest.raises(YamlError, match="mapping"):
        load_rules(path)


def test_empty_file_is_refused(tmp_path: Path) -> None:
    path = write_text(tmp_path, "")
    with pytest.raises(YamlError, match="empty"):
        load_rules(path)


def test_file_over_one_megabyte_is_refused(tmp_path: Path) -> None:
    path = write_text(tmp_path, "# " + "x" * 2_000_000 + "\nid: big\n")
    with pytest.raises(YamlError, match="1 MB"):
        load_rules(path)


def rules_with(tmp_path: Path, field: str, value: object, unit: str) -> Any:
    data = fixture_data()
    data["rules"][0].update({"field": field, "value": value, "unit": unit})
    return load_rules(write_yaml(tmp_path, data))


def test_quoted_false_for_a_bool_field_blocks_runnable(tmp_path: Path) -> None:
    rf = rules_with(tmp_path, "adu_allowed_by_right", "false", "none")
    assert any("adu-by-right" in p and "bool" in p for p in runnable_problems(rf))


def test_text_for_a_number_field_blocks_runnable(tmp_path: Path) -> None:
    rf = rules_with(tmp_path, "adu_min_size_sqft", "600 sq ft", "sqft")
    assert any("number" in p for p in runnable_problems(rf))


def test_true_for_a_number_field_blocks_runnable(tmp_path: Path) -> None:
    rf = rules_with(tmp_path, "adu_min_size_sqft", True, "sqft")
    assert any("number" in p for p in runnable_problems(rf))


def test_decimal_for_an_int_field_blocks_runnable(tmp_path: Path) -> None:
    rf = rules_with(tmp_path, "mm_max_units", 2.5, "units per lot")
    assert any("int" in p for p in runnable_problems(rf))


def test_whole_number_for_a_number_field_is_runnable(tmp_path: Path) -> None:
    rf = rules_with(tmp_path, "adu_min_size_sqft", 600, "sqft")
    assert is_runnable(rf)


def test_non_iso_text_for_a_date_field_blocks_runnable(tmp_path: Path) -> None:
    rf = rules_with(tmp_path, "effective_date", "July 1 2026", "none")
    assert any("date" in p for p in runnable_problems(rf))


def test_quoted_iso_date_for_a_date_field_is_runnable(tmp_path: Path) -> None:
    rf = rules_with(tmp_path, "effective_date", "2026-07-01", "none")
    assert is_runnable(rf)


def test_null_value_for_a_known_field_blocks_runnable(tmp_path: Path) -> None:
    rf = rules_with(tmp_path, "adu_min_size_sqft", None, "sqft")
    assert any("no value" in p for p in runnable_problems(rf))


def test_unit_other_than_the_registry_unit_blocks_runnable(tmp_path: Path) -> None:
    rf = rules_with(tmp_path, "adu_min_size_sqft", 600, "ft")
    assert any("sqft" in p and "ft" in p for p in runnable_problems(rf))


def test_rejected_rule_with_a_bad_value_does_not_block_runnable(
    tmp_path: Path,
) -> None:
    data = fixture_data()
    data["rules"][0].update({"value": "false", "status": "rejected"})
    rf = load_rules(write_yaml(tmp_path, data))
    assert is_runnable(rf)


def test_unknown_field_value_is_not_type_checked(tmp_path: Path) -> None:
    rf = rules_with(tmp_path, "garage_color", "red", "none")
    assert is_runnable(rf)


def test_unquoted_yaml_date_value_is_refused_with_a_quote_hint(
    tmp_path: Path,
) -> None:
    text = FIXTURE.read_text(encoding="utf-8").replace(
        "value: true", "value: 2026-07-01"
    )
    with pytest.raises(ValidationError, match="quoted"):
        load_rules(write_text(tmp_path, text))


def test_an_approved_principle_rule_with_null_value_and_a_lookup_table_is_runnable(
    tmp_path: Path,
) -> None:
    data = fixture_data()
    data["rules"][0].update(
        {
            "kind": "principle",
            "field": "max_density_du_per_acre",
            "value": None,
            "unit": "du per acre",
            "lookup_table": "livelocal-max-density",
        }
    )
    rf = load_rules(write_yaml(tmp_path, data))
    assert is_runnable(rf)


def test_an_approved_parameter_rule_with_null_value_still_blocks_runnable(
    tmp_path: Path,
) -> None:
    data = fixture_data()
    data["rules"][0].update(
        {
            "kind": "parameter",
            "field": "max_density_du_per_acre",
            "value": None,
            "unit": "du per acre",
            "lookup_table": "livelocal-max-density",
        }
    )
    rf = load_rules(write_yaml(tmp_path, data))
    assert any("no value" in p for p in runnable_problems(rf))


def test_value_problems_is_public_and_matches_the_old_private_name(
    tmp_path: Path,
) -> None:
    from b2p import rules

    data = fixture_data()
    data["rules"][0].update(
        {"field": "mm_max_units", "value": 2.5, "unit": "units per lot"}
    )
    rule = load_rules(write_yaml(tmp_path, data)).rules[0]
    assert rules._value_problems is rules.value_problems
    assert rules.value_problems(rule) == [
        f"rule {rule.id} value 2.5 is not a int for mm_max_units"
    ]


# ---------------------------------------------------------------- A1-6 (Session V07)


def test_county_area_is_refused_outside_a_county_scope() -> None:
    from b2p.rules import Scope

    with pytest.raises(ValueError, match="county_area"):
        Scope(applies_to="state", jurisdictions=["12"], county_area="whole_county")
    with pytest.raises(ValueError):
        Scope(applies_to="county", jurisdictions=["12001"], county_area="cities")  # type: ignore[arg-type]


def test_an_unset_county_area_keeps_the_rules_hash() -> None:
    from b2p.rules import content_hash, load_rules, rules_hash

    rf = load_rules(REPO / "rules" / "missing-middle-benchmark.yaml")
    old = rf.model_dump(mode="json")
    old["scope"].pop("county_area")
    for name in ("authoring", "provider_host", "provider_model"):  # V09 fields
        old["source"].pop(name)
    old.pop("assumptions")  # V14a field, unset
    for rule in old["rules"]:  # V19 rule fields, unset
        for name in ("op", "reference", "jurisdiction_kind", "unincorporated"):
            rule.pop(name)
        for name in ("distance_column", "conditions", "reference_vintage"):
            rule.pop(name)
    assert rules_hash(rf) == content_hash(old)  # the pre-V07 hash
    county = rf.model_copy(
        update={
            "scope": rf.scope.model_copy(
                update={"applies_to": "county", "jurisdictions": ["12001"]}
            )
        }
    )
    set_area = county.model_copy(
        update={
            "scope": county.scope.model_copy(update={"county_area": "whole_county"})
        }
    )
    assert rules_hash(set_area) != rules_hash(county)


def test_effective_county_area_defaults_by_source_kind() -> None:
    from b2p.rules import effective_county_area, load_rules

    rf = load_rules(REPO / "rules" / "missing-middle-benchmark.yaml")
    for kind, want in (
        ("ordinance", "unincorporated"),
        ("bill", "whole_county"),
        ("synthetic", "whole_county"),
    ):
        src = rf.source.model_copy(update={"kind": kind})
        assert effective_county_area(rf.model_copy(update={"source": src})) == want
    scope = rf.scope.model_copy(update={"county_area": "whole_county"})
    src = rf.source.model_copy(update={"kind": "ordinance"})
    assert (
        effective_county_area(rf.model_copy(update={"source": src, "scope": scope}))
        == "whole_county"
    )


@pytest.mark.parametrize(
    "bad", ["../x", "a/b", "a..b", "", ".hidden", "Rule 1", "x" * 65]
)
def test_a_rule_id_that_is_no_slug_is_refused_at_load(bad: str, tmp_path: Path) -> None:
    """Checker B5 (2026-11-22): a rule id names a folder (amendments/<rule_id>/), so
    only a slug of letters, digits, '.', '_' and '-' is loaded, at most 64
    characters, never with '..' or a '/'."""
    content = yaml.safe_load(FIXTURE.read_text(encoding="utf-8"))
    content["rules"][0]["id"] = bad
    path = tmp_path / "rules.yaml"
    path.write_text(yaml.safe_dump(content, sort_keys=False), encoding="utf-8")
    with pytest.raises((ValidationError, ValueError)):
        load_rules(path)


@pytest.mark.parametrize(
    "good", ["d001", "r001", "ch2026-179.height_max", "b2020", "S-1", "Rule_2"]
)
def test_every_slug_rule_id_still_loads(good: str, tmp_path: Path) -> None:
    content = yaml.safe_load(FIXTURE.read_text(encoding="utf-8"))
    content["rules"][0]["id"] = good
    path = tmp_path / "rules.yaml"
    path.write_text(yaml.safe_dump(content, sort_keys=False), encoding="utf-8")
    assert load_rules(path).rules[0].id == good


def test_two_rule_ids_that_differ_only_by_case_are_refused(tmp_path: Path) -> None:
    """V25 merge (2026-11-22): the workbench names rules S-1 to S-5, so upper case is a
    slug letter too; but amendments/<rule_id>/ on a case-insensitive disk (the Mac)
    would give S-1 and s-1 one folder, so a file may not hold both."""
    import copy

    content = yaml.safe_load(FIXTURE.read_text(encoding="utf-8"))
    content["rules"][0]["id"] = "S-1"
    content["rules"].append({**copy.deepcopy(content["rules"][0]), "id": "s-1"})
    path = tmp_path / "rules.yaml"
    path.write_text(yaml.safe_dump(content, sort_keys=False), encoding="utf-8")
    with pytest.raises((ValidationError, ValueError), match="duplicate rule id"):
        load_rules(path)


# Live test 2026-11-30 BUG-26 item 2: a rule approved by default at commit is marked
# approval: default with no reviewer and no review time, so the file never reads as if
# a person checked it; it still runs. A file without the field keeps its hash.
def test_a_default_approved_rule_has_no_reviewer_and_still_runs(tmp_path: Path) -> None:
    data = fixture_data()
    rule = data["rules"][0]
    rule.update(approval="default", reviewer=None, reviewed_at=None)
    rf = load_rules(write_yaml(tmp_path, data))
    assert rf.rules[0].approval == "default"
    assert is_runnable(rf), runnable_problems(rf)


def test_default_approval_goes_with_status_approved_only(tmp_path: Path) -> None:
    data = fixture_data()
    data["rules"][0].update(approval="default", status="pending")
    with pytest.raises(ValidationError, match="approval"):
        load_rules(write_yaml(tmp_path, data))


def test_a_file_without_the_approval_field_keeps_its_hash_and_bytes() -> None:
    from b2p.compiler.assemble import serialize_draft

    rf = load_rules(FIXTURE)
    assert "approval" not in serialize_draft(rf)
    assert rules_hash(rf) == rules_hash(load_rules(FIXTURE))
    assert "approval" not in rf.rules[0].model_dump(mode="json")
