# These tests run each provider adapter against a local fake server: the
# OpenAI-compatible chat adapter (UF NaviGator, api.openai.com, a local loopback
# model) and the Anthropic Messages adapter. Each answer must be valid against the
# rules json schema and pass the existing parser and verifier. Session V05c made them.
import json
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any

import pytest
from b2p.compiler.extract import RESPONSE_FORMAT, build_request, parse_answer
from b2p.compiler.provider import (
    ANTHROPIC_SAMPLING,
    ANTHROPIC_VERSION,
    LOCAL_MODE_ENV,
    NAVIGATOR_SAMPLING,
    ProviderConfig,
    ProviderError,
    Target,
    chat_provider,
    default_sampling,
)
from b2p.compiler.split import Clause
from b2p.compiler.verify import verify_all
from pydantic import SecretStr

from conftest import SENTINEL, Loopback

CLAUSE = Clause(
    id="Section 1",
    text="Each county shall allow one accessory dwelling unit by right on a lot.",
    line_start=1,
    line_end=1,
    parent_context="",
    section="1",
)
RULE = {
    "kind": "parameter",
    "field": "adu_allowed_by_right",
    "value": True,
    "unit": "none",
    "threshold": False,
    "narrowing": None,
    "lookup_table": None,
    "evidence_quote": "shall allow one accessory dwelling unit by right",
    "confidence": 0.9,
    "note": None,
}
ANSWER = json.dumps({"rules": [RULE]})
SCHEMA = RESPONSE_FORMAT["json_schema"]["schema"]


def conforms(value: Any, schema: dict[str, Any]) -> bool:
    """A strict check of the JSON Schema subset the rules schema uses."""
    if "anyOf" in schema:
        return any(conforms(value, s) for s in schema["anyOf"])
    kinds = schema.get("type")
    if kinds is not None:
        names = kinds if isinstance(kinds, list) else [kinds]
        checks = {
            "object": lambda v: isinstance(v, dict),
            "array": lambda v: isinstance(v, list),
            "string": lambda v: isinstance(v, str),
            "boolean": lambda v: isinstance(v, bool),
            "number": lambda v: isinstance(v, int | float) and not isinstance(v, bool),
            "null": lambda v: v is None,
        }
        if not any(checks[n](value) for n in names):
            return False
    if "enum" in schema and value not in schema["enum"]:
        return False
    if isinstance(value, dict):
        props = schema.get("properties", {})
        if any(name not in value for name in schema.get("required", [])):
            return False
        if schema.get("additionalProperties") is False and set(value) - set(props):
            return False
        return all(conforms(value[k], props[k]) for k in value if k in props)
    if isinstance(value, list) and "items" in schema:
        return all(conforms(item, schema["items"]) for item in value)
    return True


class Fake:
    """A local fake model server: it keeps every request and answers with reply."""

    def __init__(self, reply: dict[str, Any]) -> None:
        self.requests: list[dict[str, Any]] = []
        seen, body = self.requests, json.dumps(reply).encode()

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                size = int(self.headers.get("Content-Length", "0"))
                seen.append(
                    {
                        "path": self.path,
                        "headers": {k.lower(): v for k, v in self.headers.items()},
                        "body": json.loads(self.rfile.read(size)),
                    }
                )
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format: str, *args: object) -> None:
                return

        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_port
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def fakes() -> Iterator[list[Fake]]:
    made: list[Fake] = []
    yield made
    for fake in made:
        fake.close()


def openai_reply(content: str) -> dict[str, Any]:
    return {"choices": [{"message": {"role": "assistant", "content": content}}]}


def anthropic_reply(text: str, stop: str = "end_turn") -> dict[str, Any]:
    return {
        "id": "msg_test",
        "type": "message",
        "role": "assistant",
        "content": [{"type": "text", "text": text}],
        "stop_reason": stop,
    }


def config(base_url: str, key: str = SENTINEL) -> ProviderConfig:
    return ProviderConfig(base_url=base_url, model="test-model", api_key=SecretStr(key))


def checked(answer: dict[str, object]) -> None:
    """The answer is schema-valid and passes the existing parser and verifier."""
    assert conforms(answer, SCHEMA)
    proposals, errors = parse_answer(answer, CLAUSE)
    assert errors == []
    (verdict,) = verify_all(proposals, [CLAUSE])
    assert verdict.accepted, verdict.reasons


@pytest.mark.parametrize("host", ["api.ai.it.ufl.edu", "api.openai.com"])
def test_the_openai_compatible_adapter_returns_schema_valid_verified_rules(
    fakes: list[Fake], host: str
) -> None:
    fakes.append(fake := Fake(openai_reply(ANSWER)))
    target = Target(host=host, model="test-model", sampling=default_sampling(host))
    ask = chat_provider(config(f"https://{host}/v1"), handlers=[Loopback(fake.port)])
    answer = ask(build_request(CLAUSE, target))
    checked(answer)
    (sent,) = fake.requests
    assert sent["path"] == "/v1/chat/completions"
    assert sent["headers"]["authorization"] == f"Bearer {SENTINEL}"
    assert sent["body"]["model"] == "test-model"
    assert sent["body"]["response_format"] == RESPONSE_FORMAT
    assert sent["body"]["temperature"] == 0
    assert [m["role"] for m in sent["body"]["messages"]] == ["system", "user"]


