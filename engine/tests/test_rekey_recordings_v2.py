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


PLANTED = "hand-planted test recording"


def test_every_recording_is_key_v2_and_named_by_its_rebuilt_request() -> None:
    """Every committed recording is key v2 and its file name is the v2 key of a
    request a replay of its gold set rebuilds, with the stored fields matching."""
    rekey = tool()
    named: dict[str, object] = {}
    for gold_id, inputs, sub, _ in rekey.EVAL_INPUTS:
        for request in rekey.requests_of(gold_id, inputs, sub):
            named[f"{gold_id}/{request.key}.json"] = request
    paths = sorted(RECORDINGS.glob("*/*.json"))
    assert len(paths) == 108
    for path in paths:
        data = json.loads(path.read_text(encoding="utf-8"))
        where = f"{path.parent.name}/{path.name}"
        assert data.get("key_version") == "2", where
        assert data["request_sha256"] == path.stem, where
        request = named.get(where)
        assert request is not None, f"{where} is not a rebuilt v2 key"
        for field in ("host", "model", "sampling", "clause_sha256", "prompt_version"):
            assert data[field] == getattr(request, field), (where, field)


def test_the_v2_recordings_name_navigator_gemma_or_are_hand_planted() -> None:
    gemma, planted = 0, 0
    for path in RECORDINGS.glob("*/*.json"):
        data = json.loads(path.read_text(encoding="utf-8"))
        assert (data["host"], data["model"]) == (
            "api.ai.it.ufl.edu",
            "gemma-4-31b-it",
        ), path.name
        assert data["sampling"] == {"temperature": 0}
        if data["produced_by"] == GEMMA_LABEL:
            gemma += 1
        else:
            planted += 1
            assert path.parent.name == "synthetic-hallucination", path.name
            assert str(data["produced_by"]).startswith(PLANTED), path.name
    assert (gemma, planted) == (104, 4)


def test_the_dry_run_finds_nothing_left_to_migrate(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert tool().main([]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "would migrate 0; refused 0; unreached 0"
    ]


def test_the_replant_dry_run_finds_nothing_left_to_replant(
    capsys: pytest.CaptureFixture[str],
) -> None:
    folder = RECORDINGS / "synthetic-hallucination"
    assert tool().main(["--replant-hand-planted", str(folder)]) == 0
    assert capsys.readouterr().out.splitlines()[-1] == (
        "would replant 0; refused 0; already v2 4"
    )


def test_a_hand_planted_recording_may_be_replanted_with_its_answer_unchanged() -> None:
    data, request, old = v1_recording(PLANTED + " (hallucination)")
    assert tool().replant_refusal(data, request, old) is None
    moved = tool().migrated(data, request)
    assert moved["produced_by"] == PLANTED + " (hallucination)"
    assert moved["answer"] == data["answer"]
    assert (moved["host"], moved["model"], moved["sampling"]) == (
        "api.ai.it.ufl.edu",
        "gemma-4-31b-it",
        {"temperature": 0},
    )
    assert moved["request_sha256"] == request.key != old  # type: ignore[attr-defined]


@pytest.mark.parametrize(
    "label",
    [
        GEMMA_LABEL,
        "UF NaviGator llama-3.3-70b-instruct (api.ai.it.ufl.edu), prompt extract-v2",
        "AI subagent recording",
        "hand planted test recording",
        " hand-planted test recording",
        "",
    ],
)
def test_the_replant_refuses_a_recording_not_marked_hand_planted(label: str) -> None:
    data, request, old = v1_recording(label)
    assert "hand-planted" in str(tool().replant_refusal(data, request, old))


def test_the_replant_refuses_a_recording_whose_stored_key_does_not_match() -> None:
    data, request, old = v1_recording(PLANTED)
    data["request_sha256"] = "0" * 64
    assert tool().replant_refusal(data, request, old) is not None


@pytest.mark.parametrize("gold_id", ["synthetic-adu", "livelocal", "nowhere"])
def test_the_replant_refuses_every_folder_but_the_hallucination_set(
    gold_id: str, capsys: pytest.CaptureFixture[str]
) -> None:
    before = sorted(p.name for p in RECORDINGS.glob("*/*.json"))
    with pytest.raises(SystemExit) as stop:
        tool().main(["--replant-hand-planted", str(RECORDINGS / gold_id), "--apply"])
    assert stop.value.code == 2
    assert "synthetic-hallucination" in capsys.readouterr().err
    assert sorted(p.name for p in RECORDINGS.glob("*/*.json")) == before


def test_the_replant_is_idempotent_on_a_copy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Replant a v1 copy of the planted set twice in a temporary fixtures tree: the
    first --apply moves all 4 to their v2 names, the second changes nothing."""
    rekey = tool()
    fixtures = tmp_path / "fixtures"
    folder = fixtures / "recordings" / "synthetic-hallucination"
    folder.mkdir(parents=True)
    for gold_id, inputs, sub, _ in rekey.EVAL_INPUTS:
        if gold_id != "synthetic-hallucination":
            continue
        for request in rekey.requests_of(gold_id, inputs, sub):
            src = RECORDINGS / gold_id / f"{request.key}.json"
            if not src.is_file():
                continue
            data = json.loads(src.read_text(encoding="utf-8"))
            for name in ("key_version", "host", "model", "sampling"):
                data.pop(name)
            data["request_sha256"] = rekey.v1_key(request)
            (folder / f"{data['request_sha256']}.json").write_text(
                json.dumps(data), encoding="utf-8"
            )
    monkeypatch.setattr(rekey, "RECORDINGS", fixtures / "recordings")
    argv = ["--replant-hand-planted", str(folder), "--apply"]
    assert rekey.main(argv) == 0
    assert capsys.readouterr().out.splitlines()[-1] == (
        "replanted 4; refused 0; already v2 0"
    )
    first = {p.name: p.read_bytes() for p in folder.glob("*.json")}
    assert len(first) == 4
    assert all(json.loads(b)["key_version"] == "2" for b in first.values())
    assert first == {
        p.name: p.read_bytes()
        for p in (RECORDINGS / "synthetic-hallucination").glob("*.json")
    }
    assert rekey.main(argv) == 0
    assert capsys.readouterr().out.splitlines()[-1] == (
        "replanted 0; refused 0; already v2 4"
    )
    assert {p.name: p.read_bytes() for p in folder.glob("*.json")} == first
