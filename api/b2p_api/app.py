"""This file holds the API settings, the error shape, the request guards and the app.

Session 08 made it. `create_app` points the engine folder variables at the settings,
adds the host, cross-site and CORS checks, mounts the routers under /api and holds the
workspace lock while the app runs. It also caps request bodies per route and keeps the
model key out of every log line.
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import json
import logging
import os
import re
import shutil
import sys
from collections.abc import AsyncIterator, Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import b2p
from b2p.compiler.provider import ProviderError, load_config, read_env_file
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette._utils import parse_host_header
from starlette.datastructures import Headers
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.types import ASGIApp, Message, Receive, Scope, Send

REPO = Path(__file__).resolve().parents[2]
SAMPLE_ROOT = REPO / "workspace" / "sample"
RECORDINGS = REPO / "engine" / "tests" / "fixtures" / "compiler" / "recordings"
SUMMARY_RECORDINGS = REPO / "api" / "tests" / "fixtures" / "summaries"
SAMPLE_LABEL = "synthetic sample (illustrative)"
REAL_LABEL = "Alachua sample"
DEFAULT_ORIGINS = ("http://localhost:5173",)
TRUSTED_HOSTS = ("127.0.0.1", "localhost")
CLIENT_HEADER = "x-b2p-client"
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
LOCK_HELD = "Another API server is already using this workspace."
ENGINE_DIR_VARS = ("B2P_DATA_DIR", "B2P_LAYERS_DIR")
MB = 1024 * 1024
# Body caps per route (module constants, so tests can patch them). A bill upload may be
# 50 MB plus multipart overhead; a pasted bill may grow up to 6 times in JSON escaping.
BILL_CAP = 50 * MB + 64 * 1024
PASTE_CAP = 6 * 50 * MB + 64 * 1024
DEFAULT_CAP = 2 * MB
_BILL_ROUTE = re.compile(r"^/api/projects/[^/]+/bill(/text)?$")
REDACTED = "[redacted]"
LOGGERS_WITH_HANDLERS = ("", "uvicorn", "uvicorn.error", "uvicorn.access")


class ApiError(BaseModel):
    """The body of every refusal: a snake case code, one plain sentence and a list."""

    code: str
    reason: str
    items: list[str] = []


class Refusal(Exception):
    """Raised by any handler to answer with an ApiError and an HTTP status."""

    def __init__(self, status: int, code: str, reason: str, items: Sequence[str] = ()):
        super().__init__(reason)
        self.status = status
        self.error = ApiError(code=code, reason=reason, items=list(items))


@dataclass(frozen=True)
class Settings:
    """Where the API keeps its files and which data it serves, fixed at startup."""

    workspace: Path
    sample: bool
    data_dir: Path
    layers_dir: Path
    assumptions: Path
    origins: tuple[str, ...]
    env_file: Path
    counties: tuple[int, ...]
    label: str
    statute_cache: Path
    recordings_dir: Path
    summary_recordings_dir: Path
    summary_timeout_s: float = 20.0


def _path(value: str) -> Path:
    return Path(value).expanduser().resolve()


def _check_origins(origins: Sequence[str]) -> None:
    if any("*" in origin for origin in origins):
        raise ValueError(
            "B2P_API_ORIGINS may not hold a wildcard (*); list each allowed origin."
        )


def label_for(data_dir: Path) -> str:
    """Return the synthetic label only for the sample data folder, else the real one."""
    return (
        SAMPLE_LABEL
        if data_dir.resolve() == (SAMPLE_ROOT / "data").resolve()
        else REAL_LABEL
    )


def load_settings(env: Mapping[str, str] | None = None) -> Settings:
    """Read the settings from env (default the process environment); refuse bad ones."""
    env = os.environ if env is None else env
    get = {k: v.strip() for k, v in env.items() if v.strip()}.get
    sample_data = (SAMPLE_ROOT / "data").resolve()
    if workspace_value := get("B2P_WORKSPACE"):
        workspace, sample = _path(workspace_value), False
        data_dir = _path(get("B2P_DATA_DIR") or str(REPO / "data"))
        assumptions = REPO / "assumptions" / "fl-2026q3.yaml"
    else:
        workspace, sample, data_dir = SAMPLE_ROOT.resolve(), True, sample_data
        if (value := get("B2P_DATA_DIR")) and _path(value) != sample_data:
            raise ValueError(
                "Sample mode uses its own data folder; unset B2P_DATA_DIR or set "
                "B2P_WORKSPACE."
            )
        assumptions = data_dir / "test-inputs" / "illustrative.yaml"
    origins = tuple(
        o.strip() for o in get("B2P_API_ORIGINS", ",".join(DEFAULT_ORIGINS)).split(",")
    )
    origins = tuple(o for o in origins if o)
    _check_origins(origins)
    env_file = Path(get("B2P_API_ENV_FILE") or str(REPO / ".env")).expanduser()
    if not env_file.is_absolute():
        raise ValueError("B2P_API_ENV_FILE must be an absolute path.")
    try:
        counties = tuple(
            int(c) for c in get("B2P_API_COUNTIES", "11").split(",") if c.strip()
        )
    except ValueError:
        raise ValueError(
            "B2P_API_COUNTIES must be a comma list of county numbers."
        ) from None
    return Settings(
        workspace=workspace,
        sample=sample,
        data_dir=data_dir,
        layers_dir=_path(get("B2P_LAYERS_DIR") or str(workspace / "layers")),
        assumptions=_path(get("B2P_ASSUMPTIONS") or str(assumptions)),
        origins=origins,
        env_file=env_file,
        counties=counties,
        label=label_for(data_dir),
        statute_cache=data_dir / "statutes",
        recordings_dir=RECORDINGS,
        summary_recordings_dir=SUMMARY_RECORDINGS,
    )


def copy_layers(src: Path, dst: Path) -> None:
    """Copy the layer manifests and fetch scripts from src into a new folder dst."""
    tmp = dst.with_name(f".tmp-{dst.name}")
    shutil.rmtree(tmp, ignore_errors=True)
    shutil.copytree(src, tmp, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    os.replace(tmp, dst)


def error_response(status: int, error: ApiError) -> JSONResponse:
    """Answer with one ApiError body."""
    return JSONResponse(error.model_dump(), status_code=status)


class HostGuard(TrustedHostMiddleware):
    """TrustedHostMiddleware for exact local hosts, refusing with the ApiError shape."""

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] in ("http", "websocket"):
            parsed = parse_host_header(Headers(scope=scope).get("host"))
            if parsed is None or parsed.host not in self.allowed_hosts:
                error = ApiError(
                    code="bad_host", reason="This host name is not served here."
                )
                await error_response(400, error)(scope, receive, send)
                return
        await self.app(scope, receive, send)


class CrossSiteGuard:
    """Refuses a write with neither an allowed Origin nor the app client header."""

    def __init__(self, app: ASGIApp, origins: Sequence[str]) -> None:
        self.app = app
        self.origins = frozenset(origins)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["method"] not in SAFE_METHODS:
            headers = Headers(scope=scope)
            if (
                headers.get("origin") not in self.origins
                and headers.get(CLIENT_HEADER) != "app"
            ):
                error = ApiError(
                    code="cross_site",
                    reason="Requests from other websites are refused.",
                )
                await error_response(403, error)(scope, receive, send)
                return
        await self.app(scope, receive, send)


def body_cap(method: str, path: str) -> tuple[int, str]:
    """Return the body cap of a route and the reason given when a body is over it."""
    found = _BILL_ROUTE.match(path) if method == "POST" else None
    if found is None:
        return DEFAULT_CAP, "The request body is larger than this address accepts."
    if found.group(1):
        return PASTE_CAP, "The text is larger than 50 MB."
    return BILL_CAP, "The file is larger than 50 MB."


class _TooLarge(Exception):
    """Raised into the inner app when the body went over its cap."""


class BodyLimitMiddleware:
    """Refuses a body over its route's cap with 413, without reading all of it.

    A Content-Length over the cap is refused before any body message is received;
    otherwise each body message is counted as it passes, and reading stops at the
    first one that goes over (chunked bodies included).
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        cap, reason = body_cap(scope["method"], scope["path"])
        refuse = error_response(413, ApiError(code="too_large", reason=reason))
        declared = Headers(scope=scope).get("content-length", "")
        if declared.isdigit() and int(declared) > cap:
            await refuse(scope, receive, send)
            return
        seen, over, started = 0, False, False

        async def counted() -> Message:
            nonlocal seen, over
            message = await receive()
            if message["type"] == "http.request":
                seen += len(message.get("body", b""))
                if seen > cap:
                    over = True
                    raise _TooLarge
            return message

        async def guarded(message: Message) -> None:
            nonlocal started
            if over:
                return  # the inner app's answer to a cut body is replaced by the 413
            started = started or message["type"] == "http.response.start"
            await send(message)

        try:
            await self.app(scope, counted, guarded)
        except Exception:
            if not over:
                raise
        if over and not started:
            await refuse(scope, receive, send)


