"""D-1.34 (lead queue, 2026-11-23): a real run made on a dirty tree (its manifest
records git_dirty true) is refused by the publish, so no published number comes from
uncommitted code; a clean real run and an unknown (no git) run still publish.
Session V20-complete made these tests; the store is the synthetic sample, stamped real.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from b2p.grid_export import ExportRefused
from b2p.publish import publish_site
from test_publish_run import FIXTURE_K, PID, _config, _workspace
from test_publish_run import job as job  # the module fixture: one sample run

FAKE_LOCK = "ab" * 32  # a well-formed lock sha, so data_kind_of says "real"


def _stamped(tmp: Path, job: Path, dirty: bool | None) -> Path:
    ws = _workspace(tmp, job)
    path = ws / "projects" / PID / "runs" / job.name / "manifest.json"
    body = json.loads(path.read_text(encoding="utf-8"))
    body["lock_sha"], body["git_dirty"] = FAKE_LOCK, dirty
    path.write_text(json.dumps(body), encoding="utf-8")
    return ws


def test_a_real_run_made_on_a_dirty_tree_is_refused(tmp_path: Path, job: Path) -> None:
    ws = _stamped(tmp_path, job, True)
    out = tmp_path / "site"
    with pytest.raises(ExportRefused, match="dirty tree") as caught:
        publish_site(ws, out, _config(tmp_path, FIXTURE_K))
    assert job.name in str(caught.value) and "commit" in str(caught.value)
    assert not out.exists()  # refused before the swap: nothing written


@pytest.mark.parametrize("dirty", [False, None])
def test_a_clean_or_unknown_real_run_still_publishes(
    tmp_path: Path, job: Path, dirty: bool | None
) -> None:
    ws = _stamped(tmp_path, job, dirty)
    out = tmp_path / "site"
    result = publish_site(ws, out, _config(tmp_path, FIXTURE_K))
    assert result.run_ids == (job.name,)


def test_allow_synthetic_does_not_let_a_dirty_real_run_through(
    tmp_path: Path, job: Path
) -> None:
    ws = _stamped(tmp_path, job, True)
    with pytest.raises(ExportRefused, match="dirty tree"):
        publish_site(
            ws, tmp_path / "site", _config(tmp_path, FIXTURE_K), allow_synthetic=True
        )


def test_b2p_publish_exits_1_and_names_the_dirty_run(
    tmp_path: Path, job: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from b2p.cli import main

    ws = _stamped(tmp_path, job, True)
    argv = ["publish", "--workspace", str(ws), "--out", str(tmp_path / "site")]
    assert main([*argv, "--config", str(_config(tmp_path, FIXTURE_K))]) == 1
    err = capsys.readouterr().err
    assert "dirty tree" in err and job.name in err
    assert not (tmp_path / "site").exists()
