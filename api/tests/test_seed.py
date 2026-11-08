"""Tests for seed_sample, which builds the synthetic sample workspace for `make api`.

Session 08 made them. One seed runs per module into a temp sample folder (it builds a
store, compiles, commits and runs, so it is the slow part); the refusals use their own
temp folders and stop before any work.
"""

import dataclasses
import os
import socket
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from b2p.runnames import DEFAULT_SCENARIOS
from b2p_api import store
from b2p_api.app import (
    LOCK_HELD,
    REPO,
    SAMPLE_LABEL,
    Settings,
    label_for,
    main,
    seed_sample,
    workspace_lock,
)
from b2p_api.jobs import Job

LLM_VARS = ("B2P_LLM_BASE_URL", "B2P_LLM_API_KEY", "B2P_LLM_MODEL")
ENGINE_TESTS = str(REPO / "engine" / "tests")
SYNTH_MODULES = ("synth_store", "synth_parcels")


def fingerprint(root: Path) -> dict[str, tuple[int, int]]:
    """Map every file under root (no __pycache__) to its size and mtime."""
    out: dict[str, tuple[int, int]] = {}
    if not root.exists():
        return out
    for path in sorted(root.rglob("*")):
        if "__pycache__" in path.parts or not path.is_file():
            continue
        st = path.stat()
        out[str(path.relative_to(root))] = (st.st_size, st.st_mtime_ns)
    return out


def entries(root: Path) -> dict[str, int]:
    """Map the names of the entries directly in root to their mtimes."""
    if not root.exists():
        return {}
    return {e.name: e.stat(follow_symlinks=False).st_mtime_ns for e in os.scandir(root)}


def sample_settings(root: Path, **changes: object) -> Settings:
    """Settings for a sample folder at root, as load_settings would give in sample
    mode, with a model env file that does not exist."""
    data = root / "data"
    s = Settings(
        workspace=root,
        sample=True,
        data_dir=data,
        layers_dir=root / "layers",
        assumptions=data / "test-inputs" / "illustrative.yaml",
        origins=("http://localhost:5173",),
        env_file=root.parent / "no-such.env",
        counties=(11,),
        label=label_for(data),
        statute_cache=data / "statutes",
        recordings_dir=REPO / "engine/tests/fixtures/compiler/recordings",
        summary_recordings_dir=root.parent / "summaries",
    )
    return dataclasses.replace(s, **changes)  # type: ignore[arg-type]


def isolate(mp: pytest.MonkeyPatch, s: Settings) -> None:
    for name in LLM_VARS:
        mp.delenv(name, raising=False)
    mp.setenv("B2P_DATA_DIR", str(s.data_dir))
    mp.setenv("B2P_LAYERS_DIR", str(s.layers_dir))


class Seeded:
    """What the one module seed left behind, with the facts recorded around it."""

    def __init__(self, root: Path, s: Settings) -> None:
        self.root = root
        self.settings = s
        self.repo_layers_before = fingerprint(REPO / "layers")
        self.repo_runs_before = entries(REPO / "workspace" / "runs")
        self.synth_imported_during = False
        self.engine_tests_on_path_during = False
        self.forks: list[object] = []


@pytest.fixture(scope="module")
def seeded(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Seeded]:
    """Seed one temp sample folder with engine/tests off sys.path and the synthetic
    modules evicted, so the store can only come from the subprocess."""
    root = tmp_path_factory.mktemp("seed") / "sample"
    s = sample_settings(root)
    out = Seeded(root, s)
    saved_path = list(sys.path)
    saved_modules = {n: sys.modules.pop(n) for n in SYNTH_MODULES if n in sys.modules}
    with pytest.MonkeyPatch.context() as mp:
        isolate(mp, s)

        def no_fork(*args: object, **kwargs: object) -> None:
            out.forks.append(args[0] if args else None)
            raise AssertionError("seed_sample started a child process with fork")

        mp.setattr(subprocess, "_fork_exec", no_fork)
        sys.path[:] = [
            p for p in sys.path if Path(p or ".").resolve() != Path(ENGINE_TESTS)
        ]
        try:
            out.engine_tests_on_path_during = ENGINE_TESTS in sys.path
            seed_sample(s, sample_root=root)
            out.synth_imported_during = any(n in sys.modules for n in SYNTH_MODULES)
        finally:
            sys.path[:] = saved_path
            sys.modules.update(saved_modules)
        yield out


