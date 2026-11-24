"""Tests for piece-by-piece, question-by-question answering.

Every piece of a bill is sent once with every question and the catch-all; the answer
must say, for each question, whether the piece holds a rule for it. A question left
out is "not answered", never "no rule". Two pieces giving one field different values
make a conflict a person must approve. Written first by the lead for step 4 of the
extraction proof plan (2026-11-23).
"""

import json
from pathlib import Path
from typing import Any

import pytest
from b2p.compiler import answer, pieces, questions
from b2p.compiler.provider import AnswerError, ChatRequest, Target
from b2p.compiler.verify import verify_all

FIX = Path(__file__).parent / "fixtures"
TARGET = Target(host="test.invalid", model="fake", sampling={"temperature": 0})
B = "Section 1, 125.01055(7)(b)"


@pytest.fixture(scope="module")
def book() -> questions.QuestionBook:
    return questions.load()


@pytest.fixture(scope="module")
def ledger() -> pieces.Ledger:
    html = (FIX / "compiler/bills/sb1730-2025-er.html").read_text("utf-8")
    return pieces.build_pieces(pieces.html_marked_lines(html), source="html")


def _piece(ledger: pieces.Ledger, pid: str) -> pieces.Piece:
    return next(p for p in ledger.pieces if p.id == pid)


def _ids(book: questions.QuestionBook) -> list[str]:
    return [q.id for q in book.questions] + [answer.CATCH_ALL]


def _none(book: questions.QuestionBook) -> list[dict[str, Any]]:
    return [{"question": q, "found": False, "rules": []} for q in _ids(book)]


def _rule(**over: Any) -> dict[str, Any]:
    rule: dict[str, Any] = {
        "kind": "principle",
        "field": "max_density_du_per_acre",
        "op": "reference",
        "value": None,
        "unit": "du per acre",
        "reference": "livelocal-max-density",
        "threshold": False,
        "narrowing": None,
        "evidence_quote": "the highest currently allowed density",
        "confidence": 0.9,
        "note": None,
    }
    rule.update(over)
    return rule


def _with(book: questions.QuestionBook, qid: str, *rules: dict[str, Any]) -> Any:
    out = _none(book)
    for item in out:
        if item["question"] == qid:
            item["found"], item["rules"] = True, list(rules)
    return {"answers": out}


def test_request_asks_every_question_and_the_catch_all(
    book: questions.QuestionBook, ledger: pieces.Ledger
) -> None:
    req = answer.build_request(_piece(ledger, B), book, TARGET)
    schema = req.response_format["json_schema"]["schema"]  # type: ignore[index]
    item = schema["properties"]["answers"]["items"]
    assert item["properties"]["question"]["enum"] == _ids(book)
    for q in book.questions:
        assert f"[{q.id}]" in req.system
    assert f"[{answer.CATCH_ALL}]" in req.system
    # Fields the old prompt hid (parking) are named under the question that asks them.
    assert "parking_reduction_share" in req.system
    assert req.prompt_version == answer.PROMPT_VERSION
    assert req.clause_id == B


def test_request_sends_after_text_and_marks_deleted_words(
    book: questions.QuestionBook, ledger: pieces.Ledger
) -> None:
    struck = next(p for p in ledger.pieces if p.deleted)
    req = answer.build_request(
        struck, book, TARGET, outside={"125.01055(7)(h)": "A proposed development"}
    )
    assert struck.after.strip()[:40] in req.user
    assert "not law" in req.user
    assert struck.deleted[0] in req.user
    assert "125.01055(7)(h): A proposed development" not in req.user  # not cited here


def test_answer_with_every_question_fills_the_coverage_row(
    book: questions.QuestionBook, ledger: pieces.Ledger
) -> None:
    piece = _piece(ledger, B)
    quote = piece.after.split("density")[0][-20:] + "density"
    found, row, errors = answer.parse_answer(
        _with(book, "density", _rule(evidence_quote=quote)), piece, book
    )
    assert errors == []
    assert set(row) == set(_ids(book))
    assert row["density"] == "rules"
    assert row["parking"] == "none"
    (p,) = found
    assert (p.question, p.op, p.reference, p.clause_id) == (
        "density",
        "reference",
        "livelocal-max-density",
        B,
    )


def test_a_question_left_out_is_not_answered(
    book: questions.QuestionBook, ledger: pieces.Ledger
) -> None:
    data = {"answers": [a for a in _none(book) if a["question"] != "height"]}
    _, row, errors = answer.parse_answer(data, _piece(ledger, B), book)
    assert row["height"] == "not answered"
    assert any("height" in e for e in errors)


def test_found_without_a_rule_is_not_answered(
    book: questions.QuestionBook, ledger: pieces.Ledger
) -> None:
    _, row, errors = answer.parse_answer(
        _with(book, "density"), _piece(ledger, B), book
    )
    assert row["density"] == "not answered"
    assert errors


def test_reference_op_without_a_table_is_skipped_and_logged(
    book: questions.QuestionBook, ledger: pieces.Ledger
) -> None:
    found, row, errors = answer.parse_answer(
        _with(book, "density", _rule(reference=None)), _piece(ledger, B), book
    )
    assert found == []
    assert row["density"] == "not answered"
    assert any("reference" in e for e in errors)


def test_field_of_another_question_is_kept_with_a_note(
    book: questions.QuestionBook, ledger: pieces.Ledger
) -> None:
    found, _, _ = answer.parse_answer(
        _with(book, "height", _rule()), _piece(ledger, B), book
    )
    (p,) = found
    assert p.note and "not a field of question height" in p.note


