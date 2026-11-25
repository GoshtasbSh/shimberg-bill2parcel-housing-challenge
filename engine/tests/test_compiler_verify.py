# These tests check the verifier, which decides mechanically whether a proposal stands.
# Session 07 made them; each test checks one behavior of b2p.compiler.verify.
from typing import Any

from b2p.compiler.extract import Proposal
from b2p.compiler.split import Clause
from b2p.compiler.verify import score, value_in_quote, verify_all, verify_proposal

CLAUSE_TEXT = (
    "A county must authorize multifamily development if at least 40 percent of the "
    "units are “affordable” for a period of at least 30 years and the "
    "fee is $1,250 per unit. This act takes effect July 1, 2026; "
    "buildings of up to three stories."
)
CLAUSE = Clause(
    id="125.01055(7)(a)",
    text=CLAUSE_TEXT,
    line_start=3,
    line_end=4,
    parent_context="",
    section="125.01055",
)
CLAUSES = {CLAUSE.id: CLAUSE}


def proposal(**changes: Any) -> Proposal:
    data: dict[str, Any] = {
        "clause_id": CLAUSE.id,
        "kind": "parameter",
        "field": "affordability_term_years",
        "value": 30,
        "unit": "years",
        "evidence_quote": "for a period of at least 30 years",
        "confidence": 0.9,
    }
    data.update(changes)
    return Proposal(**data)


def test_a_planted_hallucinated_quote_is_rejected_with_reason_quote_not_found() -> None:
    verdict = verify_proposal(
        proposal(evidence_quote="for a period of at least 99 years"), CLAUSES
    )
    assert not verdict.accepted
    assert verdict.reasons == ["quote_not_found"]


def test_a_quote_that_differs_only_by_whitespace_is_accepted() -> None:
    verdict = verify_proposal(
        proposal(evidence_quote="  for a period\n of   at least 30\tyears "), CLAUSES
    )
    assert verdict.accepted


def test_a_quote_that_differs_by_an_em_space_versus_a_space_is_accepted() -> None:
    verdict = verify_proposal(
        proposal(evidence_quote="for a period of at least 30 years"), CLAUSES
    )
    assert verdict.accepted


def test_a_quote_with_straight_quotes_where_the_clause_has_curly_ones_is_rejected() -> (
    None
):
    verdict = verify_proposal(
        proposal(evidence_quote='units are "affordable" for a period'), CLAUSES
    )
    assert verdict.reasons == ["quote_not_found"]


def test_a_quote_with_a_dash_change_is_rejected() -> None:
    verdict = verify_proposal(
        proposal(evidence_quote="for a period of at least 30 years - and"), CLAUSES
    )
    assert verdict.reasons == ["quote_not_found"]


def test_an_empty_quote_is_rejected_with_reason_empty_quote() -> None:
    verdict = verify_proposal(proposal(evidence_quote="   "), CLAUSES)
    assert verdict.reasons == ["empty_quote"]


def test_a_proposal_for_an_unknown_clause_id_is_rejected() -> None:
    verdict = verify_proposal(proposal(clause_id="999.99(1)"), CLAUSES)
    assert verdict.reasons == ["clause_not_found"]


def test_a_numeric_value_missing_from_the_quote_is_flagged_and_confidence_capped() -> (
    None
):
    verdict = verify_proposal(proposal(value=35), CLAUSES)
    assert verdict.accepted
    assert "value_not_in_quote" in verdict.flags
    assert verdict.confidence <= 0.5


def test_a_ratio_value_is_found_in_the_quote_when_written_as_percent() -> None:
    assert value_in_quote(0.4, "ratio", "at least 40 percent of the units")


def test_a_ratio_value_is_found_in_the_quote_when_written_with_a_percent_sign() -> None:
    assert value_in_quote(0.4, "ratio", "at least 40% of the units")


def test_a_dollar_amount_with_commas_matches_the_plain_number() -> None:
    assert value_in_quote(1250, "USD per unit", "the fee is $1,250 per unit")


def test_a_date_value_matches_a_month_day_year_phrase() -> None:
    assert value_in_quote("2026-07-01", "none", "This act takes effect July 1, 2026")


def test_a_date_value_missing_from_the_quote_is_not_found() -> None:
    assert not value_in_quote("2026-07-02", "none", "takes effect July 1, 2026")


def test_a_number_word_matches_its_value() -> None:
    assert value_in_quote(3, "stories", "buildings of up to three stories")


