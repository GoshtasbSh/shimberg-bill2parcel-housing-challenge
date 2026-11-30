"""This file holds the project routes: projects, their bill (upload, paste or URL) and
the compile job that turns the bill into a draft.

Session 08 made it. File work runs in the threadpool (plain def handlers, or
run_in_threadpool from the one async upload handler), and a compile writes its draft
to a temp file renamed into place under the project lock. Session V28b added GET
/llm/providers, the read-only list the Settings screen (A1-2) picks a provider from.
"""

from __future__ import annotations

import contextlib
import datetime as dt
import functools
import hashlib
import json
import logging
import os
import re
import threading
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from collections import OrderedDict
from collections.abc import Callable
from pathlib import Path
from typing import Annotated, Any, Literal, NoReturn

from b2p.public import (
    EVAL_INPUTS,
    HTML_START,
    NAVIGATOR_HOST,
    NAVIGATOR_SAMPLING,
    PASTE_CODES,
    RECORDED_TARGET,
    ROLE_TIMEOUT_S,
    Ask,
    BillText,
    ChatRequest,
    CompileLog,
    IngestError,
    Ledger,
    ProviderConfig,
    ProviderError,
    Reader,
    ReaderScore,
    RulesFile,
    Target,
    chat_provider,
    check_base_url,
    check_url,
    compile_bill,
    compiler_score,
    default_sampling,
    fake_provider,
    fetch_url,
    ingest,
    is_chat_model,
    list_models,
    llm_hosts,
    load_config,
    local_mode,
    move_file,
    navigator_provider,
    numbered_lines,
    pdf,
    read_yaml,
    reader_scores,
    rules_hash,
)
from fastapi import APIRouter, Depends, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator

from b2p_api import store, supervisor
from b2p_api.app import (
    INGEST_MEM_MB,
    KEY_HEADER,
    KEY_MAX,
    KEY_MIN,
    ApiError,
    Refusal,
    Settings,
    redact,
    register_secret,
    request_secret,
    settings_of,
)
from b2p_api.jobs import Job, JobCancelled, JobContext, JobRunner, JobStep, RunnerDep
from b2p_api.store import BillInfo, DraftInfo, Project, ProjectSettings

log = logging.getLogger("b2p_api.projects")

TITLE_MAX = 120
# Bidi embeddings, overrides and isolates can make a title display other than it reads.
BIDI_CONTROLS = frozenset("‪‫‬‭‮⁦⁧⁨⁩")

# Module constants so tests can patch them; handlers read them at call time.
PASTE_LIMIT = ingest.MAX_BYTES
URL_HANDLERS: tuple[urllib.request.BaseHandler, ...] = ()
PROVIDER_HANDLERS: tuple[urllib.request.BaseHandler, ...] = ()
NAME_MAX = 200
FAKE_MODEL = "fake provider replaying recordings"
NO_KEY = (
    "This model host needs your key: send it in the X-B2P-LLM-Key header of the "
    "compile request. It is used for that compile only and never stored."
)
BAD_KEY = "The X-B2P-LLM-Key header is too long or holds characters a key cannot."
SHORT_KEY = (
    f"The X-B2P-LLM-Key header is too short: a model key needs at least {KEY_MIN} "
    "characters."
)
# V20-keyrule (A1-2 audit): the CLI refuses a model name or base url holding the key
# (compiler/user_provider.py); the route does too, before the name reaches a job.
KEY_IN_NAME = (
    "The model name or base url holds your key; send the key only in the "
    "X-B2P-LLM-Key header."
)
NO_MODEL = (
    "no model configured; add .env with B2P_LLM_BASE_URL, B2P_LLM_API_KEY and "
    "B2P_LLM_MODEL. Only the fixture bills can be compiled without one."
)
UNSUPPORTED = "Only PDF or plain text bills can be uploaded."
TOO_LARGE_FILE = "The file is larger than 50 MB."
TOO_LARGE_TEXT = "The text is larger than 50 MB."
NO_BILL = "This project has no bill yet; add one first."
BILL_CHANGED = "The bill was replaced while this compile ran; compile again."
LAST_LOG = "last-compile.log.json"
PROGRESS_EVERY = 5
# Live test 2026-11-30 BUG-14: what stays when the user stops a running draft.
ON_STOP = (
    "Stop ends the draft before its next model request: nothing read in this draft "
    "is kept, and the last finished draft (if any) stays as it was."
)
STORED_RE = re.compile(r"^bill-[0-9a-f]{16}\.(pdf|txt|html)$")
CODE_RE = re.compile(r"^[a-z][a-z0-9_]*$")
# C0 control bytes a text bill may not hold (tab, LF, FF and CR are allowed). In UTF-8
# they never occur inside a multibyte character, so a byte check is exact.
_CONTROL_BYTES = bytes(b for b in range(32) if b not in (9, 10, 12, 13))
_REFUSED_STATUS = {"too_large": 413, "url_not_allowed": 400, "fetch_failed": 502}
# A text bill up to this size is read in this process (milliseconds). A larger one and
# every PDF are read by a child process: re holds the GIL for a whole search, so a long
# read on a thread would stall the event loop and every other request.
INLINE_INGEST_MAX = 1024 * 1024
# Wall-clock limits on the child: a 50 MB text bill reads in about 20 s; a PDF keeps
# the engine's own PDF and OCR budgets with a minute to spare.
TEXT_INGEST_TIMEOUT_S = 120.0
PDF_INGEST_TIMEOUT_S = float(pdf.PDF_BUDGET_S + pdf.OCR_BUDGET_S + 60)
# The child reads the bill bytes on stdin and writes one JSON line (the BillText fields
# but the text, or an IngestError, or only the type of any other exception), then the
# text as UTF-8 when asked for it.
# Session V08 (ARCH-16): the -c code of the ingest child, run behind the supervisor's
# SIGTERM prelude; tests swap it for a planted child.
INGEST_CHILD = """\
import json, sys
try:
    from b2p.public import IngestError, ingest_bytes
    data = sys.stdin.buffer.read()
    try:
        bill = ingest_bytes(data, sys.argv[1])
    except IngestError as exc:
        head, text = {"code": exc.code, "message": exc.message}, ""
    else:
        head = {"bill": bill.model_dump(mode="json", exclude={"text"})}
        text = bill.text if sys.argv[2] == "1" else ""
except BaseException as exc:
    head, text = {"crash": type(exc).__name__}, ""
out = sys.stdout.buffer
out.write(json.dumps(head).encode() + b"\\n" + text.encode("utf-8", "surrogatepass"))
out.flush()
"""

