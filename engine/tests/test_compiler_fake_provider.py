# These tests check the fake provider, which replays recorded model answers.
# Session 07 made them; a recording is refused when its labels do not match its key.
import json
from pathlib import Path

import pytest
from b2p.compiler.provider import (
    ChatRequest,
    ProviderError,
    fake_provider,
    recording_key,
)

from conftest import TEST_TARGET


def request() -> ChatRequest:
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


def save(folder: Path, req: ChatRequest, **changes: object) -> Path:
    data: dict[str, object] = {
        "request_sha256": req.key,
        "prompt_version": req.prompt_version,
        "clause_id": req.clause_id,
        "clause_sha256": req.clause_sha256,
        "key_version": "2",
        "host": req.host,
        "model": req.model,
        "sampling": req.sampling,
        "produced_by": "test producer",
        "recorded_on": "2026-10-04",
        "answer": {"rules": []},
    }
    data.update(changes)
    path = folder / f"{req.key}.json"
    path.write_text(json.dumps({k: v for k, v in data.items() if v is not None}))
    return path


def test_the_fake_provider_returns_the_recording_for_a_known_key(
    tmp_path: Path,
) -> None:
    req = request()
    save(tmp_path, req, answer={"rules": [{"field": "x"}]})
    assert fake_provider(tmp_path)(req) == {"rules": [{"field": "x"}]}


def test_the_fake_provider_raises_provider_error_naming_the_clause_when_unrecorded(
    tmp_path: Path,
) -> None:
    with pytest.raises(ProviderError) as info:
        fake_provider(tmp_path)(request())
    assert "Section 1(2)" in str(info.value)


def test_a_recording_whose_stored_key_does_not_match_its_content_is_refused(
    tmp_path: Path,
) -> None:
    req = request()
    save(tmp_path, req, clause_sha256="1" * 64)
    with pytest.raises(ProviderError):
        fake_provider(tmp_path)(req)


def test_a_recording_whose_stored_key_differs_from_its_file_name_is_refused(
    tmp_path: Path,
) -> None:
    req = request()
    save(tmp_path, req, request_sha256="f" * 64)
    with pytest.raises(ProviderError):
        fake_provider(tmp_path)(req)


def test_a_recording_file_without_the_produced_by_label_is_refused(
    tmp_path: Path,
) -> None:
    req = request()
    save(tmp_path, req, produced_by=None)
    with pytest.raises(ProviderError):
        fake_provider(tmp_path)(req)


def test_a_recording_that_is_not_json_is_refused(tmp_path: Path) -> None:
    req = request()
    (tmp_path / f"{req.key}.json").write_text("not json")
    with pytest.raises(ProviderError):
        fake_provider(tmp_path)(req)
