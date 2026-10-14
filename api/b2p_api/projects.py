"""This file holds the project routes: create, list, read and change project settings.

Session 08 made it. Later tasks add the bill and compile routes here; every handler is a
plain def so FastAPI runs its file work in the threadpool.
"""

from __future__ import annotations

import datetime as dt
import unicodedata
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, field_validator

from b2p_api import store
from b2p_api.app import ApiError, Settings, settings_of
from b2p_api.store import Project, ProjectSettings

TITLE_MAX = 120
# Bidi embeddings, overrides and isolates can make a title display other than it reads.
BIDI_CONTROLS = frozenset("‪‫‬‭‮⁦⁧⁨⁩")

router = APIRouter(responses={404: {"model": ApiError}, 422: {"model": ApiError}})
SettingsDep = Annotated[Settings, Depends(settings_of)]


class ProjectCreate(BaseModel):
    """The body of POST /api/projects."""

    model_config = ConfigDict(extra="forbid")

    title: str

    @field_validator("title")
    @classmethod
    def _plain_title(cls, value: str) -> str:
        title = value.strip()
        if not 1 <= len(title) <= TITLE_MAX:
            raise ValueError(f"the title must be 1 to {TITLE_MAX} characters")
        if any(
            unicodedata.category(c) in ("Cc", "Cs") or c in BIDI_CONTROLS for c in title
        ):
            raise ValueError(
                "the title may not hold control or text direction characters"
            )
        return title


class ProjectSummary(BaseModel):
    """One row of the project list."""

    id: str
    title: str
    created_at: dt.datetime
    label: str
    has_bill: bool
    latest_rules_version: str | None
    published_run_id: str | None
    run_count: int


@router.post("/projects", status_code=201)
def create_project(body: ProjectCreate, s: SettingsDep) -> Project:
    """Create a project under a generated id."""
    return store.create_project(s, body.title)


@router.get("/projects")
def list_projects(s: SettingsDep) -> list[ProjectSummary]:
    """List every project, oldest first."""
    return [
        ProjectSummary(
            id=p.id,
            title=p.title,
            created_at=p.created_at,
            label=p.label,
            has_bill=p.bill is not None,
            latest_rules_version=p.rules_versions[-1].version
            if p.rules_versions
            else None,
            published_run_id=p.published_run_id,
            run_count=store.run_count(folder),
        )
        for p, folder in store.list_projects(s)
    ]


@router.get("/projects/{project_id}")
def get_project(project_id: str, s: SettingsDep) -> Project:
    """Read one project."""
    return store.read_project(s, project_id)


@router.patch("/projects/{project_id}/settings")
def patch_settings(project_id: str, body: ProjectSettings, s: SettingsDep) -> Project:
    """Replace a project's settings."""
    store.project_dir(s, project_id)
    with store.project_lock(project_id):
        project = store.read_project(s, project_id)
        project.settings = body
        store.save_project(s, project)
    return project
