# These tests check the engine fixes of five gate security notes (2026-11-14): one exact
# spelling of a model base url, a local endpoint whose peer must be loopback, a minimum
# model key length, and the real host label on a recording. Session V05d made them.
import json
import socket
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from b2p import cli, public, transport
from b2p.compiler import provider, user_provider
from b2p.compiler.provider import (
    LOCAL_MODE_ENV,
    MIN_KEY_CHARS,
    ChatRequest,
    ProviderConfig,
    ProviderError,
    chat_provider,
    check_base_url,
    llm_hosts,
    load_config,
)
from pydantic import SecretStr
from test_cli_compile import compile_args, quoting_answer, run

KEY_ENV = "B2P_USER_LLM_KEY"


@pytest.fixture(autouse=True)
def not_local(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(LOCAL_MODE_ENV, raising=False)


# --- (a) one exact spelling of the base url -------------------------------------


@pytest.mark.parametrize(
    "url",
    [
        "https://api.anthropic.com:0443/v1",
        "https://api.anthropic.com:00443/v1",
        "https://api.openai.com:0443/v1",
        "HTTPS://api.anthropic.com/v1",
        "Https://api.anthropic.com/v1",
        "hTTps://api.ai.it.ufl.edu/v1",
        "https://api.anthropic.com:/v1",
    ],
)
def test_a_base_url_spelled_another_way_is_refused(url: str) -> None:
    with pytest.raises(ProviderError, match="llm_hosts.yaml"):
        check_base_url(url)


@pytest.mark.parametrize(
    "url", ["https://api.anthropic.com/v1", "https://api.anthropic.com:443/v1"]
)
def test_the_plain_spelling_and_port_443_still_pass(url: str) -> None:
    assert check_base_url(url).host == "api.anthropic.com"


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1:08080/v1",
        "http://localhost:011434/v1",
        "HTTP://127.0.0.1:8080/v1",
        "Http://localhost:8080/v1",
        "HTTPS://127.0.0.1/v1",
        "http://127.0.0.1:/v1",
    ],
)
def test_a_loopback_url_spelled_another_way_is_refused_in_local_mode(
    monkeypatch: pytest.MonkeyPatch, url: str
) -> None:
    monkeypatch.setenv(LOCAL_MODE_ENV, "1")
    with pytest.raises(ProviderError):
        check_base_url(url)


@pytest.mark.parametrize(
    "url",
    ["http://127.0.0.1:8080/v1", "https://localhost:11434/v1", "http://localhost/v1"],
)
def test_a_plain_loopback_url_still_passes_in_local_mode(
    monkeypatch: pytest.MonkeyPatch, url: str
) -> None:
    monkeypatch.setenv(LOCAL_MODE_ENV, "1")
    assert check_base_url(url).local is True


# --- (b) a local endpoint must reach loopback -----------------------------------


class _Sock:
    def __init__(self, peer: tuple[Any, ...]) -> None:
        self.peer, self.closed = peer, False

    def getpeername(self) -> tuple[Any, ...]:
        return self.peer

    def close(self) -> None:
        self.closed = True


@pytest.mark.parametrize("peer", [("8.8.8.8", 443), ("2606:4700::1111", 443, 0, 0)])
def test_a_public_peer_is_refused_and_closed_when_local_is_on(
    peer: tuple[Any, ...],
) -> None:
    sock = _Sock(peer)
    with pytest.raises(ValueError, match="refusing"):
        transport.vet_peer(sock, "http://localhost:8080/v1", True)
    assert sock.closed


def test_a_loopback_peer_passes_when_local_is_on() -> None:
    for peer in [("127.0.0.1", 8080), ("::1", 8080, 0, 0)]:
        sock = _Sock(peer)
        transport.vet_peer(sock, "http://localhost:8080/v1", True)
        assert not sock.closed


def test_the_remote_path_still_allows_public_and_refuses_loopback() -> None:
    public_sock = _Sock(("8.8.8.8", 443))
    transport.vet_peer(public_sock, "https://api.openai.com/v1", False)
    assert not public_sock.closed
    loop = _Sock(("127.0.0.1", 443))
    with pytest.raises(ValueError):
        transport.vet_peer(loop, "https://api.openai.com/v1", False)
    assert loop.closed


def test_check_url_in_local_mode_refuses_a_public_ip_literal() -> None:
    with pytest.raises(ValueError, match="refusing"):
        transport.check_url("https://8.8.8.8/x", allow_local_http=True)
    transport.check_url("https://8.8.8.8/x", allow_local_http=False)
    transport.check_url("http://127.0.0.1:8080/x", allow_local_http=True)


@pytest.fixture
def resolve_to(monkeypatch: pytest.MonkeyPatch) -> Callable[[str], list[_Sock]]:
    """Each lookup answers ip; each connect returns a stand-in socket (no packet)."""

    def setup(ip: str) -> list[_Sock]:
        made: list[_Sock] = []

        def gai(host: Any, port: Any, *args: Any, **kwargs: Any) -> Any:
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port))]

        def connect(address: Any, timeout: Any = None, source: Any = None) -> Any:
            made.append(_Sock(address))
            return made[-1]

        monkeypatch.setattr(socket, "getaddrinfo", gai)
        monkeypatch.setattr(socket, "create_connection", connect)
        return made

    return setup


