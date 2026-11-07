# These tests check tools/rekey_recordings_v2.py, the one-off key v1 to v2 migration
# of the committed clause recordings (D-4.3): it migrates only a recording whose
# produced_by names exactly api.ai.it.ufl.edu and gemma-4-31b-it, and refuses the rest.
# Session V09 made them; the requests and answers are synthetic.
import importlib.util
import json
from pathlib import Path
from types import ModuleType

import pytest
from b2p.compiler.extract import build_request
from b2p.compiler.provider import RECORDED_TARGET
from b2p.compiler.split import Clause

ROOT = Path(__file__).resolve().parents[2]
RECORDINGS = ROOT / "engine" / "tests" / "fixtures" / "compiler" / "recordings"
GEMMA_LABEL = "UF NaviGator gemma-4-31b-it (api.ai.it.ufl.edu), prompt extract-v2"


def tool() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "rekey_recordings_v2", ROOT / "tools" / "rekey_recordings_v2.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def v1_recording(label: str) -> tuple[dict[str, object], object, str]:
    rekey = tool()
    clause = Clause(
        id="Section 1(a)",
        text="A synthetic clause.",
        line_start=None,
        line_end=None,
        parent_context="",
        section="1",
    )
    request = build_request(clause, RECORDED_TARGET)
    old = rekey.v1_key(request)
    data: dict[str, object] = {
        "request_sha256": old,
        "prompt_version": request.prompt_version,
        "clause_id": request.clause_id,
        "clause_sha256": request.clause_sha256,
        "produced_by": label,
        "answer": {"rules": []},
        "recorded_on": "2026-10-13",
    }
    return data, request, old


def test_an_exact_navigator_gemma_recording_may_be_migrated() -> None:
    data, request, old = v1_recording(GEMMA_LABEL)
    assert tool().refusal(data, request, old) is None
    moved = tool().migrated(data, request)
    assert (moved["key_version"], moved["host"], moved["model"]) == (
        "2",
        "api.ai.it.ufl.edu",
        "gemma-4-31b-it",
    )
    assert moved["sampling"] == {"temperature": 0}
    assert moved["request_sha256"] == request.key != old  # type: ignore[attr-defined]


@pytest.mark.parametrize(
    "label",
    [
        "hand-planted test recording (hallucination)",
        "UF NaviGator llama-3.3-70b-instruct (api.ai.it.ufl.edu), prompt extract-v2",
        "UF NaviGator gemma-4-31b-it (api.example.org), prompt extract-v2",
        "UF NaviGator gemma-4-31b-it (api.ai.it.ufl.edu), prompt extract-v1",
        "AI subagent recording",
        "",
    ],
)
def test_a_recording_without_the_exact_host_and_model_is_refused(label: str) -> None:
    data, request, old = v1_recording(label)
    assert tool().refusal(data, request, old) is not None


def test_a_recording_before_the_proven_sampling_date_is_refused() -> None:
    data, request, old = v1_recording(GEMMA_LABEL)
    data["recorded_on"] = "2026-10-01"
    assert "sampling" in str(tool().refusal(data, request, old))


def test_every_v2_recording_names_navigator_gemma_and_the_rest_are_planted() -> None:
    v2, planted = 0, 0
    for path in RECORDINGS.glob("*/*.json"):
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("key_version") == "2":
            v2 += 1
            assert data["produced_by"] == GEMMA_LABEL, path.name
            assert (data["host"], data["model"]) == (
                "api.ai.it.ufl.edu",
                "gemma-4-31b-it",
            )
            assert data["sampling"] == {"temperature": 0}
        else:
            planted += 1
            assert str(data["produced_by"]).startswith("hand-planted"), path.name
    assert (v2, planted) == (104, 4)


def test_the_dry_run_finds_nothing_left_to_migrate_and_refuses_the_planted(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert tool().main([]) == 0
    assert capsys.readouterr().out.splitlines()[-1] == (
        "would migrate 0; refused 4; unreached 0"
    )
