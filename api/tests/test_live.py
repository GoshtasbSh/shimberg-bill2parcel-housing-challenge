"""Tests for the live worker shell: one bounded child that answers slider requests
outside the API process, with a per-request time limit, a watchdog-only memory cap,
respawn after a kill, and a job fallback instead of any partial answer.

Session V25 made them (BN-1, D-4.2, D-4.5, ARCH-16). The evaluate handler is a planted
stub: the real evaluate over the mapped store waits for V23.
"""

from __future__ import annotations

import contextlib
import json
import os
import signal
import threading
import time
from typing import Any

import pytest
from b2p_api import live, supervisor

ECHO = """
def h_evaluate(args):
    return {"echo": args, "pid": os.getpid()}
HANDLERS["evaluate"] = h_evaluate
"""
SLOW = """
import time
def h_evaluate(args):
    time.sleep(args.get("sleep", 0))
    return {"pid": os.getpid()}
HANDLERS["evaluate"] = h_evaluate
"""
REFUSE = """
def h_evaluate(args):
    raise ValueError("no such run")
HANDLERS["evaluate"] = h_evaluate
"""
HOG = """
def h_evaluate(args):
    keep = []
    for _ in range(200):
        keep.append(bytearray(8 << 20))
        for i in range(0, len(keep[-1]), 4096):
            keep[-1][i] = 1
    return {"n": len(keep)}
HANDLERS["evaluate"] = h_evaluate
"""
HUGE = """
def h_evaluate(args):
    return {"blob": "x" * (args["n"])}
HANDLERS["evaluate"] = h_evaluate
"""
ENV = """
def h_evaluate(args):
    return {"env": sorted(os.environ)}
HANDLERS["evaluate"] = h_evaluate
"""


def group_gone(pgid: int, timeout_s: float = 5.0) -> bool:
    end = time.monotonic() + timeout_s
    while time.monotonic() < end:
        if not supervisor.group_alive(pgid):
            return True
        time.sleep(0.01)
    return False


def worker(handlers: str, **kw: object) -> live.LiveWorker:
    env = supervisor.child_env(engine=True)
    return live.LiveWorker(env, handlers=handlers, **kw)  # type: ignore[arg-type]


def test_evaluate_runs_in_a_child_never_in_the_api_process() -> None:
    w = worker(ECHO)
    try:
        out = w.evaluate({"fee": 1000})
        assert out["echo"] == {"fee": 1000}
        assert out["pid"] != os.getpid()
        assert out["pid"] == w.pid
    finally:
        w.close()


def test_the_worker_is_kept_between_requests() -> None:
    w = worker(ECHO)
    try:
        first = w.evaluate({})["pid"]
        assert all(w.evaluate({"i": i})["pid"] == first for i in range(20))
    finally:
        w.close()


def test_a_request_over_the_time_limit_falls_back_to_a_job_and_kills_the_worker() -> (
    None
):
    w = worker(SLOW, time_limit_s=0.3)
    try:
        pid = w.evaluate({})["pid"]
        start = time.monotonic()
        with pytest.raises(live.LiveFallback) as hit:
            w.evaluate({"sleep": 30})
        assert hit.value.reason == "time_limit"
        assert time.monotonic() - start < 3.0
        assert group_gone(pid)
        # The next request gets a fresh worker and a whole answer.
        assert w.evaluate({})["pid"] != pid
    finally:
        w.close()


def test_a_killed_worker_is_respawned_on_the_next_request() -> None:
    w = worker(ECHO)
    try:
        pid = w.evaluate({})["pid"]
        os.killpg(pid, signal.SIGKILL)
        assert group_gone(pid)
        out = w.evaluate({"after": 1})
        assert out["pid"] != pid
        assert out["echo"] == {"after": 1}
        assert w.restarts == 1
    finally:
        w.close()


def test_a_refusal_in_the_child_is_an_error_and_keeps_the_worker() -> None:
    w = worker(REFUSE)
    try:
        pid = w.pid
        with pytest.raises(live.LiveError, match="no such run"):
            w.evaluate({})
        assert w.pid == pid
        assert supervisor.group_alive(pid)
    finally:
        w.close()


def test_the_memory_watchdog_kills_a_worker_over_its_cap_and_falls_back() -> None:
    w = worker(HOG, mem_cap_mb=256, time_limit_s=20.0)
    try:
        pid = w.pid
        with pytest.raises(live.LiveFallback) as hit:
            w.evaluate({})
        assert hit.value.reason == "memory_cap"
        assert group_gone(pid)
    finally:
        w.close()


