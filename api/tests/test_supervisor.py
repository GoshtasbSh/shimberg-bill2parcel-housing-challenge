"""Tests for the child-process supervisor: posix_spawn only, the env allowlist, pipes
that never deadlock, timeouts that kill the whole process group, and no fd leaks.

Session V08 made them (ARCH-16). Planted children are tiny `python -I -c` programs; one
starts a grandchild in its own process group so a timeout must kill both.
"""

from __future__ import annotations

import json
import os
import signal
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

import pytest
from b2p_api import supervisor
from b2p_api.app import Settings

PARENT_EXTRA = {
    "HTTPS_PROXY": "http://proxy.invalid:1",
    "NO_PROXY": "*",
    "SSL_CERT_FILE": "/nonexistent/cert.pem",
    "B2P_LLM_API_KEY": "planted-not-a-key",
    "B2P_LLM_BASE_URL": "http://llm.invalid",
    "SOMETHING_ELSE": "x",
}
# Keys the operating system or Python add inside a child by themselves (macOS adds
# __CF_USER_TEXT_ENCODING); none comes from the parent.
OS_ADDED = {"__CF_USER_TEXT_ENCODING"}
ENV_CHILD = "import json, os, sys; sys.stdout.write(json.dumps(sorted(os.environ)))"


def fd_count() -> int:
    return len(os.listdir("/dev/fd"))


def group_gone(pgid: int) -> bool:
    try:
        os.killpg(pgid, 0)
    except ProcessLookupError:
        return True
    return False


def pid_gone(pid: int, timeout_s: float = 5.0) -> bool:
    end = time.monotonic() + timeout_s
    while time.monotonic() < end:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        time.sleep(0.01)
    return False


@pytest.fixture
def planted_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name, value in PARENT_EXTRA.items():
        monkeypatch.setenv(name, value)
    # Every base name gets a value: CI runners (ubuntu) have no TMPDIR or LANG, and
    # child_env passes only names present, so an "exactly the base six" test needs all.
    monkeypatch.setenv("LANG", "en_US.UTF-8")
    monkeypatch.setenv("TMPDIR", tempfile.gettempdir())
    monkeypatch.setenv("HOME", os.environ.get("HOME") or tempfile.gettempdir())


def test_child_env_keeps_exactly_the_base_six_and_drops_proxies_and_model_keys(
    planted_env: None, settings: Settings
) -> None:
    env = supervisor.child_env(settings.data_dir, settings.layers_dir)
    assert set(env) == set(supervisor.BASE_ENV)
    assert env["B2P_DATA_DIR"] == str(settings.data_dir)
    assert env["B2P_LAYERS_DIR"] == str(settings.layers_dir)
    assert env["PATH"] == os.environ["PATH"]


def test_a_spawned_child_sees_exactly_its_allowlist_env(planted_env: None) -> None:
    env = supervisor.child_env()
    done = supervisor.run_capture(["-I", "-c", ENV_CHILD], env=env, timeout_s=30)
    assert done.returncode == 0, done.stderr
    seen = set(json.loads(done.stdout)) - OS_ADDED
    assert seen == set(env) <= set(supervisor.BASE_ENV)
    assert not seen & set(PARENT_EXTRA)


def test_stdin_of_3_mb_and_stdout_and_stderr_over_1_mb_each_never_deadlock() -> None:
    data = os.urandom(3 * 1024 * 1024)
    code = (
        "import sys; d = sys.stdin.buffer.read(); "
        "sys.stderr.buffer.write(d[:1500000]); sys.stdout.buffer.write(d); "
        "sys.stderr.buffer.write(d[1500000:3000000])"
    )
    before = fd_count()
    done = supervisor.run_capture(
        ["-I", "-c", code], env=supervisor.child_env(), stdin=data, timeout_s=60
    )
    assert done.returncode == 0
    assert done.stdout == data
    assert done.stderr == data[:3000000]
    assert fd_count() == before


