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
    assert [v["properties"]["question"]["const"] for v in item["anyOf"]] == _ids(book)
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


def test_reference_op_on_a_field_without_a_table_is_skipped_and_logged(
    book: questions.QuestionBook, ledger: pieces.Ledger
) -> None:
    """Only a field with a local reference table may take a reference op."""
    rule = _rule(field="lot_coverage_max", unit="ratio", reference=None)
    found, row, errors = answer.parse_answer(
        _with(book, "floor_area_and_coverage", rule), _piece(ledger, B), book
    )
    assert found == []
    assert row["floor_area_and_coverage"] == "not answered"
    assert any("no local reference table" in e for e in errors)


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


def test_the_table_of_a_reference_op_comes_from_the_field_not_the_model(
    book: questions.QuestionBook, ledger: pieces.Ledger
) -> None:
    rule = _rule(reference="highest-currently-allowed-density")
    (p,), _, _ = answer.parse_answer(
        _with(book, "density", rule), _piece(ledger, B), book
    )
    assert (p.reference, p.lookup_table) == ("livelocal-max-density",) * 2


def _num(field: str, value: object, unit: str, **over: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "kind": "parameter",
        "field": field,
        "op": "set",
        "value": value,
        "unit": unit,
        "reference": None,
    }
    return _rule(**{**base, **over})


def test_stated_units_are_converted_by_code(
    book: questions.QuestionBook, ledger: pieces.Ledger
) -> None:
    """A quarter mile stays as stated in the quote; code converts it to the field's
    unit (1 mile = 1,609.344 m exactly) and says so in the note."""
    cut = _num("parking_cut_transit_m", 0.25, "mi", distance_to="transit stop")
    share = _num("parking_reduction_share", 15, "percent")
    found, _, errors = answer.parse_answer(
        _with(book, "parking", cut, share), _piece(ledger, B), book
    )
    assert errors == []
    by = {p.field: p for p in found}
    assert (by["parking_cut_transit_m"].value, by["parking_cut_transit_m"].unit) == (
        402.336,
        "m",
    )
    assert "stated 0.25 mi" in (by["parking_cut_transit_m"].note or "")
    assert by["parking_cut_transit_m"].distance_column == "walk_dist_m"
    assert (
        by["parking_reduction_share"].value,
        by["parking_reduction_share"].unit,
    ) == (
        0.15,
        "ratio",
    )


def test_hub_distance_picks_the_hub_column(
    book: questions.QuestionBook, ledger: pieces.Ledger
) -> None:
    cut = _num(
        "parking_cut_transit_m", 0.5, "mi", distance_to="major transportation hub"
    )
    (p,), _, _ = answer.parse_answer(
        _with(book, "parking", cut), _piece(ledger, B), book
    )
    assert (p.value, p.distance_column) == (804.672, "hub_dist_m")


def test_schema_locks_field_unit_type_and_op_per_question(
    book: questions.QuestionBook,
) -> None:
    fmt = answer.response_format(book)
    items = fmt["json_schema"]["schema"]["properties"]["answers"]["items"]
    by_q = {v["properties"]["question"]["const"]: v for v in items["anyOf"]}
    assert set(by_q) == set(_ids(book))
    rules = by_q["density"]["properties"]["rules"]["items"]["anyOf"]
    (density,) = [
        r
        for r in rules
        if r["properties"]["field"]["const"] == "max_density_du_per_acre"
    ]
    props = density["properties"]
    assert "reference" not in props
    assert "reference" in props["op"]["enum"]
    assert props["value"]["type"] == ["number", "null"]
    assert props["unit"]["enum"][0] == "du per acre"
    height = by_q["height"]["properties"]["rules"]["items"]["anyOf"]
    stories = next(
        r for r in height if r["properties"]["field"]["const"] == "height_max_stories"
    )
    assert stories["properties"]["value"]["type"] == ["integer", "null"]
    bools = by_q["approval_pathway"]["properties"]["rules"]["items"]["anyOf"]
    by_right = next(
        r for r in bools if r["properties"]["field"]["const"] == "approval_by_right"
    )
    assert by_right["properties"]["op"]["enum"] == ["set"]
    assert by_right["properties"]["value"]["type"] == "boolean"
    parking = by_q["parking"]["properties"]["rules"]["items"]["anyOf"]
    cut = next(
        r
        for r in parking
        if r["properties"]["field"]["const"] == "parking_cut_transit_m"
    )
    assert "distance_to" in cut["required"]
    catch = by_q[answer.CATCH_ALL]["properties"]["rules"]["items"]
    assert catch["properties"]["field"]["pattern"] == "^[a-z][a-z0-9_]*$"


def test_a_number_op_on_a_true_false_field_is_skipped(
    book: questions.QuestionBook, ledger: pieces.Ledger
) -> None:
    rule = _num("approval_by_right", True, "none", op="at_least")
    found, _, errors = answer.parse_answer(
        _with(book, "approval_pathway", rule), _piece(ledger, B), book
    )
    assert found == []
    assert any("op at_least" in e for e in errors)


def test_floor_and_cap_only_for_fields_with_a_value_today() -> None:
    """at_least and at_most bound a parcel's value today (b2p.scenario); a field
    without one (a distance, share or term the bill sets) is set, never bounded."""
    from b2p import scenario
    from b2p.fields import REGISTRY

    today = (
        set(scenario.BASELINE_FIELD.values())
        | set(scenario.TODAY_COPIES)
        | {"max_density_du_per_acre"}
    )
    numbers = {n for n, s in REGISTRY.items() if s.value_type in ("number", "int")}
    assert numbers & today == answer.LIMIT_FIELDS
    assert answer.field_ops("parking_cut_transit_m", ["set", "at_most"]) == ["set"]
    assert answer.field_ops("affordability_share", ["set", "at_least"]) == ["set"]
    assert answer.field_ops("height_max_stories", list(answer._OPS)) == list(
        answer._OPS
    )


def test_floor_without_a_number_is_skipped_and_stop_and_hub_do_not_conflict(
    book: questions.QuestionBook, ledger: pieces.Ledger
) -> None:
    rule = _rule(op="at_least", reference=None)
    found, _, errors = answer.parse_answer(
        _with(book, "density", rule), _piece(ledger, B), book
    )
    assert found == []
    assert any("needs a number value" in e for e in errors)
    stop = _prop(
        B, 402.336, field="parking_cut_transit_m", distance_column="walk_dist_m"
    )
    hub = _prop(B, 804.672, field="parking_cut_transit_m", distance_column="hub_dist_m")
    assert answer.conflicts([stop, hub]) == []
