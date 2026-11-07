# These tests check the run drafts, b2p runs sweep and b2p data gc (ARCH-3, FA10,
# WA-11): a live draft, a published run, a worktree, an unmerged branch and data/current
# each keep their generation; anything unpinned goes; an unreadable pin source deletes
# nothing; gc refuses outside the main checkout and never follows a symbolic link out.
# Every repo, generation and run here is synthetic, in tmp_path. Session V03 made them.
import datetime as dt
import json
import os
import shutil
import signal
import subprocess
import sys
from pathlib import Path

import pytest
from b2p import retention
from b2p.retention import (
    SWEEP_TTL,
    Draft,
    gc,
    is_live,
    job_record_pins,
    main_checkout_problem,
    read_draft,
    sweep,
    write_draft,
)

NOW = dt.datetime(2026, 11, 6, 12, 0, tzinfo=dt.UTC)
LATER = NOW + SWEEP_TTL + dt.timedelta(seconds=1)
RUN_ID = "ab" * 32  # V04: a run id is its 64 hex run hash
LEGACY_RUN_ID = "20261106T120000000000Z-abcdef01"  # a run named before V04
GIT_BIN = shutil.which("git") or "git"


def sha(ch: str) -> str:
    return ch * 64


def git(repo: Path, *args: str) -> str:
    env = {
        **os.environ,
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
    }
    return subprocess.run(  # noqa: S603 (fixed argument list)
        [
            GIT_BIN,
            "-C",
            str(repo),
            "-c",
            "user.name=t",
            "-c",
            "user.email=t@example.org",
            "-c",
            "commit.gpgsign=false",
            "-c",
            "core.hooksPath=/dev/null",
            *args,
        ],
        check=True,
        capture_output=True,
        text=True,
        env=env,
        close_fds=False,  # posix_spawn: no fork of this big test process
    ).stdout


def lock_bytes(tag: str) -> bytes:
    """Return a distinct data.lock body; its sha256 is the generation name."""
    return json.dumps({"entries": [], "schema_version": 1, "tag": tag}).encode()


def lock_sha(body: bytes) -> str:
    import hashlib

    return hashlib.sha256(body).hexdigest()


class World:
    """A synthetic Shimberg_Competition folder: bill2parcel main checkout with data,
    a worktrees folder, and helpers to make generations and runs."""

    def __init__(self, base: Path) -> None:
        self.base = base
        self.repo = base / "bill2parcel"
        self.repo.mkdir(parents=True)
        self.worktrees = base / "worktrees"
        self.worktrees.mkdir()
        self.data = self.repo / "data"
        self.runs = self.repo / "workspace" / "runs"
        self.runs.mkdir(parents=True)
        git(self.repo, "init", "-q", "-b", "main")
        (self.repo / "data.lock").write_bytes(lock_bytes("main"))
        (self.repo / ".gitignore").write_text("data/\nworkspace/\n")
        git(self.repo, "add", "data.lock", ".gitignore")
        git(self.repo, "commit", "-q", "-m", "init")

    def obj(self, layer: str, ch: str) -> Path:
        folder = self.data / "objects" / layer / sha(ch)
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "part.parquet").write_bytes(b"synthetic")
        return folder

    def gen(self, gsha: str, layers: dict[str, str]) -> Path:
        folder = self.data / "gen" / gsha
        folder.mkdir(parents=True)
        for layer, ch in layers.items():
            self.obj(layer, ch)
            os.symlink(f"../../objects/{layer}/{sha(ch)}", folder / layer)
        return folder

    def current(self, gsha: str) -> None:
        link = self.data / "current"
        if link.is_symlink():
            link.unlink()
        os.symlink(f"gen/{gsha}", link)

    def gc(self, **kw: object) -> retention.GcReport:
        args: dict[str, object] = {
            "worktrees": self.worktrees,
            "now": NOW,
            "workspaces": (),
        }
        return gc(self.repo, self.data, **(args | kw))  # type: ignore[arg-type]


@pytest.fixture
def world(tmp_path: Path) -> World:
    w = World(tmp_path / "Shimberg_Competition")
    main_sha = lock_sha(lock_bytes("main"))
    w.gen(main_sha, {"syn-a": "1"})
    w.current(main_sha)
    return w


def published(
    runs: Path, lsha: str | None, kind: str = "run.json", run_id: str = RUN_ID
) -> Path:
    folder = runs / run_id
    folder.mkdir(parents=True)
    (folder / kind).write_text(json.dumps({"run_id": run_id, "lock_sha": lsha}))
    return folder


# -- drafts and liveness -----------------------------------------------------------


def test_draft_is_one_atomic_file_holding_owner_and_lock_sha(tmp_path: Path) -> None:
    scratch = tmp_path / f".tmp-{RUN_ID}"
    scratch.mkdir()
    write_draft(scratch, sha("c"), pins=[sha("d")], started=NOW)
    assert sorted(p.name for p in scratch.iterdir()) == ["run.json"]
    d = read_draft(scratch)
    assert d is not None
    assert d.lock_sha == sha("c")
    assert d.pins == (sha("c"), sha("d"))
    assert d.pid == os.getpid()
    assert d.host
    assert d.started_at == NOW
    assert is_live(d, scratch, LATER)  # owner alive: live whatever the age


def test_dead_owner_is_live_only_until_the_ttl(tmp_path: Path) -> None:
    d = Draft(None, sha("c"), (sha("c"),), _dead_pid(), None, _host(), NOW)
    assert is_live(d, tmp_path, NOW + SWEEP_TTL - dt.timedelta(seconds=1))
    assert not is_live(d, tmp_path, LATER)


def test_pid_reuse_alive_pid_other_start_time_is_not_live_after_ttl(
    tmp_path: Path,
) -> None:
    d = Draft(None, sha("c"), (sha("c"),), os.getpid(), "1.000000", _host(), NOW)
    assert is_live(d, tmp_path, NOW)  # within the ttl, age alone keeps it
    assert not is_live(d, tmp_path, LATER)


def test_ttl_is_labelled_estimate() -> None:
    assert dt.timedelta(hours=24) == SWEEP_TTL
    assert "estimate" in (retention.__doc__ or "") + retention.SWEEP_TTL_NOTE


def _host() -> str:
    import socket

    return socket.gethostname()