def test_the_anthropic_adapter_returns_schema_valid_verified_rules(
    fakes: list[Fake],
) -> None:
    host = "api.anthropic.com"
    fakes.append(fake := Fake(anthropic_reply(ANSWER)))
    target = Target(host=host, model="test-model", sampling=default_sampling(host))
    ask = chat_provider(config(f"https://{host}/v1"), handlers=[Loopback(fake.port)])
    request = build_request(CLAUSE, target)
    answer = ask(request)
    checked(answer)
    (sent,) = fake.requests
    assert sent["path"] == "/v1/messages"
    headers = sent["headers"]
    # The current API overview: Authorization: Bearer <key>; x-api-key is the legacy
    # fallback, so only Bearer is sent.
    assert headers["authorization"] == f"Bearer {SENTINEL}"
    assert "x-api-key" not in headers
    assert headers["anthropic-version"] == ANTHROPIC_VERSION
    body = sent["body"]
    assert body["model"] == "test-model"
    assert body["system"] == request.system
    assert body["messages"] == [{"role": "user", "content": request.user}]
    assert body["max_tokens"] == ANTHROPIC_SAMPLING["max_tokens"]
    assert body["output_config"] == {
        "format": {"type": "json_schema", "schema": SCHEMA}
    }
    assert "temperature" not in body and "response_format" not in body


def test_the_local_loopback_adapter_works_only_in_local_mode_and_sends_no_key(
    fakes: list[Fake], monkeypatch: pytest.MonkeyPatch
) -> None:
    fakes.append(fake := Fake(openai_reply(ANSWER)))
    base = f"http://127.0.0.1:{fake.port}/v1"
    monkeypatch.delenv(LOCAL_MODE_ENV, raising=False)
    with pytest.raises(ProviderError, match=LOCAL_MODE_ENV):
        chat_provider(config(base, key=""))
    monkeypatch.setenv(LOCAL_MODE_ENV, "1")
    ask = chat_provider(config(base, key=""))
    target = Target(host="127.0.0.1", model="test-model", sampling=NAVIGATOR_SAMPLING)
    checked(ask(build_request(CLAUSE, target)))
    (sent,) = fake.requests
    assert sent["path"] == "/v1/chat/completions"
    assert "authorization" not in sent["headers"]


def test_an_anthropic_answer_cut_at_max_tokens_is_an_answer_error(
    fakes: list[Fake],
) -> None:
    from b2p.compiler.provider import AnswerError

    host = "api.anthropic.com"
    fakes.append(fake := Fake(anthropic_reply('{"rules": [', stop="max_tokens")))
    target = Target(host=host, model="test-model", sampling=default_sampling(host))
    ask = chat_provider(config(f"https://{host}/v1"), handlers=[Loopback(fake.port)])
    with pytest.raises(AnswerError, match="max_tokens"):
        ask(build_request(CLAUSE, target))


@pytest.mark.parametrize(
    "reply",
    [
        {"type": "message", "content": []},
        {"type": "message", "content": [{"type": "tool_use", "id": "x"}]},
        {"type": "error", "error": {"type": "overloaded_error"}},
        {"content": "not a list"},
    ],
)
def test_an_anthropic_reply_without_a_text_block_is_refused(
    fakes: list[Fake], reply: dict[str, Any]
) -> None:
    from b2p.compiler.provider import AnswerError

    host = "api.anthropic.com"
    fakes.append(fake := Fake(reply))
    target = Target(host=host, model="test-model", sampling=default_sampling(host))
    ask = chat_provider(config(f"https://{host}/v1"), handlers=[Loopback(fake.port)])
    with pytest.raises((AnswerError, ProviderError)):
        ask(build_request(CLAUSE, target))


def test_an_anthropic_request_keyed_for_temperature_is_refused_before_sending(
    fakes: list[Fake],
) -> None:
    host = "api.anthropic.com"
    fakes.append(fake := Fake(anthropic_reply(ANSWER)))
    target = Target(host=host, model="test-model", sampling={"temperature": 0})
    ask = chat_provider(config(f"https://{host}/v1"), handlers=[Loopback(fake.port)])
    with pytest.raises(ProviderError, match="max_tokens"):
        ask(build_request(CLAUSE, target))
    assert fake.requests == []


def test_a_request_keyed_for_another_host_is_refused_by_every_adapter(
    fakes: list[Fake],
) -> None:
    fakes.append(fake := Fake(openai_reply(ANSWER)))
    other = Target(
        host="api.openai.com", model="test-model", sampling=NAVIGATOR_SAMPLING
    )
    for host in ("api.ai.it.ufl.edu", "api.anthropic.com"):
        ask = chat_provider(
            config(f"https://{host}/v1"), handlers=[Loopback(fake.port)]
        )
        with pytest.raises(ProviderError, match="another host"):
            ask(build_request(CLAUSE, other))
    assert fake.requests == []


def test_an_anthropic_answer_echoing_the_key_is_refused(fakes: list[Fake]) -> None:
    from b2p.compiler.provider import AnswerError

    host = "api.anthropic.com"
    echo = json.dumps({"rules": [], "note": SENTINEL})
    fakes.append(fake := Fake(anthropic_reply(echo)))
    target = Target(host=host, model="test-model", sampling=default_sampling(host))
    ask = chat_provider(config(f"https://{host}/v1"), handlers=[Loopback(fake.port)])
    with pytest.raises(AnswerError, match="credential"):
        ask(build_request(CLAUSE, target))


def test_the_default_sampling_per_host() -> None:
    assert default_sampling("api.ai.it.ufl.edu") == NAVIGATOR_SAMPLING
    assert default_sampling("api.openai.com") == NAVIGATOR_SAMPLING
    assert default_sampling("api.anthropic.com") == ANTHROPIC_SAMPLING
    assert set(ANTHROPIC_SAMPLING) == {"max_tokens"}
