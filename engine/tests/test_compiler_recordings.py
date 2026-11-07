# These tests check the committed fake provider recordings against the fixtures.
# Session 07 made them; every clause of every fixture must replay a labeled recording,
# and the hand-planted hallucination must be rejected by the verifier. Since the
# NaviGator-only change (2026-10-13) every model recording is a UF NaviGator answer.
import json
from pathlib import Path

import pytest
from b2p.compiler.assemble import compile_bill
from b2p.compiler.extract import PROMPT_VERSION, build_request
from b2p.compiler.ingest import ingest
from b2p.compiler.provider import RECORDED_TARGET, fake_provider
from b2p.compiler.split import Clause, split

from conftest import AWAITS_RERECORD

FIXTURES = Path(__file__).parent / "fixtures" / "compiler"
RECORDINGS = FIXTURES / "recordings"
BILLS = FIXTURES / "bills"
STATUTES = FIXTURES / "statutes"
SYNTHETIC = [
    "synthetic-adu",
    "synthetic-fees",
    "synthetic-missing-middle",
    "synthetic-parking",
    "synthetic-transit",
    "synthetic-contradiction",
    pytest.param("synthetic-hallucination", marks=AWAITS_RERECORD),
]
# The exact inputs of the WP6 Live Local command.
LIVELOCAL = [STATUTES / "166.04151-2026.html", STATUTES / "125.01055-2026.html"]
NAVIGATOR_LABEL = "UF NaviGator gemma-4-31b-it (api.ai.it.ufl.edu), prompt extract-v2"
PLANTED_LABEL = "hand-planted test recording"


def clauses_of(inputs: list[Path], subsection: str | None = None) -> list[Clause]:
    return [c for path in inputs for c in split(ingest(path), subsection=subsection)]


def missing_recordings(clauses: list[Clause], folder: Path) -> list[str]:
    ask = fake_provider(folder)
    missing = []
    for clause in clauses:
        try:
            ask(build_request(clause, RECORDED_TARGET))
        except Exception:  # noqa: BLE001 - any refusal means the clause lacks one
            missing.append(clause.id)
    return missing


@pytest.mark.parametrize("stem", SYNTHETIC)
def test_every_fixture_clause_has_a_recording_for_the_current_prompt_version(
    stem: str,
) -> None:
    clauses = clauses_of([BILLS / f"{stem}.txt"])
    assert build_request(clauses[0], RECORDED_TARGET).prompt_version == PROMPT_VERSION
    assert missing_recordings(clauses, RECORDINGS / stem) == []


def test_every_clause_of_the_exact_wp6_command_inputs_has_a_recording() -> None:
    clauses = clauses_of(LIVELOCAL, subsection="7")
    assert missing_recordings(clauses, RECORDINGS / "livelocal") == []


def test_every_recording_is_labeled_as_a_navigator_or_hand_planted_answer() -> None:
    labels = {
        path.name: json.loads(path.read_text(encoding="utf-8"))["produced_by"]
        for path in RECORDINGS.glob("*/*.json")
    }
    assert labels
    wrong = [
        name
        for name, label in labels.items()
        if label != NAVIGATOR_LABEL and not label.startswith(PLANTED_LABEL)
    ]
    assert wrong == []


@AWAITS_RERECORD
def test_the_hand_planted_hallucination_is_rejected_as_quote_not_found(
    tmp_path: Path,
) -> None:
    result = compile_bill(
        [BILLS / "synthetic-hallucination.txt"],
        fake_provider(RECORDINGS / "synthetic-hallucination"),
        provider="fake",
        model="recordings",
        target=RECORDED_TARGET,
        rules_id="synthetic-hallucination",
        title="Synthetic hallucination test",
        out=tmp_path / "draft.yaml",
    )
    assert [r["codes"] for r in result.rejected] == ["quote_not_found"]


def test_no_recording_names_its_hash_key_so_a_secret_scanner_does_not_flag_it() -> None:
    names = {
        path.name
        for path in RECORDINGS.glob("*/*.json")
        if "key" in json.loads(path.read_text(encoding="utf-8"))
    }
    assert names == set()


def test_only_the_hallucination_folder_holds_hand_planted_recordings() -> None:
    planted = {
        path.parent.name
        for path in RECORDINGS.glob("*/*.json")
        if json.loads(path.read_text(encoding="utf-8"))["produced_by"].startswith(
            PLANTED_LABEL
        )
    }
    assert planted == {"synthetic-hallucination"}


def test_every_navigator_recording_names_the_json_schema_mode_it_was_answered_in() -> (
    None
):
    modes = {
        json.loads(path.read_text(encoding="utf-8")).get("json_mode")
        for path in RECORDINGS.glob("*/*.json")
        if path.parent.name != "synthetic-hallucination"
    }
    assert modes == {"json_schema"}
