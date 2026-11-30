"""Tests for the HB 399 (2026) live-test fixes in the bill compiler (job J2, fix
round 1, 2026-11-30): bill metadata (amended sections, per-section effective dates,
a sunset scoped to one section) and the review flags that keep a risky draft rule
from being approved by default. Texts are short snippets of the enrolled bill.
"""

import datetime as dt
from pathlib import Path
from typing import Any

from b2p.compiler import answer, assemble, ingest, pieces, questions
from b2p.compiler.provider import RECORDED_TARGET, ChatRequest, Target
from b2p.rules import Citation, Rule, load_rules
from test_compiler_compile_pieces import BILL, D1, Blocked, _asker

TARGET = Target(host="test.invalid", model="fake", sampling={"temperature": 0})
DASH = "\u2014"
HB399 = f"""An act relating to land use and development regulations; providing \
effective dates.
Be It Enacted by the Legislature of the State of Florida:
Section 1. Effective January 1, 2027, subsection (9) of section 125.022, Florida \
Statutes, is renumbered as subsection (10), and a new subsection (9) is added to that \
section to read:
125.022 Development permits and orders.{DASH}
(9) The amount of any application fee must reasonably relate to the costs.
Section 2. Effective January 1, 2027, subsection (9) of section 166.033, Florida \
Statutes, is renumbered as subsection (10), and a new subsection (9) is added to that \
section to read:
166.033 Development permits and orders.{DASH}
(9) The fee may not be based on a percentage of construction costs.
Section 3. Effective January 1, 2027, paragraph (j) is added to subsection (2) of \
section 163.31777, Florida Statutes, to read:
163.31777 Public schools interlocal agreement.{DASH}
(2)(j) Reasonable access, where available, to public easements.
Section 4. Section 163.31803, Florida Statutes, is created to read:
163.31803 Large destination resorts.{DASH}
(3) A local government must administratively approve any application.
(4) This section expires July 1, 2031.
Section 5. Section 163.31804, Florida Statutes, is created to read:
163.31804 Permits or other approval for facilities that process compost.{DASH}
(1) A permit may not be conditioned on a road expansion.
Section 6. Effective January 1, 2027, subsection (7) is added to section 163.3194, \
Florida Statutes, to read:
163.3194 Legal status of comprehensive plan.{DASH}
(7)(a) Plans must include factors for assessing compatibility.
Section 7. Effective January 1, 2027, section 553.382, Florida Statutes, is amended \
to read:
553.382 Placement of certain housing.{DASH}Housing may not be denied a permit.
Section 8. Effective January 1, 2027, section 553.385, Florida Statutes, is created \
to read:
553.385 Zoning of off-site constructed residential dwellings; parity.{DASH}
(1) Words.
Section 9. Except as otherwise expressly provided in this act, this act shall take \
effect upon becoming a law.
"""
LAW = "upon becoming a law"


def _meta() -> ingest.BillMetadata:
    return ingest.detect_metadata(HB399, ingest.detect_format(HB399))


# BUG-10
def test_sections_a_bill_adds_to_are_amended_sections() -> None:
    meta = _meta()
    assert sorted(meta.amended_sections) == [
        "125.022",
        "163.31777",
        "163.3194",
        "166.033",
        "553.382",
    ]
    assert meta.created_sections == ["163.31803", "163.31804", "553.385"]


# BUG-11
def test_each_bill_section_gets_its_own_effective_date() -> None:
    meta = _meta()
    day = "2027-01-01"
    assert meta.section_effective == {
        "1": day,
        "2": day,
        "3": day,
        "4": LAW,
        "5": LAW,
        "6": day,
        "7": day,
        "8": day,
        "9": LAW,
    }
    # The sections differ, so no one date stands for the whole act.
    assert meta.effective_date is None


