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

from pydantic import BaseModel, ValidationError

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
