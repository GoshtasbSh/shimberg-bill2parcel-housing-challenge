"""Tests for the step 8 scoring tools (tools/extraction_score.py, tools/gold_agree.py):
the recall numbers in workspace/step8*/RESULTS.md rest on them. The lead wrote them on
2026-11-24 after the audit found the tools had no test."""

import pytest
from scipy.stats import beta

from tools.extraction_score import (
    lower_bound,
    model_match,
    overlap,
    related,
    side_match,
)
from tools.gold_agree import agree


def _ai(clause: str, field: str, value: object, **over: object) -> dict[str, object]:
    return {
        "citation": {"clause": clause},
        "field": field,
        "value": value,
        "kind": "parameter",
        "evidence_quote": "",
        **over,
    }


def test_a_paragraph_relates_to_its_own_children_only() -> None:
    assert related("125.01055(7)(a)", "125.01055(7)(a)1.")
    assert related("125.01055", "125.01055(7)")
    assert related("Section 3", "Section 3")
    assert not related("Section 3", "Section 36")
    assert not related("Section 1", "Section 10")
    assert not related("125.01055(1)", "125.01055(10)")
    assert not related("125.01055(7)(a)1.", "125.01055(7)(a)10.")


def test_a_model_rule_matches_by_field_paragraph_and_value_or_table() -> None:
    key = {"clause": "125.01055(7)(a)", "field": "affordability_share", "value": 0.4}
    assert model_match(
        _ai("Section 1, 125.01055(7)(a)", "affordability_share", 0.4), key
    )
    assert model_match(
        _ai("Section 1, 125.01055(7)(a)", "affordability_share", 0.401), key
    )
    assert not model_match(
        _ai("Section 1, 125.01055(7)(a)", "affordability_share", 40), key
    )
    assert not model_match(
        _ai("Section 1, 125.01055(7)(b)", "affordability_share", 0.4), key
    )
    ref = {
        "clause": "125.01055(7)(b)",
        "field": "max_density_du_per_acre",
        "value": None,
        "table": "livelocal-max-density",
    }
    hit = _ai(
        "Section 1, 125.01055(7)(b)",
        "max_density_du_per_acre",
        None,
        reference="livelocal-max-density",
    )
    assert model_match(hit, ref)
    assert not model_match({**hit, "reference": None}, ref)


def test_a_true_false_side_condition_needs_every_word_of_its_name() -> None:
    key = {"clause": "163.3162(3)", "field": "exempt_wekiva_study_area", "value": True}
    near = [
        _ai(
            "Section 2, 163.3162(3)",
            "exempt_wekiva",
            True,
            evidence_quote="the Wekiva Study Area",
        )
    ]
    assert side_match(near, key)
    assert not side_match([_ai("Section 2, 163.3162(3)", "exempt_area", True)], key)


def test_quotes_overlap_when_one_holds_the_other_or_half_the_words_are_shared() -> None:
    assert overlap("at least 40 percent", "if at least 40 percent of the units")
    assert overlap("a b c d", "a b c x")
    assert not overlap("a b c d", "a x y z")
    assert not overlap("", "anything")


@pytest.mark.parametrize(("found", "n"), [(59, 59), (98, 100), (10, 11), (0, 5)])
def test_the_recall_bound_is_the_exact_one_sided_95_bound(found: int, n: int) -> None:
    want = beta.ppf(0.05, found, n - found + 1) if found else 0.0
    assert lower_bound(found, n) == pytest.approx(want)
    assert lower_bound(59, 59) == pytest.approx(0.9505, abs=1e-4)


def test_two_keys_agree_on_one_fact_worded_differently() -> None:
    known = {"affordability_share"}
    a = {
        "clause": "125.01055(7)(a)",
        "field": "affordability_share",
        "value": 0.4,
        "evidence_quote": "40 percent",
    }
    assert agree(a, {**a, "value": 0.40}, known)
    assert not agree(a, {**a, "value": 0.3}, known)
    assert not agree(
        a, {**a, "field": "share_affordable"}, known
    )  # a known name must match
    side = {
        "clause": "553.80(7)",
        "field": "fee_refund_required",
        "value": True,
        "evidence_quote": "must refund the fee",
    }
    other = {
        **side,
        "field": "refund_of_fees",
        "evidence_quote": "the local government must refund the fee",
    }
    assert agree(side, other, known)
    assert not agree(side, {**other, "clause": "553.80(8)"}, known)


def test_a_wrong_rule_held_for_its_number_is_flagged_not_silent() -> None:
    """Step 9 audit (2026-11-24): a rule whose number is not in its quote stays
    pending and blocks the commit (api review.number_unquoted), so the person sees
    it; a number code converted from a stated number in the quote is not held."""
    from tools.extraction_score import mark

    held = {"id": "r1", "note": "flags: value_not_in_quote; model note: x"}
    conv = {
        "id": "r2",
        "note": "flags: value_not_in_quote; stated 0.5 mi; "
        "converted by code to 804.672 m",
    }
    assert mark(held, set(), set()) == "flagged: number not in quote"
    assert mark(conv, set(), set()) == "silent"
    assert mark(conv, {"r2"}, set()) == "flagged by readers"
    assert mark(conv, set(), {"r2"}) == "flagged by conflict"


def test_a_review_hold_is_not_a_conflict_flag() -> None:
    """J2 round 2 (2026-11-30): every engine-field rule now carries a "review" hold, so
    counting it as a conflict would make the silent-wrong count 0 by construction.
    Review holds are counted on their own."""
    from b2p.compiler.answer import NEEDS_REVIEW
    from b2p.rules import Citation, Rule

    from tools.extraction_score import conflict_sets

    def rule(rid: str, value: int, note: str | None = None) -> Rule:
        return Rule(
            id=rid,
            kind="parameter",
            field="height_max_stories",
            value=value,
            unit="stories",
            citation=Citation(clause="Section 1, 125.01055(7)(d)1."),
            evidence_quote="q",
            confidence=0.9,
            status="pending",
            note=note,
        )

    held_note = f"{NEEDS_REVIEW}: the engine reads height_max_stories"
    conflicted, held = conflict_sets([rule("r1", 3, held_note)])
    assert (conflicted, held) == (set(), {"r1"})
    conflicted, held = conflict_sets([rule("r1", 3), rule("r2", 10)])
    assert (conflicted, held) == ({"r1", "r2"}, set())