def test_catch_all_rule_is_kept(
    book: questions.QuestionBook, ledger: pieces.Ledger
) -> None:
    rule = _rule(
        kind="parameter",
        field="notice_days",
        op="set",
        value=30,
        unit="days",
        reference=None,
    )
    found, row, _ = answer.parse_answer(
        _with(book, answer.CATCH_ALL, rule), _piece(ledger, B), book
    )
    assert row[answer.CATCH_ALL] == "rules"
    assert found[0].question == answer.CATCH_ALL


def test_answer_all_asks_every_piece_once(
    book: questions.QuestionBook, ledger: pieces.Ledger
) -> None:
    seen: list[str] = []

    def ask(req: ChatRequest) -> dict[str, object]:
        seen.append(req.clause_id)
        return {"answers": _none(book)}

    result = answer.answer_all(ledger, book, ask, TARGET)
    assert seen == [p.id for p in ledger.pieces]
    assert len(result.coverage) == len(ledger.pieces)
    assert all(s == "none" for row in result.coverage.values() for s in row.values())
    assert result.counts["not answered"] == 0


def test_a_bad_answer_leaves_its_piece_not_answered(
    book: questions.QuestionBook, ledger: pieces.Ledger
) -> None:
    def ask(req: ChatRequest) -> dict[str, object]:
        if req.clause_id == B:
            raise AnswerError("not JSON")
        return {"answers": _none(book)}

    result = answer.answer_all(ledger, book, ask, TARGET)
    assert set(result.coverage[B].values()) == {"not answered"}
    assert result.counts["not answered"] == len(_ids(book))


def _prop(pid: str, value: object, **over: Any) -> answer.PieceProposal:
    base: dict[str, Any] = {
        "clause_id": pid,
        "question": "height",
        "kind": "parameter",
        "field": "height_max_stories",
        "op": "set",
        "value": value,
        "unit": "stories",
        "evidence_quote": "q",
        "confidence": 0.9,
    }
    base.update(over)
    return answer.PieceProposal(**base)


def test_different_values_for_one_field_need_approval() -> None:
    a = "Section 1, 125.01055(7)(d)1."
    b = "Section 1, 125.01055(7)(d)3."
    found = answer.conflicts([_prop(a, 3), _prop(b, 10)])
    (c,) = found
    assert c.field == "height_max_stories"
    assert {v.piece for v in c.values} == {a, b}
    assert c.approved is False


def test_same_value_or_other_statute_or_narrowing_is_no_conflict() -> None:
    county = "Section 1, 125.01055(7)(d)1."
    city = "Section 2, 166.04151(7)(d)1."
    narrow = {"use_codes": [], "zoning_classes": ["historic"]}
    assert answer.conflicts([_prop(county, 3), _prop(county + "a.", 3)]) == []
    assert answer.conflicts([_prop(county, 3), _prop(city, 10)]) == []
    narrowed = _prop(county, 10, narrowing=narrow)
    assert answer.conflicts([_prop(county, 3), narrowed]) == []


def test_pieces_as_clauses_reject_a_quote_from_struck_words(
    ledger: pieces.Ledger,
) -> None:
    struck = next(p for p in ledger.pieces if p.deleted and p.after.strip())
    word = next(w for w in struck.deleted if w.strip() and w not in struck.after)
    clauses = answer.as_clauses(ledger)
    assert [c.id for c in clauses] == [p.id for p in ledger.pieces]
    good = _prop(struck.id, 1, evidence_quote=struck.after.strip()[:30])
    bad = _prop(struck.id, 1, evidence_quote=word.strip())
    verdicts = verify_all([good, bad], clauses)
    assert [v.accepted for v in verdicts] == [True, False]


def test_recording_key_changes_with_the_question_file(
    book: questions.QuestionBook, ledger: pieces.Ledger
) -> None:
    piece = _piece(ledger, B)
    other = book.model_copy(deep=True)
    other.questions[0].ask += " (changed)"
    k1 = answer.build_request(piece, book, TARGET).key
    k2 = answer.build_request(piece, other, TARGET).key
    assert k1 != k2
    assert json.loads(json.dumps(answer.build_request(piece, book, TARGET).sampling))


def _draft_rule(rid: str, clause: str, value: object, status: str = "pending") -> Any:
    from b2p.rules import Citation, Rule

    return Rule(
        id=rid,
        kind="parameter",
        field="height_max_stories",
        value=value,
        unit="stories",
        citation=Citation(clause=clause),
        evidence_quote="q",
        confidence=0.9,
        status=status,  # type: ignore[arg-type]
        op="at_least",
    )


def test_rule_conflicts_are_found_in_the_draft_and_need_a_person() -> None:
    d1 = "Section 1, 125.01055(7)(d)1."
    d3 = "Section 1, 125.01055(7)(d)3."
    rules = [_draft_rule("r001", d1, 3), _draft_rule("r002", d3, 10)]
    (c,) = answer.rule_conflicts(rules)
    assert (c.field, c.section, c.rule_ids, c.resolved) == (
        "height_max_stories",
        "125.01055",
        ["r001", "r002"],
        False,
    )
    # Rejecting one side, or a person approving both, resolves it.
    rejected = [rules[0], _draft_rule("r002", d3, 10, "rejected")]
    assert answer.rule_conflicts(rejected) == []
    both = [
        _draft_rule("r001", d1, 3, "approved"),
        _draft_rule("r002", d3, 10, "edited"),
    ]
    assert [c.resolved for c in answer.rule_conflicts(both)] == [True]