def test_an_unknown_field_is_kept_and_flagged_not_consumed_by_engine() -> None:
    verdict = verify_proposal(proposal(field="study_term_years"), CLAUSES)
    assert verdict.accepted
    assert "not_consumed_by_engine" in verdict.flags


def test_a_known_int_field_with_value_2_0_is_rejected_with_wrong_type() -> None:
    verdict = verify_proposal(proposal(value=30.0), CLAUSES)
    assert verdict.reasons == ["wrong_type"]


def test_a_known_field_with_a_non_registry_unit_is_rejected_with_wrong_unit() -> None:
    verdict = verify_proposal(proposal(unit="yrs"), CLAUSES)
    assert verdict.reasons == ["wrong_unit"]


def test_a_list_or_mapping_value_is_rejected_with_wrong_type() -> None:
    for value in ([30], {"a": 1}):
        verdict = verify_proposal(proposal(field="other_term", value=value), CLAUSES)
        assert verdict.reasons == ["wrong_type"]


def test_a_principle_proposal_with_null_value_and_a_lookup_table_is_accepted() -> None:
    verdict = verify_proposal(
        proposal(
            kind="principle",
            field="max_density_du_per_acre",
            value=None,
            unit="du per acre",
            lookup_table="livelocal-max-density",
        ),
        CLAUSES,
    )
    assert verdict.accepted
    assert verdict.proposal.field == "max_density_du_per_acre"


def test_a_null_value_without_a_lookup_table_is_rejected_with_wrong_type() -> None:
    verdict = verify_proposal(proposal(kind="principle", value=None), CLAUSES)
    assert verdict.reasons == ["wrong_type"]


def test_a_scope_proposal_is_flagged_review_first() -> None:
    verdict = verify_proposal(proposal(kind="scope"), CLAUSES)
    assert "review_first" in verdict.flags


def test_a_parameter_proposal_with_threshold_true_is_flagged_review_first() -> None:
    verdict = verify_proposal(proposal(threshold=True), CLAUSES)
    assert "review_first" in verdict.flags


def test_a_parameter_proposal_with_threshold_false_is_not_flagged_review_first() -> (
    None
):
    verdict = verify_proposal(proposal(threshold=False), CLAUSES)
    assert "review_first" not in verdict.flags


def test_a_proposal_from_a_struck_input_is_flagged_struck_text_possible() -> None:
    verdicts = verify_all([proposal()], [CLAUSE], struck_clauses={CLAUSE.id})
    assert "struck_text_possible" in verdicts[0].flags
    assert verdicts[0].confidence <= 0.5


def test_a_proposal_from_a_clean_input_is_not_flagged_struck_text_possible() -> None:
    verdicts = verify_all([proposal()], [CLAUSE])
    assert "struck_text_possible" not in verdicts[0].flags


def test_score_never_exceeds_the_model_confidence() -> None:
    for flags in ([], ["not_consumed_by_engine"], ["value_not_in_quote"]):
        assert score(0.3, flags, True) <= 0.3


def test_a_rejected_proposal_scores_zero() -> None:
    assert score(0.9, [], False) == 0.0


def test_a_score_carries_no_float_noise_into_the_draft() -> None:
    assert str(score(0.8, ["not_consumed_by_engine"], True)) == "0.72"


def test_a_principle_null_value_with_a_lookup_name_that_is_not_a_slug_is_rejected() -> (
    None
):
    p = proposal(kind="principle", value=None, lookup_table="../../../etc/passwd")
    assert verify_proposal(p, CLAUSES).reasons == ["wrong_type"]


def test_a_not_a_number_value_is_rejected_as_wrong_type() -> None:
    verdict = verify_proposal(proposal(value=float("nan"), field="x_ratio"), CLAUSES)
    assert verdict.reasons == ["wrong_type"]


def test_an_infinite_value_is_rejected_as_wrong_type() -> None:
    verdict = verify_proposal(proposal(value=float("inf"), field="x_ratio"), CLAUSES)
    assert verdict.reasons == ["wrong_type"]


def test_a_comma_between_two_digits_is_not_read_as_a_thousands_separator() -> None:
    assert not value_in_quote(15, "none", "in paragraphs 1,5 and 7")


def test_a_ratio_value_of_40_written_as_40_percent_is_not_found() -> None:
    assert not value_in_quote(40, "ratio", "40 percent of units")


def test_a_ratio_value_above_one_is_found_when_written_as_a_larger_percent() -> None:
    assert value_in_quote(1.5, "ratio", "below 150 percent of the highest")


def test_a_ratio_value_written_as_a_plain_number_is_found() -> None:
    assert value_in_quote(0.4, "ratio", "a share of 0.4 of the units")