_SECRETS: set[str] = set()


def register_secret(value: str | None) -> None:
    """Add a value (the model key) that KeyRedactionFilter removes from log records."""
    if value and len(value) >= 4:
        _SECRETS.add(value)


def redact(text: str) -> str:
    """Replace every registered secret in text with [redacted]."""
    for secret in tuple(_SECRETS):
        text = text.replace(secret, REDACTED)
    return text


def _clean(value: Any) -> Any:
    if isinstance(value, str):
        return redact(value)
    if isinstance(value, int | float | bool) or value is None:
        return value
    try:
        shown = f"{value}{value!r}"
    except Exception:  # an object whose str fails is left for logging to report
        return value
    return redact(str(value)) if redact(shown) != shown else value


class KeyRedactionFilter(logging.Filter):
    """Removes the model key from a record's msg, args, traceback and stack text.

    It sits on a handler, not a logger, so records passed up from b2p.* loggers are
    seen too. The traceback is formatted here with the handler's formatter, redacted
    into exc_text, and exc_info is cleared so no later formatter prints it raw.
    """

    def __init__(self, handler: logging.Handler | None = None) -> None:
        super().__init__()
        self.handler = handler

    def filter(self, record: logging.LogRecord) -> bool:
        if not _SECRETS:
            return True
        record.msg = _clean(record.msg)
        if isinstance(record.args, tuple):
            record.args = tuple(_clean(a) for a in record.args)
        elif isinstance(record.args, Mapping):
            record.args = {k: _clean(v) for k, v in record.args.items()}
        if record.exc_info and record.exc_info[0] is not None:
            formatter = (self.handler and self.handler.formatter) or logging.Formatter()
            if not record.exc_text:
                record.exc_text = formatter.formatException(record.exc_info)
            record.exc_info = None
        if record.exc_text:
            record.exc_text = redact(record.exc_text)
        if record.stack_info:
            record.stack_info = redact(record.stack_info)
        return True


