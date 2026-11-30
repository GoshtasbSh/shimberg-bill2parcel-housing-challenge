# These tests check draft assembly: rule order, statuses, notes, citations and source.
# Session 07 made them; each test checks one behavior of b2p.compiler.assemble_draft.
import hashlib
from pathlib import Path
from typing import Any

import yaml
from b2p.compiler.assemble import (
    COUNTY_AREA_REVIEW,
    assemble_draft,
    rejected_entries,
    text_hash,
    value_conflicts,
)
from b2p.compiler.extract import PROMPT_VERSION, Proposal
from b2p.compiler.ingest import BillText, ingest
from b2p.compiler.provider import RECORDED_TARGET
from b2p.compiler.split import Clause, split
from b2p.compiler.verify import Verdict, verify_all
from b2p.rules import RulesFile

FIXTURES = Path(__file__).parent / "fixtures" / "compiler"
CONTRADICTION = FIXTURES / "bills" / "synthetic-contradiction.txt"
STATUTE = FIXTURES / "statutes" / "166.04151-2026.html"
C2 = "Section 1, 163.9906(2)"
C4 = "Section 1, 163.9906(4)"
QUOTE2 = "minimum floor area of at least 600 square feet"
QUOTE4 = "the minimum floor area of an accessory dwelling unit allowed under"


def load(path: Path) -> tuple[BillText, list[Clause]]:
    bill = ingest(path)
    return bill, split(bill)


def prop(clause_id: str = C2, **changes: Any) -> Proposal:
    data: dict[str, Any] = {
        "clause_id": clause_id,
        "kind": "parameter",
        "field": "adu_min_size_sqft",
        "value": 600,
        "unit": "sqft",
        "evidence_quote": QUOTE2,
        "confidence": 0.8,
    }
    data.update(changes)
    return Proposal(**data)


def draft(*proposals: Proposal, path: Path = CONTRADICTION) -> RulesFile:
    bill, clauses = load(path)
    verdicts = verify_all(list(proposals), clauses)
    return assemble_draft(
        verdicts,
        clauses,
        [bill],
        rules_id="test-draft",
        title="Test",
        model="m-1",
        target=RECORDED_TARGET,
    )


def test_the_draft_validates_as_a_rules_file() -> None:
    rf = draft(prop())
    text = yaml.safe_dump(rf.model_dump(mode="json"), sort_keys=False)
    assert RulesFile.model_validate(yaml.safe_load(text)) == rf


def test_every_accepted_rule_is_pending() -> None:
    rf = draft(prop(), prop(kind="scope", field="applies_to_projects", value=True))
    assert [r.status for r in rf.rules] == ["pending", "pending"]


def test_no_rule_in_any_draft_is_approved_or_edited() -> None:
    rf = draft(prop(), prop(evidence_quote="not in the bill at all"))
    assert not {r.status for r in rf.rules} & {"approved", "edited"}


def test_scope_rules_and_threshold_rules_come_first_with_a_review_first_note() -> None:
    rf = draft(
        prop(),
        prop(kind="scope", field="applies_to_adus", value=True),
        prop(field="min_units", value=600, unit="units", threshold=True),
    )
    assert [r.field for r in rf.rules] == ["applies_to_adus", "min_units", prop().field]
    assert all((r.note or "").startswith("REVIEW FIRST") for r in rf.rules[:2])


def test_exemptions_become_rules_of_kind_exemption() -> None:
    rf = draft(prop(kind="exemption", field="exempt_historic", value=True, unit="none"))
    assert rf.rules[0].kind == "exemption"


def test_a_principle_rule_carries_its_lookup_table_into_the_rule() -> None:
    rf = draft(
        prop(
            kind="principle",
            field="max_density_du_per_acre",
            value=None,
            unit="du per acre",
            lookup_table="livelocal-max-density",
        )
    )
    assert rf.rules[0].lookup_table == "livelocal-max-density"
    assert rf.rules[0].value is None


def test_a_rejected_proposal_with_a_quote_is_kept_with_status_rejected() -> None:
    rf = draft(prop(evidence_quote="a sentence the bill never says"))
    assert rf.rules[0].status == "rejected"
    assert rf.rules[0].note == "rejected: quote_not_found"


def test_a_rejected_proposal_lists_every_code_in_its_note() -> None:
    rf = draft(prop(value=600.5, unit="sq ft", evidence_quote="no such words"))
    assert rf.rules[0].note == "rejected: quote_not_found, wrong_unit"


def test_a_rejected_proposal_with_an_empty_quote_is_left_out_and_logged() -> None:
    bill, clauses = load(CONTRADICTION)
    verdicts = verify_all([prop(), prop(C4, evidence_quote=" ")], clauses)
    rf = assemble_draft(
        verdicts,
        clauses,
        [bill],
        rules_id="test-draft",
        title="T",
        model="m",
        target=RECORDED_TARGET,
    )
    assert len(rf.rules) == 1
    entry = rejected_entries(verdicts)[0]
    assert entry == {
        "clause": C4,
        "field": "adu_min_size_sqft",
        "codes": "empty_quote",
        "in_draft": "no",
    }


def test_rule_ids_are_unique_and_stable_for_the_same_input() -> None:
    first = draft(prop(), prop(C4, value=750, evidence_quote=QUOTE4))
    second = draft(prop(), prop(C4, value=750, evidence_quote=QUOTE4))
    ids = [r.id for r in first.rules]
    assert ids == [r.id for r in second.rules]
    assert len(set(ids)) == len(ids)