def test_a_guard_for_a_local_endpoint_refuses_localhost_that_resolves_public(
    resolve_to: Callable[[str], list[_Sock]],
) -> None:
    made = resolve_to("8.8.8.8")
    guard = transport.Guard("http://localhost:8080/v1", None, 1 << 20, True)
    with pytest.raises(ValueError, match="refusing"):
        guard.connect(("localhost", 8080), 1.0)
    assert made and made[0].closed


def test_a_local_model_whose_localhost_resolves_public_gets_no_request(
    monkeypatch: pytest.MonkeyPatch,
    resolve_to: Callable[[str], list[_Sock]],
    chat_request: ChatRequest,
) -> None:
    monkeypatch.setenv(LOCAL_MODE_ENV, "1")
    made = resolve_to("8.8.8.8")
    config = ProviderConfig(
        base_url="http://localhost:8080/v1", model="m", api_key=SecretStr("")
    )
    ask = chat_provider(config)
    with pytest.raises(ProviderError):
        ask(chat_request.model_copy(update={"host": "localhost", "model": "m"}))
    assert made and all(s.closed for s in made)


# --- (c) minimum key length ------------------------------------------------------


def test_the_minimum_key_length_is_16_and_exported_for_the_api() -> None:
    assert MIN_KEY_CHARS == 16
    assert public.MIN_KEY_CHARS == MIN_KEY_CHARS


@pytest.fixture
def clean(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    for name in (KEY_ENV, LOCAL_MODE_ENV, "B2P_LLM_BASE_URL", "B2P_LLM_API_KEY"):
        monkeypatch.delenv(name, raising=False)


@pytest.mark.parametrize("length", [1, 3, 15])
def test_a_cli_user_key_shorter_than_16_is_refused_without_echo(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    clean: None,
    length: int,
) -> None:
    key = "Qz" * 8
    key = key[:length]
    monkeypatch.setenv(KEY_ENV, key)
    built: list[object] = []
    monkeypatch.setattr(user_provider, "chat_provider", lambda *a, **k: built.append(a))
    a = compile_args(tmp_path, "--provider", "anthropic", "--model", "m")
    code, out, err = run(a, capsys)
    assert code != 0 and not built
    assert "16 characters" in err
    assert key not in out + err.replace("16 characters", "")


def test_read_key_refuses_a_short_key_and_returns_a_16_char_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(KEY_ENV, "x" * 15)
    with pytest.raises(ProviderError, match="16 characters") as info:
        user_provider.read_key(False)
    assert "x" * 15 not in str(info.value)
    monkeypatch.setenv(KEY_ENV, "y" * 16)
    assert user_provider.read_key(False) == "y" * 16
    monkeypatch.setenv(KEY_ENV, "")
    assert user_provider.read_key(False) == ""


def test_an_env_model_key_shorter_than_16_is_refused_without_echo() -> None:
    env = {
        "B2P_LLM_BASE_URL": "https://api.ai.it.ufl.edu/v1",
        "B2P_LLM_MODEL": "m",
        "B2P_LLM_API_KEY": "k" * 15,
    }
    with pytest.raises(ProviderError, match="16 characters") as info:
        load_config(env=env)
    assert "k" * 15 not in str(info.value)
    env["B2P_LLM_API_KEY"] = "long-enough-key-16"[:16]
    assert load_config(env=env).api_key.get_secret_value() == "long-enough-key-"


# --- (e) the recording label names the real host --------------------------------


def test_a_navigator_record_for_another_allowlisted_host_names_that_host(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    clean: None,
    sentinel: str,
) -> None:
    monkeypatch.setenv("B2P_LLM_BASE_URL", "https://api.openai.com/v1")
    monkeypatch.setenv("B2P_LLM_API_KEY", sentinel)
    monkeypatch.setenv("B2P_LLM_MODEL", "gpt-test")

    def fake_navigator(config: ProviderConfig, **_: object) -> provider.Ask:
        def ask(request: ChatRequest) -> dict[str, object]:
            return quoting_answer(request.user.rpartition("Clause text:\n")[2])

        return ask

    monkeypatch.setattr(cli, "navigator_provider", fake_navigator)
    rec = tmp_path / "rec"
    a = compile_args(tmp_path, "--provider", "navigator", "--record", str(rec))
    code, out, err = run(a, capsys)
    assert code == 0, err
    labels = {
        json.loads(p.read_text("utf-8"))["produced_by"] for p in rec.glob("*.json")
    }
    want = f"{llm_hosts()['api.openai.com'].label} gpt-test (api.openai.com)"
    assert labels and all(x.startswith(want) for x in labels)
    assert not any("NaviGator" in x for x in labels)
    assert all(sentinel not in p.read_text("utf-8") for p in rec.glob("*.json"))
