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
from b2p.compiler.verify import normalize_ws, verify_all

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


def test_request_sends_the_definitions_and_the_paragraphs_the_piece_cites(
    ledger: pieces.Ledger, book: questions.QuestionBook
) -> None:
    """Plan step 1: each piece goes with its parents, the bill's definitions and any
    paragraph of the bill it points to, all found by code (audit 2026-11-24: they
    were found but never sent)."""
    inside = {p.id: p.after for p in ledger.pieces}
    for pid, ids in (
        ("Section 1, 125.01055(9)(a)", "refers_to"),
        ("Section 1, 125.01055(7)(a)", "definitions"),
    ):
        piece = _piece(ledger, pid)
        ref = getattr(piece, ids)[0]
        req = answer.build_request(piece, book, TARGET, inside=inside)
        assert f"{ref}: {inside[ref][:60]}" in " ".join(req.user.split())
        # Without the bill's pieces neither is sent, and the key changes with them.
        bare = answer.build_request(piece, book, TARGET)
        assert f"{ref}: " not in bare.user
        assert bare.key != req.key


def test_answer_all_sends_each_piece_its_context(
    ledger: pieces.Ledger, book: questions.QuestionBook
) -> None:
    seen: list[str] = []

    def ask(request: ChatRequest) -> dict[str, object]:
        seen.append(request.user)
        return {"answers": _none(book)}

    piece = _piece(ledger, "Section 1, 125.01055(9)(a)")
    cited = _piece(ledger, piece.refers_to[0])
    small = pieces.Ledger(
        source=ledger.source, pieces=[piece, cited], uncovered=[], warnings=[]
    )
    answer.answer_all(small, book, ask, TARGET, workers=1)
    assert f"{cited.id}: {cited.after[:60]}" in " ".join(seen[0].split())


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
    # Pieces are read in parallel (step 6): each once, in any order. The front
    # matter (title summary) is not law and is not asked (fix round 1, 2026-11-30).
    assert sorted(seen) == sorted(p.id for p in ledger.pieces if p.id != pieces.FRONT)
    assert list(result.coverage) == [p.id for p in ledger.pieces]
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


def test_a_percent_income_cap_is_percent_of_ami(
    book: questions.QuestionBook, ledger: pieces.Ledger
) -> None:
    """ "120 percent of the median income" stated in percent is the field's percent of
    AMI, kept as 120, not rejected as a wrong unit (step 8, SB 102 2023, 2026-11-24)."""
    cap = _num("income_cap_ami_pct", 120, "percent")
    (p,), _, errors = answer.parse_answer(
        _with(book, "income_limit", cap), _piece(ledger, B), book
    )
    assert errors == []
    assert (p.value, p.unit) == (120, "percent of AMI")


def test_an_elided_quote_becomes_the_passage_it_spans(
    book: questions.QuestionBook, ledger: pieces.Ledger
) -> None:
    """A quote joined with "..." whose parts appear in order in the piece is replaced
    by the contiguous passage from the first part to the last, so it verifies; 48
    rules were rejected for this on the step 8 bills (2026-11-24)."""
    rule = _rule(
        evidence_quote="A county may not restrict the density ... below the highest "
        "currently allowed"
    )
    (p,), _, errors = answer.parse_answer(
        _with(book, "density", rule), _piece(ledger, B), book
    )
    assert errors == []
    assert p.evidence_quote == (
        "A county may not restrict the density of a proposed development authorized "
        "under this subsection below the highest currently allowed"
    )
    assert "elided" in (p.note or "")
    (v,) = verify_all([p], answer.as_clauses(ledger))
    assert "quote_not_found" not in v.reasons


def test_an_elided_quote_out_of_order_is_left_for_the_verifier(
    book: questions.QuestionBook, ledger: pieces.Ledger
) -> None:
    quote = "below the highest currently allowed ... A county may not restrict"
    (p,), _, _ = answer.parse_answer(
        _with(book, "density", _rule(evidence_quote=quote)), _piece(ledger, B), book
    )
    assert p.evidence_quote == quote