def test_a_reply_over_the_size_cap_is_never_read_whole_and_falls_back() -> None:
    w = worker(HUGE, reply_max_bytes=1 << 16)
    try:
        pid = w.pid
        assert w.evaluate({"n": 10})["blob"] == "x" * 10
        with pytest.raises(live.LiveFallback) as hit:
            w.evaluate({"n": 1 << 20})
        assert hit.value.reason == "bad_reply"
        assert group_gone(pid)
        assert w.evaluate({"n": 3})["blob"] == "xxx"
    finally:
        w.close()


def test_a_second_request_waits_and_falls_back_when_the_worker_stays_busy() -> None:
    w = worker(SLOW, time_limit_s=1.0)
    w.evaluate({})
    errors: list[str] = []

    def slow() -> None:
        try:
            w.evaluate({"sleep": 0.8})
        except live.LiveFallback as exc:
            errors.append(exc.reason)

    try:
        t = threading.Thread(target=slow)
        t.start()
        time.sleep(0.1)
        with pytest.raises(live.LiveFallback) as hit:
            w.evaluate({}, time_limit_s=0.2)
        assert hit.value.reason == "busy"
        t.join()
        assert errors == []
    finally:
        w.close()


def test_the_worker_sees_only_the_engine_allowlist(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("B2P_LLM_API_KEY", "planted-not-a-key")
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.invalid:1")
    w = worker(ENV)
    try:
        # macOS adds __CF_USER_TEXT_ENCODING; PEP 538 may add LC_CTYPE (C locale).
        names = set(w.evaluate({})["env"]) - {"__CF_USER_TEXT_ENCODING", "LC_CTYPE"}
        assert names <= set(supervisor.BASE_ENV + supervisor.ENGINE_ENV)
        assert "B2P_LLM_API_KEY" not in names
    finally:
        w.close()


def test_close_empties_the_group_and_leaks_no_fds() -> None:
    before = len(os.listdir("/dev/fd"))
    w = worker(SLOW, time_limit_s=0.2)
    pids = [w.pid]
    for _ in range(3):
        with pytest.raises(live.LiveFallback):
            w.evaluate({"sleep": 5})
        pids.append(w.evaluate({})["pid"])
    w.close()
    assert all(group_gone(p) for p in pids)
    assert len(os.listdir("/dev/fd")) <= before
    with pytest.raises(live.LiveFallback) as hit:
        w.evaluate({})
    assert hit.value.reason == "closed"


def test_the_default_worker_answers_ping_and_says_evaluate_is_not_built() -> None:
    w = live.LiveWorker(supervisor.child_env(engine=True))
    try:
        assert w.request("ping", {})["pid"] == w.pid
        with pytest.raises(live.LiveError, match="not built"):
            w.evaluate({})
    finally:
        w.close()


def test_a_request_is_one_json_line_and_args_must_serialise() -> None:
    w = worker(ECHO)
    try:
        with pytest.raises(TypeError):
            w.evaluate({"bad": object()})
        # A newline inside a string never splits the frame.
        assert w.evaluate({"s": "a\nb"})["echo"] == {"s": "a\nb"}
        assert json.dumps(w.evaluate({"x": 0.1})["echo"]) == '{"x": 0.1}'
    finally:
        w.close()


ENDLESS = """
import time
def h_evaluate(args):
    _b2p_out.write("x" * (1 << 20))
    _b2p_out.flush()
    time.sleep(30)
HANDLERS["evaluate"] = h_evaluate
"""


def test_an_endless_reply_line_stops_at_the_size_cap_not_the_time_limit() -> None:
    w = worker(ENDLESS, reply_max_bytes=1 << 16, time_limit_s=10.0)
    try:
        start = time.monotonic()
        with pytest.raises(live.LiveFallback) as hit:
            w.evaluate({})
        assert hit.value.reason == "bad_reply"
        assert time.monotonic() - start < 5.0
    finally:
        w.close()


def test_close_never_waits_for_a_busy_request() -> None:
    w = worker(SLOW, time_limit_s=60.0)
    pid = w.pid
    got: list[str] = []

    def busy() -> None:
        try:
            w.evaluate({"sleep": 60})
        except live.LiveFallback as exc:
            got.append(exc.reason)

    t = threading.Thread(target=busy)
    t.start()
    time.sleep(0.3)
    start = time.monotonic()
    w.close()
    assert time.monotonic() - start < 5.0
    t.join(5.0)
    assert not t.is_alive()
    assert got == ["crashed"]
    assert group_gone(pid)


STALE_ID = """
def h_evaluate(args):
    _b2p_send({"id": -1, "ok": {"stale": True}})
    return {"fresh": True}
HANDLERS["evaluate"] = h_evaluate
"""
SLOW_START = """
import time
time.sleep(20)
"""


def test_a_reply_to_another_request_id_is_never_taken_as_the_answer() -> None:
    w = worker(STALE_ID)
    try:
        pid = w.pid
        with pytest.raises(live.LiveFallback) as hit:
            w.evaluate({})
        assert hit.value.reason == "bad_reply"
        assert group_gone(pid)
    finally:
        w.close()


def test_close_during_a_worker_start_is_bounded_and_leaves_no_child() -> None:
    w = worker(SLOW_START, start_timeout_s=60.0)
    got: list[str] = []

    def start() -> None:
        try:
            w.evaluate({})
        except live.LiveFallback as exc:
            got.append(exc.reason)

    t = threading.Thread(target=start)
    t.start()
    time.sleep(0.3)  # the request is inside the start, holding the lock
    began = time.monotonic()
    w.close()
    assert time.monotonic() - began < 5.0
    t.join(10.0)
    assert not t.is_alive()
    assert got and got[0] in ("start_failed", "closed")
    assert w._child is None


def test_close_is_bounded_even_when_the_group_never_empties(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # V25 lead item B: kill_group may wait GONE_WAIT_S (10 s) for an empty group;
    # close passes its remaining time down, so the whole close stays near its bound.
    w = worker(SLOW, time_limit_s=60.0)
    pid = w.pid
    t = threading.Thread(target=lambda: _quiet(w, {"sleep": 60}))
    t.start()
    time.sleep(0.3)
    monkeypatch.setattr(live, "LIVE_CLOSE_S", 0.5)
    monkeypatch.setattr(live.supervisor, "group_alive", lambda pgid: True)
    began = time.monotonic()
    w.close()
    took = time.monotonic() - began
    monkeypatch.undo()
    assert took < 2.0, took
    t.join(15.0)
    assert group_gone(pid)


def test_close_of_an_idle_worker_is_bounded_when_its_group_never_empties(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    w = worker(ECHO)
    pid = w.pid
    monkeypatch.setattr(live, "LIVE_CLOSE_S", 0.5)
    monkeypatch.setattr(live.supervisor, "group_alive", lambda pgid: True)
    # A member left that is not the leader: stop_child still kills and waits.
    monkeypatch.setattr(live.supervisor, "group_pids", lambda pgid: [pgid + 1])
    # The leader is already dead, so a real killpg would fail fast: pretend a
    # member still takes signals, the case where only gone_s bounds the wait.
    real_signal = live.supervisor._signal_group

    def signal_group(pgid: int, signum: int) -> bool:
        real_signal(pgid, signum)
        return True

    monkeypatch.setattr(live.supervisor, "_signal_group", signal_group)
    began = time.monotonic()
    w.close()
    took = time.monotonic() - began
    monkeypatch.undo()
    assert took < 2.0, took
    assert group_gone(pid)


def _quiet(w: live.LiveWorker, args: dict[str, Any]) -> None:
    with contextlib.suppress(live.LiveFallback):
        w.evaluate(args)


def test_a_close_that_lands_during_the_spawn_stops_the_new_child(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    w = worker(ECHO)
    real = live.supervisor.spawn
    made: list[supervisor.Child] = []

    def spawn(*args: Any, **kw: Any) -> supervisor.Child:
        child = real(*args, **kw)
        made.append(child)
        w._closed = True  # close() ran between the closed check and the spawn
        return child

    monkeypatch.setattr(live.supervisor, "spawn", spawn)
    with pytest.raises(live.LiveFallback) as hit:
        w.evaluate({})
    assert hit.value.reason == "closed"
    assert made and group_gone(made[0].pgid)
    assert w._child is None


@pytest.mark.parametrize(
    "exc", [OSError(35, "Resource temporarily unavailable"), RuntimeError("no thread")]
)
def test_a_spawn_failure_becomes_a_start_failed_fallback(
    monkeypatch: pytest.MonkeyPatch, exc: Exception
) -> None:
    # Lead item: a spawn OSError or RuntimeError (EAGAIN, a thread that cannot
    # start) is a job fallback, never an uncaught error out of the live lane.
    w = worker(ECHO)

    def spawn(*args: Any, **kw: Any) -> supervisor.Child:
        raise exc

    monkeypatch.setattr(live.supervisor, "spawn", spawn)
    try:
        with pytest.raises(live.LiveFallback) as hit:
            w.evaluate({})
        assert hit.value.reason == "start_failed"
        assert hit.value.detail == repr(exc)
        assert w._child is None
        monkeypatch.undo()
        assert w.evaluate({"after": 1})["echo"] == {"after": 1}  # next start works
    finally:
        w.close()
