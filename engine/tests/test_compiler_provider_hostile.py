# These tests check that the model provider survives hostile endpoints, keys and files.
# Session 07 made them after the WP3 checks; every call goes to a local stub server.
# A sentinel key stands in for a real key so a leak is easy to find.
import json
import socket
import threading
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest
from b2p.compiler import provider
from b2p.compiler.provider import (
    AnswerError,
    ChatRequest,
    ProviderConfig,
    ProviderError,
    fake_provider,
    load_config,
    openai_provider,
    parse_content,
    read_env_file,
    recording_provider,
)

NESTED = "[" * 100_000 + "]" * 100_000


def serve(
    started: list[HTTPServer], status: int, body: bytes, **headers: str
) -> dict[str, str | None]:
    seen: dict[str, str | None] = {}

    class Handler(BaseHTTPRequestHandler):
        def answer(self) -> None:
            seen["auth"] = self.headers.get("Authorization")
            self.rfile.read(int(self.headers.get("Content-Length", "0")))
            self.send_response(status)
            for name, value in headers.items():
                self.send_header(name, value)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        do_GET = answer
        do_POST = answer

        def log_message(self, format: str, *args: object) -> None:
            return

    server = HTTPServer(("127.0.0.1", 0), Handler)
    started.append(server)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    seen["base"] = f"http://127.0.0.1:{server.server_port}/v1"
    return seen


def chat_body(content: str) -> bytes:
    return json.dumps({"choices": [{"message": {"content": content}}]}).encode()


def test_a_redirect_from_the_provider_is_refused_and_the_target_never_sees_the_key(
    servers: list[HTTPServer],
    sentinel: str,
    chat_request: ChatRequest,
    make_config: Callable[..., ProviderConfig],
    leak_text: Callable[[BaseException], str],
) -> None:
    target = serve(servers, 200, chat_body('{"rules": []}'))
    first = serve(servers, 302, b"", Location=f"{target['base']}/steal")
    with pytest.raises(ProviderError) as info:
        openai_provider(make_config(str(first["base"])))(chat_request)
    assert "redirect" in str(info.value)
    assert "auth" not in target
    assert sentinel not in leak_text(info.value)


def test_a_key_holding_a_newline_is_refused_without_showing_the_key(
    sentinel: str,
    provider_env: dict[str, str],
    leak_text: Callable[[BaseException], str],
) -> None:
    with pytest.raises(ProviderError) as info:
        load_config({**provider_env, "B2P_LLM_API_KEY": sentinel + "\nX-Evil: 1"})
    assert "B2P_LLM_API_KEY" in str(info.value)
    assert sentinel not in leak_text(info.value)


def test_a_key_holding_a_curly_quote_is_refused_without_showing_the_key(
    sentinel: str,
    provider_env: dict[str, str],
    leak_text: Callable[[BaseException], str],
) -> None:
    with pytest.raises(ProviderError) as info:
        load_config({**provider_env, "B2P_LLM_API_KEY": "“" + sentinel + "”"})
    assert sentinel not in leak_text(info.value)


def test_a_key_that_cannot_be_sent_raises_provider_error_without_the_key(
    servers: list[HTTPServer],
    sentinel: str,
    chat_request: ChatRequest,
    make_config: Callable[..., ProviderConfig],
    leak_text: Callable[[BaseException], str],
) -> None:
    seen = serve(servers, 200, chat_body('{"rules": []}'))
    with pytest.raises(ProviderError) as info:
        openai_provider(make_config(str(seen["base"]), sentinel + "”"))(chat_request)
    assert sentinel not in leak_text(info.value)


def test_an_endpoint_that_does_not_speak_http_raises_provider_error(
    sentinel: str,
    chat_request: ChatRequest,
    make_config: Callable[..., ProviderConfig],
    leak_text: Callable[[BaseException], str],
) -> None:
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)

    def garbage() -> None:
        conn, _ = listener.accept()
        conn.recv(65536)
        conn.sendall(b"this is not http\r\n\r\n")
        conn.close()

    threading.Thread(target=garbage, daemon=True).start()
    port = listener.getsockname()[1]
    try:
        with pytest.raises(ProviderError) as info:
            openai_provider(make_config(f"http://127.0.0.1:{port}/v1"), timeout_s=2)(
                chat_request
            )
    finally:
        listener.close()
    assert "127.0.0.1" in str(info.value)
    assert sentinel not in leak_text(info.value)


def test_a_base_url_with_a_port_out_of_range_is_refused(
    provider_env: dict[str, str],
) -> None:
    with pytest.raises(ProviderError):
        load_config(
            {**provider_env, "B2P_LLM_BASE_URL": "https://llm.example.edu:99999/v1"}
        )


def test_a_deeply_nested_answer_raises_answer_error() -> None:
    with pytest.raises(AnswerError):
        parse_content(NESTED)


def test_a_deeply_nested_response_body_raises_provider_error(
    servers: list[HTTPServer],
    chat_request: ChatRequest,
    make_config: Callable[..., ProviderConfig],
) -> None:
    seen = serve(servers, 200, NESTED.encode())
    with pytest.raises(ProviderError):
        openai_provider(make_config(str(seen["base"])))(chat_request)


