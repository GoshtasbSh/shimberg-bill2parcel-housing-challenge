# These tests check the committed compiler gold evaluation
# (evidence/compiler-accuracy.json) and the b2p compiler-accuracy command that writes
# it. The Session 07 recheck made them; every compile replays the committed recordings
# with the fake provider, offline.
import json
import shutil
from pathlib import Path

from b2p.cli import main
from b2p.compiler.evaluation import (
    ARTIFACT,
    FIXTURES,
    evaluation_bytes,
    fixture_hashes,
)

from conftest import AWAITS_RERECORD


@AWAITS_RERECORD
def test_the_compiler_evaluation_artifact_is_reproducible_byte_for_byte() -> None:
    assert evaluation_bytes(FIXTURES) == ARTIFACT.read_bytes()


@AWAITS_RERECORD
def test_the_evaluation_holds_the_navigator_numbers_table() -> None:
    got = json.loads(evaluation_bytes(FIXTURES))
    rows = {r["id"]: r for r in got["inputs"]}
    ll = rows["livelocal"]
    assert (ll["proposed"], ll["gold"], ll["matched"]) == (91, 119, 16)
    assert (ll["precision"], ll["recall"], ll["citation_accuracy"]) == (
        0.1758,
        0.1345,
        1.0,
    )
    adu = rows["synthetic-adu"]
    assert (adu["proposed"], adu["gold"], adu["matched"]) == (6, 3, 3)
    assert rows["synthetic-hallucination"]["rejected_hallucinations"] == 1
    assert rows["synthetic-hallucination"]["status"] == "no_rules"
    syn = got["totals"]["synthetic"]
    assert (syn["proposed"], syn["gold"], syn["matched"]) == (18, 13, 13)
    assert (syn["precision"], syn["recall"]) == (0.7222, 1.0)
    assert syn["rejected_hallucinations"] == 1


@AWAITS_RERECORD
def test_the_evaluation_names_the_provider_prompt_and_recording_producers() -> None:
    got = json.loads(ARTIFACT.read_bytes())
    assert got["provider"].startswith("fake provider replaying")
    assert "UF NaviGator gemma-4-31b-it" in got["provider"]
    assert got["prompt_version"] == "extract-v2"
    assert got["endpoint"] is None
    assert sum(got["recording_producers"].values()) == 108
    assert got["hashes"] == fixture_hashes(FIXTURES)


def test_summed_per_field_rows_add_up_to_the_totals() -> None:
    got = json.loads(ARTIFACT.read_bytes())
    for total in got["totals"].values():
        assert sum(f["matched"] for f in total["per_field"]) == total["matched"]
        assert sum(f["proposed"] for f in total["per_field"]) == total["proposed"]


def test_a_changed_gold_file_changes_the_gold_hash_only(tmp_path: Path) -> None:
    copy = tmp_path / "compiler"
    shutil.copytree(FIXTURES, copy)
    gold = copy / "gold" / "synthetic-adu.gold.yaml"
    gold.write_text(gold.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    before, after = fixture_hashes(FIXTURES), fixture_hashes(copy)
    assert before["gold"] != after["gold"]
    assert (before["recordings"], before["sources"]) == (
        after["recordings"],
        after["sources"],
    )


@AWAITS_RERECORD
def test_b2p_compiler_accuracy_writes_the_committed_bytes(tmp_path: Path) -> None:
    out = tmp_path / "compiler-accuracy.json"
    assert main(["compiler-accuracy", "--out", str(out)]) == 0
    assert out.read_bytes() == ARTIFACT.read_bytes()


def test_b2p_compiler_accuracy_refuses_a_missing_folder(tmp_path: Path) -> None:
    out = tmp_path / "none" / "compiler-accuracy.json"
    assert main(["compiler-accuracy", "--out", str(out)]) == 1
    assert not out.exists()