def test_the_child_is_its_own_process_group_leader_and_carries_the_job_token() -> None:
    code = "import os, sys; print(os.getpgid(0), os.getpid(), sys.argv[-1])"
    child = supervisor.spawn(
        ["-I", "-c", code], env=supervisor.child_env(), job="ab" * 16
    )
    try:
        out = supervisor.communicate(child, None, timeout_s=30)
    finally:
        child.close()
    pgid, pid, token = out.stdout.decode().split()
    assert int(pgid) == int(pid) == child.pid == child.pgid
    assert token == f"{supervisor.JOB_FLAG}{'ab' * 16}" == child.token
    assert child.start is None or child.start.startswith(("darwin:", "linux:"))
    assert out.returncode == 0


GRANDCHILD = """\
import os, sys, time
pid = os.posix_spawn(sys.executable, [sys.executable, "-I", "-c",
    "import time; time.sleep(60)"], {})
sys.stdout.write(f"{pid}\\n"); sys.stdout.flush()
sys.stderr.write("started\\n"); sys.stderr.flush()
time.sleep(60)
"""


def test_a_timeout_kills_the_whole_group_grandchild_included() -> None:
    before = fd_count()
    with pytest.raises(supervisor.ChildTimeout) as caught:
        supervisor.run_capture(
            ["-I", "-c", GRANDCHILD], env=supervisor.child_env(), timeout_s=1.5
        )
    err = caught.value
    grandchild = int(err.stdout.split()[0])
    assert group_gone(err.pgid)
    assert pid_gone(grandchild)
    assert fd_count() == before


def test_kill_group_escalates_to_sigkill_when_sigterm_is_ignored() -> None:
    code = (
        "import signal, sys, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); "
        "print('ready', flush=True); time.sleep(60)"
    )
    child = supervisor.spawn(["-I", "-c", code], env=supervisor.child_env())
    try:
        assert child.stdout is not None
        assert os.read(child.stdout, 16).startswith(b"ready")
        start = time.monotonic()
        supervisor.kill_group(child.pgid, grace_s=0.5)
        assert time.monotonic() - start < 10
        assert group_gone(child.pgid)
        assert child.wait(5) == -signal.SIGKILL
    finally:
        child.close()


def test_child_code_turns_sigterm_into_system_exit_so_finally_blocks_run(
    tmp_path: Path,
) -> None:
    marker = tmp_path / "finally-ran"
    body = (
        "import time, pathlib, sys\n"
        "try:\n"
        "    print('ready', flush=True); time.sleep(60)\n"
        "finally:\n"
        f"    pathlib.Path({str(marker)!r}).write_text('yes')\n"
    )
    child = supervisor.spawn(
        ["-I", "-c", supervisor.child_code(body)], env=supervisor.child_env()
    )
    try:
        assert child.stdout is not None
        assert os.read(child.stdout, 16).startswith(b"ready")
        supervisor.kill_group(child.pgid, grace_s=10)
        assert child.wait(5) == supervisor.TERM_EXIT
    finally:
        child.close()
    assert marker.read_text() == "yes"


def test_the_reaper_waits_only_for_its_own_child() -> None:
    other = os.posix_spawn(sys.executable, [sys.executable, "-I", "-c", "pass"], {})
    done = supervisor.run_capture(
        ["-I", "-c", "pass"], env=supervisor.child_env(), timeout_s=30
    )
    assert done.returncode == 0
    # The supervisor never reaped the other child: this process still can.
    pid, status = os.waitpid(other, 0)
    assert pid == other and os.waitstatus_to_exitcode(status) == 0


def test_spawn_never_forks(monkeypatch: pytest.MonkeyPatch) -> None:
    def no_fork(*args: object, **kwargs: object) -> None:
        raise AssertionError("fork used")

    monkeypatch.setattr(os, "fork", no_fork)
    done = supervisor.run_capture(
        ["-I", "-c", "print('hi')"], env=supervisor.child_env(), timeout_s=30
    )
    assert done.stdout == b"hi\n"


