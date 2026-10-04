"""This module asks a language model about one clause and returns its JSON answer.

It talks to any OpenAI-compatible chat endpoint, replays recorded answers for tests
and writes new recordings; the api key never reaches a message, repr or file.
Session 07 made it, the provider stage of the bill compiler.
"""

import datetime as dt
import hashlib
import http.client
import json
import os
import re
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from email.message import Message
from pathlib import Path
from typing import IO

from pydantic import BaseModel, SecretStr

ENV_NAMES = ("B2P_LLM_BASE_URL", "B2P_LLM_API_KEY", "B2P_LLM_MODEL")
LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost"})
# A design limit: one clause answer is a few kilobytes.
MAX_RESPONSE_BYTES = 10 * 1024 * 1024
_INLINE_COMMENT = re.compile(r"\s+#.*$")
_FENCE = re.compile(r"^```[A-Za-z]*\s*\n?(.*?)\n?```$", re.DOTALL)


class ProviderError(Exception):
    """A failed model call; the message names host and reason, never the key."""


class AnswerError(Exception):
    """A model answer that is not one JSON object; the job logs it and goes on."""


class ProviderConfig(BaseModel):
    """Where and how to call the model; the key is a SecretStr so repr hides it."""

    base_url: str
    model: str
    api_key: SecretStr


class ChatRequest(BaseModel):
    """One clause question; key names its recording."""

    key: str
    prompt_version: str
    system: str
    user: str
    clause_id: str
    clause_sha256: str


Ask = Callable[[ChatRequest], dict[str, object]]


def read_env_file(path: Path) -> dict[str, str]:
    """Read plain KEY=VALUE lines; comments, blanks and other lines are skipped.

    A value may be quoted; an unquoted value ends before a space and a # comment.
    """
    try:
        text: str | None = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        text = None
    if text is None:  # raised here so no exception context keeps the file bytes
        raise ProviderError(f"env file {path.name} is unreadable")
    values: dict[str, str] = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, _, value = line.partition("=")
        value = value.strip()
        end = value.find(value[:1], 1) if value[:1] in ("'", '"') else -1
        value = value[1:end] if end > 0 else _INLINE_COMMENT.sub("", value)
        name = name.strip()
        values[name.removeprefix("export ").strip()] = value
    return values


def load_config(
    env: Mapping[str, str] | None = None, env_file: Path | None = None
) -> ProviderConfig:
    """Build the config from the process environment, then the env file if given."""
    merged = read_env_file(env_file) if env_file and env_file.is_file() else {}
    merged.update(os.environ if env is None else env)
    missing = [name for name in ENV_NAMES if not merged.get(name)]
    if missing:
        raise ProviderError(f"provider not configured: set {', '.join(missing)}")
    key = merged["B2P_LLM_API_KEY"]
    if not (key.isascii() and key.isprintable()):
        raise ProviderError(
            "B2P_LLM_API_KEY holds characters that cannot be sent in a header"
        )
    check_base_url(merged["B2P_LLM_BASE_URL"])
    return ProviderConfig(
        base_url=merged["B2P_LLM_BASE_URL"],
        model=merged["B2P_LLM_MODEL"],
        api_key=SecretStr(merged["B2P_LLM_API_KEY"]),
    )


def _host(url: str) -> str:
    return urllib.parse.urlsplit(url).hostname or "unknown host"


def check_base_url(url: str) -> None:
    """Allow https to any host, or http only to this machine."""
    parts = urllib.parse.urlsplit(url)
    try:
        _ = parts.port
    except ValueError:
        raise ProviderError(f"provider base url has a bad port: {_host(url)}") from None
    if "@" in parts.netloc or parts.query or parts.fragment:
        raise ProviderError(
            f"provider base url for host {_host(url)} must not hold "
            "credentials, a query or a fragment"
        )
    if parts.scheme == "https" and parts.hostname:
        return
    if parts.scheme == "http" and parts.hostname in LOCAL_HOSTS:
        return
    raise ProviderError(
        f"provider base url refused for host {_host(url)}: "
        "use https, or http only for 127.0.0.1 or localhost"
    )


