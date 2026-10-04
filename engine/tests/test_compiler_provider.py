# These tests check the model provider stage of the bill compiler.
# Session 07 made them; the chat calls go to a local stub server, never a real endpoint.
# A sentinel key stands in for a real key so a leak is easy to find.
import json
import socket
import threading
import traceback
from collections.abc import Callable, Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

import pytest
from b2p.compiler.provider import (
    ChatRequest,
    ProviderConfig,
    ProviderError,
    check_base_url,
    load_config,
    openai_provider,
    read_env_file,
    recording_key,
    recording_provider,
)
from pydantic import SecretStr

SENTINEL = "sk-test-SENTINEL-0000"
ENV = {
    "B2P_LLM_BASE_URL": "https://llm.example.edu/v1",
    "B2P_LLM_API_KEY": SENTINEL,
    "B2P_LLM_MODEL": "test-model",
}


def request() -> ChatRequest:
    return ChatRequest(
        key=recording_key("extract-v1", "Section 1(2)", "Text."),
        prompt_version="extract-v1",
        system="system text",
        user="user text",
        clause_id="Section 1(2)",
        clause_sha256="0" * 64,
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
def stub() -> Iterator[Callable[[Reply], tuple[str, dict[str, Any]]]]:
    servers: list[HTTPServer] = []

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

    yield start
    for server in servers:
        server.shutdown()
        server.server_close()


def config(base_url: str) -> ProviderConfig:
    return ProviderConfig(
        base_url=base_url, model="test-model", api_key=SecretStr(SENTINEL)
    )


def dead_port() -> int:
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port: int = sock.getsockname()[1]
    sock.close()
    return port


def all_text(error: BaseException) -> str:
    return str(error) + repr(error) + "".join(traceback.format_exception(error))


def test_config_reads_the_three_environment_variables() -> None:
    cfg = load_config(ENV)
    assert (cfg.base_url, cfg.model) == ("https://llm.example.edu/v1", "test-model")
    assert cfg.api_key.get_secret_value() == SENTINEL


def test_a_missing_variable_is_named_in_the_error_without_any_value() -> None:
    env = {k: v for k, v in ENV.items() if k != "B2P_LLM_MODEL"}
    with pytest.raises(ProviderError) as info:
        load_config(env)
    assert "B2P_LLM_MODEL" in str(info.value)
    assert SENTINEL not in all_text(info.value)
    assert "llm.example.edu" not in str(info.value)


def test_the_env_file_is_read_when_the_process_environment_lacks_the_variables(
    tmp_path: Path,
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("# comment\n" + "".join(f"{k}={v}\n" for k, v in ENV.items()))
    assert load_config({}, env_file).model == "test-model"


def test_the_process_environment_wins_over_the_env_file(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("".join(f"{k}={v}\n" for k, v in ENV.items()))
    assert load_config({"B2P_LLM_MODEL": "other"}, env_file).model == "other"


def test_the_env_file_reader_skips_comments_and_blank_lines(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text('# note\n\nA=1\nB = "two"\nnot a pair\n')
    assert read_env_file(env_file) == {"A": "1", "B": "two"}


def test_the_api_key_never_appears_in_the_config_repr_or_str() -> None:
    cfg = load_config(ENV)
    assert SENTINEL not in repr(cfg)
    assert SENTINEL not in str(cfg)


def test_an_http_base_url_to_a_remote_host_is_refused() -> None:
    with pytest.raises(ProviderError):
        check_base_url("http://llm.example.edu/v1")


def test_an_http_base_url_to_localhost_is_allowed() -> None:
    check_base_url("http://127.0.0.1:8000/v1")
    check_base_url("http://localhost:8000/v1")


def test_a_chat_call_posts_model_messages_and_temperature_zero_to_the_chat_endpoint(
    stub: Callable[[Reply], tuple[str, dict[str, Any]]],
) -> None:
    base, seen = stub(json_reply('{"rules": []}'))
    openai_provider(config(base))(request())
    assert seen["path"] == "/v1/chat/completions"
    assert seen["auth"] == f"Bearer {SENTINEL}"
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
) -> None:
    base, _ = stub(json_reply('{"rules": [{"field": "x"}]}'))
    assert openai_provider(config(base))(request()) == {"rules": [{"field": "x"}]}


def test_content_wrapped_in_a_json_code_fence_is_still_parsed(
    stub: Callable[[Reply], tuple[str, dict[str, Any]]],
) -> None:
    base, _ = stub(json_reply('```json\n{"rules": []}\n```'))
    assert openai_provider(config(base))(request()) == {"rules": []}


def test_content_that_is_not_a_json_object_comes_back_as_a_parse_error(
    stub: Callable[[Reply], tuple[str, dict[str, Any]]],
) -> None:
    base, _ = stub(json_reply("I could not find a rule."))
    answer = openai_provider(config(base))(request())
    assert set(answer) == {"parse_error"}


def test_an_unreachable_endpoint_raises_provider_error_with_a_clear_message() -> None:
    ask = openai_provider(config(f"http://127.0.0.1:{dead_port()}/v1"), timeout_s=2)
    with pytest.raises(ProviderError) as info:
        ask(request())
    assert "could not reach" in str(info.value)
    assert "127.0.0.1" in str(info.value)


def test_a_401_response_raises_provider_error_without_the_key_even_when_echoed(
    stub: Callable[[Reply], tuple[str, dict[str, Any]]],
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
        openai_provider(config(base))(request())
    assert "401" in str(info.value)
    assert SENTINEL not in all_text(info.value)


def test_a_timeout_raises_provider_error(
    stub: Callable[[Reply], tuple[str, dict[str, Any]]],
) -> None:
    gate = threading.Event()

    def stall(handler: BaseHTTPRequestHandler, seen: dict[str, Any]) -> None:
        gate.wait(5)

    base, _ = stub(stall)
    try:
        with pytest.raises(ProviderError) as info:
            openai_provider(config(base), timeout_s=0.3)(request())
    finally:
        gate.set()
    assert "timed out" in str(info.value)


def test_the_key_never_appears_in_the_exception_text_repr_or_traceback_string() -> None:
    ask = openai_provider(config(f"http://127.0.0.1:{dead_port()}/v1"), timeout_s=2)
    with pytest.raises(ProviderError) as info:
        ask(request())
    assert SENTINEL not in all_text(info.value)


def test_a_recording_holds_the_request_labels_and_answer_without_the_key(
    tmp_path: Path,
) -> None:
    def ask(req: ChatRequest) -> dict[str, object]:
        return {"rules": []}

    req = request()
    recording_provider(ask, tmp_path, produced_by="test producer")(req)
    files = list(tmp_path.iterdir())
    assert [f.name for f in files] == [f"{req.key}.json"]
    text = files[0].read_text()
    saved = json.loads(text)
    assert set(saved) == {
        "key",
        "prompt_version",
        "clause_id",
        "clause_sha256",
        "produced_by",
        "recorded_on",
        "answer",
    }
    assert (saved["key"], saved["produced_by"]) == (req.key, "test producer")
    assert saved["answer"] == {"rules": []}
    assert SENTINEL not in text
    assert "Bearer" not in text
