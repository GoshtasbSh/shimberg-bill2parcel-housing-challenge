# These tests check that a deterministic run.json is byte-stable (V21 WP1 FIX round 2,
# checker item 1): dicts that scenario threads fill (option_switch, timings_s) are
# written in sorted key order, so two runs of the same inputs give the same bytes
# once the start time and the timing values are masked. Session V21 made them; the
# store is the clearly synthetic sample.
import json
from pathlib import Path
from typing import Any

import pytest
from b2p.pipeline import run_deterministic, sorted_tree
from synth_store import build_sample

SCENARIOS = [
    "fees-benchmark",
    "parking-benchmark",
    "adu-benchmark",
    "missing-middle-benchmark",
]


@pytest.fixture(scope="module", autouse=True)
def _class_baseline(class_baseline_module: Path) -> Path:
    return class_baseline_module


def _masked(text: str) -> str:
    run: dict[str, Any] = json.loads(text)
    run["started_utc"] = "masked"
    run["timings_s"] = dict.fromkeys(run["timings_s"], 0)
    return json.dumps(run, indent=2)


def test_two_runs_give_the_same_run_json_bytes(tmp_path: Path) -> None:
    data = build_sample(tmp_path / "data")
    texts = [
        (
            run_deterministic([11, 12], SCENARIOS, tmp_path / f"o{i}", data)
            / "run.json"
        ).read_text(encoding="utf-8")
        for i in range(3)
    ]
    assert _masked(texts[0]) == _masked(texts[1]) == _masked(texts[2])
    timings = list(json.loads(texts[0])["timings_s"])
    assert timings == sorted(timings)


def test_sorted_tree_sorts_every_nested_mapping() -> None:
    tree = {"b": {"z": 1, "a": {"y": 2, "c": 3}}, "a": [{"q": 1, "p": 2}]}
    got = sorted_tree(tree)
    assert json.dumps(got) == json.dumps(
        {"a": [{"p": 2, "q": 1}], "b": {"a": {"c": 3, "y": 2}, "z": 1}}
    )


# --- WP2 (checker on WP1 FIX): a non-empty option_switch, CLI timings, git_dirty ----


def _keys_sorted(tree: Any) -> bool:
    if isinstance(tree, dict):
        return list(tree) == sorted(tree) and all(map(_keys_sorted, tree.values()))
    if isinstance(tree, list):
        return all(map(_keys_sorted, tree))
    return True


def test_a_non_empty_option_switch_is_written_in_sorted_key_order(
    tmp_path: Path,
) -> None:
    data = build_sample(tmp_path / "data", sales=True)  # the for-sale path switches
    run = json.loads(
        (
            run_deterministic([11, 12], SCENARIOS, tmp_path / "o", data) / "run.json"
        ).read_text(encoding="utf-8")
    )
    switch = run["option_switch"]
    assert switch and any(rows for side in switch.values() for rows in side.values())
    assert _keys_sorted(switch)


def test_the_cli_prints_timings_in_run_order(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from b2p import cli, pipeline

    def fake(*args: Any, timings: dict[str, float] | None = None, **kw: Any) -> Path:
        folder = tmp_path / "run"
        folder.mkdir()
        ran = {"read parcels": 1.0, "eligibility": 2.0, "aggregate": 3.0}
        (folder / "run.json").write_text(
            json.dumps({"scenarios": [], "timings_s": sorted_tree(ran)}),
            encoding="utf-8",
        )
        assert timings is not None
        timings.update(ran)
        return folder

    monkeypatch.setattr(pipeline, "run_deterministic", fake)
    assert cli.main(["run", "deterministic", "--counties", "11", "--out",
                     str(tmp_path)]) == 0  # fmt: skip
    lines = [x.strip() for x in capsys.readouterr().out.splitlines() if " s" in x]
    assert [x.split(":")[0] for x in lines] == ["read parcels", "eligibility",
                                                "aggregate"]  # fmt: skip


def _git(repo: Path, *argv: str) -> None:
    import shutil
    import subprocess

    git = shutil.which("git")
    assert git is not None
    subprocess.run(  # noqa: S603 - fixed git argv; posix_spawn (no fork)
        [git, "-C", str(repo), *argv], check=True, capture_output=True,
        close_fds=False,
    )  # fmt: skip


def test_git_dirty_tells_committed_code_from_changed_code(tmp_path: Path) -> None:
    from b2p.pipeline import git_dirty

    repo = tmp_path / "repo"
    (repo / "engine").mkdir(parents=True)
    (repo / "engine" / "a.py").write_text("x = 1\n", encoding="utf-8")
    _git(repo, "init", "-q")
    _git(repo, "add", "-A")
    _git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "a")
    assert git_dirty(repo) is False
    (repo / "docs" / "design").mkdir(parents=True)
    (repo / "docs" / "design" / "n.md").write_text("private\n", encoding="utf-8")
    assert git_dirty(repo) is False  # untracked docs never feed a run
    (repo / "engine" / "b.py").write_text("y = 2\n", encoding="utf-8")
    assert git_dirty(repo) is True  # untracked code does
    (repo / "engine" / "b.py").unlink()
    (repo / "engine" / "a.py").write_text("x = 2\n", encoding="utf-8")
    assert git_dirty(repo) is True
    assert git_dirty(tmp_path / "none") is None


def test_run_json_has_git_dirty_next_to_git_commit(tmp_path: Path) -> None:
    data = build_sample(tmp_path / "data")
    run = json.loads(
        (
            run_deterministic([11], SCENARIOS[:1], tmp_path / "o", data) / "run.json"
        ).read_text(encoding="utf-8")
    )
    keys = list(run)
    assert isinstance(run["git_dirty"], bool)
    assert keys.index("git_dirty") == keys.index("git_commit") + 1


def test_git_dirty_never_moves_the_run_hash(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from b2p import pipeline

    data = build_sample(tmp_path / "data")
    got = {}
    for dirty in (False, True):
        monkeypatch.setattr(pipeline, "git_dirty", lambda repo, d=dirty: d)
        out = tmp_path / f"o{dirty}"
        run = json.loads(
            (run_deterministic([11], SCENARIOS[:1], out, data) / "run.json").read_text(
                encoding="utf-8"
            )
        )
        assert run["git_dirty"] is dirty
        got[dirty] = run["run_hash"]
    assert got[False] == got[True]


def test_the_git_worker_thread_does_not_outlive_its_call() -> None:
    """Found by V23: a lingering b2p-git worker made any later fork of the process
    (a test's subprocess.run after a run) crash on macOS. The thread ends once the
    git call returns."""
    import threading
    import time

    from b2p.pipeline import git_dirty_soon

    git_dirty_soon().result()
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline:
        if not any(t.name.startswith("b2p-git") for t in threading.enumerate()):
            break
        time.sleep(0.01)
    assert not any(t.name.startswith("b2p-git") for t in threading.enumerate())


def test_the_data_lock_git_read_spawns_without_fork(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Found by V23: a fork of a process that ran the 2.x engine can crash before
    exec on macOS (retention's git already avoids it); datalock's git read uses
    posix_spawn too (absolute git, close_fds=False)."""
    import subprocess
    from types import SimpleNamespace

    from b2p import datalock

    seen: list[dict[str, object]] = []

    def fake(args: list[str], **kw: object) -> object:
        seen.append({"exe": args[0], **kw})
        return SimpleNamespace(returncode=1, stdout=b"")

    monkeypatch.setattr(subprocess, "run", fake)
    assert datalock._head_lock() is None
    (call,) = seen
    assert call["close_fds"] is False and str(call["exe"]).startswith("/")