def test_one_date_for_every_section_is_the_act_date() -> None:
    text = (
        "Section 1. Effective July 1, 2026, section 125.022, Florida Statutes, is "
        "amended to read:\n125.022 Permits.\u2014Words.\n"
        "Section 2. This act shall take effect July 1, 2026.\n"
    )
    meta = ingest.detect_metadata(text, "bill")
    assert meta.section_effective == {"1": "2026-07-01", "2": "2026-07-01"}
    assert meta.effective_date == dt.date(2026, 7, 1)


def test_a_bill_without_section_dates_keeps_no_section_list() -> None:
    text = "Section 1. Words.\nSection 2. This act shall take effect July 1, 2026."
    meta = ingest.detect_metadata(text, "bill")
    assert meta.section_effective == {}
    assert meta.effective_date == dt.date(2026, 7, 1)


# BUG-21
def test_a_section_sunset_names_its_section_and_stays_out_of_the_source() -> None:
    meta = _meta()
    assert meta.sunset_date == dt.date(2031, 7, 1)
    assert meta.sunset_scope == "s. 163.31803"
    bill = ingest.ingest_text(HB399)
    assert bill.metadata.sunset_scope == "s. 163.31803"
    assert assemble._source([bill]).sunset_date is None


def test_an_act_sunset_is_the_source_sunset() -> None:
    text = "Section 1. Words.\nSection 2. This act expires July 1, 2031."
    bill = ingest.ingest_text(text)
    assert bill.metadata.sunset_scope is None
    assert assemble._source([bill]).sunset_date == dt.date(2031, 7, 1)


def _piece(pid: str, after: str, parent: str = "") -> pieces.Piece:
    section = pid.split(", ", 1)[1].split("(", 1)[0] if ", " in pid else None
    return pieces.Piece(
        id=pid,
        section=section,
        line_start=1,
        line_end=2,
        pages=[1],
        text=after,
        parent_context=parent,
        before="",
        after=after,
        changed=True,
        inserted=[],
        deleted=[],
    )


def _ledger(*ps: pieces.Piece) -> pieces.Ledger:
    return pieces.Ledger(source="html", pieces=list(ps), uncovered=[], warnings=[])


def _raw(field: str, value: object, quote: str, **over: Any) -> dict[str, Any]:
    rule: dict[str, Any] = {
        "kind": "parameter",
        "field": field,
        "op": "set",
        "value": value,
        "unit": "none",
        "reference": None,
        "threshold": False,
        "narrowing": None,
        "evidence_quote": quote,
        "confidence": 0.9,
        "note": None,
    }
    rule.update(over)
    return rule


def _parse(qid: str, piece: pieces.Piece, *rules: dict[str, Any]) -> Any:
    book = questions.load()
    items = [
        {"question": q, "found": q == qid, "rules": list(rules) if q == qid else []}
        for q in [x.id for x in book.questions] + [answer.CATCH_ALL]
    ]
    return answer.parse_answer({"answers": items}, piece, book)


def _code(*ps: pieces.Piece) -> list[answer.PieceProposal]:
    return answer._code_rules(_ledger(*ps), [], questions.load())


def test_code_writes_a_section_effective_date_the_readers_missed() -> None:
    s1 = _piece(
        "Section 1",
        "Section 1. Effective January 1, 2027, subsection (9) of section 125.022, "
        "Florida Statutes, is renumbered as subsection (10), and a new subsection "
        "(9) is added to that section to read:",
    )
    (p,) = _code(s1)
    assert (p.field, p.value, p.votes) == ("effective_date", "2027-01-01", ["code"])
    assert p.evidence_quote == "Effective January 1, 2027"


def test_the_upon_becoming_law_rule_names_the_sections_without_a_date() -> None:
    s1 = _piece("Section 1", "Effective January 1, 2027, section 1.01 is amended:")
    s4 = _piece("Section 4", "Section 163.31803, Florida Statutes, is created to read:")
    s5 = _piece("Section 5", "Section 163.31804, Florida Statutes, is created to read:")
    s9 = _piece(
        "Section 9",
        "Except as otherwise expressly provided in this act, this act shall take "
        "effect upon becoming a law.",
    )
    rules = {p.clause_id: p for p in _code(s1, s4, s5, s9)}
    assert "Sections 4, 5 and 9" in (rules["Section 9"].note or "")


