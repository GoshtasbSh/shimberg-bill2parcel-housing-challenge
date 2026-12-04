# These tests check b2p data verify (06-DESIGN D-2.3): it passes a clean data.lock
# and names, one line each, a planted sha256 mismatch, a planted licence class
# mismatch, a refused row, a non-canonical file, an edited old row and a stale data
# pointer. All data is synthetic. Session V03 made them.
import json
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from b2p import cli
from b2p.datalock import append_rows, layer_dir, lock_path, read_lock, verify_lock
from b2p.registry import fetch_layer
from synth import add_layer_folder, layer_manifest

SCRIPT = """
import datetime as dt

import pyarrow as pa
import pyarrow.parquet as pq
from b2p.download import snapshot_of


def fetch(out_dir, counties=None):
    for county in counties or [11]:
        part = out_dir / f"co_no={county}" / "part.parquet"
        part.parent.mkdir(parents=True)
        pq.write_table(pa.table({"parcel_id": ["a", "b"], "co_no": [county] * 2}), part)
    return snapshot_of(out_dir, dt.date(2026, 10, 1))
"""


@pytest.fixture
def fetched(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    data, layers = tmp_path / "data", tmp_path / "layers"
    data.mkdir()
    monkeypatch.setenv("B2P_DATA_DIR", str(data))
    monkeypatch.setenv("B2P_LAYERS_DIR", str(layers))
    add_layer_folder(layers, layer_manifest("syn-parts"))
    (layers / "syn-parts" / "fetch.py").write_text(SCRIPT, encoding="utf-8")
    fetch_layer("syn-parts")
    return data


def edit_lock(change: dict[str, object]) -> None:
    """Rewrite data.lock by hand, bypassing the writer, as a planted fault."""
    body = json.loads(lock_path().read_bytes())
    body["entries"][0].update(change)
    text = json.dumps(body, sort_keys=True, indent=2, ensure_ascii=False) + "\n"
    lock_path().write_text(text, encoding="utf-8")


def test_a_clean_lock_verifies(
    fetched: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert verify_lock(lock_path(), fetched) == []
    assert cli.main(["data", "verify"]) == 0
    assert "data.lock ok" in capsys.readouterr().out


def test_verify_catches_a_planted_sha_mismatch(
    fetched: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    part = layer_dir("syn-parts", fetched) / "co_no=11" / "part.parquet"
    part.unlink()  # a planted change: same rows, other values
    pq.write_table(pa.table({"parcel_id": ["x", "y"], "co_no": [11, 11]}), part)
    problems = verify_lock(lock_path(), fetched)
    assert len(problems) == 1
    assert "syn-parts 12001" in problems[0]
    assert "sha256" in problems[0]
    assert cli.main(["data", "verify"]) == 1
    assert "sha256" in capsys.readouterr().err


def test_verify_catches_a_planted_row_count_mismatch(fetched: Path) -> None:
    edit_lock({"rows": 7})
    problems = verify_lock(lock_path(), fetched)
    assert any("rows" in p and "7" in p for p in problems)


def test_verify_catches_a_planted_class_mismatch(fetched: Path) -> None:
    edit_lock({"licence_text": "CC-BY-SA 4.0"})  # the class stays permissive
    problems = verify_lock(lock_path(), fetched)
    assert any("permissive" in p and "share-alike" in p for p in problems)


def test_verify_catches_a_refused_row(fetched: Path) -> None:
    edit_lock({"licence_text": "CC BY-NC 4.0", "licence_class": "refused"})
    problems = verify_lock(lock_path(), fetched)
    assert any("refused" in p for p in problems)


def test_verify_catches_a_non_canonical_file(fetched: Path) -> None:
    body = json.loads(lock_path().read_bytes())
    lock_path().write_text(json.dumps(body), encoding="utf-8")
    problems = verify_lock(lock_path(), fetched)
    assert any("canonical" in p for p in problems)


def test_verify_catches_a_lock_that_does_not_parse(fetched: Path) -> None:
    lock_path().write_text("{not json", encoding="utf-8")
    problems = verify_lock(lock_path(), fetched)
    assert len(problems) == 1 and "cannot read" in problems[0]


def test_verify_catches_an_old_row_edited_against_the_previous_lock(
    fetched: Path, tmp_path: Path
) -> None:
    previous = tmp_path / "previous.lock"
    previous.write_bytes(lock_path().read_bytes())
    edit_lock({"distinct_ids": 1})
    problems = verify_lock(lock_path(), fetched, previous=previous)
    assert any("edited or removed" in p for p in problems)
    assert cli.main(["data", "verify", "--previous", str(previous)]) == 1


def test_verify_catches_a_pointer_that_does_not_match_the_lock(
    fetched: Path,
) -> None:
    row = read_lock(lock_path()).entries[0]
    other = row.model_copy(update={"source": "syn-other"})  # no local data
    append_rows(lock_path(), [other])  # as a git pull of a newer lock would
    problems = verify_lock(lock_path(), fetched)
    assert len(problems) == 1
    assert "data/current" in problems[0]


def test_verify_of_some_counties_skips_the_other_counties_rows(
    fetched: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # A statewide test of Leon (47) alone in a new data folder (team lead,
    # 2026-12-03): data.lock keeps the committed Alachua (11) row, but the new
    # folder holds county 47 only.
    leon = tmp_path / "leon-data"
    leon.mkdir()
    monkeypatch.setenv("B2P_DATA_DIR", str(leon))
    monkeypatch.setenv("B2P_STATEWIDE", "1")  # rule A3: set by the test only
    fetch_layer("syn-parts", [47])
    everything = verify_lock(lock_path(), leon)
    assert len(everything) == 1
    assert "syn-parts 12001" in everything[0] and "co_no=11 is missing" in everything[0]
    assert verify_lock(lock_path(), leon, counties=["12073"]) == []
    assert verify_lock(lock_path(), leon, counties=["12001"]) == everything
    assert cli.main(["data", "verify", "--counties", "47"]) == 0
    assert "data.lock ok" in capsys.readouterr().out
    assert cli.main(["data", "verify"]) == 1
