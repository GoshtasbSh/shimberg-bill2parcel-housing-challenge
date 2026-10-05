# These tests check the model provider stage of the bill compiler.
# Session 07 made them; the chat calls go to a local stub server, never a real endpoint.
# A sentinel key stands in for a real key so a leak is easy to find.
import json
import threading
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

import pytest
from b2p.compiler.provider import (
    AnswerError,
    ChatRequest,
    ProviderConfig,
    ProviderError,
    check_base_url,
    load_config,
    openai_provider,
    read_env_file,
    recording_provider,
)

Reply = Callable[[BaseHTTPRequestHandler, dict[str, Any]], None]


def json_reply(content: str) -> Reply:
    def reply(handler: BaseHTTPRequestHandler, seen: dict[str, Any]) -> None:
        body = json.dumps({"choices": [{"message": {"content": content}}]}).encode()
        handler.send_response(200)
        handler.send_header("Content-Type", "application/json")
        handler.send_header("Content-Length", str(len(body)))
        handler.end_headers()
        handler.wfile.write(body)

    return reply


@pytest.fixture
def stub(
    servers: list[HTTPServer],
) -> Callable[[Reply], tuple[str, dict[str, Any]]]:
    """Start a stub chat server that answers with reply; servers shuts it down."""

    def start(reply: Reply) -> tuple[str, dict[str, Any]]:
        seen: dict[str, Any] = {}

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                size = int(self.headers.get("Content-Length", "0"))
                seen["path"] = self.path
                seen["auth"] = self.headers.get("Authorization")
                seen["body"] = json.loads(self.rfile.read(size))
                reply(self, seen)

            def log_message(self, format: str, *args: object) -> None:
                return

        server = HTTPServer(("127.0.0.1", 0), Handler)
        servers.append(server)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        return f"http://127.0.0.1:{server.server_port}/v1", seen

    return start


def test_config_reads_the_three_environment_variables(
    sentinel: str, provider_env: dict[str, str]
) -> None:
    cfg = load_config(provider_env)
    assert (cfg.base_url, cfg.model) == ("https://llm.example.edu/v1", "test-model")
    assert cfg.api_key.get_secret_value() == sentinel


def test_a_missing_variable_is_named_in_the_error_without_any_value(
    sentinel: str,
    provider_env: dict[str, str],
    leak_text: Callable[[BaseException], str],
) -> None:
    env = {k: v for k, v in provider_env.items() if k != "B2P_LLM_MODEL"}
    with pytest.raises(ProviderError) as info:
        load_config(env)
    assert "B2P_LLM_MODEL" in str(info.value)
    assert sentinel not in leak_text(info.value)
    assert "llm.example.edu" not in str(info.value)


def test_the_env_file_is_read_when_the_process_environment_lacks_the_variables(
    tmp_path: Path, provider_env: dict[str, str]
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "# comment\n" + "".join(f"{k}={v}\n" for k, v in provider_env.items())
    )
    assert load_config({}, env_file).model == "test-model"


