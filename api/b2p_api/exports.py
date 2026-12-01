"""This file holds the export placeholder, the evidence routes and the calibrate job.

Session 08 made it. Exports answer 501 and never serve a file (downloads come from the
published site); the
evidence library, its priors and the compiler accuracy are read from the evidence files
and cached until a file changes; calibrate runs the engine's calibrate on the job worker
and the calibration route serves the run's calibration.json under the API's label.
"""

from __future__ import annotations

import functools
import json
import os
import threading
from pathlib import Path
from typing import Annotated, Any, Literal, NoReturn

import duckdb
from b2p.public import (
    ARTIFACT,
    EVIDENCE,
    FIXTURES,
    OUT,
    CalibrateError,
    EvidenceLibrary,
    calibrate,
    load_assumptions,
    load_evidence,
    method_catalog,
    priors_payload,
    read_compiler_accuracy,
    require_sweep,
    run_label,
)
from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field

from b2p_api import store
from b2p_api.app import (
    SAMPLE_LABEL,
    ApiError,
    Refusal,
    Settings,
    exposed,
    refuse_other_counties,
    refuse_statewide,
    settings_of,
)
from b2p_api.jobs import Job, JobContext, RunnerDep
from b2p_api.parcels import read_small
from b2p_api.runs import read_manifest, run_dir, sentence

COMPILER_ACCURACY = ARTIFACT  # module constants, so tests can point them elsewhere
COMPILER_FIXTURES = FIXTURES
NOT_AVAILABLE = (
    "The workbench serves no files. Publish the run (`b2p publish`) and download "
    "the PDF, CSV and note from its published results pages."
)
NOT_CALIBRATED = "This run has not been calibrated yet."
CALIBRATION_MAX = 16 * 1024 * 1024
LABELED_PARTS = ("backtest", "proxy_accuracy")

router = APIRouter(
    responses={
        400: {"model": ApiError},
        404: {"model": ApiError},
        409: {"model": ApiError},
        422: {"model": ApiError},
    }
)
SettingsDep = Annotated[Settings, Depends(settings_of)]
ExportKind = Literal["docx", "pdf", "csv", "zip"]


class EvidenceView(BaseModel):
    """The evidence library and one prior per take-up key of the assumption set."""

    library: EvidenceLibrary
    priors: list[dict[str, object]]


_LOCK = threading.Lock()
_CACHE: dict[str, tuple[object, bytes]] = {}


def _stamp(path: Path) -> tuple[int, int, int]:
    st = os.stat(path)
    return st.st_mtime_ns, st.st_size, st.st_ino


def _json(body: bytes) -> Response:
    return Response(body, media_type="application/json")


@router.get(
    "/projects/{project_id}/runs/{run_id}/exports/{kind}",
    response_model=None,
    responses={501: {"model": ApiError}},
)
def export_run(
    project_id: str, run_id: str, kind: ExportKind, s: SettingsDep
) -> NoReturn:
    """Answer 501 for every export kind: downloads come from the published site.

    No file is served here.
    V21 3b (lead condition 2): a 2.x run with no beta sweep answers 409
    sweep_missing first, naming `b2p run sweep`."""
    folder = run_dir(s, store.read_project(s, project_id), run_id)
    try:
        require_sweep(folder)
    except ValueError as err:
        raise Refusal(409, "sweep_missing", str(err)) from None
    raise Refusal(501, "not_available", NOT_AVAILABLE)


def _evidence_bytes(evidence: Path, assumptions: Path) -> bytes:
    try:
        lib = load_evidence(evidence)
    except (OSError, ValueError) as exc:
        reason = sentence(f"cannot read the evidence library: {exc}")
        raise Refusal(409, "evidence_unreadable", reason) from None
    try:
        aset = load_assumptions(assumptions)
    except (OSError, ValueError) as exc:
        reason = sentence(f"cannot read the assumption set: {exc}")
        raise Refusal(409, "assumptions_unreadable", reason) from None
    try:
        priors = priors_payload(lib, aset)
    except ValueError as exc:
        raise Refusal(409, "evidence_unreadable", sentence(str(exc))) from None
    return EvidenceView(library=lib, priors=priors).model_dump_json().encode()


class Equation(BaseModel):
    """One model equation as How it works states it. Live test 2026-11-30 BUG-28:
    source joins source_lines (one plain source per line, with its link where one
    was opened); notes are plain caveats; refs is the internal citation text (a
    machine field, not for display)."""

    title: str
    formula: str
    body: str
    source: str
    source_lines: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    refs: str = ""


class MethodRow(BaseModel):
    """One registered method: its slot, version, default flag, formula, plain gloss,
    sources (citation text or the design-choice label) and the tests that pin it."""

    slot: str
    id: str
    version: str
    default: bool
    formula: str
    gloss: str
    sources: list[str]
    tests: list[str]
    # Live test 2026-11-30 BUG-28: plain caveats, and the internal citation text and
    # ids (a machine field, not for display).
    notes: list[str] = Field(default_factory=list)
    refs: list[str] = Field(default_factory=list)


class MethodsView(BaseModel):
    """The methods catalogue of the Data and methods page."""

    equations: list[Equation]
    methods: list[MethodRow]