def test_an_integer_too_large_for_a_float_is_not_found_instead_of_raising() -> None:
    assert not value_in_quote(10**400, "units", "at least 600 units")


def test_a_quote_of_fewer_than_four_words_is_flagged_short_quote() -> None:
    verdict = verify_proposal(proposal(evidence_quote="30 years"), CLAUSES)
    assert verdict.accepted
    assert "short_quote" in verdict.flags


def test_a_quote_of_four_words_or_more_is_not_flagged_short_quote() -> None:
    verdict = verify_proposal(proposal(), CLAUSES)
    assert "short_quote" not in verdict.flags


def test_a_value_equal_to_a_subsection_number_in_the_quote_is_not_found() -> None:
    assert not value_in_quote(
        7, "none", "as provided in subsection (7), parking applies"
    )


def test_a_value_equal_to_a_marker_inside_a_section_citation_is_not_found() -> None:
    assert not value_in_quote(7, "none", "under s. 166.04151(7)(a), the city approves")


def test_a_value_equal_to_a_section_number_in_the_quote_is_not_found() -> None:
    assert not value_in_quote(
        553.73, "none", "as defined in s. 553.73, the code applies"
    )


def test_a_value_equal_to_the_leading_clause_marker_is_not_found() -> None:
    assert not value_in_quote(4, "none", "(4) The fee is waived for the development")


def test_a_value_of_one_is_not_found_when_the_quote_only_says_no_one() -> None:
    assert not value_in_quote(
        1, "spaces", "no one may occupy the unit before inspection"
    )


def test_one_used_as_a_count_is_still_found() -> None:
    assert value_in_quote(1, "spaces", "one parking space for each unit")


def test_a_number_restated_in_parentheses_after_its_words_is_still_found() -> None:
    assert value_in_quote(48, "du per acre", "is forty-eight (48) units per acre")


def test_a_decimal_value_written_in_the_quote_is_still_found() -> None:
    assert value_in_quote(0.65, "ratio", "a share of 0.65 of the floor area")


# S07 recheck C1: a fraction word or a date part is not the value it contains.
def test_a_whole_number_inside_a_fraction_word_is_not_found() -> None:
    assert not value_in_quote(1, "miles", "within one-quarter mile of a transit stop")
    assert not value_in_quote(1, "miles", "within one-half mile of a major hub")
    assert not value_in_quote(3, "miles", "within three-fourths of a mile of it")


def test_a_fraction_word_matches_its_decimal_value() -> None:
    assert value_in_quote(0.25, "miles", "within one-quarter mile of a transit stop")
    assert value_in_quote(0.5, "miles", "within one-half mile of a major hub")
    assert value_in_quote(0.75, "miles", "within three-fourths of a mile of it")
    assert value_in_quote(0.25, "miles", "within one quarter mile of a stop")
    assert value_in_quote(1.5, "stories", "one and one-half stories in height")
    assert value_in_quote(0.5, "miles", "within 1/2 mile of the stop")


def test_a_repeating_fraction_matches_its_value_rounded_to_its_own_places() -> None:
    assert value_in_quote(0.33, "ratio", "at least one-third of the units")
    assert value_in_quote(0.667, "ratio", "at least two-thirds of the units")
    assert not value_in_quote(0.3, "ratio", "at least one-third of the units")


def test_a_hyphenated_word_before_a_noun_is_still_its_number() -> None:
    assert value_in_quote(3, "stories", "a three-story building on the parcel")
    assert value_in_quote(1, "spaces", "a one-third party review and one space")
    assert not value_in_quote(1, "none", "a one-third party review")


def test_the_last_word_of_a_compound_number_is_not_its_value() -> None:
    assert not value_in_quote(8, "du per acre", "forty-eight units per acre")
    assert value_in_quote(48, "du per acre", "forty-eight units per acre")


def test_the_day_or_year_of_a_date_is_not_a_value() -> None:
    assert not value_in_quote(1, "miles", "allowed on July 1, 2023")
    assert not value_in_quote(2023, "years", "allowed on July 1, 2023")
    assert not value_in_quote(2023, "years", "allowed after 2023-07-01 only")
    assert value_in_quote(30, "years", "for 30 years after July 1, 2023")


def test_a_date_value_is_still_found_in_its_date_phrase() -> None:
    assert value_in_quote("2023-07-01", "none", "allowed on July 1, 2023")