def test_the_process_environment_wins_over_the_env_file(
    tmp_path: Path, provider_env: dict[str, str]
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("".join(f"{k}={v}\n" for k, v in provider_env.items()))
    assert load_config({"B2P_LLM_MODEL": "other"}, env_file).model == "other"


def test_the_env_file_reader_skips_comments_and_blank_lines(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text('# note\n\nA=1\nB = "two"\nnot a pair\n')
    assert read_env_file(env_file) == {"A": "1", "B": "two"}


def test_the_api_key_never_appears_in_the_config_repr_or_str(
    sentinel: str, provider_env: dict[str, str]
) -> None:
    cfg = load_config(provider_env)
    assert sentinel not in repr(cfg)
    assert sentinel not in str(cfg)


def test_an_http_base_url_to_a_remote_host_is_refused() -> None:
    with pytest.raises(ProviderError):
        check_base_url("http://llm.example.edu/v1")


def test_an_http_base_url_to_localhost_is_allowed() -> None:
    check_base_url("http://127.0.0.1:8000/v1")
    check_base_url("http://localhost:8000/v1")


def test_a_chat_call_posts_model_messages_and_temperature_zero_to_the_chat_endpoint(
    stub: Callable[[Reply], tuple[str, dict[str, Any]]],
    sentinel: str,
    chat_request: ChatRequest,
    make_config: Callable[..., ProviderConfig],
) -> None:
    base, seen = stub(json_reply('{"rules": []}'))
    openai_provider(make_config(base))(chat_request)
    assert seen["path"] == "/v1/chat/completions"
    assert seen["auth"] == f"Bearer {sentinel}"
    assert seen["body"] == {
        "model": "test-model",
        "messages": [
            {"role": "system", "content": "system text"},
            {"role": "user", "content": "user text"},
        ],
        "temperature": 0,
    }


def test_the_answer_content_is_parsed_as_json(
    stub: Callable[[Reply], tuple[str, dict[str, Any]]],
    chat_request: ChatRequest,
    make_config: Callable[..., ProviderConfig],
) -> None:
    base, _ = stub(json_reply('{"rules": [{"field": "x"}]}'))
    assert openai_provider(make_config(base))(chat_request) == {
        "rules": [{"field": "x"}]
    }


def test_content_wrapped_in_a_json_code_fence_is_still_parsed(
    stub: Callable[[Reply], tuple[str, dict[str, Any]]],
    chat_request: ChatRequest,
    make_config: Callable[..., ProviderConfig],
) -> None:
    base, _ = stub(json_reply('```json\n{"rules": []}\n```'))
    assert openai_provider(make_config(base))(chat_request) == {"rules": []}


def test_content_that_is_not_a_json_object_raises_answer_error(
    stub: Callable[[Reply], tuple[str, dict[str, Any]]],
    chat_request: ChatRequest,
    make_config: Callable[..., ProviderConfig],
) -> None:
    base, _ = stub(json_reply("I could not find a rule."))
    with pytest.raises(AnswerError):
        openai_provider(make_config(base))(chat_request)


def test_an_unreachable_endpoint_raises_provider_error_with_a_clear_message(
    chat_request: ChatRequest,
    make_config: Callable[..., ProviderConfig],
    dead_port: int,
) -> None:
    ask = openai_provider(make_config(f"http://127.0.0.1:{dead_port}/v1"), timeout_s=2)
    with pytest.raises(ProviderError) as info:
        ask(chat_request)
    assert "could not reach" in str(info.value)
    assert "127.0.0.1" in str(info.value)


def test_a_401_response_raises_provider_error_without_the_key_even_when_echoed(
    stub: Callable[[Reply], tuple[str, dict[str, Any]]],
    sentinel: str,
    chat_request: ChatRequest,
    make_config: Callable[..., ProviderConfig],
    leak_text: Callable[[BaseException], str],
) -> None:
    def echo(handler: BaseHTTPRequestHandler, seen: dict[str, Any]) -> None:
        body = f"bad key {seen['auth']}".encode()
        handler.send_response(401)
        handler.send_header("X-Echo", str(seen["auth"]))
        handler.send_header("Content-Length", str(len(body)))
        handler.end_headers()
        handler.wfile.write(body)

    base, _ = stub(echo)
    with pytest.raises(ProviderError) as info:
        openai_provider(make_config(base))(chat_request)
    assert "401" in str(info.value)
    assert sentinel not in leak_text(info.value)


def test_a_timeout_raises_provider_error(
    stub: Callable[[Reply], tuple[str, dict[str, Any]]],
    chat_request: ChatRequest,
    make_config: Callable[..., ProviderConfig],
) -> None:
    gate = threading.Event()

    def stall(handler: BaseHTTPRequestHandler, seen: dict[str, Any]) -> None:
        gate.wait(5)

    base, _ = stub(stall)
    try:
        with pytest.raises(ProviderError) as info:
            openai_provider(make_config(base), timeout_s=0.3)(chat_request)
    finally:
        gate.set()
    assert "timed out" in str(info.value)


def test_the_key_never_appears_in_the_exception_text_repr_or_traceback_string(
    sentinel: str,
    chat_request: ChatRequest,
    make_config: Callable[..., ProviderConfig],
    dead_port: int,
    leak_text: Callable[[BaseException], str],
) -> None:
    ask = openai_provider(make_config(f"http://127.0.0.1:{dead_port}/v1"), timeout_s=2)
    with pytest.raises(ProviderError) as info:
        ask(chat_request)
    assert sentinel not in leak_text(info.value)


def test_a_recording_holds_the_request_labels_and_answer_without_the_key(
    tmp_path: Path, sentinel: str, chat_request: ChatRequest
) -> None:
    def ask(req: ChatRequest) -> dict[str, object]:
        return {"rules": []}

    req = chat_request
    recording_provider(ask, tmp_path, produced_by="test producer")(req)
    files = list(tmp_path.iterdir())
    assert [f.name for f in files] == [f"{req.key}.json"]
    text = files[0].read_text()
    saved = json.loads(text)
    assert set(saved) == {
        "request_sha256",
        "prompt_version",
        "clause_id",
        "clause_sha256",
        "produced_by",
        "recorded_on",
        "answer",
    }
    assert (saved["request_sha256"], saved["produced_by"]) == (req.key, "test producer")
    assert saved["answer"] == {"rules": []}
    assert sentinel not in text
    assert "Bearer" not in text
