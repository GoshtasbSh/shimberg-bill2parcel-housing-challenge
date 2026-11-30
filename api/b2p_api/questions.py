"""This file holds the question routes of the Draft rules page: the cited question
list grouped into topics, and a project's skipped topics and own questions.

The lead made it on 2026-11-25 for the question setup the team lead approved (Figma
W2a, W2c). Team lead 2026-11-25: every topic is asked by default and a user may switch
topics off (the catch-all is always asked). A pieces compile (projects._compile_steps)
asks a project's own questions of every piece after the cited set; without an engine
field their rules are kept, not modelled.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated

from b2p.public import CUSTOM_MAX, CustomQuestion, load_question_book
from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from b2p_api import store
from b2p_api.app import ApiError, Refusal, Settings, settings_of

router = APIRouter(
    tags=["questions"],
    responses={
        400: {"model": ApiError},
        404: {"model": ApiError},
        409: {"model": ApiError},
        422: {"model": ApiError},
    },
)
SettingsDep = Annotated[Settings, Depends(settings_of)]
FILE = "questions.json"

# The nine topics of the Draft rules page, in page order. Every cited question is in
# exactly one (test_questions.py); the grouping is the lead's, for reading only: it
# never changes what the model is asked.
TOPICS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (
        "scope",
        "Scope and land",
        (
            "scope_jurisdiction",
            "eligible_land",
            "allowed_uses",
            "mixed_use_composition",
            "exclusions",
        ),
    ),
    (
        "approval",
        "Approval and timing",
        ("approval_pathway", "review_time", "local_override", "caps_moratoria"),
    ),
    (
        "form",
        "Density, height and lot",
        (
            "density",
            "floor_area_and_coverage",
            "height",
            "lot_size",
            "setbacks_design",
            "units_and_unit_size",
        ),
    ),
    ("parking", "Parking and transit", ("parking", "transit_oriented")),
    ("adu", "Accessory dwelling units", ("accessory_dwellings",)),
    (
        "affordability",
        "Affordability",
        ("affordable_share", "income_limit", "affordability_term", "tenure"),
    ),
    (
        "money",
        "Fees, money and tax",
        ("fees_exactions", "bonuses", "tax_incentives", "funding"),
    ),
    (
        "buildings",
        "Tenants and buildings",
        ("demolition", "rent_regulation", "building_code", "lot_assembly"),
    ),
    (
        "dates",
        "Dates, duties and definitions",
        (
            "dates",
            "status_after_expiry",
            "definitions",
            "planning_mandates",
            "reporting",
            "enforcement",
        ),
    ),
)


class CiteOut(BaseModel):
    source: str
    title: str
    url: str
    item: str
    locator: str


class ConditionOut(BaseModel):
    """A side condition a question fills (the model does not read it)."""

    name: str
    unit: str
    meaning: str


class QuestionOut(BaseModel):
    id: str
    dimension: str
    ask: str
    fields: list[str]
    cites: list[CiteOut]
    # Team lead 2026-11-29 (review by question): the side conditions it fills.
    conditions: list[ConditionOut] = []


class TopicOut(BaseModel):
    id: str
    name: str
    questions: list[QuestionOut]


class QuestionList(BaseModel):
    """The cited question list as the Draft rules page shows it."""

    version: str
    topics: list[TopicOut]
    catch_all: str
    custom_max: int


class ProjectQuestions(BaseModel):
    """A project's skipped cited questions (asked unless listed) and own questions."""

    model_config = ConfigDict(extra="forbid")

    skipped: list[str] = Field(default=[], max_length=64)
    custom: list[CustomQuestion] = Field(default=[], max_length=CUSTOM_MAX)


def question_list() -> QuestionList:
    """The cited questions grouped into TOPICS (a question left out is an error)."""
    book = load_question_book()
    by_id = {q.id: q for q in book.questions}
    grouped = [qid for _, _, ids in TOPICS for qid in ids]
    if sorted(grouped) != sorted(by_id):
        raise RuntimeError("questions.TOPICS does not hold every cited question once")
    topics = []
    for tid, name, ids in TOPICS:
        out = []
        for qid in ids:
            q = by_id[qid]
            cites = []
            for c in q.cites:
                src = book.sources[c.source]
                cites.append(
                    CiteOut(
                        source=c.source,
                        title=src.title,
                        url=src.url,
                        item=c.item,
                        locator=c.locator,
                    )
                )
            out.append(
                QuestionOut(
                    id=q.id,
                    dimension=q.dimension,
                    ask=q.ask,
                    fields=list(q.fields),
                    cites=cites,
                    conditions=[
                        ConditionOut(name=c.name, unit=c.unit, meaning=c.meaning)
                        for c in q.conditions
                    ],
                )
            )
        topics.append(TopicOut(id=tid, name=name, questions=out))
    catch = book.catch_all.ask if book.catch_all else ""
    return QuestionList(
        version=book.version, topics=topics, catch_all=catch, custom_max=CUSTOM_MAX
    )


def _path(s: Settings, project_id: str) -> Path:
    return store.project_dir(s, project_id) / FILE


def read_questions(s: Settings, project_id: str) -> ProjectQuestions:
    """A project's question setup; an absent file skips nothing and adds nothing."""
    path = _path(s, project_id)
    try:
        return ProjectQuestions.model_validate_json(path.read_bytes())
    except FileNotFoundError:
        return ProjectQuestions()
    except (OSError, ValidationError, json.JSONDecodeError):
        raise Refusal(
            409, "questions_unreadable", "The project's question setup is unreadable."
        ) from None


def _checked(body: ProjectQuestions) -> ProjectQuestions:
    cited = {q.id for q in load_question_book().questions}
    own = [c.id for c in body.custom]
    clash = sorted({x for x in own if own.count(x) > 1} | (set(own) & cited))
    if clash:
        raise Refusal(
            400, "question_id_repeated", "A question id is used twice.", clash
        )
    unknown = sorted(set(body.skipped) - cited)
    if unknown:
        raise Refusal(
            400, "unknown_question", "A skipped question is not a cited one.", unknown
        )
    if cited <= set(body.skipped):
        raise Refusal(
            400, "nothing_asked", "At least one cited question must be asked."
        )
    return body.model_copy(update={"skipped": sorted(set(body.skipped))})


@router.get("/questions")
def get_question_list() -> QuestionList:
    """The cited question list in topics, the catch-all and the own-question limit."""
    return question_list()


@router.get("/projects/{project_id}/questions")
def get_project_questions(project_id: str, s: SettingsDep) -> ProjectQuestions:
    """A project's skipped topics and own questions."""
    return read_questions(s, project_id)


@router.put("/projects/{project_id}/questions")
def put_project_questions(
    project_id: str, body: ProjectQuestions, s: SettingsDep
) -> ProjectQuestions:
    """Replace a project's skipped topics and own questions; the next compile uses
    them."""
    checked = _checked(body)
    path = _path(s, project_id)
    with store.project_lock(project_id):
        store.write_json(path, checked)
    return checked