def only_project(seeded: Seeded) -> store.Project:
    projects = store.list_projects(seeded.settings)
    assert len(projects) == 1, projects
    return projects[0][0]


def test_seed_sample_builds_a_project_with_one_committed_version_and_a_done_run_with_the_five_benchmarks(  # noqa: E501
    seeded: Seeded,
) -> None:
    from b2p_api.runs import list_runs, read_manifest

    project = only_project(seeded)
    assert [v.version for v in project.rules_versions] == ["1.0.0"]
    runs = list_runs(project.id, seeded.settings)
    assert len(runs) == 1
    manifest = read_manifest(
        store.project_dir(seeded.settings, project.id) / "runs" / runs[0].run_id
    )
    assert set(DEFAULT_SCENARIOS) <= set(manifest.scenarios)
    assert len(manifest.scenarios) == len(DEFAULT_SCENARIOS) + 1
    assert (manifest.draws, manifest.seed) == (16, 3)
    jobs = [
        Job.model_validate_json(p.read_bytes())
        for p in (seeded.root / "jobs").glob("*.json")
    ]
    assert sorted((j.kind, j.state) for j in jobs) == [
        ("compile", "done"),
        ("run", "done"),
    ]


# Session V09 (A2-4): the rule ids the removed bulk approval approved and the seed
# then rejected, recorded by running seed_sample before the removal (2026-11-07).
RECORDED_APPROVED = ["r002", "r003", "r004", "r005"]
RECORDED_REJECTED = ["r001", "r006"]


def test_the_seeded_draft_keeps_the_recorded_approved_and_rejected_rule_sets(
    seeded: Seeded,
) -> None:
    from b2p_api import review
    from b2p_api.app import SEED_APPROVE, SEED_REVIEWER

    assert list(SEED_APPROVE) == RECORDED_APPROVED
    rules = review.get_draft(only_project(seeded).id, seeded.settings).rules_file.rules
    by_status = {
        status: sorted(r.id for r in rules if r.status == status)
        for status in ("approved", "rejected", "pending", "edited")
    }
    assert by_status == {
        "approved": RECORDED_APPROVED,
        "rejected": RECORDED_REJECTED,
        "pending": [],
        "edited": [],
    }
    assert {(r.reviewer, r.reviewed_at is not None) for r in rules} == {
        (SEED_REVIEWER, True)
    }


def test_seed_sample_builds_the_store_in_a_subprocess_without_engine_tests_on_sys_path(
    seeded: Seeded,
) -> None:
    assert not seeded.engine_tests_on_path_during
    assert not seeded.synth_imported_during
    assert (seeded.root / "data" / "b2p.duckdb").is_file()
    assert (seeded.root / "data" / "test-inputs" / "illustrative.yaml").is_file()


def test_seed_sample_starts_its_child_processes_with_posix_spawn_never_fork(
    seeded: Seeded,
) -> None:
    assert seeded.forks == []
    assert (seeded.root / "data" / "b2p.duckdb").is_file()


def test_seed_sample_copies_layers_into_the_workspace_and_leaves_the_repo_layers_alone(
    seeded: Seeded,
) -> None:
    copied = fingerprint(seeded.root / "layers")
    repo = fingerprint(REPO / "layers")
    assert set(copied) == set(repo)
    assert "index.yaml" in copied
    assert repo == seeded.repo_layers_before


def test_seed_sample_refuses_a_workspace_that_is_not_the_sample_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "sample"
    s = sample_settings(root, workspace=tmp_path / "elsewhere")
    isolate(monkeypatch, s)
    with pytest.raises(ValueError, match="sample folder"):
        seed_sample(s, sample_root=root)
    assert not root.exists() and not (tmp_path / "elsewhere").exists()


