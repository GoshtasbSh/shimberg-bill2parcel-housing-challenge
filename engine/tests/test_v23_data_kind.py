"""Tests that a published run states its data kind and that a synthetic run never goes
out looking real: publish stamps data_kind ("real" only for a run whose store was built
from a data.lock, else "synthetic") into publish.json, source.json and run.json, and
refuses a synthetic run unless allow_synthetic is set. Session V23 (deploy, lead
decision on the synthetic marker) made them; every number here is synthetic."""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import pytest
from b2p import publish
from b2p.grid_export import ExportRefused, dumps
from b2p.io import spawn
from b2p.publish import (
    MANIFEST_FILE,
    RUN_FILE,
    RUNS_DIR,
    SOURCE_FILE,
    data_kind_of,
    publish_site,
)
from b2p.runs import run_simulation
from synth_store import build_sample, write_illustrative_assumptions

ROOT = Path(__file__).resolve().parents[2]
FIXTURE_K = 5  # fixture value only; the real k is NOT FOUND until counsel
PID = "a-bill"


def _config(tmp: Path) -> Path:
    path = tmp / "publish.yaml"
    path.write_text(f"k: {FIXTURE_K}\n", encoding="utf-8")
    return path


@pytest.fixture(scope="module")
def job(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """One real run on the clearly synthetic sample store (no data.lock)."""
    base = tmp_path_factory.mktemp("data-kind")
    data = build_sample(base / "data")
    a = write_illustrative_assumptions(data / "illustrative.yaml")
    return run_simulation(
        [11],
        ["adu-benchmark"],
        base / "runs",
        draws=16,
        seed=7,
        metric="permits_authorized",
        data=data,
        assumptions=a,
    )


def _workspace(tmp: Path, job: Path) -> Path:
    ws = tmp / "workspace"
    folder = ws / "projects" / PID
    shutil.copytree(job, folder / "runs" / job.name)
    # A clean tree, as the publish of a real run needs (V20 D-1.34 refuses a dirty one);
    # the fixture run records whatever the checkout's git state was (lead merge fix).
    path = folder / "runs" / job.name / "manifest.json"
    body = json.loads(path.read_text(encoding="utf-8"))
    body["git_dirty"] = False
    path.write_text(json.dumps(body), encoding="utf-8")
    project = {
        "id": PID,
        "title": "Synthetic sample bill",
        "label": "synthetic sample (illustrative)",
        "published_run_id": job.name,
        "archived_run_ids": [],
    }
    (folder / "project.json").write_text(json.dumps(project), encoding="utf-8")
    return ws


def test_only_a_lock_sha_makes_a_run_real() -> None:
    assert data_kind_of("ab" * 32) == "real"
    # A trailing newline or any text around the 64 hex digits is not a lock sha.
    padded = ("ab" * 32 + "\n", "\n" + "ab" * 32, " " + "ab" * 32, "ab" * 32 + "0")
    for not_a_lock in (None, "", "ab" * 31, "AB" * 32, 7, *padded):
        assert data_kind_of(not_a_lock) == "synthetic"


def test_a_synthetic_run_is_refused_without_the_flag(tmp_path: Path, job: Path) -> None:
    ws, out = _workspace(tmp_path, job), tmp_path / "site"
    with pytest.raises(ExportRefused, match="synthetic"):
        publish_site(ws, out, _config(tmp_path))
    assert not out.exists()  # nothing written
    assert not [p for p in tmp_path.iterdir() if p.name.startswith(".site.tmp-")]


def test_a_synthetic_run_published_with_the_flag_says_so_everywhere(
    tmp_path: Path, job: Path
) -> None:
    ws, out = _workspace(tmp_path, job), tmp_path / "site"
    publish_site(ws, out, _config(tmp_path), allow_synthetic=True)
    site = json.loads((out / MANIFEST_FILE).read_text(encoding="utf-8"))
    assert [r["data_kind"] for r in site["runs"]] == ["synthetic"]
    run = out / RUNS_DIR / job.name
    assert json.loads((run / SOURCE_FILE).read_text())["data_kind"] == "synthetic"
    assert json.loads((run / RUN_FILE).read_text())["run"]["data_kind"] == "synthetic"


def test_a_real_run_states_real_in_publish_source_and_run_json(
    tmp_path: Path, job: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The static site labels a run unless publish.json AND run.json both say real
    # (staticSource.ts notReal), so a real run must say real in all three files.
    monkeypatch.setattr(publish, "data_kind_of", lambda _lock: "real")
    ws, out = _workspace(tmp_path, job), tmp_path / "site"
    publish_site(ws, out, _config(tmp_path))
    site = json.loads((out / MANIFEST_FILE).read_text(encoding="utf-8"))
    assert [r["data_kind"] for r in site["runs"]] == ["real"]
    run = out / RUNS_DIR / job.name
    assert json.loads((run / SOURCE_FILE).read_text())["data_kind"] == "real"
    assert json.loads((run / RUN_FILE).read_text())["run"]["data_kind"] == "real"


def test_a_run_file_set_without_a_data_kind_counts_as_synthetic(
    tmp_path: Path, job: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def files(project_id: str, folder: Path, k: int) -> dict[str, bytes]:
        del folder, k
        return {SOURCE_FILE: dumps({"project_id": project_id})}

    monkeypatch.setattr(publish, "run_payload", files)
    ws = _workspace(tmp_path, job)
    with pytest.raises(ExportRefused, match="synthetic"):
        publish_site(ws, tmp_path / "site", _config(tmp_path))


def test_a_real_run_needs_no_flag(
    tmp_path: Path, job: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def files(project_id: str, folder: Path, k: int) -> dict[str, bytes]:
        del folder, k
        return {SOURCE_FILE: dumps({"project_id": project_id, "data_kind": "real"})}

    monkeypatch.setattr(publish, "run_payload", files)
    ws, out = _workspace(tmp_path, job), tmp_path / "site"
    publish_site(ws, out, _config(tmp_path))
    site = json.loads((out / MANIFEST_FILE).read_text(encoding="utf-8"))
    assert [r["data_kind"] for r in site["runs"]] == ["real"]


def test_the_cli_and_make_take_the_flag(tmp_path: Path, job: Path) -> None:
    ws, cfg = _workspace(tmp_path, job), _config(tmp_path)
    base = [sys.executable, "-m", "b2p.cli", "publish", "--workspace", str(ws)]
    base += ["--config", str(cfg), "--out"]
    # b2p.io.spawn (posix_spawn): a forked child segfaults on macOS after the fixture
    no = spawn([*base, str(tmp_path / "a")], timeout=300)
    assert no.returncode == 1 and b"--allow-synthetic" in no.stderr
    yes = spawn([*base, str(tmp_path / "b"), "--allow-synthetic"], timeout=300)
    assert yes.returncode == 0, yes.stderr
    make = (ROOT / "Makefile").read_text(encoding="utf-8")
    assert "$(if $(PUBLISH_ALLOW_SYNTHETIC),--allow-synthetic,)" in make
