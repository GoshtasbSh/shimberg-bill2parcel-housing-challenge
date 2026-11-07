"""This module asks a language model about one clause and returns its JSON answer.

It talks only to UF NaviGator (https://api.ai.it.ufl.edu/v1, OpenAI-compatible chat),
replays recorded answers for tests and writes new recordings; the api key never
reaches a message, repr or file. Session 07 made it, the provider stage of the bill
compiler; the NaviGator-only change (2026-10-13) made NaviGator the only endpoint.
Session V05b moved the call onto the one HTTP guard, b2p.transport.open_url (ARCH-6).
Session V09 made recording key v2 (D-4.3): the key names host, model and sampling.
"""

import datetime as dt
import functools
import hashlib
import http.client
import json
import os
import re
import string
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, SecretStr, field_validator

from b2p.io import atomic_write
from b2p.transport import (
    DeadlinePassed,
    DownloadError,
    Guard,
    RedirectRefused,
    TooLarge,
    open_url,
    wire_budget,
)

ENV_NAMES = ("B2P_LLM_BASE_URL", "B2P_LLM_API_KEY", "B2P_LLM_MODEL")
# Project decision (user, 2026-10-13): every language model call goes to UF NaviGator.
NAVIGATOR_HOST = "api.ai.it.ufl.edu"
NAVIGATOR_ONLY = (
    f"only UF NaviGator (https://{NAVIGATOR_HOST}/v1) is allowed by project decision"
)
# Recording key v2 (D-4.3, Session V09): the key hashes the key version, provider host,
# model id and the sampling parameters the request sends, with the prompt and clause.
KEY_VERSION = "2"
# The only sampling parameters a request may send; each is hashed into the key.
SAMPLING_NAMES = frozenset({"temperature", "top_p", "max_tokens", "seed"})
# What every NaviGator call sends. Every provider.py version since Session 07
# (362e1e4, 2026-10-04) sent exactly this; the committed recordings were made with it.
NAVIGATOR_SAMPLING: dict[str, int | float] = {"temperature": 0}
# The fallback when NaviGator refuses a json_schema response_format for a model.
JSON_OBJECT: dict[str, Any] = {"type": "json_object"}
FALLBACK_MODE = "json_object (json_schema refused)"
# A design limit: an error body read only to see whether it names response_format.
MAX_ERROR_BYTES = 64 * 1024
# A design limit: one clause answer is a few kilobytes.
MAX_RESPONSE_BYTES = 10 * 1024 * 1024
_INLINE_COMMENT = re.compile(r"\s+#.*$")


class ProviderError(Exception):
    """A failed model call; the message names host and reason, never the key."""


class AnswerError(Exception):
    """A model answer that is not one JSON object; the job logs it and goes on."""


class ProviderConfig(BaseModel):
    """Where and how to call the model; the key is a SecretStr so repr hides it."""

    base_url: str
    model: str
    api_key: SecretStr


