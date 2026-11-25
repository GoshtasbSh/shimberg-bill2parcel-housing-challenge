"""Tests for the fixed question file: every question cites an official source.

The loader refuses a question with no citation, a citation to an unknown source, a
source without an official URL, or a model field that does not exist; and every field
the model reads must be asked by some question. Written first by the lead for step 3 of
the extraction proof plan (2026-11-23).
"""

from pathlib import Path
from typing import Any

import pytest
import yaml
from b2p.compiler import questions
from b2p.fields import NOT_READ, REGISTRY


@pytest.fixture(scope="module")
def book() -> questions.QuestionBook:
    return questions.load()


def test_every_question_cites_a_known_official_source(
    book: questions.QuestionBook,
) -> None:
    assert len(book.questions) >= 30
    for q in book.questions:
        assert q.cites, q.id
        for cite in q.cites:
            source = book.sources[cite.source]
            assert source.url.startswith("https://"), cite.source
            assert cite.item.strip(), q.id


def test_ids_are_unique(book: questions.QuestionBook) -> None:
    ids = [q.id for q in book.questions]
    assert len(ids) == len(set(ids))


def test_every_field_the_model_reads_is_asked(book: questions.QuestionBook) -> None:
    asked = {f for q in book.questions for f in q.fields}
    read = set(REGISTRY) - set(NOT_READ)
    assert read - asked == set()
    assert asked - set(REGISTRY) == set()


def test_state_law_dimensions_cite_the_statute(book: questions.QuestionBook) -> None:
    """Lot assembly, demolition, status after expiry, definitions and dates are in no
    local codebook; they cite the Florida statute that creates them."""
    by_id = {q.id: q for q in book.questions}
    for qid in ("lot_assembly", "demolition", "status_after_expiry", "definitions"):
        assert any(c.source.startswith("fs_") for c in by_id[qid].cites), qid


def _write(tmp_path: Path, data: dict[str, Any]) -> Path:
    path = tmp_path / "q.yaml"
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    return path


def _minimal() -> dict[str, Any]:
    raw: dict[str, Any] = yaml.safe_load(questions.DEFAULT_PATH.read_text("utf-8"))
    raw["questions"] = raw["questions"][:1]
    return raw


def test_a_question_without_a_citation_is_refused(tmp_path: Path) -> None:
    raw = _minimal()
    raw["questions"][0]["cites"] = []
    with pytest.raises(questions.QuestionsError, match="no citation"):
        questions.load(_write(tmp_path, raw), require_all_fields=False)


def test_an_unknown_source_is_refused(tmp_path: Path) -> None:
    raw = _minimal()
    raw["questions"][0]["cites"][0]["source"] = "a_blog"
    with pytest.raises(questions.QuestionsError, match="unknown source"):
        questions.load(_write(tmp_path, raw), require_all_fields=False)


def test_a_source_without_an_official_url_is_refused(tmp_path: Path) -> None:
    raw = _minimal()
    first = next(iter(raw["sources"]))
    raw["sources"][first]["url"] = "http://example.com"
    with pytest.raises(questions.QuestionsError, match="https"):
        questions.load(_write(tmp_path, raw), require_all_fields=False)


def test_an_unknown_field_is_refused(tmp_path: Path) -> None:
    raw = _minimal()
    raw["questions"][0]["fields"] = ["max_density_per_acre"]
    with pytest.raises(questions.QuestionsError, match="not a registry field"):
        questions.load(_write(tmp_path, raw), require_all_fields=False)


def test_missing_model_field_is_refused(tmp_path: Path) -> None:
    with pytest.raises(questions.QuestionsError, match="not asked by any question"):
        questions.load(_write(tmp_path, _minimal()))


def test_statute_quotes_are_in_the_statute(book: questions.QuestionBook) -> None:
    """A statute citation "(7)(a): words" must quote words found in that unit of the
    2025 statute, so no citation paraphrases the law."""
    from b2p.compiler.split import split_statute

    text = (
        Path(__file__).parent / "fixtures/v19/statutes/166.04151-2025.txt"
    ).read_text("utf-8")
    units = {c.id: " ".join(c.text.split()) for c in split_statute(text, "166.04151")}
    for q in book.questions:
        for cite in q.cites:
            if cite.source != "fs_166_04151" or ": " not in cite.item:
                continue
            unit, words = cite.item.split(": ", 1)
            found = [
                t for path, t in units.items() if path.startswith("166.04151" + unit)
            ]
            assert found, (q.id, unit)
            assert any(words in t for t in found), (q.id, words)


def test_catch_all_is_asked_of_every_piece(book: questions.QuestionBook) -> None:
    """No fixed list holds every rule a new bill can make. The catch-all asks, of
    every piece, for any rule none of the questions covers; such a rule is shown on
    the review screen as "no question fits", never dropped."""
    assert book.catch_all.id == "no_question_fits"
    assert "none of the questions" in book.catch_all.ask
    assert book.catch_all.id not in {q.id for q in book.questions}
    assert set(book.catch_all.ops) == {
        "set",
        "at_least",
        "at_most",
        "reference",
        "scale_of_reference",
    }


def test_a_file_without_the_catch_all_is_refused(tmp_path: Path) -> None:
    raw = _minimal()
    del raw["catch_all"]
    with pytest.raises(questions.QuestionsError, match="catch_all"):
        questions.load(_write(tmp_path, raw), require_all_fields=False)


def test_condition_fields_are_named_typed_and_never_model_fields(
    book: questions.QuestionBook,
) -> None:
    """Raise side conditions (2026-11-24): a question may list condition fields the
    model does not read (a site minimum, a mixed-use share, an excluded area), each
    with a type, a unit and a meaning, so the AI fills them instead of inventing
    names. No condition is a registry field and no name repeats."""
    names = [c.name for q in book.questions for c in q.conditions]
    assert len(names) >= 15
    assert len(names) == len(set(names))
    assert not set(names) & set(REGISTRY)
    by_q = {q.id: [c.name for c in q.conditions] for q in book.questions}
    assert "mixed_use_min_residential_share" in by_q["mixed_use_composition"]
    assert "excluded_area" in by_q["exclusions"]


def test_a_condition_with_a_registry_name_is_refused(tmp_path: Path) -> None:
    raw = _minimal()
    raw["questions"][0]["conditions"] = [
        {
            "name": "height_max_stories",
            "value_type": "int",
            "unit": "stories",
            "meaning": "x",
        }
    ]
    with pytest.raises(questions.QuestionsError, match="registry"):
        questions.load(_write(tmp_path, raw), require_all_fields=False)


def test_the_parking_question_offers_the_adu_parking_field(
    book: questions.QuestionBook,
) -> None:
    """Lead walk 2026-11-25 on SB 184 (2025): "may not increase parking requirements"
    for an ADU was answered under the parking question, which offered no ADU field, so
    the model made up parking_increase_prohibition and the engine never read it."""
    by_id = {q.id: q for q in book.questions}
    assert "adu_parking_spaces" in by_id["parking"].fields
    assert "accessory dwelling" in by_id["parking"].ask


def test_a_bar_on_adu_parking_is_named_as_the_adu_parking_field(
    book: questions.QuestionBook,
) -> None:
    """Live redraft 2026-11-25: offering the field was not enough; the model kept a
    made-up name for "may not increase parking requirements" until the ask said how
    such a bar is written."""
    by_id = {q.id: q for q in book.questions}
    for qid in ("parking", "accessory_dwellings"):
        assert "adu_parking_spaces at_most 0" in by_id[qid].ask, qid
