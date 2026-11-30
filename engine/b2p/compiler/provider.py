"""This module asks a language model about one clause and returns its JSON answer.

It talks only to UF NaviGator (https://api.ai.it.ufl.edu/v1, OpenAI-compatible chat),
replays recorded answers for tests and writes new recordings; the api key never
reaches a message, repr or file. Session 07 made it, the provider stage of the bill
compiler; the NaviGator-only change (2026-10-13) made NaviGator the only endpoint.
Session V05b moved the call onto the one HTTP guard, b2p.transport.open_url (ARCH-6).
Session V09 made recording key v2 (D-4.3): the key names host, model and sampling.
Session V05c (A1-2) made the host check an allowlist read from llm_hosts.yaml (exact
names, https, port 443; a loopback model only with B2P_LOCAL_MODE=1) and added the
Anthropic Messages adapter next to the OpenAI-compatible chat one (chat_provider).
"""

import datetime as dt
import functools
import hashlib
import http.client
import ipaddress
import json
import os
import re
import string
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, SecretStr, ValidationError, field_validator

from b2p.io import atomic_write
from b2p.rules import YamlError, read_yaml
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
# A1-2 (Session V05c): the allowlist of model hosts, edited by the team lead only.
LLM_HOSTS_FILE = Path(__file__).with_name("llm_hosts.yaml")
ALLOWLIST_ONLY = (
    "only the hosts listed in llm_hosts.yaml are allowed, over https on port 443 "
    "(Amendment A1-2)"
)
# A loopback model (llama.cpp, Ollama) is allowed only when this is exactly "1".
LOCAL_MODE_ENV = "B2P_LOCAL_MODE"
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost"})
# Session V05d (gate note, 2026-11-14): the shortest model key any path accepts (the
# env file, the CLI user key, the API key header); log redaction registers keys from
# this length. estimate: hosted model keys are far longer (tens of characters), and a
# key of 1 to 15 characters, if redacted, would shred every log line and still leak by
# pattern, so it is refused instead. A local model may still run with no key at all.
MIN_KEY_CHARS = 16
_NONZERO_DIGITS = frozenset("123456789")
KEY_TOO_SHORT = f"a model key needs at least {MIN_KEY_CHARS} characters"
Adapter = Literal["openai_chat", "anthropic_messages"]
# The anthropic-version header value the current Anthropic docs show (API overview
# and structured outputs, https://platform.claude.com/docs/en/api/overview, opened
# 2026-11-10). The Messages API requires max_tokens and lists no temperature.
ANTHROPIC_VERSION = "2026-10-21"
# estimate: a clause answer holds at most MAX_RULES_PER_ANSWER (50) rules of about
# 150 tokens each, so 8192 leaves room; a cut answer ends as an AnswerError.
ANTHROPIC_SAMPLING: dict[str, int | float] = {"max_tokens": 8192}
_ANTHROPIC_NAMES = frozenset(ANTHROPIC_SAMPLING)
# One DNS label: letters, digits and inner hyphens, at most 63 characters.
_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_HOSTNAME = re.compile(rf"{_LABEL}(?:\.{_LABEL})+")
_PATH = re.compile(r"(/[a-z0-9][a-z0-9._-]*)+")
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
    if len(secret.get_secret_value()) < MIN_KEY_CHARS:
        raise ProviderError(f"B2P_LLM_API_KEY is too short: {KEY_TOO_SHORT}")
    # V20-keycheck (A1-2): a name holding the key would carry it into job records,
    # compile logs and run manifests; refused here for every caller (CLI, compile
    # route, parcel summaries), without repeating the key.
    if any(
        secret.get_secret_value() in merged[name]
        for name in ("B2P_LLM_MODEL", "B2P_LLM_BASE_URL")
    ):
        raise ProviderError("B2P_LLM_MODEL or B2P_LLM_BASE_URL holds the API key")
    check_base_url(merged["B2P_LLM_BASE_URL"])
    return ProviderConfig(
        base_url=merged["B2P_LLM_BASE_URL"],
        model=merged["B2P_LLM_MODEL"],
        api_key=secret,
    )


def _host(url: str) -> str:
    return urllib.parse.urlsplit(url).hostname or "unknown host"


