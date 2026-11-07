# These tests check that the NaviGator call goes through the one HTTP guard (ARCH-6):
# provider.py posts through transport.open_url with a Guard, never follows a redirect,
# sends the key only as a first-hop header, and turns every guard error into a
# ProviderError that holds no key. Session V05b made them; a sentinel key stands in.
import time
from collections.abc import Callable
from typing import Any

import pytest
from b2p import transport
from b2p.compiler import provider
from b2p.compiler.provider import Ask, ChatRequest, ProviderError
from b2p.transport import DeadlinePassed, RedirectRefused, TooLarge
from test_compiler_provider_hostile import chat_body, serve

from conftest import NAVIGATOR_URL


def test_the_provider_posts_through_transport_open_url_with_a_guard(
    monkeypatch: pytest.MonkeyPatch,
    servers: list[Any],
    sentinel: str,
    chat_request: ChatRequest,
    navigator: Callable[..., Ask],
) -> None:
    calls: list[dict[str, Any]] = []
    real = transport.open_url

    def spy(*args: Any, **kwargs: Any) -> Any:
        url, headers, allow_local, _timeout, guard = args
        calls.append(
            {
                "url": url,
                "headers": dict(headers),
                "allow_local": allow_local,
                "guard": guard,
                **{k: v for k, v in kwargs.items() if k != "handlers"},
            }
        )
        return real(*args, **kwargs)

    monkeypatch.setattr(provider, "open_url", spy)
    seen = serve(servers, 200, chat_body('{"rules": []}'))
    assert navigator(str(seen["base"]))(chat_request) == {"rules": []}
    (call,) = calls
    assert call["url"] == NAVIGATOR_URL + "/chat/completions"
    assert call["allow_local"] is False
    assert isinstance(call["guard"], transport.Guard)
    assert call["follow_redirects"] is False
    assert call["method"] == "POST"
    assert isinstance(call["data"], bytes) and b"user text" in call["data"]
    assert sentinel not in repr(call["headers"])  # the key is never a redirected header
    assert call["first_hop_headers"] == {"Authorization": "Bearer " + sentinel}
    assert seen["auth"] == "Bearer " + sentinel


@pytest.mark.parametrize(
    ("error", "said"),
    [
        (DeadlinePassed("x"), "timed out"),
        (TooLarge("x"), "larger than the limit"),
        (RedirectRefused("x"), "redirected; redirects are refused"),
        (ValueError("refusing x"), "bad request or response"),
    ],
)
def test_every_guard_error_becomes_a_provider_error_without_the_key(
    monkeypatch: pytest.MonkeyPatch,
    error: Exception,
    said: str,
    sentinel: str,
    chat_request: ChatRequest,
    navigator: Callable[..., Ask],
    leak_text: Callable[[BaseException], str],
    engine_locals_text: Callable[[BaseException], str],
) -> None:
    def refuse(*args: Any, **kwargs: Any) -> Any:
        raise error

    monkeypatch.setattr(provider, "open_url", refuse)
    with pytest.raises(ProviderError) as info:
        navigator("http://127.0.0.1:9/v1")(chat_request)
    assert said in str(info.value)
    assert "api.ai.it.ufl.edu" in str(info.value)
    assert info.value.__context__ is None and info.value.__cause__ is None
    assert sentinel not in leak_text(info.value)
    assert sentinel not in engine_locals_text(info.value)


class _CutBody:
    """A response whose body read is cut by the guard's watchdog."""

    def __enter__(self) -> "_CutBody":
        return self

    def __exit__(self, *exc: object) -> None:
        return None

    def read1(self, n: int = -1) -> bytes:
        raise DeadlinePassed("cut")


def test_a_body_read_cut_by_the_guard_is_a_timeout(
    monkeypatch: pytest.MonkeyPatch,
    sentinel: str,
    chat_request: ChatRequest,
    navigator: Callable[..., Ask],
    leak_text: Callable[[BaseException], str],
) -> None:
    monkeypatch.setattr(provider, "open_url", lambda *a, **k: _CutBody())
    with pytest.raises(ProviderError, match="timed out") as info:
        navigator("http://127.0.0.1:9/v1", timeout_s=2)(chat_request)
    assert sentinel not in leak_text(info.value)


def test_the_guard_deadline_is_the_call_timeout(
    monkeypatch: pytest.MonkeyPatch,
    chat_request: ChatRequest,
    navigator: Callable[..., Ask],
) -> None:
    guards: list[transport.Guard] = []

    def keep(*args: Any, **kwargs: Any) -> Any:
        guards.append(args[4])
        raise DeadlinePassed("x")

    monkeypatch.setattr(provider, "open_url", keep)
    started = time.monotonic()
    with pytest.raises(ProviderError):
        navigator("http://127.0.0.1:9/v1", timeout_s=7)(chat_request)
    (guard,) = guards
    assert guard.deadline is not None
    assert started + 6 < guard.deadline <= time.monotonic() + 7
    assert guard.budget >= provider.MAX_RESPONSE_BYTES