def add_redaction(handler: logging.Handler) -> None:
    """Give a handler its KeyRedactionFilter once."""
    if not any(isinstance(f, KeyRedactionFilter) for f in handler.filters):
        handler.addFilter(KeyRedactionFilter(handler))


def attach_redaction() -> None:
    """Filter every handler on the root and uvicorn loggers (they do not propagate)."""
    for name in LOGGERS_WITH_HANDLERS:
        for handler in logging.getLogger(name).handlers:
            add_redaction(handler)


def register_model_key(s: Settings) -> None:
    """Register the model key from the process and the env file, even a bad config."""
    register_secret(os.environ.get("B2P_LLM_API_KEY", "").strip())
    if s.env_file.is_file():
        with contextlib.suppress(ProviderError):
            register_secret(read_env_file(s.env_file).get("B2P_LLM_API_KEY"))
    with contextlib.suppress(ProviderError):
        register_secret(load_config(env_file=s.env_file).api_key.get_secret_value())


def settings_of(request: Request) -> Settings:
    """FastAPI dependency: the Settings the app was built with."""
    return cast(Settings, request.app.state.settings)


def _set_engine_dirs(s: Settings) -> None:
    wanted = {"B2P_DATA_DIR": s.data_dir, "B2P_LAYERS_DIR": s.layers_dir}
    for name, path in wanted.items():
        current = os.environ.get(name, "").strip()
        if current and _path(current) != path.resolve():
            raise ValueError(
                f"{name} is already set to {current}, which differs from the API "
                f"settings ({path}); unset it or make them match."
            )
    for name, path in wanted.items():
        os.environ[name] = str(path)