# Step 4 of the extraction proof plan (2026-11-23): the same child reads the bill's
# underline and strike markup into pieces for a pieces-mode compile. It writes the
# bill head line, then one JSON object with the text and the pieces.
PIECES_CHILD = """\
import json, sys
try:
    from b2p.public import IngestError, read_pieces
    data = sys.stdin.buffer.read()
    try:
        bill, ledger = read_pieces(data, sys.argv[1])
    except IngestError as exc:
        head, body = {"code": exc.code, "message": exc.message}, {}
    else:
        head = {"bill": bill.model_dump(mode="json", exclude={"text"})}
        body = {"text": bill.text, "ledger": ledger.model_dump(mode="json")}
except BaseException as exc:
    head, body = {"crash": type(exc).__name__}, {}
out = sys.stdout.buffer
out.write(json.dumps(head).encode() + b"\\n" + json.dumps(body).encode())
out.flush()
"""
PIECES_SUFFIXES = (".html", ".htm", ".pdf")

router = APIRouter(
    responses={
        404: {"model": ApiError},
        409: {"model": ApiError},
        413: {"model": ApiError},
        415: {"model": ApiError},
        422: {"model": ApiError},
    }
)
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


class BillPaste(BaseModel):
    """The body of POST /bill/text: the bill as plain text."""

    model_config = ConfigDict(extra="forbid")

    text: str


class BillUrl(BaseModel):
    """The body of POST /bill/url: an https URL on a Florida legislative host."""

    model_config = ConfigDict(extra="forbid")

    url: str = Field(max_length=2048)


class ProviderChoice(BaseModel):
    """A1-2 (Session V05c): the model a compile calls, chosen per request. base_url
    must pass check_base_url (llm_hosts.yaml, or a loopback model in local mode); the
    key is never in the body, only in the X-B2P-LLM-Key header of that request."""

    model_config = ConfigDict(extra="forbid")

    base_url: str = Field(max_length=200)
    model: str = Field(min_length=1, max_length=200, pattern=r"^[A-Za-z0-9._:/@-]+$")


class CompileRequest(BaseModel):
    """The body of POST /compile; subsection limits a statute compile to one part.
    provider (V05c) picks the model host and id; without it the env file's
    NaviGator settings or the fixture replay are used, as before."""

    model_config = ConfigDict(extra="forbid")

    subsection: str | None = Field(default=None, pattern=r"^\(?[0-9A-Za-z]{1,8}\)?$")
    provider: ProviderChoice | None = None
    # Step 4 of the extraction proof plan: ask every piece of the bill every cited
    # question. None: on for a real model and an HTML or PDF bill, off for the
    # fixture replay (its recordings are per clause) and for plain text.
    pieces: bool | None = None
    # Step 6: the second reader and the tie-breaker (AI roles in Settings). A role on
    # the env file's host uses the env key; on any other host the request's key.
    second: ProviderChoice | None = None
    tiebreak: ProviderChoice | None = None
    # True: one reader only, no default second reader or tie-breaker.
    one_reader: bool = False
    # True (team lead 2026-11-29): no tie-breaker, also when the default second
    # reader rides along.
    no_tiebreak: bool = False


def _sentence(text: str) -> str:
    text = text.strip()
    text = text[:1].upper() + text[1:]
    return text if text.endswith(".") else text + "."


def _ingest_refusal(exc: IngestError) -> Refusal:
    """Turn an engine IngestError into a refusal with its code and a plain reason."""
    if exc.code == "too_large":
        return Refusal(413, "too_large", TOO_LARGE_FILE)
    reason = _sentence(exc.message)
    if exc.code in PASTE_CODES:
        reason += " Paste text instead."
    status = 400 if exc.code == "empty" else _REFUSED_STATUS.get(exc.code, 422)
    return Refusal(status, exc.code, reason)


def sniff(data: bytes) -> str:
    """Name the stored extension from the bytes: pdf, html or txt; else refuse 415."""
    if data.startswith(b"%PDF-"):
        return "pdf"
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise Refusal(415, "unsupported_type", UNSUPPORTED) from None
    if len(data.translate(None, _CONTROL_BYTES)) != len(data):
        raise Refusal(415, "unsupported_type", UNSUPPORTED)
    return "html" if HTML_START.match(text) else "txt"


def display_name(name: str) -> str:
    """Keep a name for display only: no control or direction characters, 200 at most."""
    kept = "".join(
        c
        for c in name
        if unicodedata.category(c) not in ("Cc", "Cs") and c not in BIDI_CONTROLS
    )
    return kept.strip()[:NAME_MAX] or "bill"


def _clear_draft(folder: Path, project: Project) -> None:
    drafts = folder / "drafts"
    names = [LAST_LOG]
    if project.draft is not None:
        names += [Path(project.draft.file).name, Path(project.draft.log_file).name]
    for name in names:
        with contextlib.suppress(FileNotFoundError):
            (drafts / name).unlink()
    project.draft = None


def read_bill(
    data: bytes,
    source: str,
    *,
    with_text: bool = True,
    settings: Settings | None = None,
) -> BillText:
    """ingest_bytes(data, source), in a child process for a PDF or a large text.

    Session V08 (ARCH-16): the child starts on the supervisor (posix_spawn, never fork:
    fork in a process whose pyarrow or DuckDB threads run can crash the child on
    macOS), in its own process group, with the base environment only (no proxy, CA
    bundle or model variable; the engine folders from settings when given). Past
    the time limit the whole group is killed. Without with_text the text is empty.
    """
    is_pdf = data.startswith(b"%PDF-")
    if not is_pdf and len(data) <= INLINE_INGEST_MAX:
        return ingest.ingest_bytes(data, source)
    head, text = _ingest_child(
        INGEST_CHILD, data, [source, str(int(with_text))], settings
    )
    return BillText(text=text.decode("utf-8", "surrogatepass"), **head["bill"])