def _content(body: bytes, host: str) -> str:
    try:
        content = json.loads(body)["choices"][0]["message"]["content"]
    except (ValueError, RecursionError, KeyError, IndexError, TypeError):
        raise ProviderError(f"unexpected response shape from {host}") from None
    if not isinstance(content, str):
        raise ProviderError(f"unexpected response shape from {host}")
    return content


def parse_content(content: str) -> dict[str, object]:
    """Parse the model text as one JSON object, a code fence allowed around it.

    Text that is not one JSON object raises AnswerError, never an in-band marker.
    """
    text = content.strip()
    fenced = _FENCE.match(text)
    if fenced:
        text = fenced.group(1).strip()
    try:
        answer = json.loads(text)
    except (ValueError, RecursionError):
        raise AnswerError("answer is not JSON") from None
    if not isinstance(answer, dict):
        raise AnswerError("answer is not a JSON object")
    return answer


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Refuse every redirect, so the key never travels to another url."""

    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: IO[bytes],
        code: int,
        msg: str,
        headers: Message,
        newurl: str,
    ) -> urllib.request.Request | None:
        host = _host(req.full_url)
        raise ProviderError(f"provider at {host} redirected; redirects are refused")


def _failure(error: Exception, host: str, timeout_s: float) -> str:
    """Say why a call failed, by host and error type only, never the request."""
    if isinstance(error, urllib.error.HTTPError):
        error.close()
        return f"provider at {host} returned HTTP {error.code}"
    cause = error.reason if isinstance(error, urllib.error.URLError) else error
    if isinstance(cause, TimeoutError):
        return f"provider at {host} timed out after {timeout_s} s"
    if isinstance(error, OSError):
        return f"could not reach provider at {host} ({type(cause).__name__})"
    return f"bad request or response for provider at {host} ({type(error).__name__})"


def _read_body(resp: http.client.HTTPResponse, host: str, deadline: float) -> bytes:
    """Read in chunks, stopping at the size limit or the total deadline."""
    chunks: list[bytes] = []
    size = 0
    while chunk := resp.read1(65536):
        chunks.append(chunk)
        size += len(chunk)
        if size > MAX_RESPONSE_BYTES:
            raise ProviderError(f"response from {host} is larger than the limit")
        if time.monotonic() > deadline:
            raise ProviderError(f"provider at {host} timed out reading the answer")
    return b"".join(chunks)


def openai_provider(
    config: ProviderConfig,
    *,
    timeout_s: float = 60.0,
    handlers: Sequence[urllib.request.BaseHandler] = (),
) -> Ask:
    """Return an ask function that posts one chat completion per clause.

    timeout_s bounds each socket operation, and reading the body also stops once
    timeout_s has passed since the call began. An http (loopback) url never uses
    a proxy, so the key cannot leave this machine in clear text.
    """
    check_base_url(config.base_url)
    url = config.base_url.rstrip("/") + "/chat/completions"
    host = _host(url)
    no_proxy = [urllib.request.ProxyHandler({})] if url.startswith("http:") else []
    opener = urllib.request.build_opener(*no_proxy, _NoRedirect(), *handlers)

    def ask(request: ChatRequest) -> dict[str, object]:
        body = {
            "model": config.model,
            "messages": [
                {"role": "system", "content": request.system},
                {"role": "user", "content": request.user},
            ],
            "temperature": 0,
        }
        req = urllib.request.Request(  # noqa: S310 (scheme checked by check_base_url)
            url,
            data=json.dumps(body).encode("utf-8"),
            method="POST",
            headers={"Content-Type": "application/json"},
        )
        secret = config.api_key.get_secret_value()
        req.add_unredirected_header("Authorization", "Bearer " + secret)
        deadline = time.monotonic() + timeout_s
        failure = None
        try:
            with opener.open(req, timeout=timeout_s) as resp:
                raw = _read_body(resp, host, deadline)
        except (OSError, http.client.HTTPException, ValueError) as error:
            failure = _failure(error, host, timeout_s)
        if failure is not None:  # raised here so no exception context holds headers
            raise ProviderError(failure)
        return parse_content(_content(raw, host))

    return ask


def recording_key(prompt_version: str, clause_id: str, clause_text: str) -> str:
    """Name a recording by the prompt version, clause id and clause text."""
    joined = "\n".join((prompt_version, clause_id, clause_text))
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()


def _write_json_atomic(path: Path, data: object) -> None:
    fd, temp = tempfile.mkstemp(prefix=".b2p-", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
        os.replace(temp, path)
    except BaseException:
        Path(temp).unlink(missing_ok=True)
        raise


def recording_provider(ask: Ask, out_dir: Path, *, produced_by: str) -> Ask:
    """Wrap an ask so every answer is also saved as a recording named by its key."""
    out_dir.mkdir(parents=True, exist_ok=True)

    def record(request: ChatRequest) -> dict[str, object]:
        _check_key(request)
        answer, error = None, None
        try:
            answer = ask(request)
        except AnswerError as bad:
            error = str(bad)
        _write_json_atomic(
            out_dir / f"{request.key}.json",
            {
                "key": request.key,
                "prompt_version": request.prompt_version,
                "clause_id": request.clause_id,
                "clause_sha256": request.clause_sha256,
                "produced_by": produced_by,
                "recorded_on": dt.date.today().isoformat(),
                "answer": answer,
                **({"answer_error": error} if error is not None else {}),
            },
        )
        if answer is None:
            raise AnswerError(error or "no answer")
        return answer

    return record


_MATCHED_KEYS = ("key", "prompt_version", "clause_id", "clause_sha256")
_RECORDING_KEYS = (*_MATCHED_KEYS, "recorded_on", "answer")
_HEX64 = re.compile(r"[0-9a-f]{64}")


def _check_key(request: ChatRequest) -> None:
    if not _HEX64.fullmatch(request.key):
        raise ProviderError(f"request key for clause {request.clause_id} is invalid")


def _load_recording(path: Path, request: ChatRequest) -> dict[str, object]:
    where = f"recording for clause {request.clause_id}"
    if path.is_symlink():
        raise ProviderError(f"{where} is a symbolic link")
    if path.stat().st_size > MAX_RESPONSE_BYTES:
        raise ProviderError(f"{where} is larger than the limit")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        raise ProviderError(f"{where} is unreadable") from None
    if not isinstance(data, dict):
        raise ProviderError(f"{where} is not a JSON object")
    produced_by = data.get("produced_by")
    if not isinstance(produced_by, str) or not produced_by.strip():
        raise ProviderError(f"{where} has no produced_by label")
    missing = [name for name in _RECORDING_KEYS if name not in data]
    if missing:
        raise ProviderError(f"{where} lacks {', '.join(missing)}")
    for name in _MATCHED_KEYS:
        if data[name] != getattr(request, name):
            raise ProviderError(f"{where} does not match its key ({name} differs)")
    return data


def fake_provider(recordings_dir: Path) -> Ask:
    """Return an ask function that replays recordings named <key>.json."""

    def ask(request: ChatRequest) -> dict[str, object]:
        _check_key(request)
        path = recordings_dir / f"{request.key}.json"
        if not path.is_file():
            raise ProviderError(
                f"no recording for clause {request.clause_id} "
                f"(prompt {request.prompt_version}) in {recordings_dir.name}"
            )
        data = _load_recording(path, request)
        if isinstance(error := data.get("answer_error"), str):
            raise AnswerError(error[:200])
        if not isinstance(answer := data["answer"], dict):
            raise AnswerError("answer is not a JSON object")
        return answer

    return ask