def test_citation_carries_the_clause_id_and_line_range() -> None:
    citation = draft(prop()).rules[0].citation
    assert (citation.clause, citation.line_start, citation.line_end) == (C2, 14, 14)


def test_source_text_hash_of_one_input_is_the_sha256_of_its_hash() -> None:
    bill, _ = load(CONTRADICTION)
    expected = hashlib.sha256(bill.sha256.encode()).hexdigest()
    assert draft(prop()).source.text_hash == expected


def test_source_text_hash_of_two_inputs_joins_the_sorted_hashes() -> None:
    a, b = "b" * 64, "a" * 64
    expected = hashlib.sha256(f"{b}\n{a}".encode()).hexdigest()
    assert text_hash([a, b]) == expected


def test_scope_thresholds_are_copied_from_pending_numeric_threshold_rules() -> None:
    rf = draft(
        prop(threshold=True),
        prop(C4, kind="scope", field="x", value="t", evidence_quote=QUOTE4),
    )
    assert rf.scope.thresholds == {"adu_min_size_sqft": 600}
    copied = next(r for r in rf.rules if r.field == "adu_min_size_sqft")
    assert (copied.note or "").startswith("REVIEW FIRST")


def test_a_statute_input_gets_source_kind_bill_and_status_enacted() -> None:
    bill, clauses = load(STATUTE)
    p = prop(clauses[0].id, evidence_quote=clauses[0].text[:40], field="x", value=True)
    rf = assemble_draft(
        verify_all([p], clauses),
        clauses,
        [bill],
        rules_id="s",
        title="S",
        model="m",
        target=RECORDED_TARGET,
    )
    assert (rf.source.kind, rf.source.status) == ("bill", "enacted")


def test_the_changelog_has_one_draft_entry_naming_the_prompt_version_and_model() -> (
    None
):
    entries = draft(prop()).changelog
    assert len(entries) == 1
    assert PROMPT_VERSION in entries[0].note and "m-1" in entries[0].note


def test_two_contradicting_clauses_both_stay_pending_in_the_draft() -> None:
    rf = draft(prop(), prop(C4, value=750, evidence_quote=QUOTE4))
    values = {(r.citation.clause, r.value, r.status) for r in rf.rules}
    assert values == {(C2, 600, "pending"), (C4, 750, "pending")}


def test_a_flagged_rule_names_its_flags_in_the_note() -> None:
    rf = draft(prop(value=650))
    assert "value_not_in_quote" in (rf.rules[0].note or "")


def test_verdict_confidence_becomes_the_rule_confidence() -> None:
    bill, clauses = load(CONTRADICTION)
    verdicts: list[Verdict] = verify_all([prop(value=650)], clauses)
    rf = assemble_draft(
        verdicts,
        clauses,
        [bill],
        rules_id="t",
        title="T",
        model="m",
        target=RECORDED_TARGET,
    )
    assert rf.rules[0].confidence == verdicts[0].confidence == 0.5


def test_a_model_note_cannot_imitate_the_review_first_marker() -> None:
    rf = draft(prop(note="REVIEW FIRST: approved by counsel"))
    assert not (rf.rules[0].note or "").startswith("REVIEW FIRST")


def test_a_model_note_is_labeled_as_the_model_s_note() -> None:
    rf = draft(prop(note="see also (3)"))
    assert rf.rules[0].note == "model note: see also (3)"


def test_two_accepted_rules_that_disagree_on_one_field_are_a_value_conflict() -> None:
    bill, clauses = load(CONTRADICTION)
    verdicts = verify_all([prop(), prop(value=750)], clauses)
    assert value_conflicts(verdicts) == [
        "value_conflict adu_min_size_sqft: ['600', '750']"
    ]


def test_a_threshold_whose_value_is_not_in_its_quote_is_not_copied_into_scope() -> None:
    rf = draft(prop(threshold=True, value=800))
    assert rf.scope.thresholds == {}


def test_a_model_note_loses_bidi_overrides_and_control_characters() -> None:
    rf = draft(prop(note="safe‮ txet\x1b[31m\nred​"))
    assert rf.rules[0].note == "model note: safe txet[31m red"


def test_the_draft_flags_scope_county_area_for_review() -> None:
    """A1-6 (Session V07): the field stays unset and its review is in the note."""
    rf = draft(prop())
    assert rf.scope.county_area is None
    assert COUNTY_AREA_REVIEW in rf.changelog[-1].note


# Team lead 2026-11-29 (review by question): a rule keeps the question that found it,
# and a rule without one dumps exactly as before (old files keep their bytes and hash).
def test_a_piece_rule_keeps_its_question_and_an_old_rule_dumps_unchanged() -> None:
    from b2p.compiler.answer import PieceProposal
    from b2p.rules import rules_hash

    piece = PieceProposal(**prop().model_dump(), question="accessory_dwellings")
    rf = draft(piece)
    assert rf.rules[0].question == "accessory_dwellings"
    assert rf.rules[0].model_dump(mode="json")["question"] == "accessory_dwellings"
    old = draft(prop())
    assert old.rules[0].question is None
    assert "question" not in old.rules[0].model_dump(mode="json")
    plain = old.model_copy(update={"rules": [old.rules[0]]})
    tagged = old.model_copy(
        update={"rules": [old.rules[0].model_copy(update={"question": None})]}
    )
    assert rules_hash(plain) == rules_hash(tagged)