@router.get("/methods")
def get_methods() -> MethodsView:
    """Return the model equations and every registered method with its sources
    (team lead live check 2026-11-23: the Methods tab listed nothing)."""
    return MethodsView.model_validate(method_catalog())


@router.get("/evidence", response_model=EvidenceView)
def get_evidence(s: SettingsDep) -> Response:
    """Return the evidence library and its priors, read again when a file changes."""
    evidence = EVIDENCE
    try:
        key: object = (str(evidence), _stamp(evidence))
    except OSError:
        raise Refusal(
            409, "evidence_unreadable", "The evidence library file is missing."
        ) from None
    try:
        key = (key, str(s.assumptions), _stamp(s.assumptions))
    except OSError:
        raise Refusal(
            409, "no_assumptions", "The assumption set file is missing."
        ) from None
    with _LOCK:
        hit = _CACHE.get("evidence")
    if hit is not None and hit[0] == key:
        return _json(hit[1])
    body = _evidence_bytes(evidence, s.assumptions)
    with _LOCK:
        _CACHE["evidence"] = (key, body)
    return _json(body)


@router.get("/evidence/compiler-accuracy", response_model=dict[str, Any])
def compiler_accuracy() -> Response:
    """Return the committed compiler evaluation; refuse a missing or stale file.

    A file whose gold, recordings, sources or prompt version differ from this
    checkout is refused with the engine's reason, so stale numbers are never shown.
    """
    path = COMPILER_ACCURACY
    if path.is_symlink() or not path.is_file():
        raise Refusal(
            404, "no_compiler_accuracy", "There is no compiler evaluation file."
        )
    try:
        key: object = (str(path), _stamp(path))
    except OSError:
        raise Refusal(
            404, "no_compiler_accuracy", "There is no compiler evaluation file."
        ) from None
    with _LOCK:
        hit = _CACHE.get("compiler")
    if hit is not None and hit[0] == key:
        return _json(hit[1])
    body, note = read_compiler_accuracy(path, COMPILER_FIXTURES)
    if body is None:
        raise Refusal(409, "compiler_accuracy_stale", sentence(note))
    data = json.dumps(body, ensure_ascii=False).encode()
    with _LOCK:
        _CACHE["compiler"] = (key, data)
    return _json(data)


def shown_label(s: Settings, engine_label: str) -> str:
    """Return the label a calibration is shown under: the synthetic sample label on
    synthetic data (the engine only knows county numbers), else the engine's."""
    return SAMPLE_LABEL if s.label == SAMPLE_LABEL else engine_label


def _calibrate_work(
    ctx: JobContext, s: Settings, project_id: str, run_id: str
) -> dict[str, str]:
    folder = run_dir(s, store.read_project(s, project_id), run_id)
    with ctx.step("calibrate"):
        try:
            calibrate(
                folder,
                s.data_dir,
                EVIDENCE,
                compiler_eval=COMPILER_ACCURACY,
                fixtures=COMPILER_FIXTURES,
            )
        except CalibrateError as exc:
            ctx.fail("calibrate_refused", sentence(str(exc)))
        except (OSError, duckdb.Error) as exc:
            ctx.fail("calibrate_failed", sentence(str(exc)))
    label = shown_label(s, run_label(read_manifest(folder).counties))
    return {"run_id": run_id, "file": OUT, "label": label}


@router.post("/projects/{project_id}/runs/{run_id}/calibrate", status_code=202)
def calibrate_run(
    project_id: str, run_id: str, s: SettingsDep, runner: RunnerDep
) -> Job:
    """Queue the engine's calibrate for a run; its refusal ends the job failed."""
    folder = run_dir(s, store.read_project(s, project_id), run_id)
    own = read_manifest(folder).counties  # the run's own counties
    if exposed(s):  # ARCH-24 (f)
        refuse_statewide(s, own)
    refuse_other_counties(s, own)  # V20-alachua (A3), local servers too
    work = functools.partial(_calibrate_work, s=s, project_id=project_id, run_id=run_id)
    return runner.submit("calibrate", project_id, work)


@router.get(
    "/projects/{project_id}/runs/{run_id}/calibration",
    response_model=dict[str, Any],
)
def get_calibration(project_id: str, run_id: str, s: SettingsDep) -> Response:
    """Return the run's calibration.json; a link or a damaged file is refused."""
    folder = run_dir(s, store.read_project(s, project_id), run_id)
    try:
        body = json.loads(read_small(folder / OUT, CALIBRATION_MAX))
    except FileNotFoundError:
        raise Refusal(404, "not_calibrated", NOT_CALIBRATED) from None
    except (OSError, ValueError):
        raise Refusal(
            409,
            "calibration_unreadable",
            "The run's calibration file is a link, too large or damaged; calibrate "
            "the run again.",
        ) from None
    if not isinstance(body, dict):
        raise Refusal(
            409, "calibration_unreadable", "The run's calibration file is damaged."
        )
    if s.label == SAMPLE_LABEL:
        engine_label = body.get("label")
        body["label"] = SAMPLE_LABEL
        for part in LABELED_PARTS:
            value = body.get(part)
            if isinstance(value, dict) and value.get("label") == engine_label:
                value["label"] = SAMPLE_LABEL
    return JSONResponse(body)
