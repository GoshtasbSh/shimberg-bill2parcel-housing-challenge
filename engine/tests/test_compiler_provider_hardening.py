# These tests check the provider fixes made after the second round of WP3 checks.
# Session 07 made them; they cover proxies, slow endpoints, exception context,
# env files, base url parts, recording fields and bad answers, all on local stubs.
import json
import socket
import threading
import time
import traceback
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest
from b2p.compiler.provider import (
    AnswerError,
    ChatRequest,
    ProviderConfig,
    ProviderError,
    check_base_url,
    fake_provider,
    load_config,
    openai_provider,
    parse_content,
    read_env_file,
    recording_key,
    recording_provider,
)
from pydantic import SecretStr

SENTINEL = "sk-test-SENTINEL-0000"


def request() -> ChatRequest:
    return ChatRequest(
        key=recording_key("extract-v1", "Section 1(2)", "Text."),
        prompt_version="extract-v1",
        system="system text",
        user="user text",
        clause_id="Section 1(2)",
        clause_sha256="0" * 64,
    )


def config(base_url: str) -> ProviderConfig:
    return ProviderConfig(
        base_url=base_url, model="test-model", api_key=SecretStr(SENTINEL)
    )


@pytest.fixture
def servers() -> Iterator[list[HTTPServer]]:
    started: list[HTTPServer] = []
    yield started
    for server in started:
        server.shutdown()
        server.server_close()


def serve(started: list[HTTPServer], status: int, content: str) -> dict[str, object]:
    seen: dict[str, object] = {"hits": 0}
    body = json.dumps({"choices": [{"message": {"content": content}}]}).encode()

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            seen["hits"] = int(str(seen["hits"])) + 1
            seen["auth"] = self.headers.get("Authorization")
            self.rfile.read(int(self.headers.get("Content-Length", "0")))
            self.send_response(status)
            self.send_header("X-Echo", str(seen["auth"]))
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        do_GET = do_POST

        def log_message(self, format: str, *args: object) -> None:
            return

    server = HTTPServer(("127.0.0.1", 0), Handler)
    started.append(server)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    seen["base"] = f"http://127.0.0.1:{server.server_port}/v1"
    return seen


def test_a_loopback_call_ignores_an_http_proxy_so_the_proxy_never_sees_the_key(
    servers: list[HTTPServer], monkeypatch: pytest.MonkeyPatch
) -> None:
    proxy = serve(servers, 200, '{"rules": []}')
    target = serve(servers, 200, '{"rules": []}')
    proxy_url = str(proxy["base"]).removesuffix("/v1")
    for name in ("http_proxy", "HTTP_PROXY"):
        monkeypatch.setenv(name, proxy_url)
    for name in ("no_proxy", "NO_PROXY"):
        monkeypatch.delenv(name, raising=False)
    openai_provider(config(str(target["base"])))(request())
    assert (proxy["hits"], target["hits"]) == (0, 1)


def drip_server() -> tuple[socket.socket, threading.Event]:
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    stop = threading.Event()

    def drip() -> None:
        conn, _ = listener.accept()
        conn.recv(65536)
        conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 100000\r\n\r\n")
        try:
            while not stop.is_set():
                conn.sendall(b"x")
                time.sleep(0.2)
        except OSError:
            pass
        conn.close()

    threading.Thread(target=drip, daemon=True).start()
    return listener, stop


def test_a_slow_drip_response_raises_provider_error_once_the_total_time_runs_out() -> (
    None
):
    listener, stop = drip_server()
    base = f"http://127.0.0.1:{listener.getsockname()[1]}/v1"
    started = time.monotonic()
    try:
        with pytest.raises(ProviderError) as info:
            openai_provider(config(base), timeout_s=1)(request())
    finally:
        stop.set()
        listener.close()
    assert time.monotonic() - started < 4
    assert "timed out" in str(info.value)


def test_an_http_error_leaves_no_exception_context_that_could_hold_the_key(
    servers: list[HTTPServer],
) -> None:
    seen = serve(servers, 401, "{}")
    with pytest.raises(ProviderError) as info:
        openai_provider(config(str(seen["base"])))(request())
    assert info.value.__context__ is None
    assert info.value.__cause__ is None