def test_a_section_sunset_rule_says_it_covers_that_section_only() -> None:
    piece = _piece("Section 4, 163.31803(4)", "(4) This section expires July 1, 2031.")
    rule = _raw(
        "sunset_date",
        "2031-07-01",
        "This section expires July 1, 2031",
        kind="date",
    )
    (p,), _, _ = _parse("dates", piece, rule)
    assert p.field == "sunset_date"
    assert "s. 163.31803 only" in (p.note or "")


# BUG-20
RESORT = (
    "(3) A local government must administratively approve, without further action by "
    "the local government or any quasi-judicial or administrative reviewing body, any "
    "application for a minor special exception or variance submitted by a large "
    "destination resort for the maintenance of an existing structure."
)


def test_a_narrow_by_right_rule_needs_review() -> None:
    piece = _piece("Section 4, 163.31803(3)", RESORT)
    quote = (
        "A local government must administratively approve, without further action "
        "by the local government or any quasi-judicial or administrative reviewing "
        "body, any application for a minor special exception or variance"
    )
    rule = _raw(
        "approval_by_right",
        True,
        quote,
        note="Applies to minor special exceptions or variances for large "
        "destination resorts.",
    )
    (p,), _, errors = _parse("approval_pathway", piece, rule)
    assert errors == []
    assert p.field == "approval_by_right"
    joined = " / ".join(p.review)
    assert "the engine reads approval_by_right" in joined
    assert "narrow scope: check before approve" in joined
    assert (
        "(large destination resort and minor special exception and variance)" in joined
    )


def _drule(rid: str, note: str | None, status: str = "pending") -> Rule:
    return Rule(
        id=rid,
        kind="parameter",
        field="approval_by_right",
        value=True,
        unit="none",
        citation=Citation(clause="Section 4, 163.31803(3)"),
        evidence_quote="q",
        confidence=0.9,
        status=status,  # type: ignore[arg-type]
        note=note,
    )


def test_a_rule_that_needs_review_is_held_until_a_person_decides() -> None:
    note = f"{answer.NEEDS_REVIEW}: the engine reads approval_by_right"
    (c,) = answer.rule_conflicts([_drule("r001", note)])
    assert (c.kind, c.rule_ids, c.resolved) == ("review", ["r001"], False)
    (c,) = answer.rule_conflicts([_drule("r001", note, "approved")])
    assert c.resolved
    assert answer.rule_conflicts([_drule("r001", note, "rejected")]) == []
    # An older draft without the flag holds nothing.
    assert answer.rule_conflicts([_drule("r001", "found by a, b")]) == []


def test_the_draft_note_carries_the_review_reasons(tmp_path: Path) -> None:
    ids = [q.id for q in questions.load().questions] + [answer.CATCH_ALL]
    fact = _raw("approval_by_right", True, "the proposed development")
    log, out = _compile(tmp_path, _asker(ids, {D1: ("approval_pathway", [fact])}))
    assert log.status == "ok", log.error
    notes = [r.note or "" for r in load_rules(out).rules]
    assert any(f"{answer.NEEDS_REVIEW}: " in n for n in notes), notes


# BUG-24
def test_a_ban_field_false_for_may_not_wording_gets_a_polarity_flag() -> None:
    piece = _piece(
        "Section 1, 125.022(9)",
        "(9) The fee may not be based on a percentage of construction costs.",
    )
    rule = _raw(
        "fee_valuation_basis_prohibited",
        False,
        "The fee may not be based on a percentage of construction costs",
    )
    (p,), _, _ = _parse("fees_exactions", piece, rule)
    joined = " / ".join(p.review)
    assert "polarity" in joined
    assert "yes/no rule" in joined