def _dead_pid() -> int:
    child = subprocess.Popen(  # noqa: S603 (fixed argument list)
        [sys.executable, "-c", "pass"], env=dict(os.environ), close_fds=False
    )
    child.wait()
    return child.pid


# -- sweep -------------------------------------------------------------------------


def _spawn_run(out: Path, lsha: str) -> subprocess.Popen[str]:
    """Spawn a b2p-like child that writes a run draft, says ready and waits."""
    code = (
        "import sys, time\n"
        "from pathlib import Path\n"
        "from b2p.retention import write_draft\n"
        "s = Path(sys.argv[1]); s.mkdir()\n"
        "write_draft(s, sys.argv[2])\n"
        "print('ready', flush=True)\n"
        "time.sleep(120)\n"
    )
    child = subprocess.Popen(  # noqa: S603 (fixed argument list)
        [sys.executable, "-c", code, str(out / f".tmp-{RUN_ID}"), lsha],
        stdout=subprocess.PIPE,
        text=True,
        env=dict(os.environ),
        close_fds=False,  # posix_spawn: no fork of this big test process
    )
    assert child.stdout is not None
    assert child.stdout.readline().strip() == "ready"
    return child


def test_killed_run_is_swept_after_ttl_then_gc_frees_its_generation(
    world: World,
) -> None:
    run_sha = sha("e")
    world.gen(run_sha, {"syn-a": "2", "syn-b": "3"})
    child = _spawn_run(world.runs, run_sha)
    try:
        # Alive: neither sweep nor gc touches it, even far past the ttl.
        assert sweep(world.runs, now=LATER).removed == []
        rep = world.gc(now=LATER)
        assert rep.problems == [] and rep.refused is None
        assert run_sha in rep.pins
        assert (world.data / "gen" / run_sha).is_dir()
    finally:
        child.send_signal(signal.SIGKILL)
        child.wait()
    scratch = world.runs / f".tmp-{RUN_ID}"
    # The child stamps its draft with the real clock, so the ages below count from
    # that stamp, not from the fixed NOW (which the real clock passes on 2026-11-06).
    draft = read_draft(scratch)
    assert draft is not None and draft.started_at is not None
    started = draft.started_at
    # Dead but young: still live by age.
    assert sweep(world.runs, now=started + dt.timedelta(seconds=1)).removed == []
    assert scratch.is_dir()
    past_ttl = started + SWEEP_TTL + dt.timedelta(seconds=1)
    swept = sweep(world.runs, now=past_ttl)
    assert swept.removed == [scratch.name]
    assert not scratch.exists()
    assert [p.name for p in world.runs.iterdir()] == []
    rep = world.gc(now=past_ttl)
    assert rep.problems == []
    assert rep.deleted_gens == [run_sha]
    assert not (world.data / "gen" / run_sha).exists()
    assert not (world.data / "objects" / "syn-a" / sha("2")).exists()
    assert not (world.data / "objects" / "syn-b" / sha("3")).exists()
    assert (world.data / "objects" / "syn-a" / sha("1")).is_dir()  # current's
    assert not list(world.data.glob(".gc-*"))


def test_sweep_never_touches_published_runs_and_refuses_symlinks(
    tmp_path: Path, world: World
) -> None:
    pub = published(world.runs, None)
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "keep.txt").write_text("keep")
    os.symlink(outside, world.runs / ".tmp-evil")
    rep = sweep(world.runs, now=LATER)
    assert rep.removed == []
    assert rep.refused == [".tmp-evil"]
    assert pub.is_dir()
    assert (outside / "keep.txt").read_text() == "keep"
    assert (world.runs / ".tmp-evil").is_symlink()


def test_sweep_removes_an_old_tmp_without_a_draft(world: World) -> None:
    old = world.runs / ".tmp-old"
    old.mkdir()
    (old / "x").write_text("x")
    young = world.runs / ".tmp-young"
    young.mkdir()
    stamp = (NOW - SWEEP_TTL - dt.timedelta(hours=1)).timestamp()
    os.utime(old, (stamp, stamp))
    os.utime(young, (NOW.timestamp(), NOW.timestamp()))
    rep = sweep(world.runs, now=NOW)
    assert rep.removed == [".tmp-old"]
    assert young.is_dir()


# -- gc pins -----------------------------------------------------------------------


def test_current_survives_and_unpinned_gen_and_unique_objects_go(
    world: World,
) -> None:
    junk = sha("f")
    world.gen(junk, {"syn-a": "1", "syn-b": "4"})  # syn-a/1 is shared with current
    rep = world.gc()
    assert rep.problems == [] and rep.refused is None
    assert rep.deleted_gens == [junk]
    assert rep.deleted_objects == [f"syn-b/{sha('4')}"]
    assert (world.data / "objects" / "syn-a" / sha("1")).is_dir()
    assert (world.data / "current").resolve().is_dir()


def test_dry_run_deletes_nothing(world: World) -> None:
    junk = sha("f")
    world.gen(junk, {"syn-b": "4"})
    rep = world.gc(dry_run=True)
    assert rep.deleted_gens == [junk]
    assert rep.deleted_objects == [f"syn-b/{sha('4')}"]
    assert (world.data / "gen" / junk).is_dir()
    assert (world.data / "objects" / "syn-b" / sha("4")).is_dir()


def test_live_draft_pin_survives(world: World) -> None:
    kept = sha("7")
    world.gen(kept, {"syn-b": "5"})
    scratch = world.runs / f".tmp-{RUN_ID}"
    scratch.mkdir()
    write_draft(scratch, kept, started=NOW)
    rep = world.gc()
    assert rep.problems == []
    assert kept in rep.pins and (world.data / "gen" / kept).is_dir()


def test_published_run_pin_survives_simulation_and_deterministic(
    world: World,
) -> None:
    det, sim = sha("7"), sha("8")
    world.gen(det, {"syn-b": "5"})
    world.gen(sim, {"syn-b": "6"})
    published(world.runs, det, "run.json")
    proj = world.repo / "workspace" / "sample" / "projects" / "p1" / "runs"
    proj.mkdir(parents=True)
    published(proj, sim, "manifest.json")
    rep = world.gc(workspaces=(world.repo / "workspace" / "sample",))
    assert rep.problems == []
    assert {det, sim} <= set(rep.pins)
    assert rep.deleted_gens == []