def test_an_env_file_that_is_not_utf8_raises_provider_error(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_bytes(b"B2P_LLM_API_KEY=" + SENTINEL.encode() + b"\xff\n")
    with pytest.raises(ProviderError) as info:
        load_config({}, env_file)
    assert SENTINEL not in str(info.value)
    assert info.value.__context__ is None


def test_an_inline_comment_after_an_unquoted_env_value_is_not_part_of_the_value(
    tmp_path: Path,
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("A=sk-x # note\nB='y # kept' # note\n")
    assert read_env_file(env_file) == {"A": "sk-x", "B": "y # kept"}


def test_a_base_url_holding_credentials_is_refused() -> None:
    with pytest.raises(ProviderError) as info:
        check_base_url("https://user:pw@api.example.edu/v1")
    assert "pw" not in str(info.value)


@pytest.mark.parametrize(
    "url", ["https://api.example.edu/v1?x=1", "https://api.example.edu/v1#part"]
)
def test_a_base_url_holding_a_query_or_fragment_is_refused(url: str) -> None:
    with pytest.raises(ProviderError):
        check_base_url(url)


def save(folder: Path, req: ChatRequest, **changes: object) -> None:
    data: dict[str, object] = {
        "key": req.key,
        "prompt_version": req.prompt_version,
        "clause_id": req.clause_id,
        "clause_sha256": req.clause_sha256,
        "produced_by": "test producer",
        "recorded_on": "2026-10-04",
        "answer": {"rules": []},
    }
    data.update(changes)
    kept = {k: v for k, v in data.items() if v is not None}
    (folder / f"{req.key}.json").write_text(json.dumps(kept))


def test_a_recording_without_recorded_on_is_refused(tmp_path: Path) -> None:
    req = request()
    save(tmp_path, req, recorded_on=None)
    with pytest.raises(ProviderError) as info:
        fake_provider(tmp_path)(req)
    assert "recorded_on" in str(info.value)


def test_model_text_that_is_not_json_raises_answer_error() -> None:
    with pytest.raises(AnswerError):
        parse_content("I could not find a rule.")


def test_a_json_answer_holding_a_parse_error_key_is_an_ordinary_answer() -> None:
    answer = parse_content('{"parse_error": "x", "rules": []}')
    assert answer == {"parse_error": "x", "rules": []}


def test_a_recorded_answer_that_is_not_an_object_raises_answer_error(
    tmp_path: Path,
) -> None:
    req = request()
    save(tmp_path, req, answer=[])
    with pytest.raises(AnswerError):
        fake_provider(tmp_path)(req)


def test_a_bad_answer_is_recorded_and_replays_as_the_same_answer_error(
    tmp_path: Path,
) -> None:
    def ask(req: ChatRequest) -> dict[str, object]:
        raise AnswerError("answer is not JSON")

    req = request()
    with pytest.raises(AnswerError):
        recording_provider(ask, tmp_path, produced_by="test")(req)
    with pytest.raises(AnswerError) as info:
        fake_provider(tmp_path)(req)
    assert str(info.value) == "answer is not JSON"


def test_an_uppercase_http_loopback_url_still_ignores_the_http_proxy(
    servers: list[HTTPServer], monkeypatch: pytest.MonkeyPatch
) -> None:
    proxy = serve(servers, 200, '{"rules": []}')
    target = serve(servers, 200, '{"rules": []}')
    monkeypatch.setenv("http_proxy", str(proxy["base"]).removesuffix("/v1"))
    monkeypatch.delenv("no_proxy", raising=False)
    upper = str(target["base"]).replace("http://", "HTTP://")
    openai_provider(config(upper))(request())
    assert (proxy["hits"], target["hits"]) == (0, 1)


@pytest.mark.parametrize(
    "url", [" http://127.0.0.1:8000/v1", "https://a b.example.edu/v1", "https://x\t/"]
)
def test_a_base_url_holding_whitespace_is_refused(url: str) -> None:
    with pytest.raises(ProviderError):
        check_base_url(url)


def test_a_failed_call_traceback_with_locals_never_shows_the_key() -> None:
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    port = listener.getsockname()[1]
    listener.close()
    ask = openai_provider(config(f"http://127.0.0.1:{port}/v1"), timeout_s=2)
    with pytest.raises(ProviderError) as info:
        ask(request())
    frames = traceback.TracebackException.from_exception(
        info.value, capture_locals=True
    )
    assert SENTINEL not in "".join(frames.format())


def test_an_empty_process_variable_does_not_hide_the_env_file_value(
    tmp_path: Path,
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "B2P_LLM_BASE_URL=https://api.example.edu/v1\n"
        f"B2P_LLM_API_KEY={SENTINEL}\nB2P_LLM_MODEL=m\n"
    )
    loaded = load_config({"B2P_LLM_API_KEY": ""}, env_file)
    assert loaded.api_key.get_secret_value() == SENTINEL