def read_bill_pieces(
    path: Path, settings: Settings | None = None
) -> tuple[BillText, Ledger]:
    """The bill and its pieces, read from its own markup in the child process (step 4
    of the extraction proof plan); the same limits as read_bill."""
    head, rest = _ingest_child(
        PIECES_CHILD, ingest.read_file(path), [str(path)], settings
    )
    body = json.loads(rest)
    bill = BillText(text=body["text"], **head["bill"])
    return bill, Ledger.model_validate(body["ledger"])


def _ingest_child(
    script: str, data: bytes, argv: list[str], settings: Settings | None
) -> tuple[dict[str, Any], bytes]:
    """Run a bill reader child; return its head line and the rest of its output."""
    source = argv[0]
    is_pdf = data.startswith(b"%PDF-")
    timeout = PDF_INGEST_TIMEOUT_S if is_pdf else TEXT_INGEST_TIMEOUT_S
    cap = INGEST_MEM_MB if settings is None else settings.ingest_mem_mb
    code = supervisor.child_code(script, cap)
    env = (
        supervisor.child_env()
        if settings is None
        else supervisor.child_env(settings.data_dir, settings.layers_dir)
    )
    try:
        done = supervisor.run_capture(
            ["-I", "-c", code, *argv],
            env=env,
            stdin=data,
            timeout_s=timeout,
            mem_cap_mb=cap,
        )
    except supervisor.ChildOverMemory:
        raise IngestError(
            "memory_cap", f"reading the bill used more than {cap:,} MB of memory"
        ) from None
    except supervisor.ChildTimeout:
        raise IngestError(
            "unreadable", f"reading the bill took over {timeout:g} s"
        ) from None
    head_line, _, text = done.stdout.partition(b"\n")
    try:
        head = json.loads(head_line)
    except ValueError:
        head = {"crash": f"exit status {done.returncode}"}
    if "code" in head:
        raise IngestError(str(head["code"]), str(head["message"]))
    if head.get("crash") == "MemoryError":  # Linux: RLIMIT_AS stopped the reader
        raise IngestError(
            "memory_cap", f"reading the bill used more than {cap:,} MB of memory"
        )
    if "bill" not in head:
        raise RuntimeError(f"the bill reader failed ({head.get('crash')})")
    del source
    return head, text


def read_bill_file(path: Path, settings: Settings | None = None) -> BillText:
    """The engine's ingest(path), with the bytes read by read_bill."""
    return read_bill(ingest.read_file(path), str(path), settings=settings)


def refuse_non_bill(text: BillText) -> None:
    """Refuse a text that is not a bill or a statute, and a bill or statute of a
    state without a state pack (Step 2 E, team lead 2026-11-28: any PDF is read,
    then checked); a text naming no state is read under the active pack."""
    found = text.check
    if found is None:
        return
    if found.kind == "not_a_bill":
        raise Refusal(422, "not_a_bill", _sentence(found.reason))
    if found.other_state:
        raise Refusal(
            422,
            "state_not_supported",
            f"This is a {found.state} {found.kind}. Bill2Parcel reads and runs "
            f"{found.pack} bills only today; another state needs its own state pack "
            "(parcels, zoning and permits).",
        )


def store_bill(
    s: Settings,
    project_id: str,
    data: bytes,
    *,
    original: str,
    ext: str | None = None,
    url: str | None = None,
) -> BillInfo:
    """Check, read the metadata of, and store a bill; replacing one clears the draft.

    Metadata comes from the bytes in memory (the engine's own page, time and OCR
    limits apply). The file and project.json are written under the project lock, so
    a compile that checks the bill there sees either the old bill or the new one.
    """
    folder = store.project_dir(s, project_id)
    if not data:
        raise Refusal(400, "empty", "The file is empty.")
    if len(data) > ingest.MAX_BYTES:
        raise Refusal(413, "too_large", TOO_LARGE_FILE)
    ext = ext or sniff(data)
    digest = hashlib.sha256(data).hexdigest()
    stored = f"bill-{digest[:16]}.{ext}"
    try:
        text = read_bill(data, url or stored, with_text=False, settings=s)
    except IngestError as exc:
        raise _ingest_refusal(exc) from None
    refuse_non_bill(text)
    info = BillInfo(
        stored_name=stored,
        original_name=display_name(original),
        kind="url" if url else ("pdf" if ext == "pdf" else "text"),
        url=url,
        bytes=len(data),
        sha256=digest,
        uploaded_at=dt.datetime.now(dt.UTC),
        metadata=text.metadata,
        warnings=text.warnings,
        check=text.check,
    )
    bills = folder / "bill"
    with store.project_lock(project_id):
        project = store.read_project(s, project_id)
        bills.mkdir(exist_ok=True)
        store.write_bytes(bills / stored, data)
        _clear_draft(folder, project)
        project.bill = info
        store.save_project(s, project)
        for entry in os.scandir(bills):
            if entry.name != stored and not entry.name.startswith(".tmp-"):
                with contextlib.suppress(OSError):
                    os.unlink(entry.path)
    return info


@router.post("/projects/{project_id}/bill", status_code=201)
async def upload_bill(
    project_id: str, request: Request, file: UploadFile, s: SettingsDep
) -> BillInfo:
    """Upload a bill as the multipart field file; the type is sniffed from the bytes."""
    form = await request.form()  # already parsed for file, so this reads nothing
    if len(form.getlist("file")) != 1:
        raise Refusal(400, "bad_request", "Send exactly one file, in the field file.")
    data = await file.read(ingest.MAX_BYTES + 1)
    return await run_in_threadpool(
        functools.partial(store_bill, original=file.filename or "bill"),
        s,
        project_id,
        data,
    )


@router.post("/projects/{project_id}/bill/text", status_code=201)
def paste_bill(project_id: str, body: BillPaste, s: SettingsDep) -> BillInfo:
    """Store pasted text as a text bill; at most 50 MB as UTF-8."""
    store.project_dir(s, project_id)
    try:
        data = body.text.encode("utf-8")
    except UnicodeEncodeError:
        raise Refusal(
            400, "unreadable", "The pasted text is not valid Unicode."
        ) from None
    if not data:
        raise Refusal(400, "empty", "The pasted text is empty.")
    if len(data) > PASTE_LIMIT:
        raise Refusal(413, "too_large", TOO_LARGE_TEXT)
    return store_bill(s, project_id, data, original="pasted text", ext="txt")


