# These tests check the compiler evaluation math: gold loading, matching, precision,
# recall, citation accuracy and the rejected hallucination count. Session 07 made them;
# each test checks one behavior of b2p.compiler.verify.evaluate and its helpers.
import itertools
from pathlib import Path
from typing import Any

import pytest
from b2p.compiler.verify import (
    GoldError,
    GoldRule,
    GoldSet,
    evaluate,
    format_eval_table,
    gold_clause_texts,
    load_gold,
)
from b2p.rules import RulesFile

FIXTURES = Path(__file__).parent / "fixtures" / "compiler"
GOLD = FIXTURES / "gold"
CLAUSE = "Section 1, 163.9901(2)(a)"
IDS = itertools.count(1)
TEXT = (
    "Assume ADUs of at least 600 square feet are allowed, and no parking is required."
)
QUOTE = "ADUs of at least 600 square feet"


def rule(
    field: str, value: Any, *, clause: str = CLAUSE, **extra: Any
) -> dict[str, Any]:
    base = {
        "id": f"r{next(IDS):03d}",
        "kind": "parameter",
        "field": field,
        "value": value,
        "unit": "sqft",
        "citation": {"clause": clause},
        "evidence_quote": QUOTE,
        "confidence": 0.8,
        "status": "pending",
    }
    return base | extra


# A draft needs one rule; this rejected one is never counted as a proposal.
FILLER = rule("filler", 1, status="rejected", note="rejected: wrong_unit")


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
            "rules": list(rules) or [FILLER],
        }
    )


def gold(*rules: GoldRule) -> GoldSet:
    return GoldSet(
        id="g", source_fixture="x.txt", labeler="t", notes="", rules=list(rules)
    )


def grule(
    field: str, value: Any, *, clause: str = CLAUSE, quote: str = QUOTE
) -> GoldRule:
    return GoldRule(
        clause=clause,
        kind="parameter",
        field=field,
        value=value,
        unit="sqft",
        evidence_quote=quote,
    )


TEXTS = {CLAUSE: TEXT}


def test_the_livelocal_gold_loads_with_its_also_source_fixture() -> None:
    g = load_gold(GOLD / "livelocal.gold.yaml")
    assert g.also_source_fixture == "statutes/125.01055-2026.txt"


def test_the_livelocal_gold_loads_with_its_lookup_table() -> None:
    g = load_gold(GOLD / "livelocal.gold.yaml")
    assert any(r.lookup_table == "livelocal-max-density" for r in g.rules)


GOLD_NAMES = {
    "livelocal",
    "synthetic-adu",
    "synthetic-contradiction",
    "synthetic-fees",
    "synthetic-hallucination",
    "synthetic-missing-middle",
    "synthetic-parking",
    "synthetic-transit",
}


@pytest.mark.parametrize("name", sorted(GOLD_NAMES))
def test_each_named_gold_file_loads(name: str) -> None:
    assert load_gold(GOLD / f"{name}.gold.yaml").id


def test_the_hallucination_gold_holds_no_rules() -> None:
    assert load_gold(GOLD / "synthetic-hallucination.gold.yaml").rules == []


def test_a_proposed_rule_matches_a_gold_rule_by_field_and_clause() -> None:
    result = evaluate(
        gold(grule("adu_min_size_sqft", 600)),
        draft(rule("adu_min_size_sqft", 600)),
        TEXTS,
    )
    assert result.per_field[0].matched == 1


def test_a_rule_on_another_clause_does_not_match() -> None:
    texts = TEXTS | {"Section 2": QUOTE}
    d = draft(rule("adu_min_size_sqft", 600, clause="Section 2"))
    result = evaluate(gold(grule("adu_min_size_sqft", 600)), d, texts)
    assert result.per_field[0].matched == 0


def test_value_match_normalizes_types_so_600_equals_600_0() -> None:
    result = evaluate(
        gold(grule("adu_min_size_sqft", 600)),
        draft(rule("adu_min_size_sqft", 600.0)),
        TEXTS,
    )
    assert result.precision == 1.0


def test_a_boolean_true_does_not_equal_the_number_one() -> None:
    result = evaluate(gold(grule("f", True)), draft(rule("f", 1)), TEXTS)
    assert result.precision == 0.0


