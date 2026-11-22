"""Tests that the bench tests never read the real repo's git state or real lock paths
(lead checker H4, 2026-11-22: 9 bench failures once, under a busy or slow shared .git).
Session V27 made them; conftest points the bench at a throwaway repo per test."""

from __future__ import annotations

from pathlib import Path

from b2p.io import spawn

from bench import lock, machine

REAL = Path(__file__).resolve().parents[2]


def _git(repo: Path, *args: str) -> str:
    out = spawn(["git", "-C", str(repo), *args], timeout=60, check=True)
    return out.stdout.decode().strip()


def test_the_bench_reads_a_throwaway_repo_not_the_real_one() -> None:
    assert machine.REPO.resolve() != REAL.resolve()
    assert lock.REPO.resolve() != REAL.resolve()
    state = machine.git_state()
    assert state["parent_sha"] == _git(machine.REPO, "rev-parse", "HEAD")
    assert state["engine_tree"] == _git(machine.REPO, "rev-parse", "HEAD:engine")
    assert state["dirty"] is False


def test_the_default_bench_lock_path_is_under_the_throwaway_root() -> None:
    p = lock.lock_path()
    assert p == lock.REPO.resolve().parent / "worktrees" / ".bench.lock"
    assert not p.resolve().is_relative_to(REAL.resolve().parent)