@router.post("/projects/{project_id}/bill/url", status_code=201)
def url_bill(project_id: str, body: BillUrl, s: SettingsDep) -> BillInfo:
    """Fetch a bill from an allowed Florida URL (checked first) and store it."""
    store.project_dir(s, project_id)
    # A copied address often carries a space or newline around it (live test
    # 2026-11-28): trimmed here; check_url still refuses any space inside it.
    url = body.url.strip()
    try:
        check_url(url)
        data = fetch_url(url, handlers=URL_HANDLERS)
    except IngestError as exc:
        raise _ingest_refusal(exc) from None
    try:
        return store_bill(s, project_id, data, original=url, url=url)
    except Refusal as exc:
        # A bill's web page names its number but holds no text (live test
        # 2026-11-28): point to the page's bill text link.
        if exc.error.code == "not_a_bill" and "/billtext/" not in url.lower():
            raise Refusal(
                exc.status,
                exc.error.code,
                exc.error.reason + " This address looks like a bill's web page, not "
                "its text: open the page's Bill Text tab and use the PDF link (an "
                "address with /BillText/ in it), or upload the PDF.",
            ) from None
        raise


class BillLine(BaseModel):
    """One bill line with the printed number that rule citations use."""

    number: int
    text: str


class BillLines(BaseModel):
    """The project's bill as numbered lines, for the review page's reader."""

    sha256: str
    lines: list[BillLine]


# Lead walk 2026-11-23: read once per bill (a PDF read runs in a child, about a second).
_LINES_LOCK = threading.Lock()
_LINES: OrderedDict[str, BillLines] = OrderedDict()
LINES_CACHE_MAX = 8


@router.get("/projects/{project_id}/bill/lines")
def bill_lines(project_id: str, s: SettingsDep) -> BillLines:
    """Return every line of the project's bill with its printed line number (the
    numbering of rule citations), so the review page can show the whole bill and
    highlight the focused rule's lines. 409 no_bill when there is none."""
    project = store.read_project(s, project_id)
    bill = project.bill
    if bill is None or not STORED_RE.fullmatch(bill.stored_name):
        raise Refusal(409, "no_bill", NO_BILL)
    with _LINES_LOCK:
        hit = _LINES.get(bill.sha256)
    if hit is not None:
        return hit
    path = store.project_dir(s, project_id) / "bill" / bill.stored_name
    try:
        text = read_bill_file(path, s).text
    except IngestError as exc:
        raise _ingest_refusal(exc) from None
    found = BillLines(
        sha256=bill.sha256,
        lines=[BillLine(number=n, text=t) for n, t in numbered_lines(text)],
    )
    with _LINES_LOCK:
        _LINES[bill.sha256] = found
        while len(_LINES) > LINES_CACHE_MAX:
            _LINES.popitem(last=False)
    return found


@functools.lru_cache(maxsize=4)
def fixture_index(fixtures: Path) -> dict[str, tuple[str, str | None]]:
    """Map the sha256 of each single-input gold bill to its gold id and subsection.

    Built from EVAL_INPUTS once per fixtures folder; rows with more than one input
    (livelocal) are left out, since a project stores one bill.
    """
    index: dict[str, tuple[str, str | None]] = {}
    for gold_id, inputs, subsection, _ in EVAL_INPUTS:
        if len(inputs) != 1:
            continue
        try:
            data = (fixtures / inputs[0]).read_bytes()
        except OSError:
            continue
        index[hashlib.sha256(data).hexdigest()] = (gold_id, subsection)
    return index


def provider_for(s: Settings, bill_sha256: str) -> tuple[Ask, str, str, str | None]:
    """Return (ask, provider name, model label, subsection) for a bill.

    NaviGator when all three B2P_LLM_* values are set (subsection None: the request's
    is used); else the fake provider for a fixture bill (the gold subsection, so the
    recorded keys match); else refuse with no_model.
    """
    try:
        config = load_config(env_file=s.env_file)
    except ProviderError as exc:
        if not str(exc).startswith("provider not configured"):
            reason = f"The model settings (B2P_LLM_*) cannot be used: {exc}."
            raise Refusal(409, "model_config", reason) from None
    else:
        # load_config refused a model or base url holding the key (V20-keycheck).
        register_secret(config.api_key.get_secret_value())
        ask = navigator_provider(config, handlers=PROVIDER_HANDLERS)
        return ask, "navigator", config.model, None
    fake = fixture_provider(s, bill_sha256)
    if fake is None:
        raise Refusal(409, "no_model", NO_MODEL)
    return fake


def env_host(s: Settings) -> str | None:
    """The host of the env file's B2P_LLM_BASE_URL (checked), or None without one."""
    try:
        return check_base_url(load_config(env_file=s.env_file).base_url).host
    except ProviderError:
        return None


class LlmHostOut(BaseModel):
    """One allowlisted model host as the Settings screen lists it (V28b)."""

    id: str
    label: str
    host: str
    base_url: str
    adapter: str


class DefaultModel(BaseModel):
    """The model a compile uses with no provider choice: the env file's (kind
    navigator, whatever allowlisted host it names) or the recorded replay of the
    fixture bills. server_key says only whether the env file holds a key."""

    kind: Literal["navigator", "replay"]
    host: str | None
    model: str | None
    server_key: bool


class MeasuredScore(BaseModel):
    """The committed compiler evaluation totals of the one measured host and model."""

    host: str
    model: str
    precision: float
    recall: float
    matched: int
    gold: int
    inputs: int


class DefaultRoles(BaseModel):
    """Step 6: the second reader and tie-breaker a pieces compile uses when the user
    sets none (models on the server's NaviGator); None without a NaviGator env."""

    second: str | None
    tiebreak: str | None


class Providers(BaseModel):
    """GET /llm/providers: everything the provider picker needs, never a key."""

    hosts: list[LlmHostOut]
    local_mode: bool
    default: DefaultModel
    scores: list[MeasuredScore]
    roles: DefaultRoles = DefaultRoles(second=None, tiebreak=None)


