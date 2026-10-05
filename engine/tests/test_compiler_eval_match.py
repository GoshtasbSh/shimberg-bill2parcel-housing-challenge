# These tests pin how the compiler evaluation matches draft rules to gold rules and
# how a gold file with an empty source fixture is refused. Session 07 made them; each
# test checks one behavior of b2p.compiler.verify.
from pathlib import Path
from typing import Any

import pytest
from b2p.compiler.verify import GoldError, GoldRule, GoldSet, evaluate, load_gold
from b2p.rules import RulesFile

CLAUSE = "Section 1, 163.9901(2)(a)"
QUOTE = "ADUs of at least 600 square feet"
TEXTS = {CLAUSE: f"Assume {QUOTE} are allowed."}


def rule(rule_id: str, value: Any) -> dict[str, Any]:
    return {
        "id": rule_id,
        "kind": "parameter",
        "field": "adu_min_size_sqft",
        "value": value,
        "unit": "sqft",
        "citation": {"clause": CLAUSE},
        "evidence_quote": QUOTE,
        "confidence": 0.8,
        "status": "pending",
    }


def draft(*rules: dict[str, Any]) -> RulesFile:
    return RulesFile.model_validate(
        {
            "id": "d",
            "title": "d",
            "version": "0.1.0",
            "changelog": [{"version": "0.1.0", "date": "2026-10-04", "note": "x"}],
            "source": {"kind": "bill", "status": "filed", "text_hash": "0" * 64},
            "scope": {"applies_to": "state", "jurisdictions": ["12"]},
            "scenario_type": "bill",
            "rules": list(rules),
        }
    )


def gold_of_600() -> GoldSet:
    g = GoldRule(
        clause=CLAUSE,
        kind="parameter",
        field="adu_min_size_sqft",
        value=600,
        unit="sqft",
        evidence_quote=QUOTE,
    )
    return GoldSet(id="g", source_fixture="x.txt", labeler="t", notes="", rules=[g])


def test_a_second_draft_rule_equal_to_a_matched_gold_rule_is_not_matched_twice() -> (
    None
):
    result = evaluate(gold_of_600(), draft(rule("r1", 600), rule("r2", 600)), TEXTS)
    assert result.precision == 0.5


def test_a_string_600_does_not_equal_the_number_600() -> None:
    result = evaluate(gold_of_600(), draft(rule("r1", "600")), TEXTS)
    assert result.matched == 0


def test_a_gold_file_with_an_empty_source_fixture_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "g.gold.yaml"
    path.write_text(
        "id: g\nsource_fixture: ''\nlabeler: t\nnotes: ''\nrules: []\n",
        encoding="utf-8",
    )
    with pytest.raises(GoldError):
        load_gold(path)
