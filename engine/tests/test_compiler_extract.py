# These tests check the extraction prompt and request building of the bill compiler.
# Session 07 made them; each test checks one behavior of b2p.compiler.extract.
# The pinned hashes force a version bump whenever the prompt text or the response
# format changes (extract-v2 keeps the extract-v1 text and adds the response format).
import hashlib
import json

from b2p.compiler.extract import (
    PROMPT_VERSION,
    RESPONSE_FORMAT,
    SYSTEM_PROMPT,
    build_request,
    build_system_prompt,
    extract_all,
    parse_answer,
)
from b2p.compiler.provider import (
    RECORDED_TARGET,
    AnswerError,
    ChatRequest,
    canonical_json,
    recording_key,
)
from b2p.compiler.split import Clause
from b2p.fields import REGISTRY

PINNED = {
    "extract-v1": "8c92952b199b9dac2bbf80fa935f7b156893c0c265fd241e99603e367a4b35e9",
    "extract-v2": "8c92952b199b9dac2bbf80fa935f7b156893c0c265fd241e99603e367a4b35e9",
}
PINNED_FORMAT = {
    "extract-v2": "dc5f97915f9560bc4cfa04b894223d498bdcaba4f5cc6a8a33b846262f1b7bf2",
}


def clause() -> Clause:
    return Clause(
        id="166.04151(7)(b)",
        text="A municipality may not restrict the density below the highest density.",
        line_start=None,
        line_end=None,
        parent_context="(7) Live Local intro text",
        section="166.04151",
    )


def test_the_system_prompt_lists_every_registry_field_with_its_unit_and_type() -> None:
    for spec in REGISTRY.values():
        line = f"{spec.name} | {spec.value_type} | {spec.unit}\n"
        # V19: fields added after extract-v2 stay out, so its recordings still replay
        assert (line in SYSTEM_PROMPT + "\n") is spec.in_prompt


def test_the_system_prompt_says_extract_only_quote_verbatim_never_invent_numbers() -> (
    None
):
    assert "You only extract." in SYSTEM_PROMPT
    assert "character for character" in SYSTEM_PROMPT
    assert "Never invent" in SYSTEM_PROMPT


def test_the_system_prompt_says_to_copy_quotes_exactly_including_curly_quotes() -> None:
    assert "Keep curly quotes" in SYSTEM_PROMPT
    assert "Never straighten quotes" in SYSTEM_PROMPT


def test_the_system_prompt_names_the_five_kinds_and_what_to_mark() -> None:
    for kind in ("parameter", "exemption", "principle", "scope", "date"):
        assert f'"{kind}"' in SYSTEM_PROMPT
    for word in ("Exemptions:", "Principles:", "Dates:", '"threshold"', '"scope"'):
        assert word in SYSTEM_PROMPT


def test_the_system_prompt_asks_for_a_threshold_on_every_rule_and_defines_it() -> None:
    assert '"threshold": true or false' in SYSTEM_PROMPT
    assert "numeric condition that decides whether the law applies to a project" in (
        SYSTEM_PROMPT
    )


def test_the_system_prompt_says_a_lookup_principle_keeps_the_registry_field_name() -> (
    None
):
    assert "value null" in SYSTEM_PROMPT
    assert '"lookup_table"' in SYSTEM_PROMPT
    assert "with no suffix" in SYSTEM_PROMPT
    assert "_principle" not in SYSTEM_PROMPT


def test_the_system_prompt_asks_for_one_json_object_with_a_rules_list() -> None:
    assert '{"rules": [ ... ]}' in SYSTEM_PROMPT
    assert "Return exactly one JSON object" in SYSTEM_PROMPT


def test_the_system_prompt_holds_no_em_dash() -> None:
    assert chr(0x2014) not in SYSTEM_PROMPT


def test_the_built_prompt_equals_the_constant() -> None:
    assert build_system_prompt() == SYSTEM_PROMPT


def test_the_user_message_holds_the_clause_id_parent_context_and_clause_text() -> None:
    req = build_request(clause(), RECORDED_TARGET)
    assert "166.04151(7)(b)" in req.user
    assert "(7) Live Local intro text" in req.user
    assert clause().text in req.user
    assert req.system == SYSTEM_PROMPT