class ModelOut(BaseModel):
    """One model a host lists, with its measured reader score when there is one.
    measured is False for a model with no measured score (live test 2026-11-30 BUG-3:
    the Settings list labels it "not measured")."""

    id: str
    score: ReaderScore | None = None
    measured: bool = False


class ModelList(BaseModel):
    """GET /llm/models: the host's live model list, measured models first."""

    host: str
    models: list[ModelOut]


@router.get("/llm/models")
def list_host_models(
    request: Request,
    s: SettingsDep,
    host: str | None = None,
    base_url: str | None = None,
) -> ModelList:
    """Step 6 of the extraction proof plan: the models an allowlisted host lists
    (GET /v1/models), for the Settings readers. The env file's host is asked with the
    env file's key unless the request brings one; any other host only with the
    request's X-B2P-LLM-Key header, used for this call only. Team lead 2026-11-29: a
    local loopback model (Ollama, LM Studio, llama.cpp, vLLM) is listed by its
    base_url in local mode only (check_base_url), with the request's key if it has
    one. Never returns a key."""
    key = request_key(request)
    with contextlib.ExitStack() as scope:
        if key is not None:
            scope.enter_context(request_secret(key))
        if base_url is not None:
            try:
                endpoint = check_base_url(base_url)
            except ProviderError as exc:
                raise Refusal(409, "model_config", _sentence(str(exc))) from None
            if not endpoint.local:
                raise Refusal(
                    409, "model_config", "Use the host id for an allowlisted host."
                )
            name = endpoint.host
            config = ProviderConfig(
                base_url=base_url, model="list", api_key=SecretStr(key or "")
            )
        else:
            by_id = {h.id: h for h in llm_hosts().values()}
            if host is None or host not in by_id:
                raise Refusal(
                    404, "no_host", "That model host is not on the allowed list."
                )
            name = by_id[host].host
            if key is None and env_host(s) == name:
                env = load_config(env_file=s.env_file)
                register_secret(env.api_key.get_secret_value())
                config = ProviderConfig(
                    base_url=env.base_url, model=env.model, api_key=env.api_key
                )
            elif key is None:
                raise Refusal(409, "no_key", NO_KEY)
            else:
                config = ProviderConfig(
                    base_url=by_id[host].base_url, model="list", api_key=SecretStr(key)
                )
        del key
        try:
            ids = list_models(config, handlers=PROVIDER_HANDLERS)
        except ProviderError as exc:
            raise Refusal(502, "model_list", _sentence(redact(str(exc)))) from None
    scores = {r.model: r for r in reader_scores() if r.host == name}
    ranked = [m for m in scores if m in ids]
    rest = [m for m in ids if m not in scores]
    return ModelList(
        host=name,
        models=[ModelOut(id=m, score=scores[m], measured=True) for m in ranked]
        + [ModelOut(id=m) for m in rest],
    )


@router.get("/llm/providers")
def list_providers(s: SettingsDep) -> Providers:
    """The allowlisted hosts (llm_hosts.yaml) with the base url a compile sends, local
    mode, the default model and the measured compiler score (V05d compiler_score).
    The env file's key is read by load_config into a SecretStr and dropped here."""
    hosts = [
        LlmHostOut(
            id=h.id,
            label=h.label,
            host=h.host,
            base_url=h.base_url,
            adapter=h.adapter,
        )
        for h in llm_hosts().values()
    ]
    try:
        config = load_config(env_file=s.env_file)
        default = DefaultModel(
            kind="navigator",
            host=check_base_url(config.base_url).host,
            model=config.model,
            server_key=True,
        )
        del config
    except ProviderError:
        default = DefaultModel(kind="replay", host=None, model=None, server_key=False)
    target = RECORDED_TARGET
    got = compiler_score(target.host, target.model)
    scores = []
    if isinstance(got, dict):
        t = got["all"]
        scores.append(
            MeasuredScore(
                host=target.host,
                model=target.model,
                precision=t["precision"],
                recall=t["recall"],
                matched=t["matched"],
                gold=t["gold"],
                inputs=t["inputs"],
            )
        )
    navigator = default.kind == "navigator" and default.host == NAVIGATOR_HOST
    roles = DefaultRoles(
        second=DEFAULT_SECOND if navigator else None,
        tiebreak=DEFAULT_TIEBREAK if navigator else None,
    )
    return Providers(
        hosts=hosts,
        local_mode=local_mode(),
        default=default,
        scores=scores,
        roles=roles,
    )


def fixture_provider(
    s: Settings, bill_sha256: str
) -> tuple[Ask, str, str, str | None] | None:
    """Return the fake provider tuple for a fixture bill, or None for any other bill."""
    found = fixture_index(s.recordings_dir.parent).get(bill_sha256)
    if found is None:
        return None
    gold_id, subsection = found
    return fake_provider(s.recordings_dir / gold_id), "fake", FAKE_MODEL, subsection


class _Offline(urllib.request.BaseHandler):
    """Refuses every request, so an offline compile never downloads (data rule)."""

    handler_order = 100

    def http_open(self, req: urllib.request.Request) -> NoReturn:
        raise urllib.error.URLError("network refused for an offline compile")

    https_open = ftp_open = file_open = data_open = http_open


def offline_handlers() -> tuple[urllib.request.BaseHandler, ...]:
    """Handlers for a fake provider compile: statute misses become warnings."""
    return (_Offline(),)


def _counting(
    ask: Ask, ctx: JobContext, asked: str = "clauses asked"
) -> tuple[Callable[[Ask], Ask], Callable[[], int]]:
    """Return a wrapper for each reader's ask and the count of model requests. Every
    request is counted on the job's live progress (in memory, BUG-14); a stopped job
    sends no further request (JobCancelled); every PROGRESS_EVERY requests the
    running step shows the count."""
    calls = 0
    guard = threading.Lock()

    def wrap(inner: Ask) -> Ask:
        def counted(request: ChatRequest) -> dict[str, object]:
            nonlocal calls
            if ctx.cancelled:
                raise JobCancelled()
            with guard:
                calls += 1
                n = calls
            ctx.count_request()
            if n % PROGRESS_EVERY == 0:
                ctx.update(count=n, detail=f"{n} {asked}")
            return inner(request)

        return counted

    return wrap, lambda: calls