@contextlib.contextmanager
def workspace_lock(workspace: Path) -> Iterator[None]:
    """Hold an exclusive lock on <workspace>/.api.lock; refuse when another holds it."""
    workspace.mkdir(parents=True, exist_ok=True)
    fd = os.open(workspace / ".api.lock", os.O_RDWR | os.O_CREAT, 0o600)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError(LOCK_HELD) from None
        try:
            yield
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        os.close(fd)


def _add_error_handlers(app: FastAPI) -> None:
    async def refusal(_: Request, exc: Exception) -> JSONResponse:
        r = cast(Refusal, exc)
        return error_response(r.status, r.error)

    async def invalid(_: Request, exc: Exception) -> JSONResponse:
        lines = [
            f"{'.'.join(map(str, e['loc']))}: {e['msg']}" if e["loc"] else str(e["msg"])
            for e in cast(RequestValidationError, exc).errors()
        ]
        error = ApiError(
            code="bad_request", reason="The request is not valid.", items=lines
        )
        return error_response(422, error)

    async def http(_: Request, exc: Exception) -> JSONResponse:
        status = cast(StarletteHTTPException, exc).status_code
        code, reason = {
            400: ("bad_request", "The request body could not be read."),
            404: ("not_found", "There is nothing at this address."),
            405: ("method_not_allowed", "This address does not take that method."),
        }.get(status, (f"http_{status}", "The request was refused."))
        return error_response(status, ApiError(code=code, reason=reason))

    async def internal(_: Request, exc: Exception) -> JSONResponse:
        reason = "Something went wrong on the server; the log has details."
        return error_response(500, ApiError(code="internal", reason=reason))

    app.add_exception_handler(Refusal, refusal)
    app.add_exception_handler(RequestValidationError, invalid)
    app.add_exception_handler(StarletteHTTPException, http)
    app.add_exception_handler(Exception, internal)


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the API app for settings (default load_settings()); see the file header."""
    s = settings or load_settings()
    _check_origins(s.origins)
    _set_engine_dirs(s)
    if not s.sample and not s.layers_dir.exists():
        copy_layers(REPO / "layers", s.layers_dir)
    from b2p_api import exports, jobs, layers, projects, review, runs

    projects.fixture_index(s.recordings_dir.parent)  # built once, at startup

    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        with workspace_lock(s.workspace):
            register_model_key(s)
            attach_redaction()
            runner = jobs.JobRunner(s)
            runner.start()
            app.state.runner = runner
            try:
                yield
            finally:
                runner.stop()

    app = FastAPI(title="Bill2Parcel API", version=b2p.__version__, lifespan=lifespan)
    app.state.settings = s
    # add_middleware puts each new one outside the last, so the host check runs first
    # and the body limit last, inside CORS, so a 413 still carries the CORS headers.
    app.add_middleware(BodyLimitMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(s.origins),
        allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE"],
        allow_headers=["Content-Type", "X-B2P-Client"],
    )
    app.add_middleware(CrossSiteGuard, origins=s.origins)
    app.add_middleware(HostGuard, allowed_hosts=list(TRUSTED_HOSTS), www_redirect=False)
    _add_error_handlers(app)

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "label": s.label, "engine_version": b2p.__version__}

    app.include_router(projects.router, prefix="/api")
    app.include_router(jobs.router, prefix="/api")
    app.include_router(review.router, prefix="/api")
    app.include_router(layers.router, prefix="/api")
    app.include_router(runs.router, prefix="/api")
    app.include_router(exports.router, prefix="/api")
    return app


def main(argv: Sequence[str] | None = None) -> int:
    """Run `serve` (uvicorn on 127.0.0.1, one worker, no reload) or `openapi`."""
    parser = argparse.ArgumentParser(prog="b2p-api")
    sub = parser.add_subparsers(dest="command", required=True)
    serve = sub.add_parser("serve", help="serve the API on 127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    sub.add_parser("openapi", help="print the OpenAPI schema as JSON")
    args = parser.parse_args(argv)
    try:
        app = create_app(load_settings())
    except ValueError as exc:
        print(f"b2p-api: {exc}", file=sys.stderr)
        return 2
    if args.command == "openapi":
        json.dump(app.openapi(), sys.stdout, indent=2, sort_keys=True)
        sys.stdout.write("\n")
        return 0
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=args.port, workers=1, reload=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