def test_seed_sample_refuses_settings_that_are_not_in_sample_mode(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "sample"
    s = sample_settings(root, sample=False)
    isolate(monkeypatch, s)
    with pytest.raises(ValueError, match="sample mode"):
        seed_sample(s, sample_root=root)
    assert not root.exists()


def test_seed_sample_refuses_a_data_folder_outside_the_sample_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "sample"
    real = tmp_path / "real-data"
    s = sample_settings(root, data_dir=real)
    isolate(monkeypatch, s)
    with pytest.raises(ValueError, match="data folder"):
        seed_sample(s, sample_root=root)
    assert not root.exists() and not real.exists()


def test_seed_sample_refuses_a_layers_folder_outside_the_sample_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "sample"
    s = sample_settings(root, layers_dir=REPO / "layers")
    isolate(monkeypatch, s)
    with pytest.raises(ValueError, match="layers folder"):
        seed_sample(s, sample_root=root)
    assert not root.exists()


def test_seed_sample_twice_does_nothing_the_second_time(
    seeded: Seeded, monkeypatch: pytest.MonkeyPatch
) -> None:
    isolate(monkeypatch, seeded.settings)
    before = fingerprint(seeded.root)
    seed_sample(seeded.settings, sample_root=seeded.root)
    after = fingerprint(seeded.root)
    assert after == before


def test_the_sample_project_is_labeled_illustrative(seeded: Seeded) -> None:
    project = only_project(seeded)
    assert project.label == SAMPLE_LABEL
    assert "illustrative" in project.title


def test_seed_sample_never_touches_workspace_runs(seeded: Seeded) -> None:
    assert entries(REPO / "workspace" / "runs") == seeded.repo_runs_before


def real_workspace_env(tmp_path: Path, mp: pytest.MonkeyPatch) -> Path:
    """Point the process at a temp real workspace (no model, temp data and layers)."""
    workspace = tmp_path / "ws"
    for name in LLM_VARS:
        mp.delenv(name, raising=False)
    for folder in (workspace, tmp_path / "data", tmp_path / "layers"):
        folder.mkdir()
    mp.setenv("B2P_WORKSPACE", str(workspace))
    mp.setenv("B2P_DATA_DIR", str(tmp_path / "data"))
    mp.setenv("B2P_LAYERS_DIR", str(tmp_path / "layers"))
    mp.setenv("B2P_API_ENV_FILE", str(tmp_path / "no-such.env"))
    return workspace


def test_the_seed_sample_command_refuses_a_real_workspace(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    real_workspace_env(tmp_path, monkeypatch)
    assert main(["seed-sample"]) == 2
    assert "sample mode" in capsys.readouterr().err
    assert not (tmp_path / "ws" / "projects").exists()


def test_serve_refuses_a_port_that_is_in_use_with_a_plain_reason(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    real_workspace_env(tmp_path, monkeypatch)
    with socket.socket() as taken:
        taken.bind(("127.0.0.1", 0))
        taken.listen()
        port = taken.getsockname()[1]
        assert main(["serve", "--port", str(port)]) == 1
    assert f"port {port} is in use" in capsys.readouterr().err


def test_serve_refuses_a_workspace_another_server_holds_with_the_lock_reason(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    workspace = real_workspace_env(tmp_path, monkeypatch)
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    with workspace_lock(workspace):
        assert main(["serve", "--port", str(port)]) == 1
    assert LOCK_HELD in capsys.readouterr().err


# runpy warns that b2p_api.app is already imported; a real `python -m` run starts clean.
@pytest.mark.filterwarnings("ignore:'b2p_api.app' found in sys.modules")
def test_python_dash_m_serve_answers_a_refusal_from_a_router_with_its_own_status(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import runpy

    import b2p_api.app
    import uvicorn

    real_workspace_env(tmp_path, monkeypatch)
    served: list[object] = []
    monkeypatch.setattr(uvicorn, "run", lambda app, **_: served.append(app))
    monkeypatch.setattr(sys, "argv", ["b2p_api.app", "serve", "--port", "0"])
    with pytest.raises(SystemExit) as ended:
        runpy.run_module("b2p_api.app", run_name="__main__", alter_sys=True)
    assert ended.value.code == 0
    (app,) = served
    # The routers raise b2p_api.app.Refusal, not a __main__ copy of the class.
    assert b2p_api.app.Refusal in app.exception_handlers  # type: ignore[attr-defined]
