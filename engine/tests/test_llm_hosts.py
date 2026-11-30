# These tests check the A1-2 host allowlist of the model call: check_base_url reads
# llm_hosts.yaml (exact hostnames, https, port 443), a loopback model needs
# B2P_LOCAL_MODE=1, and no redirect, private address or DNS rebinding reaches a host.
# Session V05c made them; every key is a fake sentinel, never a real one.
import ipaddress
import socket
from collections.abc import Callable
from http.server import HTTPServer
from pathlib import Path
from typing import Any

import pytest
from b2p import transport
from b2p.compiler import provider
from b2p.compiler.provider import (
    LLM_HOSTS_FILE,
    LOCAL_MODE_ENV,
    ChatRequest,
    LlmHost,
    ProviderConfig,
    ProviderError,
    chat_provider,
    check_base_url,
    llm_hosts,
    load_llm_hosts,
)
from b2p.rules import read_yaml
from pydantic import SecretStr, ValidationError
from test_compiler_provider_hostile import chat_body, serve

from conftest import SENTINEL, Loopback, port_of

# Team lead 2026-11-29: seven OpenAI-compatible hosts added, each with its path.
PATHS = {
    "api.ai.it.ufl.edu": "/v1",
    "api.anthropic.com": "/v1",
    "api.openai.com": "/v1",
    "api.groq.com": "/openai/v1",
    "openrouter.ai": "/api/v1",
    "generativelanguage.googleapis.com": "/v1beta/openai",
    "api.mistral.ai": "/v1",
    "api.together.ai": "/v1",
    "api.cerebras.ai": "/v1",
    "api.fireworks.ai": "/inference/v1",
}
ALLOWED = tuple(PATHS)
ADAPTERS = {h: "openai_chat" for h in PATHS} | {
    "api.anthropic.com": "anthropic_messages"
}
ANTHROPIC_OK = (
    b'{"type": "message", "content": [{"type": "text", "text": "{\\"rules\\": []}"}],'
    b' "stop_reason": "end_turn"}'
)