def test_lines_are_streamed_while_the_child_runs() -> None:
    code = "import time\nfor n in range(3):\n    print(n, flush=True); time.sleep(0.05)"
    lines: list[bytes] = []
    child = supervisor.spawn(["-I", "-c", code], env=supervisor.child_env())
    try:
        out = supervisor.communicate(child, None, on_line=lines.append)
    finally:
        child.close()
    assert lines == [b"0", b"1", b"2"]
    assert out.returncode == 0


BASE_SIX = {"PATH", "HOME", "LANG", "TMPDIR", "B2P_DATA_DIR", "B2P_LAYERS_DIR"}
# Team lead 2026-11-07 (ARCH-16 amended): run and seed-store children also get the
# non-secret engine settings the API has; the ingest child stays at the base six.
ENGINE_SETTINGS = {
    "B2P_STATE": "fl",
    "B2P_DATA_LOCK": "/planted/data.lock",
    "B2P_DUCKDB_MEMORY_LIMIT": "1GB",
    "B2P_DUCKDB_THREADS": "2",
    "B2P_PARCELS_PER_CHUNK": "50000",
    "B2P_COUNTIES_PER_CHUNK": "1",
    "B2P_WORKSPACE": "/planted/workspace",
}


@pytest.fixture
def engine_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    for name, value in ENGINE_SETTINGS.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("B2P_STATEWIDE", "1")
    monkeypatch.setenv("B2P_GEO_BASE_URL", "https://planted.example")


def test_the_engine_child_env_adds_exactly_the_named_engine_settings(
    planted_env: None, engine_settings: None, settings: Settings
) -> None:
    env = supervisor.child_env(settings.data_dir, settings.layers_dir, engine=True)
    assert set(env) == BASE_SIX | set(ENGINE_SETTINGS)
    assert {k: env[k] for k in ENGINE_SETTINGS} == ENGINE_SETTINGS
    assert not set(env) & set(PARENT_EXTRA)


