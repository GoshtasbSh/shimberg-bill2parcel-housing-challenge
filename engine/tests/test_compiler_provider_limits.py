# These tests check provider limits found by the WP3 checks: fence parsing time,
# key safety while the config loads, and recording file errors and permissions.
# Session 07 made them; each test checks one behavior of b2p.compiler.provider.
import stat
import time
from collections.abc import Callable
from pathlib import Path

import pytest
from b2p.compiler import provider
from b2p.compiler.provider import (
    AnswerError,
    ChatRequest,
    ProviderError,
    load_config,
    parse_content,
    recording_provider,
)


@pytest.mark.parametrize("filler", [" " * 200_000, "a" * 200_000])
def test_an_unclosed_fence_with_a_huge_body_is_refused_in_under_a_second(
    filler: str,
) -> None:
    started = time.monotonic()
    with pytest.raises(AnswerError):
        parse_content("```" + filler + "x")
    assert time.monotonic() - started < 1


def test_a_fence_without_a_language_tag_is_still_parsed() -> None:
    assert parse_content('```\n{"rules": []}\n```') == {"rules": []}


def test_a_fence_on_one_line_is_still_parsed() -> None:
    assert parse_content('```json {"rules": []}```') == {"rules": []}


def test_a_refused_base_url_traceback_with_locals_never_shows_the_key(
    sentinel: str,
    provider_env: dict[str, str],
    engine_locals_text: Callable[[BaseException], str],
) -> None:
    with pytest.raises(ProviderError) as info:
        load_config(provider_env | {"B2P_LLM_BASE_URL": "http://evil.example/v1"})
    assert sentinel not in engine_locals_text(info.value)


def test_a_refused_key_traceback_with_locals_never_shows_the_key(
    sentinel: str,
    provider_env: dict[str, str],
    engine_locals_text: Callable[[BaseException], str],
) -> None:
    with pytest.raises(ProviderError) as info:
        load_config(provider_env | {"B2P_LLM_API_KEY": sentinel + "\n"})
    assert sentinel not in engine_locals_text(info.value)


def test_a_recording_that_vanishes_before_it_is_read_raises_provider_error(
    tmp_path: Path, chat_request: ChatRequest
) -> None:
    with pytest.raises(ProviderError):
        provider._load_recording(tmp_path / "gone.json", chat_request)


def test_a_written_recording_is_readable_by_everyone(
    tmp_path: Path, chat_request: ChatRequest
) -> None:
    record = recording_provider(lambda _: {"rules": []}, tmp_path, produced_by="t")
    record(chat_request)
    mode = (tmp_path / f"{chat_request.key}.json").stat().st_mode
    assert stat.S_IMODE(mode) == 0o644
