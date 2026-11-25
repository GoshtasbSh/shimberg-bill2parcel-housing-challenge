"""Tests for a project's own questions in a pieces compile: each is asked of every
piece after the cited set, with its engine field locked when the user mapped one, and
under its own field name (never read by the engine) when not. The lead wrote them first
on 2026-11-25 for the Draft rules question setup the team lead approved.
"""

from pathlib import Path

import pytest
from b2p.compiler import answer, assemble, questions
from b2p.compiler.provider import RECORDED_TARGET
from b2p.fields import REGISTRY
from b2p.rules import load_rules
from test_compiler_compile_pieces import BILL, D1, Blocked, _asker, _rule

OWNER = questions.CustomQuestion(
    id="custom_owner_occupancy",
    ask="Does the bill stop a local government from requiring owner occupancy?",
    answer="yes_no",
)
PARK = questions.CustomQuestion(
    id="custom_adu_parking",
    ask="Does the bill limit extra parking for an ADU?",
    answer="number",
    field="adu_parking_spaces",
)


def test_a_custom_question_is_asked_after_the_cited_set() -> None:
    book = questions.with_custom(questions.load(), [OWNER, PARK])
    ids = [q.id for q in book.questions]
    assert ids[-2:] == ["custom_owner_occupancy", "custom_adu_parking"]
    text = answer.build_system_prompt(book)
    assert "[custom_owner_occupancy] Does the bill stop" in text
    assert "custom_owner_occupancy" not in REGISTRY


def test_an_unmapped_question_names_its_own_field_and_a_mapped_one_locks_it() -> None:
    book = questions.with_custom(questions.load(), [OWNER, PARK])
    by_id = {q.id: q for q in book.questions}
    assert by_id["custom_owner_occupancy"].fields == []
    assert "custom_owner_occupancy" in by_id["custom_owner_occupancy"].ask
    assert by_id["custom_adu_parking"].fields == ["adu_parking_spaces"]
    assert by_id["custom_adu_parking"].ops == ["set", "at_least", "at_most"]
    assert by_id["custom_owner_occupancy"].ops == ["set"]


@pytest.mark.parametrize(
    "bad",
    [
        {"id": "owner", "ask": "x?", "answer": "yes_no"},
        {"id": "custom_x", "ask": "", "answer": "yes_no"},
        {"id": "custom_x", "ask": "x?", "answer": "maybe"},
        {"id": "custom_x", "ask": "x?", "answer": "number", "field": "not_a_field"},
    ],
)
def test_a_malformed_custom_question_is_refused(bad: dict[str, str]) -> None:
    with pytest.raises(ValueError):
        questions.CustomQuestion.model_validate(bad)


def test_a_custom_id_may_not_repeat_or_shadow_a_cited_question() -> None:
    with pytest.raises(ValueError):
        questions.with_custom(questions.load(), [OWNER, OWNER])


def test_a_pieces_compile_asks_the_custom_questions_and_logs_them(
    tmp_path: Path,
) -> None:
    height = questions.CustomQuestion(
        id="custom_height",
        ask="Does the bill set a height in stories?",
        answer="number",
        field="height_max_stories",
    )
    book = questions.with_custom(questions.load(), [OWNER, height])
    ids = [q.id for q in book.questions] + [answer.CATCH_ALL]
    out = tmp_path / "draft.yaml"
    log = assemble.compile_bill(
        [BILL],
        _asker(ids, {D1: ("custom_height", [_rule("3 stories")])}),
        provider="fake",
        model="fake",
        target=RECORDED_TARGET,
        rules_id="sb1730-custom",
        title="SB 1730 custom",
        out=out,
        statute_cache=tmp_path / "cache",
        handlers=[Blocked()],
        pieces=True,
        custom=[OWNER, height],
    )
    assert log.status == "ok", log.error
    refs = {q.id: q.dimension for q in log.questions}
    assert refs["custom_height"].startswith("Your question")
    assert log.coverage_table[D1]["custom_height"] == "rules"
    assert log.coverage_table[D1]["custom_owner_occupancy"] == "none"
    (rule,) = load_rules(out).rules
    assert (rule.field, rule.op, rule.value) == ("height_max_stories", "at_least", 3)


def test_a_skipped_question_is_not_asked_but_the_catch_all_still_is() -> None:
    """Team lead 2026-11-25: every topic is asked by default, and a user may switch a
    topic off; its questions leave the prompt, the catch-all stays."""
    book = questions.without(questions.load(), ["parking", "transit_oriented"])
    ids = {q.id for q in book.questions}
    assert "parking" not in ids and "transit_oriented" not in ids
    assert "height" in ids
    text = answer.build_system_prompt(book)
    assert "[parking]" not in text
    assert answer.CATCH_ALL in text


def test_skipping_an_unknown_question_or_every_question_is_refused() -> None:
    with pytest.raises(ValueError):
        questions.without(questions.load(), ["not_a_question"])
    every = [q.id for q in questions.load().questions]
    with pytest.raises(ValueError):
        questions.without(questions.load(), every)


def test_a_pieces_compile_leaves_skipped_questions_out_of_the_log(
    tmp_path: Path,
) -> None:
    book = questions.without(questions.load(), ["parking"])
    ids = [q.id for q in book.questions] + [answer.CATCH_ALL]
    out = tmp_path / "draft.yaml"
    log = assemble.compile_bill(
        [BILL],
        _asker(ids, {D1: ("height", [_rule("3 stories")])}),
        provider="fake",
        model="fake",
        target=RECORDED_TARGET,
        rules_id="sb1730-skip",
        title="SB 1730 skip",
        out=out,
        statute_cache=tmp_path / "cache",
        handlers=[Blocked()],
        pieces=True,
        skip=["parking"],
    )
    assert log.status == "ok", log.error
    assert "parking" not in {q.id for q in log.questions}
    assert "parking" not in log.coverage_table[D1]
    assert log.coverage_table[D1]["height"] == "rules"