def _failure(error: str | None) -> tuple[str, str]:
    """Split a CompileLog error "code: message" on its first ": "."""
    code, sep, reason = (error or "").partition(": ")
    if not sep or not CODE_RE.fullmatch(code):
        return "compile_failed", error or "the compile failed"
    return code, reason


def compile_target(provider: str, model: str, host: str | None = None) -> Target:
    """The target the compile keys its requests for (key v2, D-4.3): the chosen host
    (NaviGator by default) with the model and that host's sampling, or the target the
    fixture recordings were made with for a replay."""
    if provider == "navigator" and host in (None, NAVIGATOR_HOST):
        return Target(host=NAVIGATOR_HOST, model=model, sampling=NAVIGATOR_SAMPLING)
    if provider == "navigator" and host is not None:
        return Target(host=host, model=model, sampling=default_sampling(host))
    return RECORDED_TARGET


def chosen_provider(
    choice: ProviderChoice, key: str | None, s: Settings | None = None
) -> tuple[Ask, str, str, str]:
    """Build the ask for a per-request provider choice (A1-2) and return it with the
    provider name, the model id and the host. The key lives only in the ask's
    ProviderConfig (a SecretStr) and is dropped with it when the job ends. Team lead
    2026-11-29: with no key, a choice on the env file's host (any of its models) uses
    the env key, as the second reader and tie-breaker already do."""
    if key and (key in choice.model or key in choice.base_url):
        raise Refusal(409, "model_config", KEY_IN_NAME)
    try:
        endpoint = check_base_url(choice.base_url)
    except ProviderError as exc:
        raise Refusal(409, "model_config", _sentence(str(exc))) from None
    secret = SecretStr(key or "")
    if not key and s is not None and env_host(s) == endpoint.host:
        env = load_config(env_file=s.env_file)
        register_secret(env.api_key.get_secret_value())
        secret = env.api_key
    elif not endpoint.local and not key:
        raise Refusal(409, "no_key", NO_KEY)
    try:
        config = ProviderConfig(
            base_url=choice.base_url, model=choice.model, api_key=secret
        )
        ask = chat_provider(config, handlers=PROVIDER_HANDLERS)
    except ProviderError as exc:
        raise Refusal(409, "model_config", _sentence(str(exc))) from None
    return ask, "navigator", choice.model, endpoint.host


# Step 6 default roles (team lead decision 6, 2026-11-23): two NaviGator readers from
# different makers (Google gemma first, OpenAI gpt-oss-120b second) and a third maker
# (Meta llama-3.3-70b) as tie-breaker on disputed pieces only. Claude takes the
# tie-breaker role when the user picks it in Settings with a key.
DEFAULT_SECOND = "gpt-oss-120b"
DEFAULT_TIEBREAK = "llama-3.3-70b-instruct"


def role_reader(
    s: Settings, choice: ProviderChoice, key: str | None, name: str = "reader"
) -> Reader:
    """Build one AI role (step 6). The key stays in the ask's ProviderConfig
    (a SecretStr) and is dropped with it when the job ends. key must be the key of
    this reader's own host (live test 2026-11-30 BUG-4); with none, a host that needs
    one is refused by the reader's name before anything runs."""
    try:
        endpoint = check_base_url(choice.base_url)
    except ProviderError as exc:
        raise Refusal(409, "model_config", _sentence(str(exc))) from None
    if key and (key in choice.model or key in choice.base_url):
        raise Refusal(409, "model_config", KEY_IN_NAME)
    if env_host(s) == endpoint.host:
        env = load_config(env_file=s.env_file)
        register_secret(env.api_key.get_secret_value())
        secret = env.api_key
    elif key or endpoint.local:
        secret = SecretStr(key or "")
    else:
        raise Refusal(
            409,
            "no_key",
            f"The {name} ({choice.model} on {endpoint.host}) needs your key for "
            f"{endpoint.host}: hold it on Settings. Nothing was run.",
        )
    try:
        config = ProviderConfig(
            base_url=choice.base_url, model=choice.model, api_key=secret
        )
        ask = chat_provider(
            config, handlers=PROVIDER_HANDLERS, timeout_s=ROLE_TIMEOUT_S
        )
    except ProviderError as exc:
        raise Refusal(409, "model_config", _sentence(str(exc))) from None
    target = Target(
        host=endpoint.host,
        model=choice.model,
        sampling=default_sampling(endpoint.host),
    )
    return Reader(choice.model, ask, target)


# Team lead 2026-11-29: the three readers may sit on different hosts, so the second
# reader and the tie-breaker may each bring their own key; without one they use the
# X-B2P-LLM-Key of the request only when they sit on reader 1's chosen host (live
# test 2026-11-30 BUG-4: a key is sent only to its own host).
SECOND_KEY_HEADER = f"{KEY_HEADER}-Second"
TIEBREAK_KEY_HEADER = f"{KEY_HEADER}-Tiebreak"


def _own_key(
    choice: ProviderChoice, own: str | None, key: str | None, first: str | None
) -> str | None:
    """A reader's key: its own header, else reader 1's key when both readers sit on
    the same scheme, host and port as reader 1's chosen base url (first), else None.
    Never another host's key (J10 round 2: 127.0.0.1:11434 is not 127.0.0.1:1234)."""
    if own is not None or key is None or first is None:
        return own
    return key if _origin(choice.base_url) == _origin(first) else None


_DEFAULT_PORTS = {"http": 80, "https": 443}


def _origin(url: str) -> tuple[str, str, int | None]:
    """(scheme, host, port) of a url, a scheme's default port filled in."""
    parts = urllib.parse.urlsplit(url)
    scheme = parts.scheme.lower()
    try:
        port = parts.port
    except ValueError:
        port = None
    return scheme, (parts.hostname or ""), port or _DEFAULT_PORTS.get(scheme)


def request_key(request: Request, header: str = KEY_HEADER) -> str | None:
    """The user's model key from this request's X-B2P-LLM-Key header (or a reader's
    own header), or None; a value too long, too short (V05d: under KEY_MIN) or not
    printable ASCII is refused without being echoed."""
    value = request.headers.get(header)
    if value is None or value == "":
        return None
    if len(value) > KEY_MAX or not all("!" <= c <= "~" for c in value):
        raise Refusal(400, "bad_key", BAD_KEY)
    if len(value) < KEY_MIN:
        raise Refusal(400, "bad_key", SHORT_KEY)
    return value