def test_the_ingest_child_sees_exactly_the_base_six(
    planted_env: None,
    engine_settings: None,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from b2p_api import projects

    code = (
        "import json, os, sys\n"
        "keys = sorted(k for k in os.environ if k != '__CF_USER_TEXT_ENCODING')\n"
        "head = {'code': 'unreadable', 'message': ','.join(keys)}\n"
        "sys.stdout.write(json.dumps(head) + '\\n')\n"
    )
    monkeypatch.setattr(projects, "INLINE_INGEST_MAX", 0)
    monkeypatch.setattr(projects, "INGEST_CHILD", code)
    with pytest.raises(projects.IngestError) as caught:
        projects.read_bill(b"plain words", "x.txt", settings=settings)
    assert set(caught.value.message.split(",")) == BASE_SIX


def test_the_seed_store_child_sees_the_base_six_and_the_engine_settings(
    planted_env: None,
    engine_settings: None,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    from b2p_api import app as app_module

    script = tmp_path / "planted_store.py"
    script.write_text(
        "import os, sys\n"
        "keys = sorted(k for k in os.environ if k != '__CF_USER_TEXT_ENCODING')\n"
        "sys.stderr.write(','.join(keys) + '\\n')\n"
        "sys.exit(1)\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(app_module, "SYNTH_STORE", script)
    with pytest.raises(ValueError, match="could not be built") as caught:
        app_module._build_store(settings)
    keys = str(caught.value).rsplit(": ", 1)[1]
    assert set(keys.split(",")) == BASE_SIX | set(ENGINE_SETTINGS)


# Session V08 WP2 (ARCH-16): a group whose members all exited but are not reaped yet
# (zombies) makes macOS killpg answer EPERM; kill_group must wait, never raise.
def test_kill_group_on_a_group_of_unreaped_zombies_waits_and_never_raises() -> None:
    for _ in range(5):
        pid = os.posix_spawn(
            sys.executable, [sys.executable, "-I", "-c", "pass"], {}, setpgroup=0
        )
        time.sleep(0.2)  # exited, not reaped: a zombie-only group
        reaper = threading.Timer(0.1, os.waitpid, (pid, 0))
        reaper.start()
        start = time.monotonic()
        assert supervisor.kill_group(pid, grace_s=0.5, gone_s=5) is True
        reaper.join()
        assert time.monotonic() - start < 5
        assert group_gone(pid)


def test_group_members_and_argv_find_the_job_token_of_a_live_child() -> None:
    child = supervisor.spawn(
        ["-I", "-c", "print('ready', flush=True); import time; time.sleep(60)"],
        env=supervisor.child_env(),
        job="cd" * 16,
    )
    try:
        assert child.stdout is not None
        assert os.read(child.stdout, 16).startswith(b"ready")
        assert supervisor.group_pids(child.pgid) == [child.pid]
        argv = supervisor.process_argv(child.pid)
        assert argv is not None and argv[-1] == f"{supervisor.JOB_FLAG}{'cd' * 16}"
        assert supervisor.group_has_token(child.pgid, child.token or "")
        assert not supervisor.group_has_token(child.pgid, f"{supervisor.JOB_FLAG}x")
        # A token that is a prefix of the real one is no match.
        assert not supervisor.group_has_token(
            child.pgid, f"{supervisor.JOB_FLAG}{'cd' * 15}"
        )
    finally:
        supervisor.kill_group(child.pgid, grace_s=1)
        child.close()
    assert supervisor.group_pids(child.pgid) == []
    assert supervisor.process_argv(child.pid) is None


def test_stop_orphan_never_signals_a_reused_pid_and_kills_its_own_group() -> None:
    innocent = supervisor.spawn(
        ["-I", "-c", "print('ready', flush=True); import time; time.sleep(60)"],
        env=supervisor.child_env(),
    )
    try:
        assert innocent.stdout is not None
        assert os.read(innocent.stdout, 16).startswith(b"ready")
        token = f"{supervisor.JOB_FLAG}{'ef' * 16}"
        outcome = supervisor.stop_orphan(
            innocent.pid, innocent.pgid, "darwin:1.000000", token, grace_s=0.2
        )
        assert outcome == "foreign"
        assert innocent.wait(0.3) is None  # never signalled: still running
        mine = supervisor.spawn(
            ["-I", "-c", "print('ready', flush=True); import time; time.sleep(60)"],
            env=supervisor.child_env(),
            job="ef" * 16,
        )
        assert mine.stdout is not None
        assert os.read(mine.stdout, 16).startswith(b"ready")
        # The start time is lost, but the leader carries the token: killed.
        assert supervisor.stop_orphan(mine.pid, mine.pgid, None, token) == "killed"
        assert group_gone(mine.pgid)
        mine.close()
        assert supervisor.stop_orphan(mine.pid, mine.pgid, mine.start, token) == "gone"
    finally:
        supervisor.kill_group(innocent.pgid, grace_s=1)
        innocent.close()


# V08 lead gate LOW: once the leader is reaped, an empty group is never signalled
# (its pgid may be reused); left members of our own group still are.
def test_stop_child_skips_a_reaped_empty_group_without_signalling(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    child = supervisor.spawn(["-I", "-c", "pass"], env=supervisor.child_env())
    try:
        assert child.wait(30) == 0
    finally:
        child.close()
    called: list[int] = []
    monkeypatch.setattr(supervisor, "kill_group", lambda pgid, *a: called.append(pgid))
    assert supervisor.stop_child(child) is True
    assert called == []


def test_stop_child_still_kills_members_left_after_the_leader_was_reaped() -> None:
    code = (
        "import os, sys\n"
        "pid = os.posix_spawn(sys.executable, [sys.executable, '-I', '-c',\n"
        "    'import time; time.sleep(60)'], {}, file_actions=[\n"
        "    (os.POSIX_SPAWN_OPEN, fd, os.devnull, os.O_WRONLY, 0) for fd in (1, 2)])\n"
        "sys.stdout.write(f'{pid}\\n'); sys.stdout.flush()\n"
    )
    child = supervisor.spawn(["-I", "-c", code], env=supervisor.child_env())
    try:
        out = supervisor.communicate(child, None, timeout_s=30)
    finally:
        child.close()
    grandchild = int(out.stdout.split()[0])
    assert child.returncode == 0 and grandchild in supervisor.group_pids(child.pgid)
    assert supervisor.stop_child(child, 0.5) is True
    assert pid_gone(grandchild)
    assert group_gone(child.pgid)


# -- V25 lead item A: a failure after posix_spawn leaves no child and no fd ----------


def _failing_thread(monkeypatch: pytest.MonkeyPatch, prefix: str) -> None:
    real = threading.Thread

    class Failing(real):  # type: ignore[valid-type,misc]
        def start(self) -> None:
            if self.name.startswith(prefix):
                raise RuntimeError("can't start new thread")
            super().start()

    monkeypatch.setattr(supervisor.threading, "Thread", Failing)


def _spawned_pids(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    pids: list[int] = []
    real = os.posix_spawn

    def spawn(*args: Any, **kw: Any) -> int:
        pid = real(*args, **kw)
        pids.append(pid)
        return pid

    monkeypatch.setattr(supervisor.os, "posix_spawn", spawn)
    return pids


@pytest.mark.parametrize(("prefix", "cap"), [("b2p-reap-", None), ("b2p-mem-", 256)])
def test_a_thread_start_failure_after_spawn_kills_the_child_and_closes_its_fds(
    monkeypatch: pytest.MonkeyPatch, prefix: str, cap: int | None
) -> None:
    before = fd_count()
    pids = _spawned_pids(monkeypatch)
    _failing_thread(monkeypatch, prefix)
    # Bounded: a regression that skips the kill must fail in seconds, never hang
    # the suite (the child ignores stdin EOF, so only the kill ends it).
    monkeypatch.setattr(supervisor, "GONE_WAIT_S", 0.5)
    try:
        start = time.monotonic()
        with pytest.raises(RuntimeError, match="can't start new thread"):
            supervisor.spawn(
                ["-I", "-c", "import time; time.sleep(60)"],
                env=supervisor.child_env(),
                stdin=True,
                mem_cap_mb=cap,
            )
        assert time.monotonic() - start < 5.0, "spawn's cleanup did not return"
        monkeypatch.undo()
        assert len(pids) == 1
        assert pid_gone(pids[0], timeout_s=2.0), "the child was not killed"
        assert group_gone(pids[0])
        with pytest.raises(ChildProcessError):  # reaped: no zombie left behind
            os.waitpid(pids[0], os.WNOHANG)
        assert fd_count() == before
    finally:
        for pid in pids:  # never leak a child, even when an assert failed
            try:
                os.killpg(pid, signal.SIGKILL)
                os.waitpid(pid, 0)
            except (ProcessLookupError, ChildProcessError, PermissionError):
                pass


def test_child_code_puts_a_source_engine_first_and_leaves_an_installed_one(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """V28b (lead 2026-11-22): every child runs python -I, so the code puts the API's
    own engine folder first on sys.path when it is a source tree (a worktree or a
    checker copy); an installed engine (site-packages) is left to the interpreter."""
    from b2p_api import supervisor

    src = tmp_path / "wt" / "engine"
    monkeypatch.setattr(supervisor, "engine_root", lambda: src)
    assert f"_b2p_sys.path.insert(0, {str(src)!r})" in supervisor.child_code("pass\n")
    site = tmp_path / "venv" / "lib" / "python3.12" / "site-packages"
    monkeypatch.setattr(supervisor, "engine_root", lambda: site)
    assert "path.insert" not in supervisor.child_code("pass\n")