def test_a_ban_field_true_for_may_not_wording_has_no_polarity_flag() -> None:
    piece = _piece(
        "Section 5, 163.31804(2)",
        "(2) An existing permit may not be revoked by the local government.",
    )
    rule = _raw(
        "compost_facility_permit_revocation_ban",
        True,
        "An existing permit may not be revoked by the local government",
    )
    (p,), _, _ = _parse(answer.CATCH_ALL, piece, rule)
    assert not any("polarity" in r for r in p.review)
    # Every yes/no rule still waits for a person.
    assert any("yes/no rule" in r for r in p.review)


def test_a_text_rule_outside_the_engine_needs_no_review() -> None:
    piece = _piece("Section 1, 125.022(9)", "(9) The fee must relate to the costs.")
    rule = _raw("fee_cost_relation", "relate to the costs", "must relate to the costs")
    (p,), _, _ = _parse("fees_exactions", piece, rule)
    assert p.review == []


# BUG-18
KEYS = (
    "Any such housing unit may not be placed on a mobile home lot without the prior "
    "written approval of the park owner. Any such housing unit must continue to meet "
    "all requirements associated with the permit allocation system of the Florida "
    "Keys Area of Critical State Concern."
)


def test_an_exempt_field_from_a_duty_sentence_is_flagged() -> None:
    piece = _piece("Section 7, 553.382", KEYS)
    rule = _raw(
        "exempt_critical_state_concern",
        False,
        "must continue to meet all requirements associated with the permit "
        "allocation system of the Florida Keys Area of Critical State Concern",
        kind="exemption",
    )
    (p,), _, _ = _parse("exclusions", piece, rule)
    assert any("no exemption words" in r for r in p.review)


def _compile(tmp_path: Path, ask: Any, custom: Any = ()) -> Any:
    out = tmp_path / "draft.yaml"
    log = assemble.compile_bill(
        [BILL],
        ask,
        provider="fake",
        model="fake",
        target=RECORDED_TARGET,
        rules_id="sb1730-pieces",
        title="SB 1730 pieces",
        out=out,
        statute_cache=tmp_path / "cache",
        handlers=[Blocked()],
        pieces=True,
        custom=list(custom),
    )
    return log, out


def test_the_front_matter_is_not_asked(tmp_path: Path) -> None:
    ids = [q.id for q in questions.load().questions] + [answer.CATCH_ALL]
    asked: list[str] = []
    inner = _asker(ids, {})

    def ask(req: ChatRequest) -> dict[str, object]:
        asked.append(req.clause_id)
        return inner(req)

    log, _ = _compile(tmp_path, ask)
    assert pieces.FRONT not in asked
    assert set(log.coverage_table[pieces.FRONT].values()) == {"none"}


def test_near_copy_scope_rules_of_one_section_collapse_into_one(
    tmp_path: Path,
) -> None:
    ids = [q.id for q in questions.load().questions] + [answer.CATCH_ALL]
    scope = _raw("local_government", "Local government", "the proposed", kind="scope")
    lower = _raw("local_government", "local  government", "the proposed", kind="scope")
    other = "Section 1, 125.01055(7)(d)2."
    q = "scope_jurisdiction"
    ask = _asker(ids, {D1: (q, [scope]), other: (q, [lower])})
    log, out = _compile(tmp_path, ask)
    assert log.status == "ok", log.error
    rules = [r for r in load_rules(out).rules if r.field == "local_government"]
    assert len(rules) == 1, [(r.citation.clause, r.value) for r in rules]
    assert rules[0].value == "Local government"
    assert other in (rules[0].note or "")


# BUG-17
OWNER = questions.CustomQuestion(
    id="custom_owner_occupancy",
    ask="Does the bill stop a local government from requiring owner occupancy?",
    answer="yes_no",
)


def test_a_custom_yes_no_answer_must_be_true_or_false(tmp_path: Path) -> None:
    book = questions.with_custom(questions.load(), [OWNER])
    ids = [q.id for q in book.questions] + [answer.CATCH_ALL]
    words = _raw(OWNER.id, "the proposed development", "the proposed development")
    log, out = _compile(tmp_path, _asker(ids, {D1: (OWNER.id, [words])}), [OWNER])
    assert log.status == "failed" or all(
        r.status == "rejected" for r in load_rules(out).rules if r.field == OWNER.id
    )
    assert any("custom_yes_no_not_true_or_false" in r["codes"] for r in log.rejected)