def _bill_matches(s: Settings, project_id: str, sha256: str) -> bool:
    bill = store.read_project(s, project_id).bill
    return bill is not None and bill.sha256 == sha256


def _compile_work(
    ctx: JobContext,
    *,
    s: Settings,
    project: Project,
    bill: BillInfo,
    ask: Ask,
    provider: str,
    model: str,
    subsection: str | None,
    host: str | None = None,
    secret: SecretStr | None = None,
    pieces: bool | None = None,
    second: Reader | None = None,
    tiebreak: Reader | None = None,
    role_secrets: tuple[SecretStr, ...] = (),
) -> dict[str, str]:
    """The compile job: compile into temp files, then rename them under the lock. A
    per-request key (secret) and the readers' own keys are redacted from every log
    record while the job runs."""
    failure: str | None = None
    with contextlib.ExitStack() as scope:
        for held in (secret, *role_secrets):
            if held is not None:
                scope.enter_context(request_secret(held.get_secret_value()))
        try:
            return _compile_steps(
                ctx,
                s=s,
                project=project,
                bill=bill,
                ask=ask,
                provider=provider,
                model=model,
                subsection=subsection,
                host=host,
                pieces=pieces,
                second=second,
                tiebreak=tiebreak,
            )
        except (Refusal, JobCancelled):
            raise  # their text is built here and never holds a key
        except Exception as exc:
            if secret is None and not role_secrets:
                raise
            # The runner logs a crash after this scope ends, when the key is no
            # longer redacted, so the traceback is logged here, redacted, and a
            # plain error with no context goes up.
            log.exception("compile job %s crashed", ctx.job_id)
            failure = f"{type(exc).__name__}: {redact(str(exc))}"[:500]
    raise RuntimeError(f"the compile crashed ({failure})")


def _compile_steps(
    ctx: JobContext,
    *,
    s: Settings,
    project: Project,
    bill: BillInfo,
    ask: Ask,
    provider: str,
    model: str,
    subsection: str | None,
    host: str | None,
    pieces: bool | None = None,
    second: Reader | None = None,
    tiebreak: Reader | None = None,
) -> dict[str, str]:
    pid, sha = project.id, bill.sha256
    bill_path = store.project_dir(s, pid) / "bill" / bill.stored_name
    if pieces is None:
        pieces = provider != "fake" and bill_path.suffix.lower() in PIECES_SUFFIXES
    reader: Any = (
        functools.partial(read_bill_pieces, bill_path, s)
        if pieces
        else functools.partial(read_bill_file, bill_path, s)
    )
    folder = store.project_dir(s, pid)
    drafts = folder / "drafts"
    drafts.mkdir(exist_ok=True)
    tmp_out = drafts / f".compile-{ctx.job_id}.yaml"
    tmp_log = drafts / f".compile-{ctx.job_id}.log.json"
    draft, log_file = drafts / f"{pid}.yaml", drafts / f"{pid}.log.json"
    try:
        with store.project_lock(pid):
            if not _bill_matches(s, pid, sha):
                ctx.fail("bill_changed", BILL_CHANGED)
        asked = "model requests" if pieces else "clauses asked"
        wrap, calls = _counting(ask, ctx, asked)
        unit = "pieces" if pieces else "clauses"
        ctx.progress(stage="starting", unit=unit, done=0, total=None, on_stop=ON_STOP)
        if second is not None:
            second = second._replace(ask=wrap(second.ask))
        if tiebreak is not None:
            tiebreak = tiebreak._replace(ask=wrap(tiebreak.ask))
        # Draft rules question setup (team lead approval 2026-11-25): the project's own
        # questions, asked after the cited set (pieces mode only).
        from b2p_api.questions import read_questions

        setup = read_questions(s, pid)
        custom = setup.custom if pieces else []
        skip = setup.skipped if pieces else []
        with ctx.step("extract"):
            log = compile_bill(
                [reader],
                wrap(ask),
                provider=provider,
                model=model,
                target=compile_target(provider, model, host),
                rules_id=pid,
                title=project.title,
                out=tmp_out,
                log=tmp_log,
                subsection=subsection,
                statute_cache=s.statute_cache,
                handlers=offline_handlers() if provider == "fake" else (),
                pieces=pieces,
                second=second,
                tiebreak=tiebreak,
                custom=custom,
                skip=skip,
                progress=lambda stage, done, total: ctx.progress(
                    stage=stage, unit=unit, done=done, total=total
                ),
            )
            if ctx.cancelled:  # stopped: the temp files go, nothing is kept
                raise JobCancelled()
            ctx.update(count=calls(), detail=f"{calls()} {asked}")
        ctx.set_steps(
            [
                JobStep(
                    name=step.step,
                    count=step.count,
                    detail=step.detail,
                    elapsed_s=step.seconds,
                    state="done",
                )
                for step in log.steps
            ]
        )
        digest = None
        if log.status == "ok":
            digest = rules_hash(RulesFile.model_validate(read_yaml(tmp_out)))
        with store.project_lock(pid):
            current = store.read_project(s, pid)
            if current.bill is None or current.bill.sha256 != sha:
                ctx.fail("bill_changed", BILL_CHANGED)
            if digest is None:
                if tmp_log.exists():
                    move_file(tmp_log, drafts / LAST_LOG)
                ctx.fail(*_failure(log.error))
            move_file(tmp_out, draft)
            move_file(tmp_log, log_file)
            # BUG-26 item 6 (2026-11-30): the draft log is private like its copy.
            os.chmod(log_file, 0o600)
            store.write_bytes(drafts / LAST_LOG, log_file.read_bytes())
            current.draft = DraftInfo(
                rules_id=pid,
                file=f"drafts/{draft.name}",
                hash=digest,
                compiled_at=dt.datetime.now(dt.UTC),
                log_file=f"drafts/{log_file.name}",
            )
            store.save_project(s, current)
        return {"rules_id": pid, "draft": current.draft.file}
    finally:
        for temp in (tmp_out, tmp_log):
            with contextlib.suppress(FileNotFoundError):
                temp.unlink()