def test_a_run_named_before_v04_still_pins_its_generation(world: World) -> None:
    """V04 names runs by their 64 hex run hash; a timestamp-named run published
    before keeps its pin, so gc never frees the generation it reproduces from."""
    old, new = sha("7"), sha("8")
    world.gen(old, {"syn-b": "5"})
    world.gen(new, {"syn-b": "6"})
    published(world.runs, old, "manifest.json", run_id=LEGACY_RUN_ID)
    published(world.runs, new, "manifest.json")
    rep = world.gc()
    assert rep.problems == []
    assert {old, new} <= set(rep.pins)
    assert rep.deleted_gens == []


def test_a_folder_named_like_neither_run_id_form_pins_nothing(world: World) -> None:
    gone = sha("7")
    world.gen(gone, {"syn-b": "5"})
    published(world.runs, gone, "manifest.json", run_id="A" * 64)
    published(world.runs, gone, "manifest.json", run_id="a" * 63)
    assert gone in world.gc().deleted_gens


def test_extra_runs_folder_is_a_pin_source(tmp_path: Path, world: World) -> None:
    kept = sha("7")
    world.gen(kept, {"syn-b": "5"})
    elsewhere = tmp_path / "elsewhere"
    published(elsewhere, kept)
    assert world.gc().deleted_gens == [kept]  # dry check below would delete it
    world.gen(kept, {"syn-b": "5"})
    rep = world.gc(runs=(elsewhere,))
    assert rep.deleted_gens == []


def test_worktree_working_tree_lock_survives(world: World) -> None:
    body = lock_bytes("worktree edit")
    kept = lock_sha(body)
    world.gen(kept, {"syn-b": "5"})
    wt = world.worktrees / "V99"
    git(world.repo, "worktree", "add", "-q", "-b", "v3/V99", str(wt))
    (wt / "data.lock").write_bytes(body)  # uncommitted edit in the worktree
    rep = world.gc()
    assert rep.problems == []
    assert kept in rep.pins and (world.data / "gen" / kept).is_dir()


def test_plain_folder_under_worktrees_is_read_too(world: World) -> None:
    body = lock_bytes("loose checkout")
    kept = lock_sha(body)
    world.gen(kept, {"syn-b": "5"})
    loose = world.worktrees / "loose"
    loose.mkdir()
    (loose / "data.lock").write_bytes(body)
    assert kept in world.gc().pins


def test_unmerged_branch_lock_survives(world: World) -> None:
    body = lock_bytes("branch only")
    kept = lock_sha(body)
    world.gen(kept, {"syn-b": "5"})
    git(world.repo, "checkout", "-q", "-b", "feature")
    (world.repo / "data.lock").write_bytes(body)
    git(world.repo, "commit", "-q", "-am", "branch lock")
    git(world.repo, "checkout", "-q", "main")
    assert (world.repo / "data.lock").read_bytes() == lock_bytes("main")
    rep = world.gc()
    assert rep.problems == []
    assert "refs/heads/feature:data.lock" in rep.pins[kept]


def test_branch_without_data_lock_is_no_pin(world: World) -> None:
    git(world.repo, "checkout", "-q", "--orphan", "bare")
    git(world.repo, "rm", "-q", "-rf", "--cached", ".")
    (world.repo / "x.txt").write_text("x")
    git(world.repo, "add", "x.txt")
    git(world.repo, "commit", "-q", "-m", "no lock")
    git(world.repo, "checkout", "-q", "-f", "main")
    rep = world.gc()
    assert rep.problems == [] and rep.refused is None


