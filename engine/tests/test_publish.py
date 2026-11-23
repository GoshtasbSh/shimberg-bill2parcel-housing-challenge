"""Tests for the static-site publish core (WD-4, ARCH-19, lead Q2 binding note): k null
refuses every publish path before anything is read or written; only each project's
published_run_id goes out, with the published-bills list. Session V27 (WP1b core)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from b2p import grid_export as ge
from b2p import publish
from b2p.cli import main
from b2p.grid_export import CONFIG_PATH, ExportRefused, dumps
from b2p.publish import BILLS_FILE, MANIFEST_FILE, RUNS_DIR, SOURCE_FILE, publish_site

FIXTURE_K = 5  # fixture value only; the real k is NOT FOUND until counsel


@pytest.fixture(autouse=True)
def _source_only(monkeypatch: pytest.MonkeyPatch) -> None:
    # These run folders are stubs (manifest "{}"); the real payload (run.json from a
    # job's Figures, WP1c) is tested on a real run in test_publish_run.py.
    def files(project_id: str, folder: Path, k: int | None) -> dict[str, bytes]:
        del folder, k
        # V23: the stubs stand for real runs, so the no-flag path is what is tested
        return {SOURCE_FILE: dumps({"project_id": project_id, "data_kind": "real"})}

    monkeypatch.setattr(publish, "run_payload", files)


def _config(tmp: Path, k: int | None) -> Path:
    path = tmp / "publish.yaml"
    path.write_text("k: null\n" if k is None else f"k: {k}\n", encoding="utf-8")
    return path


def _project(ws: Path, pid: str, published: str | None, runs: list[str]) -> None:
    folder = ws / "projects" / pid
    for run_id in runs:
        (folder / "runs" / run_id).mkdir(parents=True)
        (folder / "runs" / run_id / "manifest.json").write_text("{}", encoding="utf-8")
    folder.mkdir(parents=True, exist_ok=True)
    project = {
        "id": pid,
        "title": f"Title {pid}",
        "created_at": "2026-11-19T00:00:00Z",
        "label": f"label-{pid}",
        "published_run_id": published,
        "archived_run_ids": [r for r in runs if r != published],
    }
    (folder / "project.json").write_text(json.dumps(project), encoding="utf-8")


@pytest.fixture
def ws(tmp_path: Path) -> Path:
    w = tmp_path / "workspace"
    _project(w, "b-bill", "run-b2", ["run-b1", "run-b2"])
    _project(w, "a-bill", "run-a1", ["run-a1"])
    _project(w, "c-draft", None, ["run-c1"])
    return w


# Lead decision 2026-11-22 (item 3): k null publishes the site without the 1 km grid --


def test_k_null_publishes_without_a_grid(tmp_path: Path, ws: Path) -> None:
    # ARCH-19's small-cell rule governs grid cells only: with k unset the site goes out
    # with k null and the grid labelled not published, and no grid file is written
    out = tmp_path / "site"
    result = publish_site(ws, out, _config(tmp_path, None))
    assert result.k is None and result.run_ids == ("run-a1", "run-b2")
    site = json.loads((out / MANIFEST_FILE).read_bytes())
    assert site["k"] is None
    assert site["grid"] == "not published: small-cell limit not set"
    assert not [p for p in out.rglob("*") if "grid" in p.name]


def test_a_set_k_publishes_no_grid_label(tmp_path: Path, ws: Path) -> None:
    out = tmp_path / "site"
    publish_site(ws, out, _config(tmp_path, FIXTURE_K))
    site = json.loads((out / MANIFEST_FILE).read_bytes())
    assert site["k"] == FIXTURE_K and "grid" not in site


def test_a_grid_export_still_refuses_with_k_null() -> None:
    # any grid export keeps calling required_k: no cell ever ships without k
    with pytest.raises(ExportRefused, match="NOT FOUND"):
        ge.PublishConfig(k=None).required_k()
    with pytest.raises(ExportRefused, match="k must be"):
        ge.plan_suppression([], None)


@pytest.mark.parametrize("k", [0, 1, -1])
def test_k_below_two_refuses_before_reading_or_writing(
    tmp_path: Path, ws: Path, k: int
) -> None:
    out = tmp_path / "site"
    with pytest.raises(ExportRefused, match=">= 2"):
        publish_site(ws, out, _config(tmp_path, k))
    assert not out.exists()
    with pytest.raises(ExportRefused, match=">= 2"):  # refused before any read
        publish_site(tmp_path / "no-such-workspace", out, _config(tmp_path, k))
    assert not out.exists()


def test_cli_publishes_while_k_is_null(
    tmp_path: Path, ws: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "site"
    args = ["publish", "--workspace", str(ws), "--out", str(out)]
    code = main([*args, "--config", str(_config(tmp_path, None))])
    assert code == 0
    printed = capsys.readouterr().out
    assert "k null" in printed and "grid not published" in printed
    assert (out / BILLS_FILE).is_file()


def test_cli_default_config_is_the_repo_file_and_publishes_without_a_grid(
    tmp_path: Path, ws: Path
) -> None:
    # The repo file holds k: null until the team lead sets k with counsel; when that
    # happens this test must change with it (never a default k in code).
    assert CONFIG_PATH.name == "publish.yaml"
    out = tmp_path / "site"
    assert main(["publish", "--workspace", str(ws), "--out", str(out)]) == 0
    assert json.loads((out / MANIFEST_FILE).read_bytes())["k"] is None


def _files(out: Path) -> dict[Path, bytes]:
    return {p.relative_to(out): p.read_bytes() for p in out.rglob("*") if p.is_file()}


def test_a_refusal_leaves_the_previous_publish_untouched(
    tmp_path: Path, ws: Path
) -> None:
    out = tmp_path / "site"
    publish_site(ws, out, _config(tmp_path, FIXTURE_K))
    before = _files(out)
    with pytest.raises(ExportRefused):
        publish_site(ws, out, _config(tmp_path, 1))
    assert _files(out) == before


# WD-4: published_run_id only, plus the published-bills list ---------------------------


def test_only_each_projects_published_run_goes_out(tmp_path: Path, ws: Path) -> None:
    out = tmp_path / "site"
    result = publish_site(ws, out, _config(tmp_path, FIXTURE_K))
    assert result.run_ids == ("run-a1", "run-b2")
    assert sorted(p.name for p in (out / RUNS_DIR).iterdir()) == ["run-a1", "run-b2"]
    manifest = json.loads((out / MANIFEST_FILE).read_bytes())
    assert manifest["k"] == FIXTURE_K
    assert [r["run_id"] for r in manifest["runs"]] == ["run-a1", "run-b2"]


def test_published_bills_list(tmp_path: Path, ws: Path) -> None:
    out = tmp_path / "site"
    publish_site(ws, out, _config(tmp_path, FIXTURE_K))
    bills = json.loads((out / BILLS_FILE).read_bytes())
    assert bills == {
        "bills": [
            {
                "project_id": "a-bill",
                "title": "Title a-bill",
                "label": "label-a-bill",
                "run_id": "run-a1",
            },
            {
                "project_id": "b-bill",
                "title": "Title b-bill",
                "label": "label-b-bill",
                "run_id": "run-b2",
            },
        ]
    }


def test_a_published_run_without_its_folder_is_refused(
    tmp_path: Path, ws: Path
) -> None:
    _project(ws, "d-gone", "run-d9", [])
    out = tmp_path / "site"
    with pytest.raises(ExportRefused, match="run-d9"):
        publish_site(ws, out, _config(tmp_path, FIXTURE_K))
    assert not out.exists()


def test_a_run_id_that_leaves_its_folder_is_refused(tmp_path: Path, ws: Path) -> None:
    _project(ws, "e-bad", "../../a-bill/runs/run-a1", [])
    with pytest.raises(ExportRefused, match="run id"):
        publish_site(ws, tmp_path / "site", _config(tmp_path, FIXTURE_K))


def test_an_out_folder_that_is_not_a_publish_is_never_replaced(
    tmp_path: Path, ws: Path
) -> None:
    out = tmp_path / "site"
    out.mkdir()
    (out / "notes.txt").write_text("keep me", encoding="utf-8")
    with pytest.raises(ExportRefused, match="not a publish folder"):
        publish_site(ws, out, _config(tmp_path, FIXTURE_K))
    assert (out / "notes.txt").read_text(encoding="utf-8") == "keep me"


def test_publish_is_deterministic_and_replaces_the_old_site(
    tmp_path: Path, ws: Path
) -> None:
    out = tmp_path / "site"
    publish_site(ws, out, _config(tmp_path, FIXTURE_K))
    first = _files(out)
    publish_site(ws, out, _config(tmp_path, FIXTURE_K))
    assert _files(out) == first
    assert not [p for p in tmp_path.iterdir() if p.name.startswith(".")]


def test_cli_publishes_with_a_fixture_k(
    tmp_path: Path, ws: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "site"
    args = ["publish", "--workspace", str(ws), "--out", str(out)]
    assert main([*args, "--config", str(_config(tmp_path, FIXTURE_K))]) == 0
    assert "2 published runs" in capsys.readouterr().out
    assert (out / BILLS_FILE).is_file()


# Lead checker edges on 37a20076 ------------------------------------------------------


def test_out_and_workspace_may_not_nest(tmp_path: Path, ws: Path) -> None:
    cfg = _config(tmp_path, FIXTURE_K)
    with pytest.raises(ExportRefused, match="nest"):
        publish_site(ws, ws / "site", cfg)  # out inside the workspace
    assert not (ws / "site").exists()
    with pytest.raises(ExportRefused, match="nest"):
        publish_site(ws, ws.parent, cfg)  # the workspace inside out
    with pytest.raises(ExportRefused, match="nest"):
        publish_site(ws, ws, cfg)
    assert (ws / "projects" / "a-bill" / "project.json").is_file()


def test_an_id_with_a_trailing_newline_is_refused(tmp_path: Path, ws: Path) -> None:
    _project(ws, "f-nl", "run-f1\n", ["run-f1\n"])
    with pytest.raises(ExportRefused, match="bad run id"):
        publish_site(ws, tmp_path / "site", _config(tmp_path, FIXTURE_K))


@pytest.mark.parametrize("text", ["{not json", "[1, 2]", '"a string"', ""])
def test_a_malformed_project_file_is_refused_not_a_traceback(
    tmp_path: Path, ws: Path, text: str
) -> None:
    folder = ws / "projects" / "g-bad"
    folder.mkdir()
    (folder / "project.json").write_text(text, encoding="utf-8")
    with pytest.raises(ExportRefused, match="project.json"):
        publish_site(ws, tmp_path / "site", _config(tmp_path, FIXTURE_K))


def test_run_ids_differing_only_in_case_are_refused(tmp_path: Path, ws: Path) -> None:
    _project(ws, "h-one", "Run-X", ["Run-X"])
    _project(ws, "i-two", "run-x", ["run-x"])
    with pytest.raises(ExportRefused, match="published twice"):
        publish_site(ws, tmp_path / "site", _config(tmp_path, FIXTURE_K))


def test_a_crash_mid_build_leaves_the_previous_site_and_no_temp_folder(
    tmp_path: Path, ws: Path
) -> None:
    # Lead checker 2026-11-22: a failure while the run files are written must keep
    # the old site byte-identical and leave no .site.tmp-* sibling.
    out = tmp_path / "site"
    cfg = _config(tmp_path, FIXTURE_K)
    publish_site(ws, out, cfg)
    before = _files(out)
    calls = 0

    def crash(project_id: str, folder: Path, k: int) -> dict[str, bytes]:
        nonlocal calls
        calls += 1
        if calls == 2:  # the first run's files are written, then the build dies
            raise OSError(28, "No space left on device")
        return {"source.json": b"{}"}

    with pytest.raises(OSError):
        publish_site(ws, out, cfg, run_files=crash, allow_synthetic=True)
    assert calls == 2
    assert _files(out) == before
    assert not list(tmp_path.glob(".site.tmp-*"))
    assert not list(tmp_path.glob(".site*-old"))


def test_a_run_file_name_that_leaves_its_folder_is_refused(
    tmp_path: Path, ws: Path
) -> None:
    # Lead checker H2 on 8027c02: the run_files containment guard, tested.
    out = tmp_path / "site"

    def escape(project_id: str, folder: Path, k: int) -> dict[str, bytes]:
        del project_id, folder, k
        return {"../x": b"1"}

    with pytest.raises(ExportRefused, match="leaves its folder"):
        publish_site(
            ws,
            out,
            _config(tmp_path, FIXTURE_K),
            run_files=escape,
            allow_synthetic=True,
        )
    assert not out.exists()
    assert not list(tmp_path.glob(".site.tmp-*"))
    assert not list(tmp_path.rglob("x"))