def test_a_free_named_percent_becomes_a_ratio(
    book: questions.QuestionBook, ledger: pieces.Ledger
) -> None:
    """A name of the model's own stated in percent is kept as a ratio, the unit every
    share field uses (step 8: 20 percent written as 20, key 0.2)."""
    share = _num("bonus_share_of_units", 20, "percent")
    (p,), _, errors = answer.parse_answer(
        _with(book, answer.CATCH_ALL, share), _piece(ledger, B), book
    )
    assert errors == []
    assert (p.value, p.unit) == (0.2, "ratio")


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
        if r["properties"]["field"].get("const") == "max_density_du_per_acre"
    ]
    props = density["properties"]
    assert "reference" not in props
    assert "reference" in props["op"]["enum"]
    assert props["value"]["type"] == ["number", "null"]
    assert props["unit"]["enum"][0] == "du per acre"
    height = by_q["height"]["properties"]["rules"]["items"]["anyOf"]
    stories = next(
        r
        for r in height
        if r["properties"]["field"].get("const") == "height_max_stories"
    )
    assert stories["properties"]["value"]["type"] == ["integer", "null"]
    bools = by_q["approval_pathway"]["properties"]["rules"]["items"]["anyOf"]
    by_right = next(
        r for r in bools if r["properties"]["field"].get("const") == "approval_by_right"
    )
    assert by_right["properties"]["op"]["enum"] == ["set"]
    assert by_right["properties"]["value"]["type"] == "boolean"
    parking = by_q["parking"]["properties"]["rules"]["items"]["anyOf"]
    cut = next(
        r
        for r in parking
        if r["properties"]["field"].get("const") == "parking_cut_transit_m"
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


def test_every_question_also_takes_an_own_name_that_is_not_a_registry_field(
    book: questions.QuestionBook,
) -> None:
    """A fact no field means exactly (an airport exemption, a register date) gets a
    name of the model's own, so it is never forced into the nearest field."""

    fmt = answer.response_format(book)
    items = fmt["json_schema"]["schema"]["properties"]["answers"]["items"]["anyOf"]
    by_q = {v["properties"]["question"]["const"]: v for v in items}
    shapes = by_q["exclusions"]["properties"]["rules"]["items"]["anyOf"]
    free = [s for s in shapes if "pattern" in s["properties"]["field"]]
    assert len(free) == 1
    assert free[0]["properties"]["field"]["pattern"] == "^[a-z][a-z0-9_]*$"
    assert "reference" not in free[0]["properties"]["op"]["enum"]


def test_an_own_name_rule_is_kept_without_a_note(
    book: questions.QuestionBook, ledger: pieces.Ledger
) -> None:
    rule = _num("exempt_airport_impacted_area", True, "none")
    (p,), _, errors = answer.parse_answer(
        _with(book, "exclusions", rule), _piece(ledger, B), book
    )
    assert errors == []
    assert p.field == "exempt_airport_impacted_area"
    assert not (p.note or "").endswith("is not a field of question exclusions")


def test_prompt_limits_registry_fields_and_law_dates() -> None:
    text = answer.build_system_prompt(questions.load())
    assert "only when its meaning is exactly" in text
    assert "never a reference date" in text
    assert answer.PROMPT_VERSION == "pieces-v7"


def test_a_floor_on_a_condition_number_is_read_as_the_condition(
    book: questions.QuestionBook, ledger: pieces.Ledger
) -> None:
    """ "At least 40 percent" sets the condition's number; a condition field has no
    value today to bound (held-out HB 1389, 2026-11-24)."""
    rule = _num("affordability_share", 40, "percent", op="at_least")
    (p,), _, errors = answer.parse_answer(
        _with(book, "affordable_share", rule), _piece(ledger, B), book
    )
    assert errors == []
    assert (p.op, p.value, p.unit) == ("set", 0.4, "ratio")
    assert "at_least read as the condition's number" in (p.note or "")


def test_a_date_that_ends_one_provision_is_not_the_law_sunset(
    book: questions.QuestionBook, ledger: pieces.Ledger
) -> None:
    rule = _num(
        "sunset_date",
        "2030-07-01",
        "none",
        kind="date",
        evidence_quote="This subparagraph expires July 1, 2030",
    )
    p = answer.parse_answer(_with(book, "dates", rule), _piece(ledger, B), book)[0][0]
    assert p.field == "provision_sunset_date"
    assert "one provision" in (p.note or "")


def test_an_exemption_without_exclusion_words_is_rejected_but_kept(
    book: questions.QuestionBook, ledger: pieces.Ledger
) -> None:
    from b2p.compiler.verify import verify_all

    quote = "below the highest currently allowed"
    bad = _num("exempt_historic", True, "none", kind="exemption", evidence_quote=quote)
    (p,), _, _ = answer.parse_answer(
        _with(book, "exclusions", bad), _piece(ledger, B), book
    )
    (v,) = verify_all([p], answer.as_clauses(ledger))
    assert not v.accepted
    assert "exemption_without_exclusion_words" in v.reasons


def test_a_limit_the_local_government_may_apply_is_a_local_option(
    book: questions.QuestionBook, ledger: pieces.Ledger
) -> None:
    """(7)(d)2. lets a county restrict height next to single-family homes; it is not
    a limit on every parcel. (7)(d)1. ("may not restrict") stays a model rule."""
    d2 = _piece(ledger, "Section 1, 125.01055(7)(d)2.")
    d1 = _piece(ledger, "Section 1, 125.01055(7)(d)1.")
    cap = _num("height_max_stories", 10, "stories", op="at_most", evidence_quote="10")
    (p,), _, _ = answer.parse_answer(_with(book, "height", cap), d2, book)
    assert p.field == "height_max_stories_local_option"
    assert "may apply" in (p.note or "")
    floor = _num("height_max_stories", 3, "stories", op="at_least", evidence_quote="3")
    (q,), _, _ = answer.parse_answer(_with(book, "height", floor), d1, book)
    assert q.field == "height_max_stories"


def test_exclusion_words_may_sit_in_the_parent_paragraph(
    book: questions.QuestionBook, ledger: pieces.Ledger
) -> None:
    item = next(p for p in ledger.pieces if p.id.endswith("125.01055(7)(o)1."))
    rule = _num(
        "exempt_critical_state_concern",
        True,
        "none",
        kind="exemption",
        evidence_quote=item.after.split()[1],
    )
    (p,), _, _ = answer.parse_answer(_with(book, "exclusions", rule), item, book)
    assert p.problems == []


# Step 6 of the extraction proof plan (2026-11-24): a second reader checks every
# model-field rule; a tie-breaker reads only pieces where the two disagree.


def _reader(label: str, by_piece: dict[str, list[dict[str, Any]]], book: Any) -> Any:
    seen: list[str] = []

    def ask(req: ChatRequest) -> dict[str, object]:
        seen.append(req.clause_id)
        out = [{"question": q, "found": False, "rules": []} for q in _ids(book)]
        rules = by_piece.get(req.clause_id, [])
        for item in out:
            if item["question"] == "density" and rules:
                item["found"], item["rules"] = True, rules
        return {"answers": out}

    target = Target(host="test.invalid", model=label, sampling={"temperature": 0})
    return answer.Reader(label=label, ask=ask, target=target), seen


def _density(value: object = None, op: str = "reference", **over: Any) -> Any:
    return _rule(op=op, value=value, **over)


def _run(book: Any, ledger: Any, a: Any, b: Any = None, c: Any = None) -> Any:
    return answer.answer_all(
        ledger, book, a.ask, a.target, second=b, tiebreak=c, first_label=a.label
    )


def test_two_readers_that_agree_keep_the_rule(
    book: questions.QuestionBook, ledger: pieces.Ledger
) -> None:
    a, _ = _reader("gemma", {B: [_density()]}, book)
    b, _ = _reader("gpt-oss", {B: [_density()]}, book)
    out = _run(book, ledger, a, b)
    (p,) = [p for p in out.proposals if p.field == "max_density_du_per_acre"]
    assert (p.votes, p.disputed) == (["gemma", "gpt-oss"], False)
    assert out.readers == {"agreed": 1, "tie-broken": 0, "disputed": 0}


def test_a_rule_one_reader_found_is_disputed_without_a_tie_breaker(
    book: questions.QuestionBook, ledger: pieces.Ledger
) -> None:
    a, _ = _reader("gemma", {B: [_density()]}, book)
    b, _ = _reader("gpt-oss", {}, book)
    out = _run(book, ledger, a, b)
    (p,) = [p for p in out.proposals if p.field == "max_density_du_per_acre"]
    assert (p.votes, p.disputed) == (["gemma"], True)


def test_the_tie_breaker_reads_only_disputed_pieces_and_decides(
    book: questions.QuestionBook, ledger: pieces.Ledger
) -> None:
    a, _ = _reader("gemma", {B: [_density()]}, book)
    b, _ = _reader("gpt-oss", {B: [_density(3, "at_least", reference=None)]}, book)
    c, seen = _reader("llama", {B: [_density(3, "at_least", reference=None)]}, book)
    out = _run(book, ledger, a, b, c)
    # Only the disputed piece; its "at least 3" quote lacks the 3, so it is re-asked.
    assert set(seen) == {B}
    kept = {
        (p.op, tuple(p.votes), p.disputed)
        for p in out.proposals
        if p.field == "max_density_du_per_acre"
    }
    assert kept == {
        ("at_least", ("gpt-oss", "llama"), False),
        ("reference", ("gemma",), True),
    }
    assert out.readers == {"agreed": 0, "tie-broken": 1, "disputed": 1}


def test_rules_the_model_does_not_read_come_from_the_first_reader(
    book: questions.QuestionBook, ledger: pieces.Ledger
) -> None:
    own = _num("county_scope", "county", "none")
    a, _ = _reader("gemma", {B: [dict(own)]}, book)
    b, _ = _reader("gpt-oss", {B: [_num("other_name", "x", "none")]}, book)
    out = _run(book, ledger, a, b)
    assert [p.field for p in out.proposals] == ["county_scope"]
    assert out.proposals[0].disputed is False


def test_one_reader_alone_works_as_before(
    book: questions.QuestionBook, ledger: pieces.Ledger
) -> None:
    a, _ = _reader("gemma", {B: [_density()]}, book)
    out = _run(book, ledger, a)
    (p,) = out.proposals
    assert (p.votes, p.disputed) == (["gemma"], False)


def test_a_passing_server_error_is_retried_then_stops_the_job(
    book: questions.QuestionBook, ledger: pieces.Ledger, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Step 6: with several readers in parallel NaviGator sometimes answers HTTP 502
    once; a piece is retried twice before a ProviderError stops the job."""
    from b2p.compiler.provider import ProviderError

    monkeypatch.setattr(answer, "RETRY_WAIT_S", (0.0, 0.0))
    calls: dict[str, int] = {}

    def flaky(req: ChatRequest) -> dict[str, object]:
        calls[req.clause_id] = calls.get(req.clause_id, 0) + 1
        if req.clause_id == B and calls[B] == 1:
            raise ProviderError("provider at test.invalid returned HTTP 502")
        return {"answers": _none(book)}

    out = answer.answer_all(ledger, book, flaky, TARGET)
    assert calls[B] == 2
    calls.clear()

    def slow_once(req: ChatRequest) -> dict[str, object]:
        calls[req.clause_id] = calls.get(req.clause_id, 0) + 1
        if req.clause_id == B and calls[B] == 1:
            raise ProviderError("provider at test.invalid timed out after 60.0 s")
        return {"answers": _none(book)}

    answer.answer_all(ledger, book, slow_once, TARGET)
    assert calls[B] == 2
    assert out.counts["not answered"] == 0

    def down(req: ChatRequest) -> dict[str, object]:
        raise ProviderError("provider at test.invalid returned HTTP 503")

    with pytest.raises(ProviderError):
        answer.answer_all(ledger, book, down, TARGET)


def test_condition_fields_are_locked_in_the_schema_and_kept(
    book: questions.QuestionBook, ledger: pieces.Ledger
) -> None:
    fmt = answer.response_format(book)
    items = fmt["json_schema"]["schema"]["properties"]["answers"]["items"]["anyOf"]
    by_q = {v["properties"]["question"]["const"]: v for v in items}
    shapes = by_q["mixed_use_composition"]["properties"]["rules"]["items"]["anyOf"]
    share = next(
        s
        for s in shapes
        if s["properties"]["field"].get("const") == "mixed_use_min_residential_share"
    )
    assert share["properties"]["unit"]["enum"][0] == "ratio"
    assert share["properties"]["op"]["enum"] == ["set"]
    rule = _num("mixed_use_min_residential_share", 65, "percent", op="at_least")
    (p,), _, errors = answer.parse_answer(
        _with(book, "mixed_use_composition", rule), _piece(ledger, B), book
    )
    assert errors == []
    assert (p.field, p.op, p.value, p.unit) == (
        "mixed_use_min_residential_share",
        "set",
        0.65,
        "ratio",
    )
    assert "mixed_use_min_residential_share" in answer.build_system_prompt(book)


# Step 8b (2026-11-24): silent wrong rules on unseen bills, fixed by code checks on
# what the bill's words mean. Each piece below is the enrolled text the model read.


def _text_piece(pid: str, text: str) -> pieces.Piece:
    return pieces.Piece(
        id=pid,
        section=None,
        line_start=1,
        line_end=2,
        pages=[1],
        text=text,
        parent_context="",
        before=text,
        after=text,
        changed=False,
        inserted=[],
        deleted=[],
    )


def test_a_right_the_local_government_may_grant_is_a_local_option(
    book: questions.QuestionBook,
) -> None:
    """HB 1339 (2020) 163.31771(3): "may adopt an ordinance to allow" ADUs lets the
    local government choose; it is not an ADU right on every parcel."""
    text = (
        "(3) A local government may adopt an ordinance to allow accessory dwelling "
        "units in any area zoned for single-family residential use."
    )
    piece = _text_piece("Section 6, 163.31771(3)", text)
    rule = _num(
        "adu_allowed_by_right",
        True,
        "none",
        evidence_quote="A local government may adopt an ordinance to allow accessory "
        "dwelling units",
    )
    (p,), _, _ = answer.parse_answer(
        _with(book, "accessory_dwellings", rule), piece, book
    )
    assert p.field == "adu_allowed_by_right_local_option"
    assert "may grant" in (p.note or "")


def test_a_right_the_bill_requires_stays_a_model_rule(
    book: questions.QuestionBook,
) -> None:
    """ "must be administratively approved" and "may not require" are mandates."""
    for quote in (
        "must be administratively approved",
        "a county may not require a proposed multifamily development to obtain a "
        "zoning or land use change",
    ):
        piece = _text_piece("Section 1, 125.01055(7)(a)", quote)
        rule = _num("approval_by_right", True, "none", evidence_quote=quote)
        (p,), _, _ = answer.parse_answer(
            _with(book, "approval_pathway", rule), piece, book
        )
        assert not p.field.endswith("_local_option")  # a mandate, never an option


@pytest.mark.parametrize(
    ("pid", "text", "quote"),
    [
        (
            "Section 3, 129.03(3)(d)7.",
            "7. A report on the use of the funds, with submission due by October 15, "
            "2020.",
            "submission due by October 15, 2020",
        ),
        (
            "Section 2, 125.379(1)",
            "(1) By October 1, 2023, and every 3 years thereafter, each county shall "
            "prepare an inventory list.",
            "By October 1, 2023",
        ),
        (
            "Section 19, 420.9076(2)",
            "(2) The governing board shall appoint the members. Effective October 1, "
            "2020, the committee must consist of one locally elected official.",
            "Effective October 1, 2020",
        ),
    ],
)
def test_a_deadline_or_a_date_inside_statute_text_is_not_the_law_date(
    book: questions.QuestionBook, pid: str, text: str, quote: str
) -> None:
    rule = _num(
        "effective_date", "2020-10-01", "none", kind="date", evidence_quote=quote
    )
    (p,), _, _ = answer.parse_answer(
        _with(book, "dates", rule), _text_piece(pid, text), book
    )
    assert p.field in ("deadline_date", "provision_effective_date")
    assert "not the law" in (p.note or "")


def test_the_law_date_in_a_bill_section_stays_a_model_rule(
    book: questions.QuestionBook,
) -> None:
    for pid, quote in (
        ("Section 36", "This act shall take effect July 1, 2020"),
        ("Section 4", "Effective January 1, 2026, paragraphs (g) and (h) are amended"),
        (
            "Section 8, 212.08(5)(v)7.",
            "applies to sales of building materials that occur on or after July 1, "
            "2023",
        ),
    ):
        rule = _num(
            "effective_date", "2020-07-01", "none", kind="date", evidence_quote=quote
        )
        (p,), _, _ = answer.parse_answer(
            _with(book, "dates", rule), _text_piece(pid, quote), book
        )
        assert p.field == "effective_date", quote


def test_a_reference_without_a_highest_level_is_not_the_jurisdiction_table(
    book: questions.QuestionBook,
) -> None:
    """HB 1339 723.041(5): rebuild "at the same density as was approved, permitted,
    and built before the park was damaged" is the park's own density, not the
    highest density allowed in the jurisdiction."""
    text = (
        "(5) A mobile home park that is damaged or destroyed may be rebuilt with the "
        "same density as was approved, permitted, and built before the park was "
        "damaged or destroyed."
    )
    rule = _rule(
        evidence_quote="with the same density as was approved, permitted, and built "
        "before the park was damaged or destroyed"
    )
    (p,), _, _ = answer.parse_answer(
        _with(book, "density", rule),
        _text_piece("Section 30, 723.041(5)", text),
        book,
    )
    assert p.field == "max_density_du_per_acre_other_reference"
    assert p.reference is None
    assert "highest" in (p.note or "")
    # Kept for the reviewer as the bill's own words, never rejected as a bad type.
    assert (p.value, p.unit) == (rule["evidence_quote"], "none")
    ledger = pieces.Ledger(
        source="x",
        pieces=[_text_piece("Section 30, 723.041(5)", text)],
        uncovered=[],
        warnings=[],
    )
    (v,) = verify_all([p], answer.as_clauses(ledger))
    assert "wrong_type" not in v.reasons


# Plan step 5 (audit 2026-11-24): a rule that fails a code check is asked again, up
# to 3 times, with the failures named; then what is left goes to the person.


def _density_answer(book: questions.QuestionBook, quote: str) -> dict[str, Any]:
    return _with(book, "density", _rule(evidence_quote=quote))


def test_a_failed_check_is_asked_again_with_the_failure_named(
    book: questions.QuestionBook, ledger: pieces.Ledger
) -> None:
    piece = _piece(ledger, B)
    good = " ".join(piece.after.split()[2:9])
    replies = [
        _density_answer(book, "a quote the bill never prints"),
        _density_answer(book, good),
    ]
    seen: list[ChatRequest] = []

    def ask(request: ChatRequest) -> dict[str, object]:
        seen.append(request)
        return replies[min(len(seen) - 1, 1)]

    small = pieces.Ledger(source="x", pieces=[piece], uncovered=[], warnings=[])
    got = answer.answer_all(small, book, ask, TARGET, workers=1)
    assert len(seen) == 2
    assert "failed these code checks" in seen[1].user
    assert "quote_not_found" in seen[1].user
    assert seen[1].key != seen[0].key
    assert [p.evidence_quote for p in got.proposals] == [good]
    assert any("re-asked 1 time" in e for e in got.errors)


def test_re_asking_stops_after_three_and_keeps_the_answer_for_the_person(
    book: questions.QuestionBook, ledger: pieces.Ledger
) -> None:
    seen: list[ChatRequest] = []

    def ask(request: ChatRequest) -> dict[str, object]:
        seen.append(request)
        return _density_answer(book, "a quote the bill never prints")

    small = pieces.Ledger(
        source="x", pieces=[_piece(ledger, B)], uncovered=[], warnings=[]
    )
    got = answer.answer_all(small, book, ask, TARGET, workers=1)
    assert len(seen) == 1 + answer.REPAIR_TRIES == 4
    assert len(got.proposals) == 1  # kept; the verifier rejects it for the person
    assert any("1 check still fails" in e for e in got.errors)


HALF_MILE = "Section 1, 125.01055(7)(f)1.b."


def _half_mile(piece: pieces.Piece) -> str:
    text = normalize_ws(piece.after)
    start = text.index("located within one-half mile")
    return text[start : start + len("located within one-half mile")]


def test_code_converts_only_a_number_the_quote_states(
    book: questions.QuestionBook, ledger: pieces.Ledger
) -> None:
    """Step 9 audit (SB 102 2023, s. 220.1878(1), 2026-11-24): the model said "1
    percent" for "a credit of 100 percent"; code converted 1 percent to 0.01 and the
    note "converted by code" let the wrong number pass unheld. Code now vouches for a
    conversion only when the stated number is in the quote."""
    piece = _piece(ledger, HALF_MILE)
    quote = _half_mile(piece)
    right = _num("parking_cut_transit_m", 0.5, "mi", evidence_quote=quote)
    wrong = _num("transit_distance_m", 5, "mi", evidence_quote=quote)
    share = _num("live_local_program_credit", 1, "percent", evidence_quote=quote)
    found, _, _ = answer.parse_answer(
        _with(book, "parking", right, wrong, share), piece, book
    )
    notes = {p.field: p.note or "" for p in found}
    assert "converted by code" in notes["parking_cut_transit_m"]
    for field in ("transit_distance_m", "live_local_program_credit"):
        assert "stated" in notes[field]
        assert not any(c in notes[field] for c in answer._CONVERTED)
        assert "not in the quote" in notes[field]


def test_a_value_code_converted_is_not_asked_again(
    book: questions.QuestionBook, ledger: pieces.Ledger
) -> None:
    seen: list[ChatRequest] = []
    piece = _piece(ledger, HALF_MILE)
    cut = _num("parking_cut_transit_m", 0.5, "mi", evidence_quote=_half_mile(piece))

    def ask(request: ChatRequest) -> dict[str, object]:
        seen.append(request)
        return _with(book, "parking", cut)

    small = pieces.Ledger(source="x", pieces=[piece], uncovered=[], warnings=[])
    answer.answer_all(small, book, ask, TARGET, workers=1)
    assert len(seen) == 1


def test_a_very_long_piece_is_asked_in_sentence_parts_and_answered_as_one(
    book: questions.QuestionBook,
) -> None:
    """Plan step 1 (audit 2026-11-24): only a very long unnumbered piece is split, at
    sentence ends, so no part buries a rule in the middle of a long text; the answers
    come back to the one piece, which keeps its lines and citations."""
    sentence = "The county shall review each application within 30 days of its filing."
    long_text = " ".join([sentence] * 200)  # 2,200 words
    piece = _text_piece("Section 3, 163.01(7)(d)", long_text)
    seen: list[ChatRequest] = []

    def ask(request: ChatRequest) -> dict[str, object]:
        seen.append(request)
        return _with(
            book,
            answer.CATCH_ALL,
            _num("review_days", 30, "days", evidence_quote=sentence[:-1]),
        )

    small = pieces.Ledger(source="x", pieces=[piece], uncovered=[], warnings=[])
    got = answer.answer_all(small, book, ask, TARGET, workers=1)
    parts = len(long_text.split()) // answer.PART_WORDS + 1
    assert len(seen) == parts
    for r in seen:
        text = r.user.split("Text in force after the bill:\n", 1)[1].split("\n\n", 1)[0]
        assert len(text.split()) <= answer.PART_WORDS
        assert text.endswith(".")
    assert {p.clause_id for p in got.proposals} == {piece.id}
    assert list(got.coverage) == [piece.id]
    assert got.coverage[piece.id][answer.CATCH_ALL] == "rules"
    short = _text_piece("Section 3, 163.01(7)(e)", sentence)
    one: list[ChatRequest] = []
    answer.answer_all(
        pieces.Ledger(source="x", pieces=[short], uncovered=[], warnings=[]),
        book,
        lambda r: (one.append(r), {"answers": _none(book)})[1],
        TARGET,
        workers=1,
    )
    assert len(one) == 1


def test_upon_becoming_a_law_is_written_by_code_with_the_date_not_found(
    book: questions.QuestionBook,
) -> None:
    """Step 9 audit (2026-11-24): "This act shall take effect upon becoming a law"
    states no calendar date, so the AI wrote nothing; code writes the rule and says
    the date (the Governor's approval) is not in the bill."""
    text = "Section 3. This act shall take effect upon becoming a law."
    piece = _text_piece("Section 3", text)
    small = pieces.Ledger(source="x", pieces=[piece], uncovered=[], warnings=[])
    got = answer.answer_all(
        small, book, lambda r: {"answers": _none(book)}, TARGET, workers=1
    )
    (p,) = got.proposals
    assert (p.field, p.value, p.votes) == (
        "effective_upon_becoming_law",
        True,
        ["code"],
    )
    assert p.evidence_quote == "This act shall take effect upon becoming a law"
    assert "NOT FOUND" in (p.note or "")
    dated = _num(
        "effective_date",
        "2021-07-01",
        "none",
        kind="date",
        evidence_quote="This act shall take effect upon becoming a law",
    )
    got = answer.answer_all(
        small,
        book,
        lambda r: _with(book, "dates", dated),
        TARGET,
        workers=1,
    )
    assert all(p.field != "effective_upon_becoming_law" for p in got.proposals)


CONSIDER = (
    "(e) A county must consider reducing parking requirements for a proposed "
    "development authorized under this subsection if the development is located "
    "within one-half mile of a major transit stop. A county must, upon request of an "
    "applicant, reduce parking requirements by 15 percent for a proposed development "
    "located within one-quarter mile of a transit stop."
)


def test_a_number_the_bill_only_asks_to_consider_is_not_a_binding_rule() -> None:
    """Step 9 audit (SB 102 2023 and SB 328 2024, 2026-11-24): "must consider
    reducing parking ... within one-half mile" became a binding parking cut and
    transit distance on every parcel. A sentence that only asks the local government
    to consider is a local option; the binding sentence next to it stays."""
    piece = _text_piece("Section 3, 125.01055(7)(e)", CONSIDER)
    soft = _num(
        "transit_distance_m",
        804.672,
        "m",
        evidence_quote="located within one-half mile of a major transit stop",
    )
    hard = _num(
        "parking_reduction_share",
        0.15,
        "ratio",
        evidence_quote="reduce parking requirements by 15 percent",
    )
    rule, notes = answer._normalized(soft, piece)
    assert rule["field"] == "transit_distance_m_local_option"
    assert any("consider" in n for n in notes)
    rule, notes = answer._normalized(hard, piece)
    assert rule["field"] == "parking_reduction_share"


@pytest.mark.parametrize(
    ("quote", "kept"),
    [
        (
            "A proposed development authorized under this subsection must be "
            "administratively approved and no further action by the board of county "
            "commissioners is required",
            True,
        ),
        (
            "a county may not require a proposed multifamily development to obtain a "
            "zoning or land use change, special exception, conditional use approval, "
            "variance, or comprehensive plan amendment",
            False,
        ),
        ("shall proceed to process the application for approval or denial", False),
    ],
)
def test_approval_by_right_needs_words_of_administrative_approval(
    quote: str, kept: bool
) -> None:
    """Step 9 audit (2026-11-24): approval_by_right (approved administratively, no
    public hearing) was written for "may not require a zoning change" ((7)(a)) and
    "shall process the application"; every key rule of it quotes "administratively
    approved". Without such words the field is not used and the note says why."""
    piece = _text_piece("Section 3, 125.01055(7)(a)", quote + ".")
    rule, notes = answer._normalized(
        _num("approval_by_right", True, "none", evidence_quote=quote), piece
    )
    assert (rule["field"] == "approval_by_right") is kept
    if not kept:
        assert rule["field"] == "approval_by_right_unconfirmed"
        assert any("administrativ" in n for n in notes)
