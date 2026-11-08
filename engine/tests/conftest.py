# This file holds the pytest fixtures the provider tests share: a sentinel key, the
# provider environment, one chat request, a config maker, local stub servers and
# a dead port. Session 07 made it so four provider test files stop repeating them.
# The NaviGator-only change (2026-10-13) added the loopback route: the provider only
# accepts https://api.ai.it.ufl.edu, so tests reach their local stub through a handler.
# The autouse no_shell_proxy fixture clears proxy variables, so a machine behind a
# proxy runs the stub calls the same way CI does.
import functools
import http.client
import socket
import traceback
import urllib.parse
import urllib.request
from collections import Counter
from collections.abc import Callable, Iterator
from http.server import HTTPServer
from pathlib import Path
from typing import Any

import pytest
from b2p import cli
from b2p.compiler.provider import (
    NAVIGATOR_HOST,
    Ask,
    ChatRequest,
    ProviderConfig,
    Target,
    navigator_provider,
    recording_key,
)
from pydantic import SecretStr

SENTINEL = "sk-test-SENTINEL-0000"
NAVIGATOR_URL = "https://api.ai.it.ufl.edu/v1"
# Session V09 (key v2): the target the stub tests key their requests for.
TEST_TARGET = Target(
    host=NAVIGATOR_HOST, model="test-model", sampling={"temperature": 0}
)


class Loopback(urllib.request.HTTPSHandler):
    """Send the provider's NaviGator https call to a plain http stub on this machine;
    the url the provider checks stays https://api.ai.it.ufl.edu (tests only)."""

    def __init__(self, port: int) -> None:
        super().__init__()
        self.port = port

    def https_open(self, req: urllib.request.Request) -> http.client.HTTPResponse:
        def connect(host: str, **options: Any) -> http.client.HTTPConnection:
            return http.client.HTTPConnection(
                "127.0.0.1", self.port, timeout=options.get("timeout")
            )

        return self.do_open(connect, req)  # type: ignore[arg-type]


def port_of(stub_url: str) -> int:
    port = urllib.parse.urlsplit(stub_url).port
    assert port is not None
    return port


PROXY_VARS = (
    "https_proxy",
    "HTTPS_PROXY",
    "http_proxy",
    "HTTP_PROXY",
    "all_proxy",
    "ALL_PROXY",
)


@pytest.fixture(autouse=True)
def no_shell_proxy(monkeypatch: pytest.MonkeyPatch) -> None:
    """Drop proxy settings inherited from the shell; urllib would otherwise tunnel a
    stub call through a CONNECT request. A test that wants a proxy sets its own."""
    for name in PROXY_VARS:
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def sentinel() -> str:
    """A fake key, so a leak is easy to find by text search."""
    return SENTINEL


@pytest.fixture
def provider_env() -> dict[str, str]:
    return {
        "B2P_LLM_BASE_URL": NAVIGATOR_URL,
        "B2P_LLM_API_KEY": SENTINEL,
        "B2P_LLM_MODEL": "test-model",
    }


@pytest.fixture
def chat_request() -> ChatRequest:
    return ChatRequest(
        key=recording_key(
            TEST_TARGET,
            "extract-v2",
            "Section 1(2)",
            "Text.",
            "system text",
            "user text",
            "null",
        ),
        prompt_version="extract-v2",
        system="system text",
        user="user text",
        clause_id="Section 1(2)",
        clause_sha256="0" * 64,
        host=TEST_TARGET.host,
        model=TEST_TARGET.model,
        sampling=dict(TEST_TARGET.sampling),
    )


@pytest.fixture
def make_config() -> Callable[..., ProviderConfig]:
    def make(base_url: str, key: str = SENTINEL) -> ProviderConfig:
        return ProviderConfig(
            base_url=base_url, model="test-model", api_key=SecretStr(key)
        )

    return make


@pytest.fixture
def navigator(make_config: Callable[..., ProviderConfig]) -> Callable[..., Ask]:
    """Build the NaviGator ask routed to the stub at stub_url (any loopback url)."""

    def make(
        stub_url: str,
        key: str = SENTINEL,
        *,
        timeout_s: float = 60.0,
        modes: Counter[str] | None = None,
    ) -> Ask:
        return navigator_provider(
            make_config(NAVIGATOR_URL, key),
            timeout_s=timeout_s,
            handlers=[Loopback(port_of(stub_url))],
            modes=modes,
        )

    return make


@pytest.fixture
def route_cli(monkeypatch: pytest.MonkeyPatch) -> Callable[[str], None]:
    """Make b2p compile --provider navigator reach the stub at stub_url; the env
    base url is the NaviGator url, as the provider requires."""

    def route(stub_url: str) -> None:
        monkeypatch.setenv("B2P_LLM_BASE_URL", NAVIGATOR_URL)
        routed = functools.partial(
            navigator_provider, handlers=[Loopback(port_of(stub_url))]
        )
        monkeypatch.setattr(cli, "navigator_provider", routed)

    return route


@pytest.fixture
def servers() -> Iterator[list[HTTPServer]]:
    """Collect stub servers a test starts and shut them all down after it."""
    started: list[HTTPServer] = []
    yield started
    for server in started:
        server.shutdown()
        server.server_close()


@pytest.fixture
def dead_port() -> int:
    """A loopback port with nothing listening on it."""
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port: int = sock.getsockname()[1]
    sock.close()
    return port


@pytest.fixture
def leak_text() -> Callable[[BaseException], str]:
    """Return every text an error shows: message, repr and traceback."""

    def text(error: BaseException) -> str:
        return str(error) + repr(error) + "".join(traceback.format_exception(error))

    return text


@pytest.fixture
def engine_locals_text() -> Callable[[BaseException], str]:
    """Return the traceback with locals for the engine frames only; the test frame
    is left out because it holds the key on purpose."""

    def text(error: BaseException) -> str:
        assert error.__traceback__ is not None
        frames = traceback.TracebackException(
            type(error), error, error.__traceback__.tb_next, capture_locals=True
        )
        return "".join(frames.format())

    return text


@pytest.fixture
def class_baseline_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Path]:
    """Point runs at the per-class test baseline (Session V12): the synthetic sample
    lies in no listed jurisdiction's verified values for coverage, so engine-flow
    tests that need feasible options read fixed class values instead."""
    from b2p import pipeline
    from class_baseline import FIXTURE

    monkeypatch.setattr(pipeline, "BASELINE", FIXTURE)
    yield FIXTURE


@pytest.fixture(scope="module")
def class_baseline_module(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    """class_baseline_file for a whole module (its runs are module fixtures)."""
    from b2p import pipeline
    from class_baseline import FIXTURE

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(pipeline, "BASELINE", FIXTURE)
        yield FIXTURE