@pytest.mark.parametrize("source", ["run", "draft", "worktree", "git", "store"])
def test_any_unreadable_pin_source_deletes_nothing(
    world: World, source: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    junk = sha("f")
    world.gen(junk, {"syn-b": "4"})
    if source == "run":
        (world.runs / RUN_ID).mkdir()
        (world.runs / RUN_ID / "run.json").write_text("{not json")
    elif source == "draft":
        (world.runs / f".tmp-{RUN_ID}").mkdir()
        (world.runs / f".tmp-{RUN_ID}" / "run.json").write_text("[1, 2")
    elif source == "worktree":
        loose = world.worktrees / "loose"
        loose.mkdir()
        (loose / "data.lock").mkdir()  # a folder: cannot be read as a file
    elif source == "git":
        # A git that answers the main checkout check but fails every pin read.
        fake = world.base / "fake-git"
        fake.write_text(
            '#!/bin/sh\ncase "$*" in *rev-parse*) exec git "$@";; esac\nexit 1\n'
        )
        fake.chmod(0o755)
        monkeypatch.setattr(retention, "GIT", str(fake))
    else:
        (world.data / "b2p.duckdb").write_bytes(b"not a duckdb file")
    rep = world.gc()
    assert rep.problems, source
    assert rep.deleted_gens == [] and rep.deleted_objects == []
    assert (world.data / "gen" / junk).is_dir()


def test_bad_lock_sha_in_run_is_a_problem(world: World) -> None:
    published(world.runs, "../../etc")
    assert world.gc().problems


def _job_record(space: Path, job_id: str, state: str, pins: object) -> Path:
    """Plant an API job record (b2p_api.jobs.Job, only the fields gc reads)."""
    jobs = space / "jobs"
    jobs.mkdir(parents=True, exist_ok=True)
    path = jobs / f"{job_id}.json"
    path.write_text(json.dumps({"id": job_id, "state": state, "pins": pins}))
    return path


def test_a_running_jobs_pin_survives_gc_and_is_collectable_after_it_ends(
    world: World,
) -> None:
    # V08 (ARCH-16, V03 carry): a queued or running job record pins its generation
    # though nothing else (no draft, no published run) names it.
    kept = sha("8")
    world.gen(kept, {"syn-c": "6"})
    space = world.repo / "workspace"
    record = _job_record(space, "a" * 32, "running", [kept])
    _job_record(space, "b" * 32, "done", [sha("9")])  # an ended job pins nothing
    assert job_record_pins(space / "jobs") == {kept}
    rep = world.gc()
    assert rep.problems == [], rep.problems
    assert "job record" in " ".join(rep.pins[kept])
    assert (world.data / "gen" / kept).is_dir()
    record.write_text(json.dumps({"id": "a" * 32, "state": "failed", "pins": [kept]}))
    rep = world.gc()
    assert rep.problems == [] and kept in rep.deleted_gens
    assert not (world.data / "gen" / kept).exists()


def test_a_queued_job_in_an_api_workspace_pins_its_generation(
    tmp_path: Path, world: World
) -> None:
    kept = sha("8")
    world.gen(kept, {"syn-c": "6"})
    space = tmp_path / "api-workspace"
    _job_record(space, "c" * 32, "queued", [kept])
    rep = world.gc(workspaces=(space,))
    assert rep.problems == [] and (world.data / "gen" / kept).is_dir()


@pytest.mark.parametrize(
    "body",
    [
        b"{not json",
        b"[1, 2]",
        b'{"state": 3, "pins": []}',
        b'{"state": "running"}',
        b'{"state": "running", "pins": "x"}',
        b'{"state": "running", "pins": ["zz"]}',
    ],
)
def test_an_unreadable_job_record_makes_gc_delete_nothing(
    world: World, body: bytes
) -> None:
    junk = sha("e")
    world.gen(junk, {"syn-d": "7"})
    jobs = world.repo / "workspace" / "jobs"
    jobs.mkdir(parents=True)
    (jobs / f"{'d' * 32}.json").write_bytes(body)
    (jobs / "notes.txt").write_text("not a record: ignored")
    rep = world.gc()
    assert rep.problems, body
    assert rep.deleted_gens == [] and (world.data / "gen" / junk).is_dir()


# -- refusals ----------------------------------------------------------------------


def test_gc_refuses_a_linked_worktree(world: World) -> None:
    wt = world.worktrees / "V98"
    git(world.repo, "worktree", "add", "-q", "-b", "v3/V98", str(wt))
    problem = main_checkout_problem(wt, wt / "data")
    assert problem is not None and "worktree" in problem
    rep = gc(wt, wt / "data", worktrees=world.worktrees, now=NOW, workspaces=())
    assert rep.refused is not None


def test_gc_refuses_a_data_dir_that_is_not_the_main_checkouts(
    tmp_path: Path, world: World
) -> None:
    other = tmp_path / "other-data"
    other.mkdir()
    problem = main_checkout_problem(world.repo, other)
    assert problem is not None and "data" in problem
    assert main_checkout_problem(world.repo, world.data) is None


def test_gc_refuses_a_folder_without_git(tmp_path: Path) -> None:
    plain = tmp_path / "plain"
    (plain / "data").mkdir(parents=True)
    assert main_checkout_problem(plain, plain / "data") is not None


def test_cli_gc_refuses_here_with_one_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from b2p.cli import main

    monkeypatch.setenv("B2P_DATA_DIR", str(tmp_path / "data"))
    assert main(["data", "gc", "--dry-run"]) == 1
    err = capsys.readouterr().err.strip().splitlines()
    assert len(err) == 1 and "refused" in err[0]


# -- symlink tricks ----------------------------------------------------------------


def test_gen_entry_pointing_outside_data_is_never_followed(
    tmp_path: Path, world: World
) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "keep.txt").write_text("keep")
    junk = world.data / "gen" / sha("f")
    junk.mkdir()
    os.symlink(outside, junk / "syn-a")
    rep = world.gc()
    assert rep.deleted_gens == [sha("f")]
    assert not junk.exists()
    assert (outside / "keep.txt").read_text() == "keep"


def test_symlinked_gen_or_object_is_skipped_not_followed(
    tmp_path: Path, world: World
) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "keep.txt").write_text("keep")
    os.symlink(outside, world.data / "gen" / sha("9"))
    (world.data / "objects" / "syn-c").mkdir(parents=True)
    os.symlink(outside, world.data / "objects" / "syn-c" / sha("9"))
    rep = world.gc()
    assert sha("9") not in rep.deleted_gens
    assert rep.skipped
    assert (outside / "keep.txt").read_text() == "keep"
    assert (world.data / "gen" / sha("9")).is_symlink()


def test_kept_gen_with_an_entry_outside_data_deletes_no_object(
    tmp_path: Path, world: World
) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    current = world.data / "gen" / lock_sha(lock_bytes("main"))
    os.symlink(outside, current / "syn-z")
    world.obj("syn-b", "4")  # unreferenced object
    rep = world.gc()
    assert rep.problems
    assert (world.data / "objects" / "syn-b" / sha("4")).is_dir()


# -- the run path writes one draft per run -----------------------------------------


def test_runs_write_one_draft_per_run_and_publish_without_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from b2p.pipeline import run_deterministic
    from b2p.runs import run_simulation
    from synth_store import build_sample, write_illustrative_assumptions

    data = build_sample(tmp_path / "data")
    assumptions = write_illustrative_assumptions(data / "illustrative.yaml")
    calls: list[tuple[str, Draft | None]] = []
    real = retention.write_draft

    def spy(scratch: Path, *args: object, **kw: object) -> None:
        real(scratch, *args, **kw)  # type: ignore[arg-type]
        calls.append((scratch.name, read_draft(scratch)))

    monkeypatch.setattr(retention, "write_draft", spy)
    det = run_deterministic([11], ["fees-benchmark"], tmp_path / "det", data)
    assert len(calls) == 1 and calls[0][0].startswith(f".tmp-{det.name}-")  # V04 nonce
    assert calls[0][1] is not None and calls[0][1].pid == os.getpid()
    assert "pid" not in json.loads((det / "run.json").read_text())
    run = run_simulation(
        [11],
        ["fees-benchmark"],
        tmp_path / "runs",
        draws=64,
        seed=7,
        data=data,
        assumptions=assumptions,
        chunk=1,
    )
    assert len(calls) == 2 and calls[1][0].startswith(f".tmp-{run.name}-")
    assert not (run / "run.json").exists()
    assert [p.name for p in (tmp_path / "runs").iterdir()] == [run.name]


def test_sweep_leftover_is_removed_and_pins_nothing(world: World) -> None:
    left = world.runs / f".tmp-swept-{RUN_ID}-1"
    left.mkdir()
    (left / "half").write_text("x")
    junk = sha("f")
    world.gen(junk, {"syn-b": "4"})
    rep = world.gc()
    assert rep.problems == [] and rep.deleted_gens == [junk], rep
    assert sweep(world.runs, now=NOW).removed == [left.name]
    assert not left.exists()


# -- review round 4: scan races and missed run folders ------------------------------


