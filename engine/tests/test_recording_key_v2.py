# These tests check recording key v2 (D-4.3, ARCH-23, A1-2): the key hashes the key
# version, provider host, model id and sampling parameters with the prompt and clause,
# so a changed model gives a new key and a replay miss that fails loudly. Session V09
# made them; every recording and model answer here is synthetic.
import hashlib
import json
from pathlib import Path
from typing import Any

import pytest
from b2p.compiler import provider
from b2p.compiler.extract import RESPONSE_FORMAT_JSON, build_request
from b2p.compiler.provider import (
    KEY_VERSION,
    NAVIGATOR_HOST,
    NAVIGATOR_SAMPLING,
    RECORDED_TARGET,
    ChatRequest,
    ProviderError,
    Target,
    canonical_json,
    fake_provider,
    recording_key,
    recording_provider,
)
from b2p.compiler.split import Clause

GEMMA = Target(host=NAVIGATOR_HOST, model="gemma-4-31b-it", sampling={"temperature": 0})


def clause() -> Clause:
    return Clause(
        id="Section 1, 163.9901(2)",
        text="A local government shall allow one accessory dwelling unit (synthetic).",
        line_start=None,
        line_end=None,
        parent_context="",
        section="163.9901",
    )


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def test_key_v2_hashes_its_fields_in_the_documented_order() -> None:
    key = recording_key(GEMMA, "p-v", "c-1", "clause text", "sys", "usr", "null")
    fields = [
        "2",
        NAVIGATOR_HOST,
        "gemma-4-31b-it",
        '{"temperature":0}',
        "p-v",
        "c-1",
        "clause text",
        sha("sys"),
        sha("usr"),
        sha("null"),
    ]
    joined = json.dumps(fields, ensure_ascii=False, separators=(",", ":"))
    assert KEY_VERSION == "2"
    assert key == sha(joined)


@pytest.mark.parametrize(
    "other",
    [
        Target(host=NAVIGATOR_HOST, model="gemma-5-it", sampling={"temperature": 0}),
        Target(
            host="api.example.org", model="gemma-4-31b-it", sampling={"temperature": 0}
        ),
        Target(
            host=NAVIGATOR_HOST, model="gemma-4-31b-it", sampling={"temperature": 0.2}
        ),
        Target(
            host=NAVIGATOR_HOST,
            model="gemma-4-31b-it",
            sampling={"temperature": 0, "seed": 7},
        ),
    ],
)
def test_a_changed_host_model_or_sampling_gives_a_new_key(other: Target) -> None:
    assert build_request(clause(), other).key != build_request(clause(), GEMMA).key


def test_the_request_carries_its_target_and_the_key_names_it() -> None:
    req = build_request(clause(), GEMMA)
    assert (req.host, req.model, req.sampling) == (
        NAVIGATOR_HOST,
        "gemma-4-31b-it",
        {"temperature": 0},
    )
    assert req.key == recording_key(
        GEMMA,
        req.prompt_version,
        req.clause_id,
        clause().text,
        req.system,
        req.user,
        RESPONSE_FORMAT_JSON,
    )


def test_the_recorded_target_is_navigator_gemma_with_the_sampling_sent() -> None:
    assert RECORDED_TARGET == GEMMA
    assert NAVIGATOR_SAMPLING == {"temperature": 0}


def test_sampling_outside_the_four_named_parameters_is_refused() -> None:
    with pytest.raises(ValueError, match="sampling"):
        Target(host=NAVIGATOR_HOST, model="m", sampling={"frequency_penalty": 1})


def record(folder: Path, req: ChatRequest) -> None:
    ask = recording_provider(lambda r: {"rules": []}, folder, produced_by="synthetic")
    assert ask(req) == {"rules": []}


def test_a_recording_stores_key_version_host_model_and_sampling(tmp_path: Path) -> None:
    req = build_request(clause(), GEMMA)
    record(tmp_path, req)
    saved = json.loads((tmp_path / f"{req.key}.json").read_text(encoding="utf-8"))
    assert saved["key_version"] == "2"
    assert (saved["host"], saved["model"]) == (NAVIGATOR_HOST, "gemma-4-31b-it")
    assert saved["sampling"] == {"temperature": 0}


def test_migration_a_model_change_gives_a_new_key_and_a_loud_replay_miss(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    record(tmp_path, build_request(clause(), GEMMA))
    assert fake_provider(tmp_path)(build_request(clause(), GEMMA)) == {"rules": []}

    def no_network(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("a replay miss reached the network")

    monkeypatch.setattr(provider, "open_url", no_network)
    newer = Target(host=NAVIGATOR_HOST, model="gemma-5-it", sampling={"temperature": 0})
    with pytest.raises(ProviderError, match="no recording"):
        fake_provider(tmp_path)(build_request(clause(), newer))


def test_a_recording_whose_stored_model_differs_from_the_request_is_refused(
    tmp_path: Path,
) -> None:
    req = build_request(clause(), GEMMA)
    record(tmp_path, req)
    path = tmp_path / f"{req.key}.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["model"] = "llama-3.3-70b-instruct"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ProviderError, match="model differs"):
        fake_provider(tmp_path)(req)


@pytest.mark.parametrize("drop", ["key_version", "host", "model", "sampling"])
def test_a_v1_recording_without_the_v2_fields_is_refused(
    tmp_path: Path, drop: str
) -> None:
    req = build_request(clause(), GEMMA)
    record(tmp_path, req)
    path = tmp_path / f"{req.key}.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    del data[drop]
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ProviderError, match=drop):
        fake_provider(tmp_path)(req)


def test_a_request_without_a_target_is_refused_by_record_and_replay(
    tmp_path: Path,
) -> None:
    bare = ChatRequest(
        key="0" * 64,
        prompt_version="p",
        system="s",
        user="u",
        clause_id="c",
        clause_sha256="0" * 64,
    )
    with pytest.raises(ProviderError, match="host and model"):
        fake_provider(tmp_path)(bare)
    with pytest.raises(ProviderError, match="host and model"):
        record(tmp_path, bare)


def test_canonical_sampling_is_sorted_and_compact() -> None:
    assert (
        canonical_json({"top_p": 1, "temperature": 0}) == '{"temperature":0,"top_p":1}'
    )
