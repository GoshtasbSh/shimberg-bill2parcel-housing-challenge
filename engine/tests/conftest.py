# This file holds the pytest fixtures the provider tests share: a sentinel key, the
# provider environment, one chat request, a config maker, local stub servers and
# a dead port. Session 07 made it so four provider test files stop repeating them.
import socket
import traceback
from collections.abc import Callable, Iterator
from http.server import HTTPServer

import pytest
from b2p.compiler.provider import ChatRequest, ProviderConfig, recording_key
from pydantic import SecretStr

SENTINEL = "sk-test-SENTINEL-0000"


@pytest.fixture
def sentinel() -> str:
    """A fake key, so a leak is easy to find by text search."""
    return SENTINEL


@pytest.fixture
def provider_env() -> dict[str, str]:
    return {
        "B2P_LLM_BASE_URL": "https://llm.example.edu/v1",
        "B2P_LLM_API_KEY": SENTINEL,
        "B2P_LLM_MODEL": "test-model",
    }


@pytest.fixture
def chat_request() -> ChatRequest:
    return ChatRequest(
        key=recording_key("extract-v1", "Section 1(2)", "Text."),
        prompt_version="extract-v1",
        system="system text",
        user="user text",
        clause_id="Section 1(2)",
        clause_sha256="0" * 64,
    )


@pytest.fixture
def make_config() -> Callable[..., ProviderConfig]:
    def make(base_url: str, key: str = SENTINEL) -> ProviderConfig:
        return ProviderConfig(
            base_url=base_url, model="test-model", api_key=SecretStr(key)
        )

    return make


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