def test_the_request_key_equals_recording_key_of_everything_the_model_saw() -> None:
    req = build_request(clause(), RECORDED_TARGET)
    assert req.key == recording_key(
        RECORDED_TARGET,
        PROMPT_VERSION,
        clause().id,
        clause().text,
        SYSTEM_PROMPT,
        req.user,
        canonical_json(RESPONSE_FORMAT),
    )
    assert req.prompt_version == PROMPT_VERSION
    assert req.clause_sha256 == hashlib.sha256(clause().text.encode()).hexdigest()


def test_changing_the_prompt_text_without_changing_the_version_fails_this_pin() -> None:
    digest = hashlib.sha256(SYSTEM_PROMPT.encode("utf-8")).hexdigest()
    assert PINNED[PROMPT_VERSION] == digest


def test_changing_the_response_format_without_changing_the_version_fails_this_pin() -> (
    None
):
    text = json.dumps(RESPONSE_FORMAT, sort_keys=True, separators=(",", ":"))
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    assert PINNED_FORMAT[PROMPT_VERSION] == digest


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


def test_a_recorded_answer_parses_into_proposals() -> None:
    proposals, errors = parse_answer({"rules": [rule()]}, clause())
    assert errors == []
    assert [(p.field, p.value, p.unit) for p in proposals] == [
        ("max_density_du_per_acre", 24, "du per acre")
    ]


def test_threshold_and_lookup_table_are_carried_into_the_proposal_when_present() -> (
    None
):
    answer = {"rules": [rule(threshold=True, lookup_table="max-density", value=None)]}
    proposal = parse_answer(answer, clause())[0][0]
    assert (proposal.threshold, proposal.lookup_table) == (True, "max-density")


def test_threshold_and_lookup_table_default_to_false_and_none() -> None:
    proposal = parse_answer({"rules": [rule()]}, clause())[0][0]
    assert (proposal.threshold, proposal.lookup_table) == (False, None)


def test_an_answer_that_is_not_a_mapping_yields_no_proposals_and_one_error() -> None:
    proposals, errors = parse_answer([rule()], clause())  # type: ignore[arg-type]
    assert proposals == []
    assert len(errors) == 1


def test_an_answer_whose_rules_is_not_a_list_yields_no_proposals_and_one_error() -> (
    None
):
    proposals, errors = parse_answer({"rules": "x"}, clause())
    assert (proposals, len(errors)) == ([], 1)


def test_a_rule_missing_required_keys_is_skipped_with_an_error_naming_the_key() -> None:
    broken = rule()
    del broken["evidence_quote"]
    proposals, errors = parse_answer({"rules": [broken, rule()]}, clause())
    assert len(proposals) == 1
    assert len(errors) == 1
    assert "evidence_quote" in errors[0]


def test_a_rule_with_an_unknown_kind_is_skipped_with_an_error() -> None:
    proposals, errors = parse_answer({"rules": [rule(kind="opinion")]}, clause())
    assert (proposals, len(errors)) == ([], 1)


def test_a_confidence_outside_0_to_1_is_clamped_and_noted() -> None:
    proposal = parse_answer({"rules": [rule(confidence=1.7)]}, clause())[0][0]
    assert proposal.confidence == 1.0
    assert proposal.note is not None
    assert "clamped" in proposal.note


def test_a_non_scalar_value_is_kept_for_the_verifier_to_reject() -> None:
    proposal = parse_answer({"rules": [rule(value={"a": 1})]}, clause())[0][0]
    assert proposal.value == {"a": 1}


def test_a_proposal_is_tied_to_the_asked_clause_even_if_the_answer_names_another() -> (
    None
):
    answer = {"rules": [rule(clause_id="125.01055(7)(z)")]}
    assert parse_answer(answer, clause())[0][0].clause_id == "166.04151(7)(b)"


def test_extract_all_continues_after_one_clause_fails_to_parse_and_reports_it() -> None:
    other = clause().model_copy(
        update={"id": "166.04151(7)(c)", "text": "Other text with the highest density."}
    )

    def ask(req: ChatRequest) -> dict[str, object]:
        if req.clause_id == "166.04151(7)(b)":
            raise AnswerError("answer is not JSON")
        return {"rules": [rule()]}

    proposals, errors = extract_all([clause(), other], ask, RECORDED_TARGET)
    assert [p.clause_id for p in proposals] == ["166.04151(7)(c)"]
    assert errors == ["166.04151(7)(b): answer is not JSON"]
