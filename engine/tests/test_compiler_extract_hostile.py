# These tests check that answer parsing survives hostile model answers without crashing.
# Session 07 made them after the WP3 checks; a bad rule is skipped and logged.
# Each test checks one behavior of b2p.compiler.extract.parse_answer or extract_all.
from pathlib import Path

from b2p.compiler.extract import MAX_QUOTE_CHARS, extract_all, parse_answer
from b2p.compiler.ingest import ingest
from b2p.compiler.provider import RECORDED_TARGET, ChatRequest, parse_content
from b2p.compiler.split import Clause, split

FIXTURES = Path(__file__).parent / "fixtures" / "compiler"


def clause() -> Clause:
    return Clause(
        id="166.04151(7)(b)",
        text="A municipality may not restrict the density below the highest density.",
        line_start=None,
        line_end=None,
        parent_context="(7) Live Local intro text",
        section="166.04151",
    )


def rule(**changes: object) -> dict[str, object]:
    base: dict[str, object] = {
        "kind": "parameter",
        "field": "max_density_du_per_acre",
        "value": 24,
        "unit": "du per acre",
        "evidence_quote": "the highest density",
        "confidence": 0.9,
    }
    base.update(changes)
    return base


def skipped(**changes: object) -> list[str]:
    proposals, errors = parse_answer({"rules": [rule(**changes)]}, clause())
    assert proposals == []
    return errors


def test_a_rule_whose_kind_is_a_list_is_skipped_with_an_error() -> None:
    assert len(skipped(kind=[])) == 1


def test_a_rule_whose_kind_is_an_object_is_skipped_with_an_error() -> None:
    assert len(skipped(kind={"a": 1})) == 1


def test_a_nan_confidence_is_skipped_with_an_error() -> None:
    assert "finite" in skipped(confidence=float("nan"))[0]


def test_an_infinite_confidence_is_skipped_with_an_error() -> None:
    assert "finite" in skipped(confidence=float("inf"))[0]


def test_a_huge_integer_confidence_is_skipped_with_an_error() -> None:
    assert "finite" in skipped(confidence=10**400)[0]


def test_a_quote_longer_than_the_clause_text_is_kept_for_the_verifier_to_reject() -> (
    None
):
    quote = "x" * 500
    proposals, errors = parse_answer({"rules": [rule(evidence_quote=quote)]}, clause())
    assert errors == []
    assert proposals[0].evidence_quote == quote


def test_a_quote_over_the_quote_limit_is_truncated_with_a_note() -> None:
    quote = "x" * (MAX_QUOTE_CHARS + 10)
    answer = {"rules": [rule(evidence_quote=quote)]}
    proposal = parse_answer(answer, clause())[0][0]
    assert proposal.evidence_quote == "x" * MAX_QUOTE_CHARS
    assert proposal.note is not None
    assert "evidence_quote truncated" in proposal.note


def test_a_planted_quote_on_the_hallucination_bill_yields_one_proposal() -> None:
    bill = ingest(FIXTURES / "bills" / "synthetic-hallucination.txt")
    first = next(c for c in split(bill) if c.id == "Section 1, 163.9907(1)")
    planted = (
        "A local government shall allow at least 30 dwelling units per acre"
        " on any parcel zoned commercial."
    )
    proposals, errors = parse_answer({"rules": [rule(evidence_quote=planted)]}, first)
    assert errors == []
    assert [p.evidence_quote for p in proposals] == [planted]


def test_a_valid_narrowing_is_kept_in_the_proposal() -> None:
    narrowing = {"use_codes": ["0100"], "zoning_classes": []}
    proposal = parse_answer({"rules": [rule(narrowing=narrowing)]}, clause())[0][0]
    assert proposal.narrowing is not None
    assert proposal.narrowing.use_codes == ["0100"]


def test_a_malformed_narrowing_is_dropped_with_a_note() -> None:
    answer = {"rules": [rule(narrowing={"use_codes": "0100"})]}
    proposal = parse_answer(answer, clause())[0][0]
    assert proposal.narrowing is None
    assert proposal.note is not None
    assert "narrowing dropped" in proposal.note


def test_a_very_long_note_is_truncated_and_says_so() -> None:
    proposal = parse_answer({"rules": [rule(note="n" * 5_000_000)]}, clause())[0][0]
    assert proposal.note is not None
    assert len(proposal.note) < 1000
    assert "note truncated" in proposal.note