def test_a_response_over_the_size_limit_raises_provider_error(
    servers: list[HTTPServer],
    monkeypatch: pytest.MonkeyPatch,
    chat_request: ChatRequest,
    make_config: Callable[..., ProviderConfig],
) -> None:
    monkeypatch.setattr(provider, "MAX_RESPONSE_BYTES", 100)
    seen = serve(servers, 200, chat_body("x" * 200))
    with pytest.raises(ProviderError) as info:
        openai_provider(make_config(str(seen["base"])))(chat_request)
    assert "limit" in str(info.value)


def test_an_export_prefix_in_the_env_file_is_not_part_of_the_name(
    tmp_path: Path,
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("export A=1\n")
    assert read_env_file(env_file) == {"A": "1"}


def test_a_recording_is_not_written_for_a_request_key_that_is_not_a_sha256(
    tmp_path: Path, chat_request: ChatRequest
) -> None:
    out = tmp_path / "out"
    bad = chat_request.model_copy(update={"key": "../escaped"})
    with pytest.raises(ProviderError):
        recording_provider(lambda req: {"rules": []}, out, produced_by="test")(bad)
    assert not (tmp_path / "escaped.json").exists()


def save(folder: Path, req: ChatRequest, text: str) -> Path:
    path = folder / f"{req.key}.json"
    path.write_text(text)
    return path


def test_a_deeply_nested_recording_file_is_refused(
    tmp_path: Path, chat_request: ChatRequest
) -> None:
    req = chat_request
    save(tmp_path, req, NESTED)
    with pytest.raises(ProviderError):
        fake_provider(tmp_path)(req)


def test_a_recording_file_over_the_size_limit_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, chat_request: ChatRequest
) -> None:
    monkeypatch.setattr(provider, "MAX_RESPONSE_BYTES", 10)
    req = chat_request
    save(tmp_path, req, json.dumps({"request_sha256": req.key, "padding": "x" * 100}))
    with pytest.raises(ProviderError) as info:
        fake_provider(tmp_path)(req)
    assert "limit" in str(info.value)


def test_a_recording_that_is_a_symlink_is_refused(
    tmp_path: Path, chat_request: ChatRequest
) -> None:
    req = chat_request
    real = tmp_path / "elsewhere.json"
    real.write_text("{}")
    (tmp_path / f"{req.key}.json").symlink_to(real)
    with pytest.raises(ProviderError) as info:
        fake_provider(tmp_path)(req)
    assert "link" in str(info.value)


@pytest.mark.parametrize("content", [None, 7, ["text"]])
def test_a_reply_without_text_content_raises_answer_error_so_the_job_goes_on(
    servers: list[HTTPServer],
    content: object,
    chat_request: ChatRequest,
    make_config: Callable[..., ProviderConfig],
) -> None:
    body = json.dumps({"choices": [{"message": {"content": content}}]}).encode()
    seen = serve(servers, 200, body)
    with pytest.raises(AnswerError, match="no text content"):
        openai_provider(make_config(str(seen["base"])))(chat_request)


def test_a_reply_without_choices_still_raises_provider_error(
    servers: list[HTTPServer],
    chat_request: ChatRequest,
    make_config: Callable[..., ProviderConfig],
) -> None:
    seen = serve(servers, 200, b'{"error": "x"}')
    with pytest.raises(ProviderError, match="unexpected response shape"):
        openai_provider(make_config(str(seen["base"])))(chat_request)


def test_an_answer_that_echoes_the_key_raises_answer_error_without_the_key(
    servers: list[HTTPServer],
    make_config: Callable[..., ProviderConfig],
    chat_request: ChatRequest,
    sentinel: str,
) -> None:
    seen = serve(
        servers, 200, chat_body('{"rules": [], "note": "Bearer ' + sentinel + '"}')
    )
    ask = openai_provider(make_config(seen["base"]))
    with pytest.raises(AnswerError) as caught:
        ask(chat_request)
    assert sentinel not in str(caught.value)


def test_a_recording_folder_is_not_created_when_no_call_succeeds(
    tmp_path: Path, chat_request: ChatRequest
) -> None:
    def broken(request: ChatRequest) -> dict[str, object]:
        raise ProviderError("provider at example timed out")

    out = tmp_path / "rec"
    with pytest.raises(ProviderError):
        recording_provider(broken, out, produced_by="test")(chat_request)
    assert not out.exists()


def test_an_answer_that_echoes_a_key_holding_a_quote_raises_answer_error(
    servers: list[HTTPServer],
    make_config: Callable[..., ProviderConfig],
    chat_request: ChatRequest,
) -> None:
    key = 'test-key-with-"quote"-and-\\backslash'
    content = json.dumps({"rules": [], "note": key})  # the key arrives escaped
    seen = serve(servers, 200, chat_body(content))
    with pytest.raises(AnswerError, match="echoes the credential"):
        openai_provider(make_config(seen["base"], key=key))(chat_request)