@router.post("/projects/{project_id}/compile", status_code=202)
def compile_project(
    project_id: str,
    request: Request,
    s: SettingsDep,
    runner: RunnerDep,
    body: CompileRequest | None = None,
) -> Job:
    """Queue a compile of the project's bill; refused first with no_bill or no_model.
    With body.provider (A1-2) the chosen host is called with the key of the
    X-B2P-LLM-Key header, used for this compile only and never written anywhere."""
    key = request_key(request)
    second_key = request_key(request, SECOND_KEY_HEADER)
    tiebreak_key = request_key(request, TIEBREAK_KEY_HEADER)
    with contextlib.ExitStack() as scope:
        for value in {key, second_key, tiebreak_key} - {None}:
            scope.enter_context(request_secret(value))  # type: ignore[arg-type]
        project = store.read_project(s, project_id)
        if project.bill is None or not STORED_RE.fullmatch(project.bill.stored_name):
            raise Refusal(409, "no_bill", NO_BILL)
        host: str | None = None
        if body is not None and body.provider is not None:
            ask, provider, model, host = chosen_provider(body.provider, key, s)
            subsection = body.subsection
        else:
            ask, provider, model, subsection = provider_for(s, project.bill.sha256)
            if provider == "navigator":
                subsection = body.subsection if body else None
                # The env file may name any allowlisted host since A1-2 (V05c).
                host = env_host(s)
        chosen_roles = body is not None and (body.second or body.tiebreak) is not None
        if (
            provider == "navigator"
            and host == NAVIGATOR_HOST
            and (body is None or (body.second is None and not body.one_reader))
            and (body is None or body.pieces is not False)
        ):
            base = load_config(env_file=s.env_file).base_url
            body = (body or CompileRequest()).model_copy(
                update={
                    "second": ProviderChoice(base_url=base, model=DEFAULT_SECOND),
                    # Live test 2026-11-30 BUG-13: a tie-breaker the user set is
                    # kept when only the second reader is the server default.
                    "tiebreak": None
                    if body is not None and body.no_tiebreak
                    else (body.tiebreak if body is not None else None)
                    or ProviderChoice(base_url=base, model=DEFAULT_TIEBREAK),
                }
            )
        if chosen_roles and body is not None and body.pieces is False:
            raise Refusal(
                409,
                "roles_need_pieces",
                "A second reader or tie-breaker needs pieces mode.",
            )
        # Reader 1's key is shared only with a reader on reader 1's chosen host.
        first = (
            body.provider.base_url
            if body is not None and body.provider is not None
            else None
        )
        second = (
            role_reader(
                s,
                body.second,
                _own_key(body.second, second_key, key, first),
                "second reader",
            )
            if body is not None and body.second
            else None
        )
        tiebreak = (
            role_reader(
                s,
                body.tiebreak,
                _own_key(body.tiebreak, tiebreak_key, key, first),
                "tie-breaker",
            )
            if body is not None and body.tiebreak
            else None
        )
        if tiebreak is not None and second is None:
            raise Refusal(
                409, "roles_need_second", "A tie-breaker needs a second reader."
            )
        # J10 round 3 (BUG-3): the API takes any model id, so a reader whose name
        # marks it as no chat model is refused before a job is queued; the compile
        # checks again before its first request.
        _chat_only(
            [model] + [r.target.model for r in (second, tiebreak) if r is not None]
        )
        # From here only SecretStr objects in memory hold the key: the ask's config
        # and the job's redaction scope. The Job record and its file never see it.
        secret = None if key is None else SecretStr(key)
        role_secrets = tuple(
            SecretStr(v) for v in (second_key, tiebreak_key) if v is not None
        )
        del key, second_key, tiebreak_key
        return submit_compile(
            s,
            runner,
            project,
            (ask, provider, model, subsection),
            host=host,
            secret=secret,
            role_secrets=role_secrets,
            # Roles the user picked need pieces mode; the default roles ride along
            # only when the bill compiles in pieces mode (HTML or PDF).
            pieces=True if chosen_roles else (None if body is None else body.pieces),
            second=second,
            tiebreak=tiebreak,
        )


def _chat_only(models: list[str]) -> None:
    """Refuse 409 model_not_chat for a model whose name marks an image, speech,
    embedding, rerank or moderation model (b2p.public.is_chat_model by name)."""
    for name in models:
        if not is_chat_model({"id": name}):
            raise Refusal(
                409,
                "model_not_chat",
                f"{name} is not a chat model (its name marks an image, speech, "
                "embedding, rerank or moderation model); pick a chat model on "
                "Settings. Nothing was run.",
            )


def submit_compile(
    s: Settings,
    runner: JobRunner,
    project: Project,
    chosen: tuple[Ask, str, str, str | None],
    *,
    host: str | None = None,
    secret: SecretStr | None = None,
    pieces: bool | None = None,
    second: Reader | None = None,
    tiebreak: Reader | None = None,
    role_secrets: tuple[SecretStr, ...] = (),
) -> Job:
    """Queue the compile job of a project with a bill and a provider tuple; host
    names a per-request provider (None: NaviGator or the fixture replay) and secret
    its key, redacted from every log line while the job runs, then forgotten."""
    if project.bill is None:
        raise Refusal(409, "no_bill", NO_BILL)
    ask, provider, model, subsection = chosen
    work = functools.partial(
        _compile_work,
        s=s,
        project=project,
        bill=project.bill,
        ask=ask,
        provider=provider,
        model=model,
        subsection=subsection,
        host=host,
        secret=secret,
        pieces=pieces,
        second=second,
        tiebreak=tiebreak,
        role_secrets=role_secrets,
    )
    return runner.submit("compile", project.id, work)


@router.get("/projects/{project_id}/compile/log")
def compile_log(project_id: str, s: SettingsDep) -> CompileLog:
    """Return the log of the latest finished compile of the current bill."""
    path = store.project_dir(s, project_id) / "drafts" / LAST_LOG
    try:
        return CompileLog.model_validate_json(path.read_bytes())
    except FileNotFoundError:
        raise Refusal(
            404, "no_compile_log", "This project has not been compiled yet."
        ) from None