def test_a_misread_fraction_on_the_real_live_local_clauses_is_flagged() -> None:
    from pathlib import Path

    from b2p.compiler.ingest import ingest
    from b2p.compiler.split import split

    statute = Path(__file__).parent / "fixtures/compiler/statutes/166.04151-2026.txt"
    clauses = split(ingest(statute), subsection="7")

    def p(clause: str, value: float, quote: str) -> Proposal:
        return proposal(
            clause_id=clause,
            field="transit_stop_distance_miles",
            value=value,
            unit="miles",
            evidence_quote=quote,
        )

    got = verify_all(
        [
            p("166.04151(7)(f)1.a.", 1, "within one-quarter mile of a transit stop"),
            p("166.04151(7)(d)3.", 3, "within three-fourths of a mile of the"),
            p("166.04151(7)(f)1.a.", 0.25, "within one-quarter mile of a transit stop"),
        ],
        clauses,
    )
    assert [v.accepted for v in got] == [True, True, True]
    assert ["value_not_in_quote" in v.flags for v in got] == [True, True, False]
    assert [v.confidence for v in got] == [0.5, 0.5, 0.81]


# Step 9 (2026-11-24): the "no rule" audit found list items whose rules quote the
# lead-in of their parent ("... may not require ... associated with:"). Each piece is
# sent with that lead-in (step 1), and it holds only text in force after the bill.
ITEM = Clause(
    id="Section 3, 553.80(7)(a)5.a.",
    text="a. Providing proof of licensure under chapter 489;",
    line_start=9,
    line_end=9,
    parent_context="The local enforcement agency may not require at any time the "
    "payment of any additional fees, charges, or expenses associated with:",
    section="553.80",
)


def test_a_quote_from_the_parent_lead_in_is_accepted_and_flagged() -> None:
    p = proposal(
        clause_id=ITEM.id,
        field="prohibited_fee_licensure_proof",
        value=True,
        unit="none",
        evidence_quote="may not require at any time the payment of any additional fees",
    )
    verdict = verify_proposal(p, {ITEM.id: ITEM})
    assert verdict.accepted
    assert "quote_from_parent" in verdict.flags


def test_a_quote_running_from_the_lead_in_into_the_item_is_accepted() -> None:
    """Step 9 audit (SB 1080 2025, s. 553.80(7)(a)5.a.-c., 2026-11-24): three rules
    quoted the lead-in and their item as one passage ("... associated with: a.
    Providing proof of licensure under chapter 489") and were rejected, so the pieces
    showed no rule though the AI had read them."""
    p = proposal(
        clause_id=ITEM.id,
        field="prohibited_fee_licensure_proof",
        value=True,
        unit="none",
        evidence_quote="the payment of any additional fees, charges, or expenses "
        "associated with: a. Providing proof of licensure under chapter 489",
    )
    verdict = verify_proposal(p, {ITEM.id: ITEM})
    assert verdict.accepted, verdict.reasons
    assert "quote_from_parent" in verdict.flags


def test_a_quote_in_neither_the_piece_nor_its_lead_in_is_still_rejected() -> None:
    p = proposal(
        clause_id=ITEM.id,
        field="prohibited_fee_licensure_proof",
        value=True,
        unit="none",
        evidence_quote="may not require any fee for a permit",
    )
    verdict = verify_proposal(p, {ITEM.id: ITEM})
    assert verdict.reasons == ["quote_not_found"]


def test_a_zero_is_stated_by_no_none_zero_or_eliminate() -> None:
    """Audit 2026-11-24: a number not in its quote is held for the reviewer, so a zero
    the text states in words must count ("no additional parking is required")."""
    for quote in (
        "no additional parking is required",
        "none are required",
        "zero spaces",
        "must eliminate parking requirements",
    ):
        assert value_in_quote(0, "spaces per ADU", quote), quote
    assert not value_in_quote(0, "spaces per ADU", "one space is required")
    assert not value_in_quote(2, "spaces per ADU", "no additional parking is required")


def test_a_number_spelled_out_in_words_is_read() -> None:
    """Audit 2026-11-24: bills spell out deadlines and distances ("within thirty
    days", "one hundred twenty days", "one thousand feet")."""
    for n, quote in (
        (30, "within thirty days"),
        (60, "sixty days after"),
        (120, "one hundred twenty days"),
        (180, "one hundred and eighty days"),
        (1000, "one thousand feet"),
        (2500, "two thousand five hundred square feet"),
        (45, "forty-five days"),
    ):
        assert value_in_quote(n, "days", quote), quote
    assert not value_in_quote(30, "days", "within twenty days")
    assert not value_in_quote(100, "days", "one hundred twenty days")