class Target(BaseModel):
    """Where a request goes and how it samples: the host, the model id and the
    sampling parameters, all three hashed into recording key v2 (D-4.3)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    host: str
    model: str
    sampling: dict[str, int | float]

    @field_validator("sampling")
    @classmethod
    def _named_sampling(cls, value: dict[str, int | float]) -> dict[str, int | float]:
        unknown = sorted(set(value) - SAMPLING_NAMES)
        if unknown:
            raise ValueError(f"sampling parameters {unknown} are not allowed")
        return value


# The target the committed clause recordings were made with (NaviGator, model
# gemma-4-31b-it, NAVIGATOR_SAMPLING); a replay of them builds its keys for it.
RECORDED_TARGET = Target(
    host=NAVIGATOR_HOST, model="gemma-4-31b-it", sampling=dict(NAVIGATOR_SAMPLING)
)


class ChatRequest(BaseModel):
    """One clause question; key names its recording. response_format is sent as is,
    or left out when None. host and model name the target the key was built for
    (None for a request that is never recorded, such as a parcel summary); sampling
    is sent as is in the body."""

    key: str
    prompt_version: str
    system: str
    user: str
    clause_id: str
    clause_sha256: str
    response_format: dict[str, Any] | None = None
    host: str | None = None
    model: str | None = None
    sampling: dict[str, int | float] = dict(NAVIGATOR_SAMPLING)


Ask = Callable[[ChatRequest], dict[str, object]]


def read_env_file(path: Path) -> dict[str, str]:
    """Read KEY=VALUE lines; a value may be quoted, else it ends before " #"."""
    try:
        text: str | None = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        text = None
    if text is None:  # raised here so no exception context keeps the file bytes
        raise ProviderError(f"env file {path.name} is unreadable")
    values: dict[str, str] = {}
    for line in text.splitlines():
        name, sep, value = line.strip().removeprefix("export ").partition("=")
        if sep and not name.startswith("#"):
            value = value.strip()
            end = value.find(value[:1], 1) if value[:1] in ("'", '"') else -1
            value = value[1:end] if end > 0 else _INLINE_COMMENT.sub("", value)
            values[name.strip()] = value
    return values


def load_config(
    env: Mapping[str, str] | None = None, env_file: Path | None = None
) -> ProviderConfig:
    """Build the config from the process environment, then the env file if given."""
    merged = read_env_file(env_file) if env_file and env_file.is_file() else {}
    # An empty process variable does not hide a filled env file value.
    merged.update({k: v for k, v in (os.environ if env is None else env).items() if v})
    missing = [name for name in ENV_NAMES if not merged.get(name)]
    # From here only the SecretStr holds the key, so locals in a traceback hide it.
    del env
    secret = SecretStr(merged.pop("B2P_LLM_API_KEY", ""))
    if missing:
        raise ProviderError(f"provider not configured: set {', '.join(missing)}")
    if not all(" " <= char <= "~" for char in secret.get_secret_value()):
        raise ProviderError("B2P_LLM_API_KEY holds characters a header cannot carry")
    check_base_url(merged["B2P_LLM_BASE_URL"])
    return ProviderConfig(
        base_url=merged["B2P_LLM_BASE_URL"],
        model=merged["B2P_LLM_MODEL"],
        api_key=secret,
    )


def _host(url: str) -> str:
    return urllib.parse.urlsplit(url).hostname or "unknown host"


def check_base_url(url: str) -> None:
    """Allow only https to the NaviGator host on the default port; no whitespace."""
    if not url.isprintable() or any(char.isspace() for char in url):
        raise ProviderError("provider base url holds whitespace or control characters")
    parts = urllib.parse.urlsplit(url)
    try:
        port = parts.port
    except ValueError:
        raise ProviderError(f"provider base url has a bad port: {_host(url)}") from None
    if "@" in parts.netloc or parts.query or parts.fragment:
        raise ProviderError(f"provider base url for {_host(url)} has extra parts")
    if (
        parts.scheme == "https"
        and parts.hostname == NAVIGATOR_HOST
        and port
        in (
            None,
            443,
        )
    ):
        return
    raise ProviderError(f"base url refused for {_host(url)}: {NAVIGATOR_ONLY}")


def _content(body: bytes, host: str) -> str:
    """Return the reply text; a well-formed reply with no text is an answer problem."""
    try:
        message = json.loads(body)["choices"][0]["message"]
    except (ValueError, RecursionError, KeyError, IndexError, TypeError):
        message = None
    if not isinstance(message, dict):  # raised here so no exception context remains
        raise ProviderError(f"unexpected response shape from {host}")
    if not isinstance(content := message.get("content"), str):
        raise AnswerError("model returned no text content")
    return content


def parse_content(content: str) -> dict[str, object]:
    """Parse the model text as one JSON object (a code fence allowed) or raise."""
    text = content.strip()
    # Plain string steps, not a regex, so hostile text costs linear time.
    if len(text) >= 6 and text.startswith("```") and text.endswith("```"):
        text = text[3:-3].lstrip(string.ascii_letters).strip()
    try:
        answer = json.loads(text)
    except (ValueError, RecursionError):
        raise AnswerError("answer is not JSON") from None
    if not isinstance(answer, dict):
        raise AnswerError("answer is not a JSON object")
    return answer


class _SchemaRefused(ProviderError):
    """NaviGator refused a json_schema response_format by name (a 4xx)."""


def _names_response_format(error: urllib.error.HTTPError) -> bool:
    """True when a 4xx error body names response_format; the body is read bounded
    and never kept, so no message or traceback can show it."""
    if not 400 <= error.code < 500:
        return False
    try:
        head = error.read(MAX_ERROR_BYTES)
    except (OSError, http.client.HTTPException, ValueError):
        return False
    return isinstance(head, bytes) and b"response_format" in head.lower()


def _failure(error: Exception, host: str, timeout_s: float) -> str:
    """Say why a call failed, by host and error type only, never the request."""
    if isinstance(error, urllib.error.HTTPError):
        error.close()
        return f"provider at {host} returned HTTP {error.code}"
    if isinstance(error, RedirectRefused):
        return f"provider at {host} redirected; redirects are refused"
    if isinstance(error, DeadlinePassed):
        return f"provider at {host} timed out after {timeout_s} s"
    if isinstance(error, TooLarge):
        return f"response from {host} is larger than the limit"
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


def _holds_key(answer: object, key: SecretStr) -> bool:
    """True when any string in the parsed answer holds the key; a loop, not recursion,
    so a deeply nested answer cannot exhaust the stack."""
    stack = [answer]
    while stack:
        item = stack.pop()
        if isinstance(item, str) and key.get_secret_value() in item:
            return True
        if isinstance(item, dict):
            stack += [*item.keys(), *item.values()]
        elif isinstance(item, list):
            stack += item
    return False


def _mode(response_format: dict[str, Any] | None) -> str:
    return "none" if response_format is None else str(response_format.get("type"))


def navigator_provider(
    config: ProviderConfig,
    *,
    timeout_s: float = 60.0,
    handlers: Sequence[urllib.request.BaseHandler] = (),
    modes: Counter[str] | None = None,
) -> Ask:
    """Return an ask that posts one chat completion per clause to UF NaviGator, with
    the request's response_format (a json_schema). If NaviGator answers a json_schema
    with a 4xx naming response_format, the call is retried once as a json_object and
    every later call asks for a json_object directly; modes counts each mode used,
    so the compile log says which one. timeout_s bounds each socket read and the
    body read."""
    check_base_url(config.base_url)
    url = config.base_url.rstrip("/") + "/chat/completions"
    host = _host(url)
    schema_refused = False

    def post(request: ChatRequest, response_format: dict[str, Any] | None) -> bytes:
        """One call; raises _SchemaRefused when a json_schema is refused by name."""
        body: dict[str, Any] = {
            "model": config.model,
            "messages": [
                {"role": "system", "content": request.system},
                {"role": "user", "content": request.user},
            ],
            **request.sampling,
        }
        if response_format is not None:
            body["response_format"] = response_format
        deadline = time.monotonic() + timeout_s
        # One HTTP guard (ARCH-6): the watchdog shuts the socket at the deadline,
        # every byte read counts against the cap, and vet_peer checks the address.
        guard = Guard(url, deadline, wire_budget(MAX_RESPONSE_BYTES))
        failure, refused = None, False
        try:
            # The key goes only in the first-hop header map built in the call, so no
            # local name holds it and a traceback with locals cannot show it; a
            # redirect is refused, so the key and body never reach a second url.
            with open_url(
                url,
                {"Content-Type": "application/json"},
                False,
                timeout_s,
                guard,
                handlers=handlers,
                first_hop_headers={
                    "Authorization": "Bearer " + config.api_key.get_secret_value()
                },
                data=json.dumps(body).encode("utf-8"),
                method="POST",
                follow_redirects=False,
            ) as resp:
                return _read_body(resp, host, deadline)
        except (
            OSError,
            http.client.HTTPException,
            ValueError,
            DownloadError,
        ) as error:
            refused = (
                _mode(response_format) == "json_schema"
                and isinstance(error, urllib.error.HTTPError)
                and _names_response_format(error)
            )
            failure = _failure(error, host, timeout_s)
        finally:
            guard.close()
        if refused:  # raised here so no exception context holds headers
            raise _SchemaRefused(failure)
        raise ProviderError(failure)

    def ask(request: ChatRequest) -> dict[str, object]:
        nonlocal schema_refused
        # A key built for another host or model must never be sent here (D-4.3).
        named = (request.host, request.model)
        if named != (None, None) and named != (host, config.model):
            raise ProviderError(
                f"request for clause {request.clause_id} was keyed for another host "
                "or model"
            )
        if set(request.sampling) - SAMPLING_NAMES:
            raise ProviderError(
                "request sends sampling parameters that are not allowed"
            )
        response_format = request.response_format
        mode = _mode(response_format)
        if mode == "json_schema" and schema_refused:
            response_format, mode = JSON_OBJECT, FALLBACK_MODE
        try:
            raw: bytes | None = post(request, response_format)
        except _SchemaRefused:
            raw = None
        if raw is None:  # retried here so no exception context joins a second error
            schema_refused = True
            response_format, mode = JSON_OBJECT, FALLBACK_MODE
            raw = post(request, response_format)
        if modes is not None:
            modes[mode] += 1
        if config.api_key.get_secret_value().encode("utf-8") in raw:
            raise AnswerError("answer echoes the credential")
        answer = parse_content(_content(raw, host))
        if _holds_key(answer, config.api_key):  # a key JSON escaped in the raw bytes
            raise AnswerError("answer echoes the credential")
        return answer

    return ask


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# The system prompt and the response format are the same for every clause of a run,
# so their hashes are kept (a str caches its own hash, so a lookup is cheap).
_fixed_sha = functools.lru_cache(maxsize=16)(_sha)


def canonical_json(response_format: dict[str, Any] | None) -> str:
    """The response_format as the recording key hashes it: sorted keys, no spaces."""
    return json.dumps(response_format, sort_keys=True, separators=(",", ":"))


def recording_key(
    target: Target,
    prompt_version: str,
    clause_id: str,
    clause_text: str,
    system: str,
    user: str,
    response_format_json: str,
) -> str:
    """Name a recording by everything that shaped the answer (key v2, D-4.3): in this
    order the key version, host, model id, sampling parameters (canonical_json),
    prompt version, clause id and text, and the sha256 of the system prompt, the user
    message and the response_format (its canonical_json). The fields are hashed as
    one compact JSON array, so no field can run into the next; a changed model,
    sampling, prompt text or answer schema can never replay an old answer."""
    fields = [
        KEY_VERSION,
        target.host,
        target.model,
        canonical_json(target.sampling),
        prompt_version,
        clause_id,
        clause_text,
        _fixed_sha(system),
        _sha(user),
        _fixed_sha(response_format_json),
    ]
    return _sha(json.dumps(fields, ensure_ascii=False, separators=(",", ":")))


# Recording field -> request attribute. The hash is stored as request_sha256, not
# key, so a secret scanner does not read every recording as a leaked api key.
_MATCHED_KEYS = {
    "request_sha256": "key",
    "prompt_version": "prompt_version",
    "clause_id": "clause_id",
    "clause_sha256": "clause_sha256",
    "host": "host",
    "model": "model",
    "sampling": "sampling",
}
_RECORDING_KEYS = (*_MATCHED_KEYS, "key_version", "recorded_on", "answer")
_HEX64 = re.compile(r"[0-9a-f]{64}")


def _write_json_atomic(path: Path, data: object) -> None:
    text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    # a recording is a shared test fixture, not a secret
    atomic_write(path, text, mode=0o644)


def recording_provider(
    ask: Ask, out_dir: Path, *, produced_by: str, modes: Counter[str] | None = None
) -> Ask:
    """Wrap an ask so every answer is also saved as a recording named by its key;
    the folder is made at the first answer, so a run with none leaves no folder.
    With the modes the wrapped ask counts, each recording names its json mode."""

    def record(request: ChatRequest) -> dict[str, object]:
        _check_key(request)
        before = Counter(modes or {})
        answer, error = None, None
        try:
            answer = ask(request)
        except AnswerError as bad:
            error = str(bad)
        data = {name: getattr(request, attr) for name, attr in _MATCHED_KEYS.items()}
        data |= {
            "key_version": KEY_VERSION,
            "produced_by": produced_by,
            "answer": answer,
        }
        data["recorded_on"] = dt.date.today().isoformat()
        used = [m for m, n in (modes or {}).items() if n > before[m]]
        if used:
            data["json_mode"] = used[0]
        if error is not None:
            data["answer_error"] = error
        out_dir.mkdir(parents=True, exist_ok=True)
        _write_json_atomic(out_dir / f"{request.key}.json", data)
        if answer is None:
            raise AnswerError(error or "no answer")
        return answer

    return record


def _check_key(request: ChatRequest) -> None:
    if not _HEX64.fullmatch(request.key):
        raise ProviderError(f"request key for clause {request.clause_id} is invalid")
    if not (request.host and request.model):
        raise ProviderError(
            f"request for clause {request.clause_id} names no host and model (key v2)"
        )


def _load_recording(path: Path, request: ChatRequest) -> dict[str, object]:
    where = f"recording for clause {request.clause_id}"
    if path.is_symlink():
        raise ProviderError(f"{where} is a symbolic link")
    try:  # one bounded read: a file that vanishes or is oversize is refused
        with path.open("rb") as handle:
            raw = handle.read(MAX_RESPONSE_BYTES + 1)
        data = json.loads(raw) if len(raw) <= MAX_RESPONSE_BYTES else None
    except (OSError, ValueError, RecursionError):
        data = None
    if not isinstance(data, dict):
        raise ProviderError(f"{where} is unreadable, over the size limit or not JSON")
    label = data.get("produced_by")
    missing = [name for name in _RECORDING_KEYS if name not in data]
    if missing or not (isinstance(label, str) and label.strip()):
        raise ProviderError(f"{where} lacks {', '.join(missing) or 'produced_by'}")
    if data["key_version"] != KEY_VERSION:
        raise ProviderError(f"{where} is not a key v{KEY_VERSION} recording")
    for name, attr in _MATCHED_KEYS.items():
        if data[name] != getattr(request, attr):
            raise ProviderError(f"{where} does not match its key ({name} differs)")
    return data


def fake_provider(recordings_dir: Path) -> Ask:
    """Return an ask function that replays recordings named <key>.json. A missing
    recording raises ProviderError; a replay never falls through to a live call."""

    def ask(request: ChatRequest) -> dict[str, object]:
        _check_key(request)
        path = recordings_dir / f"{request.key}.json"
        if not path.is_file():
            where = f"clause {request.clause_id} (prompt {request.prompt_version})"
            raise ProviderError(f"no recording for {where} in {recordings_dir.name}")
        data = _load_recording(path, request)
        if isinstance(error := data.get("answer_error"), str):
            raise AnswerError(error[:200])
        if not isinstance(answer := data["answer"], dict):
            raise AnswerError("answer is not a JSON object")
        return answer

    return ask
