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