def test_a_custom_yes_answer_in_words_becomes_true(tmp_path: Path) -> None:
    book = questions.with_custom(questions.load(), [OWNER])
    ids = [q.id for q in book.questions] + [answer.CATCH_ALL]
    yes = _raw(OWNER.id, "yes", "the proposed development")
    log, out = _compile(tmp_path, _asker(ids, {D1: (OWNER.id, [yes])}), [OWNER])
    assert log.status == "ok", log.error
    (rule,) = [r for r in load_rules(out).rules if r.field == OWNER.id]
    assert rule.value is True


def test_the_custom_question_prompt_asks_for_the_rule_itself() -> None:
    book = questions.with_custom(questions.load(), [OWNER])
    text = answer.build_system_prompt(book)
    assert "states the asked rule itself" in text
    assert "JSON true or false" in text


# BUG-22
def test_the_prompt_asks_for_each_number_and_condition_as_its_own_rule() -> None:
    text = answer.build_system_prompt(questions.load())
    assert "one rule per number" in text
    assert "own rule" in text
    assert answer.PROMPT_VERSION == "pieces-v7"


# Round 2 (reviewer low notes, 2026-11-30)
def test_a_custom_yes_read_from_words_is_held_like_a_json_bool(
    tmp_path: Path,
) -> None:
    book = questions.with_custom(questions.load(), [OWNER])
    ids = [q.id for q in book.questions] + [answer.CATCH_ALL]
    yes = _raw(OWNER.id, "yes", "the proposed development")
    log, out = _compile(tmp_path, _asker(ids, {D1: (OWNER.id, [yes])}), [OWNER])
    assert log.status == "ok", log.error
    (rule,) = [r for r in load_rules(out).rules if r.field == OWNER.id]
    assert f"{answer.NEEDS_REVIEW}: " in (rule.note or "")
    assert "yes/no rule" in (rule.note or "")


def test_collapsed_scope_rules_keep_every_members_review_reasons() -> None:
    from b2p.compiler.verify import Verdict

    plain = _piece("Section 4, 163.31803(1)", "(1) A local government must act.")
    narrow = _piece(
        "Section 4, 163.31803(3)",
        "(3) A local government must approve a variance for a large destination "
        "resort.",
    )
    rule = _raw("local_government", "local government", "A local government")
    rule["kind"] = "scope"
    (a,), _, _ = _parse("scope_jurisdiction", plain, rule)
    (b,), _, _ = _parse("scope_jurisdiction", narrow, rule)
    assert a.review == [] and b.review
    verdicts = [
        Verdict(proposal=p, accepted=True, reasons=[], flags=[], confidence=0.9)
        for p in (a, b)
    ]
    (kept,) = assemble.collapse_scope(verdicts)
    assert kept.proposal.clause_id == plain.id
    assert kept.proposal.review == b.review


# J10 final round (2026-11-30, BUG-24): a yes/no read from words ("no") gets the same
# ban polarity check a JSON bool gets.
def test_a_ban_answered_no_in_words_gets_the_polarity_flag() -> None:
    piece = _piece(
        "Section 1, 125.022(9)",
        "(9) The fee may not be based on a percentage of construction costs.",
    )
    rule = _raw(
        "fee_valuation_basis_prohibited",
        False,
        "The fee may not be based on a percentage of construction costs",
    )
    (parsed,), _, _ = _parse("fees_exactions", piece, rule)
    ban = questions.CustomQuestion(
        id="custom_fee_basis",
        ask="Does the bill ban a percentage fee?",
        answer="yes_no",
    )
    words = parsed.model_copy(update={"value": "no", "review": [], "question": ban.id})
    (out,) = assemble._custom_yes_no([words], [ban])
    assert out.value is False
    assert any("polarity" in r for r in out.review), out.review
    assert any("yes/no rule" in r for r in out.review)