def test_a_run_published_between_list_and_read_fails_gc_closed(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    # F1: gc lists the runs folder, then the run renames .tmp-<id> to <id> before gc
    # reads its draft. The published name was not in the listing, so the generation
    # would lose its only pin; gc must fail closed instead.
    run_sha = sha("9")
    world.gen(run_sha, {"syn-b": "5"})
    scratch = world.runs / f".tmp-{RUN_ID}"
    scratch.mkdir()
    write_draft(scratch, run_sha, started=NOW)
    real = retention.read_draft

    def racing(folder: Path) -> Draft | None:
        if folder == scratch and scratch.exists():
            (scratch / "run.json").write_text(json.dumps({"lock_sha": run_sha}))
            os.replace(scratch, world.runs / RUN_ID)
        return real(folder)

    monkeypatch.setattr(retention, "read_draft", racing)
    rep = world.gc()
    assert rep.problems, rep
    assert rep.deleted_gens == [] and rep.deleted_objects == []
    assert (world.data / "gen" / run_sha).is_dir()
    monkeypatch.setattr(retention, "read_draft", real)
    rep = world.gc()  # a later gc sees the published run and keeps the generation
    assert rep.problems == [] and run_sha in rep.pins


def test_gc_never_drops_the_pin_of_a_run_that_keeps_publishing(world: World) -> None:
    # F1 with a real child process: it loops write a new draft, remove the previous
    # run, write the final run.json, rename. A run with run_sha is always live or
    # published, so no gc pass that reports no problem may list run_sha for deletion.
    run_sha = sha("9")
    world.gen(run_sha, {"syn-b": "5"})
    # Filler drafts that sort before the child's folder and pin nothing, so the time
    # between gc's listing and its read of the child's draft is wide.
    for i in range(100):
        f = world.runs / f".tmp-10000000T000000{i:06d}Z-00000000"
        f.mkdir()
        write_draft(f, None)
    stop = world.base / "stop"
    code = (
        "import json, os, shutil, sys, time\n"
        "from pathlib import Path\n"
        "from b2p.retention import write_draft\n"
        "runs, sha, stop = Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3])\n"
        "name = lambda i: f'20261106T12{i:010d}Z-66666666'\n"
        "i = 0\n"
        "print('ready', flush=True)\n"
        "while not stop.exists():\n"
        "    s = runs / ('.tmp-' + name(i)); s.mkdir(); write_draft(s, sha)\n"
        "    if i: shutil.rmtree(runs / name(i - 1))\n"
        "    time.sleep(0.001)\n"
        "    (s / 'run.json').write_text(json.dumps({'lock_sha': sha}))\n"
        "    os.replace(s, runs / name(i))\n"
        "    time.sleep(0.001)\n"
        "    i += 1\n"
    )
    child = subprocess.Popen(  # noqa: S603 (fixed argument list)
        [sys.executable, "-c", code, str(world.runs), run_sha, str(stop)],
        stdout=subprocess.PIPE,
        text=True,
        env=dict(os.environ),
        close_fds=False,  # posix_spawn: no fork of this big test process
    )
    assert child.stdout is not None
    assert child.stdout.readline().strip() == "ready"
    passes = misses = 0
    try:
        deadline = dt.datetime.now(dt.UTC) + dt.timedelta(seconds=4)
        while dt.datetime.now(dt.UTC) < deadline:
            rep = world.gc(dry_run=True, now=None)
            passes += 1
            if not rep.problems and run_sha in rep.deleted_gens:
                misses += 1
    finally:
        stop.touch()
        child.wait(timeout=30)
    assert passes > 5
    assert misses == 0, f"{misses} of {passes} passes dropped a live run's pin"


def test_runs_under_a_worktrees_sample_workspace_are_pin_sources(
    world: World,
) -> None:
    # F2: the API's sample workspace of every checkout holds project runs too.
    done, live = sha("a"), sha("b")
    world.gen(done, {"syn-b": "5"})
    world.gen(live, {"syn-b": "6"})
    wt = world.worktrees / "V98"
    git(world.repo, "worktree", "add", "-q", "-b", "v3/V98", str(wt))
    runs = wt / "workspace" / "sample" / "projects" / "p1" / "runs"
    runs.mkdir(parents=True)
    published(runs, done, "manifest.json")
    scratch = runs / ".tmp-20261106T120000000000Z-77777778"
    scratch.mkdir()
    write_draft(scratch, live, started=NOW)
    for workspaces in ((), None):
        rep = world.gc(dry_run=True, workspaces=workspaces)
        assert rep.problems == [], rep.problems
        assert {done, live} <= set(rep.pins), workspaces
        assert rep.deleted_gens == []


def test_git_children_never_see_git_variables(
    world: World, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # F4: GIT_DIR (and any other GIT_* variable) would point the branch scan at
    # another repository, so gc would pin that repository's locks instead.
    other = tmp_path / "other"
    other.mkdir()
    git(other, "init", "-q", "-b", "main")
    (other / "data.lock").write_bytes(lock_bytes("other"))
    git(other, "add", "data.lock")
    git(other, "commit", "-q", "-m", "other")
    body = lock_bytes("branch only")
    kept = lock_sha(body)
    world.gen(kept, {"syn-b": "5"})
    git(world.repo, "checkout", "-q", "-b", "side")
    (world.repo / "data.lock").write_bytes(body)
    git(world.repo, "commit", "-q", "-am", "side lock")
    git(world.repo, "checkout", "-q", "main")
    monkeypatch.setenv("GIT_DIR", str(other / ".git"))
    monkeypatch.setenv("GIT_WORK_TREE", str(other))
    rep = world.gc(dry_run=True)
    assert rep.refused is None and rep.problems == [], rep
    assert kept in rep.pins
    assert rep.deleted_gens == []


# -- review round 5: broken refs (BUG-2) and publish races (BUG-1) ------------------


def _side_branch(world: World) -> str:
    """Commit a branch-only data.lock on branch side; return its generation sha."""
    body = lock_bytes("side only")
    kept = lock_sha(body)
    world.gen(kept, {"syn-z": "4"})
    git(world.repo, "checkout", "-q", "-b", "side")
    (world.repo / "data.lock").write_bytes(body)
    git(world.repo, "commit", "-q", "-am", "side lock")
    git(world.repo, "checkout", "-q", "main")
    rep = world.gc(dry_run=True)
    assert rep.problems == [] and kept in rep.pins
    return kept


@pytest.mark.parametrize("mode", ["chmod", "badref", "missingobj"])
def test_broken_refs_fail_gc_closed(world: World, mode: str) -> None:
    # Review round 5, BUG-2: an unreadable refs/heads folder (for-each-ref answers rc
    # 0 with no refs), a garbage ref file (rc 0, "warning: ignoring broken ref" on
    # stderr) and a deleted data.lock blob (cat-file answers "missing") each dropped
    # the branch pin silently, so gc deleted the branch-only generation.
    kept = _side_branch(world)
    heads = world.repo / ".git" / "refs" / "heads"
    if mode == "chmod":
        heads.chmod(0)
    elif mode == "badref":
        (heads / "side").write_text("garbage\n")
    else:
        blob = git(world.repo, "rev-parse", "side:data.lock").strip()
        path = world.repo / ".git" / "objects" / blob[:2] / blob[2:]
        path.chmod(0o644)
        path.unlink()
    try:
        rep = world.gc()
    finally:
        heads.chmod(0o755)
    assert rep.problems, mode
    assert rep.deleted_gens == [] and rep.deleted_objects == []
    assert (world.data / "gen" / kept).is_dir()


def test_packed_refs_still_pin_and_pass_the_cross_check(world: World) -> None:
    # The BUG-2 cross-check reads packed-refs too: a packed branch is no difference.
    kept = _side_branch(world)
    git(world.repo, "pack-refs", "--all")
    assert not (world.repo / ".git" / "refs" / "heads" / "side").exists()
    git(world.repo, "branch", "-q", "nested/deep", "side")
    rep = world.gc(dry_run=True)
    assert rep.problems == [], rep.problems
    assert "refs/heads/side:data.lock" in rep.pins[kept]
    assert "refs/heads/nested/deep:data.lock" in rep.pins[kept]


def test_a_ref_git_does_not_list_fails_gc_closed(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    # BUG-2: a ref file on disk that for-each-ref leaves out is a difference.
    kept = _side_branch(world)
    real = retention._git

    def hiding(repo: Path, *args: str, **kw: object) -> bytes:
        out = real(repo, *args, **kw)  # type: ignore[arg-type]
        if args[:1] == ("for-each-ref",):
            out = b"\n".join(r for r in out.split() if not r.endswith(b"/side"))
        return out

    monkeypatch.setattr(retention, "_git", hiding)
    rep = world.gc()
    assert rep.problems
    assert (world.data / "gen" / kept).is_dir()


def _scratch_run(runs: Path, run_id: str, lsha: str) -> Path:
    scratch = runs / f".tmp-{run_id}"
    scratch.mkdir()
    write_draft(scratch, lsha, started=NOW)
    return scratch


def test_publish_waits_for_gc(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    # Review round 5, BUG-1: on APFS readdir can miss a folder renamed during the
    # listing under both names, so gc must never list a runs folder while a run
    # publishes. publish_run holds data/.gen.lock shared; gc holds it exclusive from
    # its pin collection to its last delete, so a publish started during gc waits.
    import threading

    run_sha = sha("9")
    world.gen(run_sha, {"syn-b": "5"})
    scratch = _scratch_run(world.runs, RUN_ID, run_sha)
    final = world.runs / RUN_ID
    real = retention.read_draft
    state: dict[str, object] = {}

    def publisher() -> None:
        (scratch / "out.txt").write_text("x")
        retention.publish_run(scratch, final, world.data)
        state["done"] = True

    def slow_read(folder: Path) -> Draft | None:
        if "thread" not in state:
            t = threading.Thread(target=publisher)
            state["thread"] = t
            t.start()
            t.join(0.5)
            state["blocked"] = t.is_alive() and final.exists() is False
        return real(folder)

    monkeypatch.setattr(retention, "read_draft", slow_read)
    rep = world.gc()
    t = state["thread"]
    assert isinstance(t, threading.Thread)
    t.join(10)
    assert state.get("blocked") is True, "publish did not wait for gc"
    assert state.get("done") is True and final.is_dir() and not scratch.exists()
    assert not (final / retention.DRAFT).exists()
    assert rep.problems == [] and run_sha in rep.pins
    assert (world.data / "gen" / run_sha).is_dir()


def test_start_run_makes_the_folder_and_draft_under_the_shared_lock(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    from b2p import datalock

    held: list[bool] = []
    real = retention.write_draft

    def watching(scratch: Path, *a: object, **kw: object) -> None:
        held.append(_lock_is_held(world.data))
        real(scratch, *a, **kw)  # type: ignore[arg-type]

    monkeypatch.setattr(retention, "write_draft", watching)
    scratch = world.runs / f".tmp-{RUN_ID}"
    start = retention.start_run(scratch, world.data)
    assert start == lock_sha(lock_bytes("main"))
    assert scratch.is_dir() and read_draft(scratch) is not None
    assert held == [True]
    assert not _lock_is_held(world.data)  # released right after the draft write
    with pytest.raises(FileExistsError):
        retention.start_run(scratch, world.data)
    # Legacy data with no data folder: no lock, the run still starts.
    legacy = world.base / "no-data"
    other = world.runs / ".tmp-20261106T120000000001Z-abcdef02"
    assert retention.start_run(other, legacy) is None
    assert not legacy.exists()
    assert datalock.gen_lock  # the lock gc takes exclusive


def _lock_is_held(data: Path) -> bool:
    """Return True when another open of data/.gen.lock cannot take it exclusive."""
    import fcntl

    fd = os.open(data / ".gen.lock", os.O_RDWR | os.O_CREAT, 0o644)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return True
    finally:
        os.close(fd)
    return False


def test_a_run_missed_by_the_listing_fails_gc_closed(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    # BUG-1 belt: an unlocked publisher (older code) renames .tmp-<id> to <id> while
    # gc lists the runs folder and readdir misses it under both names. gc re-lists
    # every runs folder after collecting pins and fails closed on a new run id.
    run_sha = sha("9")
    world.gen(run_sha, {"syn-b": "5"})
    published(world.runs, run_sha)
    real = retention._list_dir
    calls: list[Path] = []

    def missing_first(root: Path) -> list[os.DirEntry[str]]:
        got = real(root)
        calls.append(root)
        if calls.count(root) == 1:
            return [e for e in got if e.name != RUN_ID]
        return got

    monkeypatch.setattr(retention, "_list_dir", missing_first)
    rep = world.gc()
    assert any("appeared" in p for p in rep.problems), rep.problems
    assert rep.deleted_gens == [] and (world.data / "gen" / run_sha).is_dir()


def test_a_missed_run_that_moved_on_to_a_new_draft_fails_gc_closed(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    # V03b (main CI 42cfe1e, 1 of 255 passes): readdir misses an unlocked publisher's
    # run under both names, then before the re-list the publisher starts its next run
    # (a new .tmp draft pinning the same generation) and removes the published one.
    # The re-list sees no new run id, only a new .tmp folder, so it must fail closed
    # on that too or the generation is freed while the new draft pins it.
    run_sha = sha("9")
    world.gen(run_sha, {"syn-b": "5"})
    published(world.runs, run_sha)
    real = retention._list_dir
    calls: list[Path] = []

    def missing_then_moved_on(root: Path) -> list[os.DirEntry[str]]:
        got = real(root)
        calls.append(root)
        if root == world.runs and calls.count(root) == 1:
            shutil.rmtree(root / RUN_ID)
            nxt = root / f".tmp-{'cd' * 32}-00000001"
            nxt.mkdir()
            write_draft(nxt, run_sha)
            return [e for e in got if e.name != RUN_ID]
        return got

    monkeypatch.setattr(retention, "_list_dir", missing_then_moved_on)
    rep = world.gc()
    assert any("appeared" in p for p in rep.problems), rep.problems
    assert rep.deleted_gens == [] and (world.data / "gen" / run_sha).is_dir()


def test_locked_publishers_never_lose_a_pin_under_gc(world: World) -> None:
    # BUG-1 with a real child process and a big runs folder (2000 entries, where the
    # checkers saw APFS readdir miss a renamed folder): the child loops start_run and
    # publish_run; no gc pass without problems may list the run's generation.
    run_sha = sha("9")
    world.gen(run_sha, {"syn-b": "5"})
    for i in range(2000):
        (world.runs / f"filler-{i:05d}").mkdir()
    stop = world.base / "stop"
    code = (
        "import json, shutil, sys\n"
        "from pathlib import Path\n"
        "from b2p import retention\n"
        "runs, data, sha, stop = (Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3],"
        " Path(sys.argv[4]))\n"
        "name = lambda i: f'20261106T12{i:010d}Z-66666666'\n"
        "i = 0\n"
        "print('ready', flush=True)\n"
        "while not stop.exists():\n"
        "    s = runs / ('.tmp-' + name(i))\n"
        "    retention.start_run(s, data)\n"
        "    retention.note_store_lock(s, None, sha)\n"
        "    if i: shutil.rmtree(runs / name(i - 1))\n"
        "    (s / 'run.json').write_text(json.dumps({'lock_sha': sha}))\n"
        "    retention.publish_run(s, runs / name(i), data, drop_draft=False)\n"
        "    i += 1\n"
        "print(i, flush=True)\n"
    )
    child = subprocess.Popen(  # noqa: S603 (fixed argument list)
        [
            sys.executable,
            "-c",
            code,
            str(world.runs),
            str(world.data),
            run_sha,
            str(stop),
        ],
        stdout=subprocess.PIPE,
        text=True,
        env=dict(os.environ),
        close_fds=False,  # posix_spawn: no fork of this big test process
    )
    assert child.stdout is not None
    assert child.stdout.readline().strip() == "ready"
    passes = misses = clean = 0
    try:
        deadline = dt.datetime.now(dt.UTC) + dt.timedelta(seconds=4)
        while dt.datetime.now(dt.UTC) < deadline:
            rep = world.gc(dry_run=True, now=None)
            passes += 1
            clean += not rep.problems
            if not rep.problems and run_sha in rep.deleted_gens:
                misses += 1
    finally:
        stop.touch()
        out, _ = child.communicate(timeout=30)
    assert passes > 5 and int(out.strip()) > 5
    assert clean > 0  # the lock makes gc and publish take turns: most passes are clean
    assert misses == 0, f"{misses} of {passes} passes dropped a live run's pin"


# Team lead review (2026-11-07, project lead Tier 3): a run published with
# `b2p run --out <dir>` outside every known runs folder was never pinned, so gc freed
# its generation and `b2p reproduce` broke. start_run now records the run's out folder
# in data/.run-roots, and gc reads that registry as a pin source (fail closed).
def test_a_run_published_outside_known_roots_keeps_its_generation(
    world: World,
) -> None:
    main_sha = lock_sha(lock_bytes("main"))
    run_sha = sha("e")
    world.gen(run_sha, {"syn-a": "2"})
    world.current(run_sha)  # the run starts while current names generation e
    out = world.base / "elsewhere" / "my-runs"
    out.mkdir(parents=True)
    scratch = out / f".tmp-{RUN_ID}"
    assert retention.start_run(scratch, world.data) == run_sha
    (scratch / "manifest.json").write_text(json.dumps({"lock_sha": run_sha}))
    retention.publish_run(scratch, out / RUN_ID, world.data)
    world.current(main_sha)  # a later fetch moves current on
    rep = world.gc()
    assert rep.problems == [], rep.problems
    assert run_sha in rep.pins
    assert rep.deleted_gens == []
    assert (world.data / "gen" / run_sha).is_dir()
    assert (world.data / "objects" / "syn-a" / sha("2")).is_dir()
    # The registry names the out folder once, however many runs start there.
    retention.start_run(out / ".tmp-20261106T120000000001Z-abcdef02", world.data)
    lines = (world.data / retention.RUN_ROOTS).read_text().splitlines()
    assert lines == [json.dumps(os.path.abspath(out))]


def test_an_unreadable_run_roots_registry_fails_gc_closed(world: World) -> None:
    world.gen(sha("e"), {"syn-a": "2"})  # unpinned: gc would free it
    registry = world.data / retention.RUN_ROOTS
    bodies = (b"not json\n", b'"relative/path"\n', b'"/torn/no-newline"', b"\xff\n")
    for body in bodies:
        registry.write_bytes(body)
        rep = world.gc()
        assert any(retention.RUN_ROOTS in p for p in rep.problems), (body, rep.problems)
        assert rep.deleted_gens == []
    registry.unlink()
    registry.symlink_to(world.base / "elsewhere-registry")
    rep = world.gc()
    assert rep.problems and rep.deleted_gens == []
    assert (world.data / "gen" / sha("e")).is_dir()


# Session V04 (ARCH-4 FA2'): publish_once never takes an existing run folder (an empty
# one included) and renames under the generation lock held shared, like publish_run.
def test_publish_once_publishes_under_the_shared_lock_or_finds_the_winner(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    from b2p import io as b2p_io

    held: list[bool] = []
    real = b2p_io.move_dir_new

    def watching(src: Path, dst: Path) -> None:
        held.append(_lock_is_held(world.data))
        real(src, dst)

    monkeypatch.setattr(retention, "move_dir_new", watching)
    scratch = world.runs / f".tmp-{RUN_ID}-{'1' * 32}"
    retention.start_run(scratch, world.data, run_id=RUN_ID)
    final = world.runs / RUN_ID
    assert retention.publish_once(scratch, final, world.data) is True
    assert held == [True] and not scratch.exists()
    assert not (final / retention.DRAFT).exists()
    loser = world.runs / f".tmp-{RUN_ID}-{'2' * 32}"
    retention.start_run(loser, world.data, run_id=RUN_ID)
    assert retention.publish_once(loser, final, world.data) is False
    assert read_draft(loser) is not None  # untouched: the caller removes it
    empty = world.runs / ("cd" * 32)
    empty.mkdir()
    third = world.runs / f".tmp-{'cd' * 32}-{'3' * 32}"
    retention.start_run(third, world.data, run_id="cd" * 32)
    assert retention.publish_once(third, empty, world.data) is False
    assert list(empty.iterdir()) == []


def test_draft_records_the_run_id_and_exact_scratch_path(tmp_path: Path) -> None:
    scratch = tmp_path / f".tmp-{RUN_ID}-{'4' * 32}"
    scratch.mkdir()
    write_draft(scratch, sha("c"), started=NOW, run_id=RUN_ID)
    d = read_draft(scratch)
    assert d is not None and d.run_id == RUN_ID
    assert d.scratch == os.path.abspath(scratch)
    retention.note_store_lock(scratch, sha("c"), sha("e"), run_id=RUN_ID)
    d = read_draft(scratch)
    assert (
        d is not None and d.run_id == RUN_ID and d.scratch == os.path.abspath(scratch)
    )


# -- V08 (ARCH-16): the API's startup sweep and the supervisor's scratch removal ----

JOB = "c" * 32  # an API job id (32 hex) is a scratch nonce


def _scratch(out: Path, nonce: str, pid: int | None = None) -> Path:
    """Make out/.tmp-<RUN_ID>-<nonce> holding a draft naming itself, owned by pid
    (default: a dead process on this host)."""
    folder = out / f".tmp-{RUN_ID}-{nonce}"
    folder.mkdir(parents=True)
    write_draft(folder, None, run_id=RUN_ID)
    body = json.loads((folder / "run.json").read_text())
    body["pid"] = _dead_pid() if pid is None else pid
    body["pid_start"] = retention.process_start(body["pid"])
    (folder / "run.json").write_text(json.dumps(body))
    return folder


def test_discard_scratch_removes_exactly_the_recorded_path_never_a_prefix(
    tmp_path: Path,
) -> None:
    out = tmp_path / "runs"
    mine = _scratch(out, JOB)
    longer = _scratch(out, JOB + "0")  # the recorded name is a prefix of this one
    shorter = _scratch(out, JOB[:-1])  # and this one is a prefix of the recorded one
    (mine / "half.parquet").write_bytes(b"x")
    assert retention.discard_scratch(str(mine), out) is True
    assert not mine.exists()
    assert longer.is_dir() and shorter.is_dir()
    assert not [p for p in out.iterdir() if p.name.startswith(retention.SWEPT)]
    # Gone already: fine, nothing else is touched.
    assert retention.discard_scratch(str(mine), out) is False
    assert sorted(p.name for p in out.iterdir()) == sorted([longer.name, shorter.name])


def test_discard_scratch_refuses_a_link_a_path_outside_out_and_a_non_tmp_name(
    tmp_path: Path,
) -> None:
    out = tmp_path / "runs"
    out.mkdir()
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / "keep.txt").write_text("keep")
    link = out / f".tmp-{RUN_ID}-{JOB}"
    os.symlink(elsewhere, link)
    with pytest.raises(ValueError, match="not a real folder"):
        retention.discard_scratch(str(link), out)
    assert link.is_symlink() and (elsewhere / "keep.txt").exists()
    deeper = out / "sub" / f".tmp-{RUN_ID}-{JOB}"
    deeper.mkdir(parents=True)
    with pytest.raises(ValueError, match="directly under"):
        retention.discard_scratch(str(deeper), out)
    published_run = out / RUN_ID
    published_run.mkdir()
    with pytest.raises(ValueError, match="not a run scratch"):
        retention.discard_scratch(str(published_run), out)
    with pytest.raises(ValueError, match="not a run scratch"):
        retention.discard_scratch(str(out / ".tmp-swept-x"), out)
    assert deeper.is_dir() and published_run.is_dir()


def test_sweep_dead_now_removes_a_dead_owner_at_once_and_keeps_owned_and_live(
    tmp_path: Path,
) -> None:
    out = tmp_path / "runs"
    dead = _scratch(out, "d" * 32)
    owned = _scratch(out, "e" * 32)  # dead owner, but a live job records this path
    live = _scratch(out, "f" * 32, pid=os.getpid())
    no_draft = out / f".tmp-{RUN_ID}-{'1' * 32}"
    no_draft.mkdir()
    rep = sweep(out, dead_now=True, owned={str(owned)})
    assert rep.removed == [dead.name]
    assert not dead.exists()
    assert owned.is_dir() and live.is_dir()
    # A young folder without a draft follows the TTL rule (it may be a run between
    # its mkdir and its draft), so it stays until it is older than SWEEP_TTL.
    assert no_draft.is_dir()
    assert sorted(rep.live) == sorted([owned.name, live.name, no_draft.name])
    # Without dead_now a young dead-owner draft still waits for the TTL.
    again = _scratch(out, "2" * 32)
    assert sweep(out).removed == []
    assert again.is_dir()