def test_a_null_gold_value_matches_a_null_draft_value() -> None:
    principle = {"kind": "principle", "lookup_table": "livelocal-max-density"}
    result = evaluate(
        gold(grule("f", None)), draft(rule("f", None, **principle)), TEXTS
    )
    assert result.precision == 1.0


def test_a_null_gold_value_does_not_match_a_zero_draft_value() -> None:
    result = evaluate(gold(grule("f", None)), draft(rule("f", 0)), TEXTS)
    assert result.precision == 0.0


def test_a_matched_rule_with_the_wrong_value_counts_against_both() -> None:
    result = evaluate(
        gold(grule("adu_min_size_sqft", 600)),
        draft(rule("adu_min_size_sqft", 750)),
        TEXTS,
    )
    assert (result.precision, result.recall) == (0.0, 0.0)


def test_precision_counts_only_non_rejected_draft_rules() -> None:
    rejected = rule(
        "adu_min_size_sqft", 750, status="rejected", note="rejected: wrong_type"
    )
    d = draft(rule("adu_min_size_sqft", 600), rejected)
    result = evaluate(gold(grule("adu_min_size_sqft", 600)), d, TEXTS)
    assert (result.per_field[0].proposed, result.precision) == (1, 1.0)


def test_recall_divides_by_the_number_of_gold_rules_for_that_field() -> None:
    other = "Section 1, 163.9901(3)"
    g = gold(grule("f", 600), grule("f", 600, clause=other))
    result = evaluate(g, draft(rule("f", 600)), TEXTS | {other: QUOTE})
    assert (result.per_field[0].gold, result.per_field[0].recall) == (2, 0.5)


def test_a_field_with_no_proposals_has_precision_none_not_zero() -> None:
    result = evaluate(gold(grule("adu_min_size_sqft", 600)), draft(), TEXTS)
    assert result.per_field[0].precision is None
    assert result.precision is None


def test_a_field_with_no_gold_rules_has_recall_none_not_zero() -> None:
    result = evaluate(gold(), draft(rule("adu_min_size_sqft", 600)), TEXTS)
    assert result.per_field[0].recall is None


def test_citation_accuracy_is_the_share_of_matched_rules_quoting_their_clause() -> None:
    other = "Section 1, 163.9901(3)"
    texts = TEXTS | {other: "Each   ADU of at least 600 square feet"}
    g = gold(
        grule("f", 600), grule("f", 600, clause=other, quote="ADU of at least 600")
    )
    good = rule("f", 600, evidence_quote="ADUs  of at\nleast 600 square feet")
    bad = rule("f", 600, clause=other, evidence_quote="not in the clause 600")
    result = evaluate(g, draft(good, bad), texts)
    assert result.citation_accuracy == 0.5


def test_citation_accuracy_is_none_when_nothing_matched() -> None:
    result = evaluate(gold(grule("f", 600)), draft(), TEXTS)
    assert result.citation_accuracy is None


def test_livelocal_clause_texts_come_from_both_source_fixtures() -> None:
    g = load_gold(GOLD / "livelocal.gold.yaml")
    texts = gold_clause_texts(g, FIXTURES)
    assert [r.clause for r in g.rules if r.clause not in texts] == []
    assert any(c.startswith("125.01055(7)") for c in texts)


def test_rejected_hallucinations_count_rejected_rules_with_quote_codes() -> None:
    d = draft(
        rule("a", 1, status="rejected", note="rejected: quote_not_found"),
        rule("b", 1, status="rejected", note="rejected: wrong_type, quote_not_found"),
        rule("c", 1, status="rejected", note="rejected: wrong_unit"),
        rule("d", 1, note="quote_not_found mentioned in a pending note"),
    )
    assert evaluate(gold(), d, TEXTS).rejected_hallucinations == 2


def test_rejected_hallucinations_add_log_entries_not_in_the_draft_once() -> None:
    d = draft(rule("a", 1, status="rejected", note="rejected: quote_not_found"))
    rejected = [
        {"clause": CLAUSE, "field": "a", "codes": "quote_not_found", "in_draft": "yes"},
        {"clause": CLAUSE, "field": "b", "codes": "empty_quote", "in_draft": "no"},
        {"clause": CLAUSE, "field": "c", "codes": "wrong_type", "in_draft": "no"},
    ]
    assert evaluate(gold(), d, TEXTS, rejected=rejected).rejected_hallucinations == 2


