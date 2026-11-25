"""This module loads the fixed question list and refuses any question without an
official citation.

Each question names the dimension of housing regulation it asks about, the model fields
it feeds, the operations its answer may use, and at least one citation to a published
index, codebook, federal form or statute. The lead made it for step 3 of the extraction
proof plan (2026-11-23), so the question list a judge sees is traceable item by item.
"""

import re
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from b2p.fields import NOT_READ, REGISTRY
from b2p.rules import YamlError, read_yaml

DEFAULT_PATH = Path(__file__).with_name("questions.yaml")
Op = Literal["set", "at_least", "at_most", "reference", "scale_of_reference"]


class QuestionsError(ValueError):
    """The question file breaks a rule; the message names the question and the rule."""


class Source(BaseModel):
    title: str
    url: str


class Cite(BaseModel):
    source: str
    item: str
    locator: str


class Condition(BaseModel):
    """A side condition the model does not read (a site minimum, a mixed-use share,
    an excluded area): its name, type, unit and meaning, filled by the AI under its
    question instead of a name the AI invents (2026-11-24, raise side conditions)."""

    name: str
    value_type: Literal["number", "int", "bool", "date", "text"]
    unit: str
    meaning: str


class Question(BaseModel):
    id: str
    dimension: str
    ask: str
    fields: list[str]
    ops: list[Op]
    cites: list[Cite]
    conditions: list[Condition] = []


class CatchAll(BaseModel):
    """Asked of every piece after the questions: any rule none of them covers. It is
    not a dimension of regulation, so it cites no codebook; its answers are shown on
    the review screen as "no question fits" and become candidates for new questions."""

    id: str
    ask: str
    ops: list[Op]


class QuestionBook(BaseModel):
    version: str
    accessed: str
    sources: dict[str, Source]
    questions: list[Question]
    catch_all: CatchAll | None = None


# A project's own questions (team lead approval 2026-11-25, Draft rules question setup):
# asked of every piece after the cited set. Not cited: the user wrote them, and the
# run's method note lists them so readers see what was added.
CUSTOM_PREFIX = "custom_"
CUSTOM_MAX = 10
Answer = Literal["yes_no", "number", "date", "text"]
_CUSTOM_OPS: dict[str, list[Op]] = {
    "yes_no": ["set"],
    "number": ["set", "at_least", "at_most"],
    "date": ["set"],
    "text": ["set"],
}


class CustomQuestion(BaseModel):
    """One question a user added. Without an engine field its rules are kept under the
    question's own id as field name, which the engine never reads (not modelled)."""

    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern=r"^custom_[a-z0-9_]{1,40}$")
    ask: str = Field(min_length=3, max_length=400)
    answer: Answer
    field: str | None = None

    @field_validator("ask")
    @classmethod
    def _plain(cls, v: str) -> str:
        v = " ".join(v.split())
        if len(v) < 3:
            raise ValueError("a question needs words")
        return v

    @field_validator("field")
    @classmethod
    def _known(cls, v: str | None) -> str | None:
        if v is not None and v not in REGISTRY:
            raise ValueError(f"{v} is not an engine field")
        return v


def custom_question(c: CustomQuestion) -> Question:
    """The Question a custom question is asked as (no citation: the user wrote it)."""
    ask = c.ask
    if c.field is None:
        ask += f" Write any rule you find under the field name {c.id}."
    return Question(
        id=c.id,
        dimension=f"Your question: {c.ask}",
        ask=ask,
        fields=[] if c.field is None else [c.field],
        ops=list(_CUSTOM_OPS[c.answer]),
        cites=[],
    )


def with_custom(
    book: QuestionBook, custom: "list[CustomQuestion] | tuple[CustomQuestion, ...]"
) -> QuestionBook:
    """Return book with the custom questions after the cited ones; a repeated or
    colliding id, or more than CUSTOM_MAX of them, is refused."""
    if not custom:
        return book
    if len(custom) > CUSTOM_MAX:
        raise QuestionsError(f"at most {CUSTOM_MAX} custom questions")
    seen = {q.id for q in book.questions}
    added: list[Question] = []
    for c in custom:
        if c.id in seen:
            raise QuestionsError(f"{c.id}: the question id is used twice")
        seen.add(c.id)
        added.append(custom_question(c))
    return book.model_copy(update={"questions": [*book.questions, *added]})


def without(book: QuestionBook, skip: "list[str] | tuple[str, ...]") -> QuestionBook:
    """Return book without the cited questions a user switched off (team lead
    2026-11-25: every topic is asked by default; a user may skip some). The catch-all
    is never skipped, so a rule of a skipped topic can still surface there. An unknown
    id, or skipping every question, is refused."""
    if not skip:
        return book
    ids = {q.id for q in book.questions}
    unknown = sorted(set(skip) - ids)
    if unknown:
        raise QuestionsError(f"unknown questions to skip: {', '.join(unknown)}")
    kept = [q for q in book.questions if q.id not in set(skip)]
    if not kept:
        raise QuestionsError("at least one cited question must be asked")
    return book.model_copy(update={"questions": kept})


def load(path: Path = DEFAULT_PATH, *, require_all_fields: bool = True) -> QuestionBook:
    """Read and check the question file.

    Refused: a file without the catch-all, a question without a citation, a
    citation to a source not listed, a source without an https URL, an empty cited
    item, a field not in the model's registry, a repeated id, and (when
    require_all_fields) any field the model reads that no question asks for.
    """
    try:
        book = QuestionBook.model_validate(read_yaml(path))
    except (OSError, YamlError, ValidationError) as exc:
        raise QuestionsError(f"{path.name} cannot be read: {exc}") from exc
    if book.catch_all is None:
        raise QuestionsError("catch_all is missing: rules no question covers")
    for sid, source in book.sources.items():
        if not source.url.startswith("https://"):
            raise QuestionsError(f"source {sid} has no https URL")
    seen: set[str] = {book.catch_all.id}
    conditions: set[str] = set()
    for q in book.questions:
        if q.id in seen:
            raise QuestionsError(f"question {q.id} appears twice")
        seen.add(q.id)
        if not q.cites:
            raise QuestionsError(f"question {q.id} has no citation")
        for cite in q.cites:
            if cite.source not in book.sources:
                raise QuestionsError(
                    f"question {q.id} cites unknown source {cite.source}"
                )
            if not cite.item.strip():
                raise QuestionsError(f"question {q.id} cites an empty item")
        for c in q.conditions:
            if c.name in REGISTRY:
                raise QuestionsError(
                    f"question {q.id}: condition {c.name} is a registry field"
                )
            if not re.fullmatch(r"[a-z][a-z0-9_]*", c.name) or c.name in conditions:
                raise QuestionsError(
                    f"question {q.id}: condition {c.name} is not a new name"
                )
            if c.value_type in ("bool", "date", "text") and c.unit != "none":
                raise QuestionsError(
                    f"question {q.id}: condition {c.name} needs unit none"
                )
            conditions.add(c.name)
        for field in q.fields:
            if field not in REGISTRY:
                raise QuestionsError(
                    f"question {q.id}: {field} is not a registry field"
                )
    if require_all_fields:
        asked = {f for q in book.questions for f in q.fields}
        missing = sorted(set(REGISTRY) - set(NOT_READ) - asked)
        if missing:
            raise QuestionsError(
                f"model fields not asked by any question: {', '.join(missing)}"
            )
    return book


# The name the API reads the cited question list by (b2p.public).
load_question_book = load