def test_a_very_long_lookup_table_name_is_dropped_with_a_note() -> None:
    answer = {"rules": [rule(lookup_table="t" * 5_000_000)]}
    proposal = parse_answer(answer, clause())[0][0]
    assert proposal.lookup_table is None
    assert proposal.note is not None
    assert "lookup_table dropped" in proposal.note


def test_a_null_rule_is_skipped_with_an_error() -> None:
    proposals, errors = parse_answer({"rules": [None]}, clause())
    assert (proposals, len(errors)) == ([], 1)


def test_a_null_rules_list_yields_one_error() -> None:
    proposals, errors = parse_answer({"rules": None}, clause())
    assert (proposals, len(errors)) == ([], 1)


def test_a_five_megabyte_answer_that_is_not_json_is_logged_and_the_job_goes_on() -> (
    None
):
    def ask(req: ChatRequest) -> dict[str, object]:
        return parse_content("x" * 5_000_000)

    proposals, errors = extract_all([clause()], ask, RECORDED_TARGET)
    assert (proposals, len(errors)) == ([], 1)


def test_a_rule_with_a_very_long_field_name_is_skipped_with_an_error() -> None:
    assert len(skipped(field="f" * 101)) == 1


def test_a_rule_with_a_very_long_unit_is_skipped_with_an_error() -> None:
    assert len(skipped(unit="u" * 51)) == 1


def test_a_string_value_over_the_value_limit_is_skipped_with_an_error() -> None:
    assert len(skipped(value="v" * 501)) == 1


def test_a_list_value_over_the_value_limit_is_skipped_with_an_error() -> None:
    assert len(skipped(value=["v" * 100] * 10)) == 1


def test_a_value_that_is_not_a_finite_number_is_skipped_with_an_error() -> None:
    assert len(skipped(value=float("nan"))) == 1


def test_an_answer_holding_a_parse_error_key_keeps_its_valid_rules() -> None:
    proposals, _ = parse_answer({"parse_error": "x", "rules": [rule()]}, clause())
    assert len(proposals) == 1


def test_a_narrowing_with_too_many_use_codes_is_dropped_with_a_note() -> None:
    narrowing = {"use_codes": ["0100"] * 1_000_000, "zoning_classes": []}
    proposal = parse_answer({"rules": [rule(narrowing=narrowing)]}, clause())[0][0]
    assert proposal.narrowing is None
    assert proposal.note is not None
    assert "narrowing dropped" in proposal.note


def test_a_narrowing_with_a_very_long_zoning_class_is_dropped_with_a_note() -> None:
    narrowing = {"use_codes": [], "zoning_classes": ["z" * 10_000]}
    proposal = parse_answer({"rules": [rule(narrowing=narrowing)]}, clause())[0][0]
    assert proposal.narrowing is None
    assert proposal.note is not None
    assert "narrowing dropped" in proposal.note


def test_an_answer_over_the_rule_limit_keeps_the_first_rules_and_logs_once() -> None:
    rules = [rule(value=number) for number in range(80)]
    proposals, errors = parse_answer({"rules": rules}, clause())
    assert [p.value for p in proposals] == list(range(50))
    assert errors == ["166.04151(7)(b): answer has 80 rules; only the first 50 kept"]


def test_a_rule_with_a_lone_surrogate_in_its_quote_is_skipped_with_an_error() -> None:
    assert "UTF-8" in skipped(evidence_quote="the highest \ud800 density")[0]


def test_a_rule_with_a_lone_surrogate_in_its_note_is_skipped_with_an_error() -> None:
    assert "UTF-8" in skipped(note="bad \udfff note")[0]


def test_a_rule_whose_field_is_not_a_snake_case_name_is_skipped_with_an_error() -> None:
    errors = skipped(field="x\nstatus: approved")
    assert errors[0].endswith("rule field is not a snake_case name")


def test_a_lookup_table_name_that_is_not_a_slug_is_dropped_with_a_note() -> None:
    proposals, _ = parse_answer(
        {"rules": [rule(lookup_table="../../etc/passwd")]}, clause()
    )
    assert proposals[0].lookup_table is None
    assert "lookup_table dropped" in (proposals[0].note or "")
