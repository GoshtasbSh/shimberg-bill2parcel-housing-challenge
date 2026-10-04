# These tests check provider limits found by the WP3 checks: fence parsing time,
# key safety while the config loads, and recording file errors and permissions.
# Session 07 made them; each test checks one behavior of b2p.compiler.provider.
import stat
import time
import traceback
from pathlib import Path

import pytest
from b2p.compiler import provider
from b2p.compiler.provider import (
    AnswerError,
    ChatRequest,
    ProviderError,
    load_config,
    parse_content,
    recording_key,
    recording_provider,
)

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


def locals_text(error: BaseException) -> str:
    frames = traceback.TracebackException.from_exception(error, capture_locals=True)
    return "".join(frames.format())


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


def test_a_refused_base_url_traceback_with_locals_never_shows_the_key() -> None:
    with pytest.raises(ProviderError) as info:  # no test local holds the key
        load_config(ENV | {"B2P_LLM_BASE_URL": "http://evil.example/v1"})
    assert SENTINEL not in locals_text(info.value)


def test_a_refused_key_traceback_with_locals_never_shows_the_key() -> None:
    with pytest.raises(ProviderError) as info:  # no test local holds the key
        load_config(ENV | {"B2P_LLM_API_KEY": SENTINEL + "\n"})
    assert SENTINEL not in locals_text(info.value)


def test_a_recording_that_vanishes_before_it_is_read_raises_provider_error(
    tmp_path: Path,
) -> None:
    with pytest.raises(ProviderError):
        provider._load_recording(tmp_path / "gone.json", request())


def test_a_written_recording_is_readable_by_everyone(tmp_path: Path) -> None:
    req = request()
    recording_provider(lambda _: {"rules": []}, tmp_path, produced_by="test")(req)
    mode = (tmp_path / f"{req.key}.json").stat().st_mode
    assert stat.S_IMODE(mode) == 0o644