@pytest.fixture(autouse=True)
def not_local(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every test starts outside local mode; a test that needs it sets it."""
    monkeypatch.delenv(LOCAL_MODE_ENV, raising=False)


def config(
    base_url: str, key: str = SENTINEL, model: str = "test-model"
) -> ProviderConfig:
    return ProviderConfig(base_url=base_url, model=model, api_key=SecretStr(key))


def keyed_for(request: ChatRequest, host: str) -> ChatRequest:
    """The shared chat request, named for host (Anthropic sends max_tokens only)."""
    sampling: dict[str, int | float] = (
        {"max_tokens": 64} if host == "api.anthropic.com" else {"temperature": 0}
    )
    return request.model_copy(update={"host": host, "sampling": sampling})


# --- the allowlist file -------------------------------------------------------


def test_the_allowlist_file_holds_exactly_the_approved_hosts() -> None:
    hosts = read_yaml(LLM_HOSTS_FILE)["hosts"]
    assert isinstance(hosts, list)
    assert sorted(h["host"] for h in hosts) == sorted(ALLOWED)
    assert {h["host"]: h["adapter"] for h in hosts} == ADAPTERS
    assert all(h["scheme"] == "https" and h["port"] == 443 for h in hosts)
    assert all(str(h["docs"]).startswith("https://") for h in hosts)
    assert sorted(llm_hosts()) == sorted(ALLOWED)
    assert {h.host: h.path for h in llm_hosts().values()} == PATHS
    for h in llm_hosts().values():
        assert h.base_url == f"https://{h.host}{h.path}"
        assert check_base_url(h.base_url).host == h.host


@pytest.mark.parametrize(
    "path", ["v1", "/v1/", "/V1", "/../v1", "/v1?x=1", "/v1 ", "//v1", "/a/../b"]
)
def test_a_bad_path_refuses_the_entry(path: str) -> None:
    entry = {
        "id": "x",
        "label": "X",
        "host": "api.example.com",
        "scheme": "https",
        "port": 443,
        "adapter": "openai_chat",
        "docs": "https://d",
        "path": path,
    }
    with pytest.raises(ValidationError):
        LlmHost.model_validate(entry)


GOOD = "id: x, label: X, docs: 'https://d', "


@pytest.mark.parametrize(
    "entry",
    [
        "host: api.example.com, adapter: openai_chat, scheme: http, port: 443",
        "host: api.example.com, adapter: openai_chat, scheme: https, port: 8443",
        "host: API.example.com, adapter: openai_chat, scheme: https, port: 443",
        "host: 'api.example.com.', adapter: openai_chat, scheme: https, port: 443",
        "host: 10.0.0.1, adapter: openai_chat, scheme: https, port: 443",
        "host: localhost, adapter: openai_chat, scheme: https, port: 443",
        "host: '*.example.com', adapter: openai_chat, scheme: https, port: 443",
        "host: api.example.com, adapter: telnet, scheme: https, port: 443",
        "host: api.example.com, adapter: openai_chat, scheme: https, port: 443, x: 1",
    ],
)
def test_a_hosts_file_entry_that_is_not_an_exact_https_443_name_is_refused(
    tmp_path: Path, entry: str
) -> None:
    path = tmp_path / "llm_hosts.yaml"
    path.write_text("hosts:\n  - {" + GOOD + entry + "}\n", encoding="utf-8")
    with pytest.raises(ProviderError, match="llm_hosts.yaml"):
        load_llm_hosts(path)


def test_a_host_listed_twice_is_refused(tmp_path: Path) -> None:
    one = (
        "  - {" + GOOD + "host: api.example.com, adapter: openai_chat, "
        "scheme: https, port: 443}\n"
    )
    path = tmp_path / "llm_hosts.yaml"
    path.write_text("hosts:\n" + one + one, encoding="utf-8")
    with pytest.raises(ProviderError, match="twice"):
        load_llm_hosts(path)


# --- check_base_url -----------------------------------------------------------


@pytest.mark.parametrize("host", ALLOWED)
def test_each_allowlisted_host_is_allowed_on_https_port_443(host: str) -> None:
    for url in (f"https://{host}/v1", f"https://{host}:443/v1"):
        endpoint = check_base_url(url)
        assert endpoint.host == host
        assert endpoint.adapter == ADAPTERS[host]
        assert endpoint.local is False


@pytest.mark.parametrize(
    "url",
    [
        "https://api.example.com/v1",
        "https://api.openai.com.evil.com/v1",
        "https://evil.api.openai.com/v1",
        "https://anthropic.com/v1",
        "https://api.anthropic.com./v1",
        "https://API.OPENAI.COM/v1",
        "https://api.ai.it.ufl.edu.evil.com/v1",
        "https://ai.it.ufl.edu/v1",
        "https://10.0.0.1/v1",
        "https://172.16.0.1/v1",
        "https://192.168.1.1/v1",
        "https://169.254.169.254/v1",
        "https://[fc00::1]/v1",
        "https://[::1]/v1",
    ],
)
def test_a_host_not_on_the_allowlist_is_refused(url: str) -> None:
    with pytest.raises(ProviderError, match="llm_hosts.yaml"):
        check_base_url(url)


@pytest.mark.parametrize(
    "url",
    [
        "http://api.openai.com/v1",
        "http://api.anthropic.com/v1",
        "http://api.ai.it.ufl.edu/v1",
        "https://api.openai.com:8443/v1",
        "https://api.anthropic.com:80/v1",
        "https://api.ai.it.ufl.edu:444/v1",
        "ftp://api.openai.com/v1",
    ],
)
def test_plain_http_or_a_port_other_than_443_is_refused(url: str) -> None:
    with pytest.raises(ProviderError, match="llm_hosts.yaml"):
        check_base_url(url)


@pytest.mark.parametrize(
    "url",
    [
        "https://user@api.openai.com/v1",
        "https://api.openai.com/v1?x=1",
        "https://api.openai.com/v1#f",
        "https://api.openai.com/v1 ",
        "https://api.openai.com:99999/v1",
    ],
)
def test_a_user_name_query_fragment_space_or_bad_port_is_refused(url: str) -> None:
    with pytest.raises(ProviderError):
        check_base_url(url)


# --- local mode ---------------------------------------------------------------

LOOPBACK = [
    "http://127.0.0.1:8080/v1",
    "http://localhost:11434/v1",
    "https://127.0.0.1/v1",
]


@pytest.mark.parametrize("url", LOOPBACK)
def test_a_loopback_model_is_refused_without_local_mode(url: str) -> None:
    with pytest.raises(ProviderError, match=LOCAL_MODE_ENV):
        check_base_url(url)


@pytest.mark.parametrize("url", LOOPBACK)
def test_a_loopback_model_is_allowed_in_local_mode(
    monkeypatch: pytest.MonkeyPatch, url: str
) -> None:
    monkeypatch.setenv(LOCAL_MODE_ENV, "1")
    endpoint = check_base_url(url)
    assert endpoint.local is True
    assert endpoint.adapter == "openai_chat"


@pytest.mark.parametrize(
    "url",
    [
        "http://[::1]:8080/v1",
        "http://127.0.0.2:8080/v1",
        "http://0.0.0.0:8080/v1",
        "http://localhost.evil.com/v1",
        "http://10.0.0.1:8080/v1",
        "http://api.openai.com/v1",
        "https://api.openai.com:8443/v1",
    ],
)
def test_local_mode_allows_no_other_host_and_no_other_plain_http(
    monkeypatch: pytest.MonkeyPatch, url: str
) -> None:
    monkeypatch.setenv(LOCAL_MODE_ENV, "1")
    with pytest.raises(ProviderError):
        check_base_url(url)


@pytest.mark.parametrize("value", ["0", "", "true", "yes", " 1"])
def test_local_mode_is_on_only_for_the_value_1(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv(LOCAL_MODE_ENV, value)
    with pytest.raises(ProviderError, match=LOCAL_MODE_ENV):
        check_base_url("http://127.0.0.1:8080/v1")


def test_a_loopback_ask_is_refused_when_built_outside_local_mode() -> None:
    with pytest.raises(ProviderError, match=LOCAL_MODE_ENV):
        chat_provider(config("http://127.0.0.1:8080/v1", key=""))


def test_a_remote_host_needs_a_key() -> None:
    with pytest.raises(ProviderError, match="key"):
        chat_provider(config("https://api.openai.com/v1", key=""))


def test_an_ask_for_a_host_off_the_list_is_refused_before_any_request() -> None:
    with pytest.raises(ProviderError, match="llm_hosts.yaml"):
        chat_provider(config("https://api.example.com/v1"))


# --- redirects and the one guarded fetch ----------------------------------------


@pytest.mark.parametrize(
    ("host", "body"),
    [
        ("api.openai.com", chat_body('{"rules": []}')),
        ("api.anthropic.com", ANTHROPIC_OK),
    ],
)
def test_a_redirect_from_any_allowlisted_host_is_refused_and_the_target_gets_no_key(
    servers: list[HTTPServer],
    chat_request: ChatRequest,
    host: str,
    body: bytes,
    leak_text: Callable[[BaseException], str],
) -> None:
    target = serve(servers, 200, body)
    first = serve(servers, 307, b"", Location=f"{target['base']}/steal")
    ask = chat_provider(
        config(f"https://{host}/v1"), handlers=[Loopback(port_of(str(first["base"])))]
    )
    with pytest.raises(ProviderError) as info:
        ask(keyed_for(chat_request, host))
    assert "redirects are refused" in str(info.value)
    assert "auth" not in target
    assert SENTINEL not in leak_text(info.value)


def test_every_adapter_posts_through_open_url_with_a_guard_and_no_redirects(
    monkeypatch: pytest.MonkeyPatch,
    servers: list[HTTPServer],
    chat_request: ChatRequest,
) -> None:
    calls: list[dict[str, Any]] = []
    real = transport.open_url

    def spy(*args: Any, **kwargs: Any) -> Any:
        url, headers, _allow_local, _timeout, guard = args
        calls.append({"url": url, "headers": dict(headers), "guard": guard, **kwargs})
        return real(*args, **kwargs)

    monkeypatch.setattr(provider, "open_url", spy)
    for host, body in (
        ("api.openai.com", chat_body('{"rules": []}')),
        ("api.anthropic.com", ANTHROPIC_OK),
    ):
        seen = serve(servers, 200, body)
        ask = chat_provider(
            config(f"https://{host}/v1"),
            handlers=[Loopback(port_of(str(seen["base"])))],
        )
        assert ask(keyed_for(chat_request, host)) == {"rules": []}
    assert [call["url"] for call in calls] == [
        "https://api.openai.com/v1/chat/completions",
        "https://api.anthropic.com/v1/messages",
    ]
    for call in calls:
        assert isinstance(call["guard"], transport.Guard)
        assert call["follow_redirects"] is False
        assert SENTINEL not in repr(call["headers"])
        assert SENTINEL in "".join(call["first_hop_headers"].values())


# --- private addresses and DNS rebinding --------------------------------------


class FakeSock:
    """A connected socket stand-in whose peer is the address it was connected to."""

    def __init__(self, peer: tuple[Any, ...]) -> None:
        self.peer, self.closed = peer, False

    def getpeername(self) -> tuple[Any, ...]:
        return self.peer

    def close(self) -> None:
        self.closed = True


Resolver = Callable[..., dict[str, list[Any]]]


@pytest.fixture
def resolve_to(monkeypatch: pytest.MonkeyPatch) -> Resolver:
    """Make each lookup return the next given address (the last repeats) and each
    connect a FakeSock, so no packet leaves the machine."""

    def setup(*answers: str) -> dict[str, list[Any]]:
        calls: dict[str, list[Any]] = {"gai": [], "connect": []}
        queue = list(answers)

        def gai(host: Any, port: Any, *args: Any, **kwargs: Any) -> Any:
            calls["gai"].append(host)
            ip = queue.pop(0) if len(queue) > 1 else queue[0]
            if ":" in ip:
                return [(socket.AF_INET6, socket.SOCK_STREAM, 6, "", (ip, port, 0, 0))]
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port))]

        def connect(address: Any, timeout: Any = None, source: Any = None) -> Any:
            sock = FakeSock(address)
            calls["connect"].append(sock)
            return sock

        monkeypatch.setattr(socket, "getaddrinfo", gai)
        monkeypatch.setattr(socket, "create_connection", connect)
        return calls

    return setup


PRIVATE = [
    "10.1.2.3",
    "172.16.0.1",
    "172.31.255.254",
    "192.168.1.1",
    "169.254.169.254",
    "127.0.0.1",
    "::1",
    "fc00::1",
    "fd12:3456::1",
]


@pytest.mark.parametrize("ip", PRIVATE)
@pytest.mark.parametrize("host", ALLOWED)
def test_an_allowlisted_name_that_resolves_to_a_private_address_is_refused(
    resolve_to: Resolver,
    chat_request: ChatRequest,
    ip: str,
    host: str,
    leak_text: Callable[[BaseException], str],
) -> None:
    calls = resolve_to(ip)
    ask = chat_provider(config(f"https://{host}/v1"))
    with pytest.raises(ProviderError) as info:
        ask(keyed_for(chat_request, host))
    (sock,) = calls["connect"]
    assert sock.peer[0] == ip
    assert sock.closed
    assert SENTINEL not in leak_text(info.value)


def test_dns_rebinding_is_refused_because_the_connected_address_is_the_one_checked(
    resolve_to: Resolver, chat_request: ChatRequest
) -> None:
    calls = resolve_to("8.8.8.8", "10.0.0.7")  # first answer public, then private
    # A check-then-connect guard would see this public answer first...
    first = socket.getaddrinfo("api.openai.com", 443)
    assert ipaddress.ip_address(first[0][4][0]).is_global
    # ...and then connect on a second lookup. The guard vets the socket it connected.
    ask = chat_provider(config("https://api.openai.com/v1"))
    with pytest.raises(ProviderError):
        ask(keyed_for(chat_request, "api.openai.com"))
    (sock,) = calls["connect"]
    assert sock.peer == ("10.0.0.7", 443)
    assert sock.closed


def test_one_guarded_connect_resolves_once_and_vets_the_address_it_connected_to(
    resolve_to: Resolver,
) -> None:
    calls = resolve_to("8.8.8.8", "10.0.0.7")
    guard = transport.Guard("https://api.openai.com/v1", None, 1 << 20)
    sock: Any = guard.connect(("api.openai.com", 443), 1.0)
    assert sock.peer == ("8.8.8.8", 443)
    assert calls["gai"] == ["api.openai.com"]
    with pytest.raises(ValueError, match="not a public address"):
        guard.connect(("api.openai.com", 443), 1.0)
    assert calls["connect"][1].closed