def two_field_table() -> str:
    g = gold(grule("adu_min_size_sqft", 600), grule("adu_parking_spaces", 0))
    return format_eval_table(evaluate(g, draft(rule("adu_min_size_sqft", 600)), TEXTS))


def test_the_table_prints_one_row_per_field() -> None:
    lines = two_field_table().splitlines()
    assert sum(line.startswith("adu_") for line in lines) == 2


def test_the_table_prints_one_total_row() -> None:
    lines = two_field_table().splitlines()
    assert sum(line.startswith("TOTAL") for line in lines) == 1


def test_the_table_prints_the_citation_accuracy_line() -> None:
    assert "citation accuracy" in two_field_table()


def test_the_table_prints_the_rejected_hallucinations_line() -> None:
    assert "rejected hallucinations" in two_field_table()


def test_a_gold_file_whose_quote_is_not_in_its_clause_is_refused() -> None:
    broken = gold(grule("f", 600, quote="this sentence is not in the clause"))
    with pytest.raises(GoldError, match="quote"):
        evaluate(broken, draft(), TEXTS)


def test_a_gold_file_whose_clause_is_missing_is_refused() -> None:
    with pytest.raises(GoldError, match="clause"):
        evaluate(gold(grule("f", 600, clause="Section 9")), draft(), TEXTS)


def test_a_gold_file_with_an_unknown_key_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "g.gold.yaml"
    path.write_text(
        "id: g\nsource_fixture: x.txt\nlabeler: t\nnotes: ''\nrules: []\nextra: 1\n",
        encoding="utf-8",
    )
    with pytest.raises(GoldError):
        load_gold(path)


LOG_ENTRY = {
    "clause": CLAUSE,
    "field": "b",
    "codes": "quote_not_found",
    "in_draft": "no",
}


def test_no_draft_proposes_nothing() -> None:
    result = evaluate(gold(grule("f", 600)), None, TEXTS, rejected=[LOG_ENTRY])
    assert (result.proposed, result.recall) == (0, 0.0)


def test_no_draft_still_counts_the_log_hallucinations() -> None:
    result = evaluate(gold(grule("f", 600)), None, TEXTS, rejected=[LOG_ENTRY])
    assert result.rejected_hallucinations == 1


def fixture_gold(source: str, also: str | None = None) -> GoldSet:
    return GoldSet(
        id="g",
        source_fixture=source,
        also_source_fixture=also,
        labeler="t",
        notes="",
        rules=[],
    )


def test_a_clause_id_shared_by_both_gold_source_fixtures_is_refused() -> None:
    same = "statutes/166.04151-2026.txt"
    with pytest.raises(GoldError, match="166.04151"):
        gold_clause_texts(fixture_gold(same, same), FIXTURES)


@pytest.mark.parametrize("escape", ["../outside.txt", "/etc/hosts"])
def test_a_gold_source_fixture_outside_the_fixtures_folder_is_refused(
    escape: str, tmp_path: Path
) -> None:
    inside = tmp_path / "fixtures"
    inside.mkdir()
    (tmp_path / "outside.txt").write_text("Section 1. Text.\n", encoding="utf-8")
    with pytest.raises(GoldError, match="outside the fixtures folder"):
        gold_clause_texts(fixture_gold(escape), inside)


def test_a_gold_source_fixture_symlinked_out_of_the_fixtures_folder_is_refused(
    tmp_path: Path,
) -> None:
    inside = tmp_path / "fixtures"
    inside.mkdir()
    outside = tmp_path / "outside.txt"
    outside.write_text("Section 1. Text.\n", encoding="utf-8")
    (inside / "link.txt").symlink_to(outside)
    with pytest.raises(GoldError, match="outside the fixtures folder"):
        gold_clause_texts(fixture_gold("link.txt"), inside)


def test_a_huge_integer_draft_value_does_not_crash_evaluation() -> None:
    result = evaluate(gold(grule("f", 600)), draft(rule("f", 10**400)), TEXTS)
    assert result.matched == 0