class LlmHost(BaseModel):
    """One allowlisted model host: an exact lower-case DNS name (never an IP or a
    loopback name), https on port 443, and the request shape it speaks."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    id: str
    label: str
    host: str
    scheme: Literal["https"]
    port: Literal[443]
    adapter: Adapter
    docs: str
    # Team lead 2026-11-29: the path before /chat/completions and /models as the host
    # documents it ("/v1" for most; Groq "/openai/v1", OpenRouter "/api/v1").
    path: str = "/v1"

    @field_validator("path")
    @classmethod
    def _plain_path(cls, value: str) -> str:
        if not _PATH.fullmatch(value) or ".." in value:
            raise ValueError(
                "a path is lower-case segments like /v1, no trailing slash"
            )
        return value

    @property
    def base_url(self) -> str:
        """The base url a call to this host sends: https, the host and its path."""
        return f"https://{self.host}{self.path}"

    @field_validator("host")
    @classmethod
    def _exact_name(cls, value: str) -> str:
        try:
            ipaddress.ip_address(value)
        except ValueError:
            pass
        else:
            raise ValueError("a host is a DNS name, not an IP address")
        if not _HOSTNAME.fullmatch(value) or value in LOOPBACK_HOSTS:
            raise ValueError("a host is one exact lower-case DNS name")
        return value


class Endpoint(BaseModel):
    """A checked base url: its host, the adapter that speaks to it and whether it is
    a local loopback model (local mode only)."""

    model_config = ConfigDict(frozen=True)

    host: str
    adapter: Adapter
    local: bool


def load_llm_hosts(path: Path) -> dict[str, LlmHost]:
    """Read and check an allowlist file (rules.read_yaml); any bad entry, a host
    listed twice or an unreadable file refuses the whole file."""
    try:
        data = read_yaml(path)
        entries = data.get("hosts")
        if set(data) != {"hosts"} or not isinstance(entries, list) or not entries:
            raise ValueError("it must hold one non-empty hosts list")
        hosts = [LlmHost.model_validate(entry) for entry in entries]
    except (OSError, YamlError, ValueError, ValidationError) as exc:
        reason = f"{type(exc).__name__}: {str(exc).splitlines()[0][:200]}"
        raise ProviderError(f"{path.name} is refused ({reason})") from None
    out: dict[str, LlmHost] = {}
    for entry in hosts:
        if entry.host in out:
            raise ProviderError(f"{path.name} lists {entry.host} twice")
        out[entry.host] = entry
    return out


@functools.cache
def llm_hosts() -> dict[str, LlmHost]:
    """The allowlist of model hosts, read once per process from LLM_HOSTS_FILE."""
    return load_llm_hosts(LLM_HOSTS_FILE)


def local_mode() -> bool:
    """True when B2P_LOCAL_MODE is exactly "1" (a loopback model is allowed)."""
    return os.environ.get(LOCAL_MODE_ENV) == "1"


def check_base_url(url: str) -> Endpoint:
    """Allow only an allowlisted host (llm_hosts.yaml) over https on port 443, or a
    loopback model (127.0.0.1 or localhost, http or https, any port) in local mode;
    no user name, query, fragment, whitespace or other spelling of a scheme, host or
    port (Session V05d: ":0443", "HTTPS://" are refused)."""
    if not url.isprintable() or any(char.isspace() for char in url):
        raise ProviderError("provider base url holds whitespace or control characters")
    parts = urllib.parse.urlsplit(url)
    try:
        port = parts.port
    except ValueError:
        raise ProviderError(f"provider base url has a bad port: {_host(url)}") from None
    del port  # only parsed here, so an out of range port is refused by name
    if "@" in parts.netloc or parts.query or parts.fragment:
        raise ProviderError(f"provider base url for {_host(url)} has extra parts")
    host = parts.hostname or ""
    # urlsplit lower-cases the scheme and the hostname; the url must spell both exactly
    # that way, and write a port as plain ASCII digits with no leading zero (V05d gate
    # note: one spelling keeps recording keys, logs and allowlist checks unambiguous;
    # the url goes to urlopen and the logs unchanged, so it is refused, not normalised).
    port_text = parts.netloc[len(host) :] if parts.netloc.startswith(host) else "?"
    digits = port_text[1:]
    exact = (
        bool(host)
        and url.startswith(parts.scheme + "://")
        and (
            port_text == ""
            or (
                port_text[:1] == ":"
                and digits[:1] in _NONZERO_DIGITS
                and all(char in string.digits for char in digits)
            )
        )
    )
    if exact and host in LOOPBACK_HOSTS:
        if not local_mode():
            raise ProviderError(
                f"base url refused for {host}: a local model needs {LOCAL_MODE_ENV}=1 "
                "(local mode)"
            )
        if parts.scheme in ("http", "https"):
            return Endpoint(host=host, adapter="openai_chat", local=True)
    entry = llm_hosts().get(host) if exact else None
    if entry is not None and parts.scheme == "https" and port_text in ("", ":443"):
        return Endpoint(host=host, adapter=entry.adapter, local=False)
    raise ProviderError(f"base url refused for {_host(url)}: {ALLOWLIST_ONLY}")


def default_sampling(host: str) -> dict[str, int | float]:
    """The sampling a request to host sends (and its recording key hashes): max_tokens
    for an Anthropic Messages host, else temperature 0 as every NaviGator call."""
    entry = llm_hosts().get(host)
    if entry is not None and entry.adapter == "anthropic_messages":
        return dict(ANTHROPIC_SAMPLING)
    return dict(NAVIGATOR_SAMPLING)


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


_usage_seen = threading.local()


def _count(value: object) -> int | None:
    """A token count the host gave: a whole number of 0 or more, else None."""
    ok = isinstance(value, int) and not isinstance(value, bool) and value >= 0
    return value if ok else None  # type: ignore[return-value]


def _usage(body: bytes) -> tuple[int | None, int | None, int | None]:
    """(prompt, completion, total) tokens from the host reply's "usage" object
    (OpenAI prompt_tokens/completion_tokens/total_tokens; Anthropic input_tokens/
    output_tokens). A count the host does not give is None; nothing is estimated and
    no content is read (live test 2026-11-30 BUG-15)."""
    try:
        usage = json.loads(body).get("usage")
    except (ValueError, RecursionError, AttributeError):
        return None, None, None
    if not isinstance(usage, dict):
        return None, None, None
    prompt = _count(usage.get("prompt_tokens", usage.get("input_tokens")))
    done = _count(usage.get("completion_tokens", usage.get("output_tokens")))
    total = _count(usage.get("total_tokens"))
    if total is None and prompt is not None and done is not None:
        total = prompt + done
    return prompt, done, total


def take_usage() -> tuple[int | None, int | None, int | None] | None:
    """The (prompt, completion, total) tokens of the last host reply this thread read
    through chat_provider, or None when no reply came since the last call. Reading
    clears it, so a request that never reached a host cannot reuse an old count."""
    seen = getattr(_usage_seen, "value", None)
    _usage_seen.value = None
    return seen


# J10 round 3 (live test 2026-11-30 BUG-15): HTTP posts this thread sent through
# chat_provider since take_posts last read them, the json_object re-post after a
# refused schema and posts that failed included. A count only: nothing else changes.
_posts_seen = threading.local()


def take_posts() -> int:
    """The HTTP posts this thread sent since the last call; reading clears it."""
    seen = int(getattr(_posts_seen, "value", 0))
    _posts_seen.value = 0
    return seen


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


def _openai_body(
    model: str, request: ChatRequest, response_format: dict[str, Any] | None
) -> dict[str, Any]:
    """An OpenAI-compatible chat completion body, exactly as every NaviGator call
    since Session 07 sent it (the committed recordings were made with it)."""
    body: dict[str, Any] = {
        "model": model,
        "messages": [
            {"role": "system", "content": request.system},
            {"role": "user", "content": request.user},
        ],
        **request.sampling,
    }
    if response_format is not None:
        body["response_format"] = response_format
    return body


def _anthropic_body(
    model: str, request: ChatRequest, response_format: dict[str, Any] | None
) -> dict[str, Any]:
    """An Anthropic Messages body: system at the top level, the sampling (max_tokens
    only) and the json_schema as output_config.format (structured outputs docs,
    https://platform.claude.com/docs/en/build-with-claude/structured-outputs)."""
    body: dict[str, Any] = {
        "model": model,
        "system": request.system,
        "messages": [{"role": "user", "content": request.user}],
        **request.sampling,
    }
    if response_format is not None:
        schema = response_format.get("json_schema", {}).get("schema")
        if response_format.get("type") != "json_schema" or not isinstance(schema, dict):
            raise ProviderError("the Anthropic adapter sends only a json_schema format")
        body["output_config"] = {"format": {"type": "json_schema", "schema": schema}}
    return body


def _anthropic_content(body: bytes, host: str) -> str:
    """Return the text of an Anthropic Messages reply; a cut or refused answer and a
    reply with no text block are answer problems, a malformed reply a provider one."""
    try:
        reply = json.loads(body)
        blocks = reply["content"]
    except (ValueError, RecursionError, KeyError, TypeError):
        blocks = None
    if not isinstance(blocks, list):  # raised here so no exception context remains
        raise ProviderError(f"unexpected response shape from {host}")
    stop = reply.get("stop_reason")
    if stop in ("max_tokens", "model_context_window_exceeded"):
        raise AnswerError(f"answer was cut ({stop}): raise max_tokens")
    if stop == "refusal":
        raise AnswerError("model refused to answer")
    texts = [
        b["text"]
        for b in blocks
        if isinstance(b, dict)
        and b.get("type") == "text"
        and isinstance(b.get("text"), str)
    ]
    if not texts:
        raise AnswerError("model returned no text content")
    return "".join(texts)


def _check_sampling(adapter: Adapter, request: ChatRequest) -> None:
    names = set(request.sampling)
    if names - SAMPLING_NAMES:
        raise ProviderError("request sends sampling parameters that are not allowed")
    if adapter == "anthropic_messages" and (
        names - _ANTHROPIC_NAMES or "max_tokens" not in names
    ):
        raise ProviderError(
            f"request for clause {request.clause_id} must send max_tokens only to an "
            "Anthropic Messages host"
        )


def chat_provider(
    config: ProviderConfig,
    *,
    timeout_s: float = 60.0,
    handlers: Sequence[urllib.request.BaseHandler] = (),
    modes: Counter[str] | None = None,
) -> Ask:
    """Return an ask that posts one request per clause to the checked base url: an
    OpenAI-compatible chat completion (UF NaviGator, api.openai.com, a local model in
    local mode) or an Anthropic Messages call, each with the request's json_schema.
    If an OpenAI-compatible host answers a json_schema with a 4xx naming
    response_format, the call is retried once as a json_object and every later call
    asks for a json_object directly; modes counts each mode used, so the compile log
    says which one. timeout_s bounds the whole exchange (Guard watchdog)."""
    endpoint = check_base_url(config.base_url)
    if not endpoint.local and not config.api_key.get_secret_value():
        raise ProviderError(f"provider at {endpoint.host} needs a key")
    anthropic = endpoint.adapter == "anthropic_messages"
    url = config.base_url.rstrip("/") + (
        "/messages" if anthropic else "/chat/completions"
    )
    host = endpoint.host
    build = _anthropic_body if anthropic else _openai_body
    fixed = {"anthropic-version": ANTHROPIC_VERSION} if anthropic else {}
    schema_refused = False

    def post(request: ChatRequest, response_format: dict[str, Any] | None) -> bytes:
        """One call; raises _SchemaRefused when a json_schema is refused by name."""
        _posts_seen.value = getattr(_posts_seen, "value", 0) + 1
        body = build(config.model, request, response_format)
        deadline = time.monotonic() + timeout_s
        # One HTTP guard (ARCH-6): the watchdog shuts the socket at the deadline,
        # every byte read counts against the cap, and vet_peer checks the address
        # the socket really reached (loopback only for a local-mode endpoint).
        guard = Guard(url, deadline, wire_budget(MAX_RESPONSE_BYTES), endpoint.local)
        failure, refused = None, False
        try:
            # The key goes only in the first-hop header map built in the call, so no
            # local name holds it and a traceback with locals cannot show it; a
            # redirect is refused, so the key and body never reach a second url.
            with open_url(
                url,
                {"Content-Type": "application/json", **fixed},
                endpoint.local,
                timeout_s,
                guard,
                handlers=handlers,
                first_hop_headers=(
                    {"Authorization": "Bearer " + config.api_key.get_secret_value()}
                    if config.api_key.get_secret_value()
                    else None
                ),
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
                not anthropic
                and _mode(response_format) == "json_schema"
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
        _check_sampling(endpoint.adapter, request)
        response_format = request.response_format
        mode = _mode(response_format)
        if mode == "json_schema" and schema_refused and not anthropic:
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
        _usage_seen.value = _usage(raw)
        key = config.api_key
        if key.get_secret_value() and key.get_secret_value().encode("utf-8") in raw:
            raise AnswerError("answer echoes the credential")
        text = _anthropic_content(raw, host) if anthropic else _content(raw, host)
        answer = parse_content(text)
        if key.get_secret_value() and _holds_key(answer, key):  # a JSON-escaped key
            raise AnswerError("answer echoes the credential")
        return answer

    return ask


MAX_MODELS = 500

# Live test 2026-11-30 BUG-3: the Settings readers pick chat models only. A host's own
# model type field decides when the host gives one: Together "type" (chat, language,
# code, image, embedding, moderation, rerank, ...), Mistral
# "capabilities.completion_chat", OpenRouter "architecture.output_modalities" (each
# host's list-models API reference). Anthropic's "type" is always "model" and says
# nothing. With no such field, a name list of known non-chat families drops the model
# (an estimate from model names, not a host field): image (flux, dall-e, gpt-image,
# imagen, stable diffusion, sdxl), speech (whisper, kokoro, tts, transcribe),
# embeddings, rerankers and moderation models.
NON_CHAT_TYPES = frozenset(
    {"embedding", "image", "audio", "moderation", "rerank", "transcribe", "tts"}
)
NON_CHAT_NAME = re.compile(
    r"embed|whisper|kokoro|flux|dall-e|gpt-image|imagen|stable-diffusion|sdxl"
    r"|moderation|transcribe|rerank|(?:^|[-_./:])tts(?:[-_./:0-9]|$)"
)


def is_chat_model(entry: Mapping[str, Any]) -> bool:
    """True when one GET /models entry is a chat model (see NON_CHAT_TYPES)."""
    kind = entry.get("type")
    if isinstance(kind, str) and kind.lower() in NON_CHAT_TYPES:
        return False
    caps = entry.get("capabilities")
    if isinstance(caps, dict) and caps.get("completion_chat") is False:
        return False
    arch = entry.get("architecture")
    out = arch.get("output_modalities") if isinstance(arch, dict) else None
    if isinstance(out, list) and "text" not in out:
        return False
    return NON_CHAT_NAME.search(str(entry["id"]).lower()) is None


def list_models(
    config: ProviderConfig,
    *,
    timeout_s: float = 20.0,
    handlers: Sequence[urllib.request.BaseHandler] = (),
) -> list[str]:
    """The model ids the host's GET /models lists (OpenAI-compatible and Anthropic
    both answer {"data": [{"id": ...}]}), chat models only (is_chat_model), sorted,
    at most MAX_MODELS. Step 6 of the
    extraction proof plan: the Settings roles pick from this live list. The same
    guard as a chat call (allowlisted host, size cap, deadline, no redirect)."""
    endpoint = check_base_url(config.base_url)
    if not endpoint.local and not config.api_key.get_secret_value():
        raise ProviderError(f"provider at {endpoint.host} needs a key")
    anthropic = endpoint.adapter == "anthropic_messages"
    url = config.base_url.rstrip("/") + "/models"
    deadline = time.monotonic() + timeout_s
    guard = Guard(url, deadline, wire_budget(MAX_RESPONSE_BYTES), endpoint.local)
    failure = None
    try:
        with open_url(
            url,
            {"anthropic-version": ANTHROPIC_VERSION} if anthropic else {},
            endpoint.local,
            timeout_s,
            guard,
            handlers=handlers,
            first_hop_headers=(
                {"Authorization": "Bearer " + config.api_key.get_secret_value()}
                if config.api_key.get_secret_value()
                else None
            ),
            method="GET",
            follow_redirects=False,
        ) as resp:
            raw = _read_body(resp, endpoint.host, deadline)
    except (OSError, http.client.HTTPException, ValueError, DownloadError) as error:
        failure = _failure(error, endpoint.host, timeout_s)
    finally:
        guard.close()
    if failure is not None:
        raise ProviderError(failure)
    try:
        data = json.loads(raw)
        ids = [
            str(m["id"])
            for m in data["data"]
            if isinstance(m, dict) and is_chat_model(m)
        ]
    except (ValueError, KeyError, TypeError) as exc:
        raise ProviderError(f"{endpoint.host} sent no model list") from exc
    return sorted(set(ids))[:MAX_MODELS]


def navigator_provider(
    config: ProviderConfig,
    *,
    timeout_s: float = 60.0,
    handlers: Sequence[urllib.request.BaseHandler] = (),
    modes: Counter[str] | None = None,
) -> Ask:
    """chat_provider under its Session 07 name: the CLI, the compile route and the
    parcel summaries call it. For UF NaviGator it sends the same bytes as before
    V05c, so the committed recordings and replay tests are unchanged."""
    return chat_provider(config, timeout_s=timeout_s, handlers=handlers, modes=modes)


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
