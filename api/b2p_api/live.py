"""This module runs the live lane: one bounded worker process that answers slider
requests outside the API process (D-4.2, D-4.5, ARCH-16).

Session V25 made it (BN-1). The worker starts through the supervisor (posix_spawn, own
process group, engine allowlist env) with a watchdog-only memory cap (no RLIMIT_AS),
and stays up between requests. A request is one JSON line on its stdin; the answer is
one JSON line on its stdout. A request that passes its time limit, finds the worker
busy past that limit, goes over the memory cap or gets a bad reply raises LiveFallback
(the caller turns it into a job), never a partial answer; the worker is then killed and
respawned on the next request. The evaluate handler over the mapped store waits for
V23 (session V25 WP1); until then the default worker says evaluate is not built.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import selectors
import threading
import time
from collections.abc import Mapping
from typing import Any

from b2p.public import LIVE_BYTES

from b2p_api import supervisor

log = logging.getLogger("b2p_api.live")

# estimate (D-4.2 sets a per-request limit but no value): about 6.7 times the 150 ms
# live p95 target (D-4.6), so a slow outlier still answers while a stuck evaluate
# becomes a job. Editable per worker; measured p95 decides the live scope (TL6).
LIVE_TIME_LIMIT_S = 1.0
# estimate: Python start plus the engine import on this Mac took about 0.6 s in the
# run child (V08 FOR THE TEAM LEAD 1); 30 s covers a loaded shared machine.
LIVE_START_S = 30.0
# estimate (lead answer Q4, STATUS "A-wave prep answers"): the V23 live-store LRU of
# 1,024 MiB of mapped bytes plus a 256 MiB worker margin (the run child's margin). One
# source, b2p.budget.LIVE_BYTES: V25 WP2 counts it in the 8 GB D-2.5 sum, so the run
# share (and the default chunk) leave room for it.
LIVE_MEM_MB = LIVE_BYTES // (1 << 20)  # 1,280
# estimate: a slider answer is a few Figures (tens of KB); 64 MiB bounds a planted or
# broken reply so the API never buffers an unbounded line.
LIVE_REPLY_MAX = 64 << 20
LIVE_STDERR_TAIL = 1 << 16  # bytes of the worker's log kept for a crash report
# estimate: close() waits at most this long for a request that holds the worker
# (a kill is repeated meanwhile, so the wait normally ends in milliseconds).
LIVE_CLOSE_S = 5.0

# The worker's -c code, behind the supervisor's SIGTERM prelude. {handlers} adds
# entries to HANDLERS (op name -> function of the args dict). Anything the handlers
# print goes to stderr; only replies reach the reply pipe.
_CHILD = """\
import json, os, sys
_b2p_out = os.fdopen(os.dup(1), "w", encoding="utf-8")
os.dup2(2, 1)
def _b2p_send(reply):
    _b2p_out.write(json.dumps(reply) + "\\n")
    _b2p_out.flush()
def h_ping(args):
    return {{"pid": os.getpid()}}
def h_evaluate(args):
    raise LookupError("evaluate is not built yet: it waits for the V23 store")
HANDLERS = {{"ping": h_ping, "evaluate": h_evaluate}}
{handlers}
_b2p_send({{"ready": os.getpid()}})
for _b2p_line in sys.stdin.buffer:
    _b2p_req = json.loads(_b2p_line)
    _b2p_id = _b2p_req["id"]
    try:
        _b2p_fn = HANDLERS[_b2p_req["op"]]
    except KeyError:
        _b2p_send({{"id": _b2p_id, "error": "unknown op " + str(_b2p_req["op"])}})
        continue
    try:
        _b2p_send({{"id": _b2p_id, "ok": _b2p_fn(_b2p_req["args"])}})
    except (LookupError, ValueError, OSError) as _b2p_exc:
        _b2p_send({{"id": _b2p_id, "error": str(_b2p_exc)}})
"""


class LiveFallback(Exception):
    """The live lane cannot answer this request whole; run it as a job instead.

    reason: time_limit, busy, memory_cap, crashed, bad_reply, start_failed or closed.
    """

    def __init__(self, reason: str, detail: str = "") -> None:
        super().__init__(f"{reason}: {detail}" if detail else reason)
        self.reason = reason
        self.detail = detail


class LiveError(Exception):
    """The worker refused the request (unknown run, bad override, not built). The
    worker stays up; the API maps this to a refusal, not a job."""


class _Reply(Exception):
    """Internal: the reply could not be read (reason as in LiveFallback)."""

    def __init__(self, reason: str, detail: str = "") -> None:
        super().__init__(reason)
        self.reason = reason
        self.detail = detail


class LiveWorker:
    """One live worker child, spawned on first use and after any kill.

    env is the child's environment (supervisor.child_env(..., engine=True)); handlers
    is extra -c code that adds HANDLERS entries (tests plant a stub evaluate there).
    Requests are served one at a time; a caller waits for the worker at most its own
    time limit, then gets LiveFallback("busy").
    """

    def __init__(
        self,
        env: Mapping[str, str],
        *,
        handlers: str = "",
        mem_cap_mb: int = LIVE_MEM_MB,
        time_limit_s: float = LIVE_TIME_LIMIT_S,
        start_timeout_s: float = LIVE_START_S,
        reply_max_bytes: int = LIVE_REPLY_MAX,
    ) -> None:
        if mem_cap_mb <= 0 or time_limit_s <= 0 or reply_max_bytes <= 0:
            raise ValueError("the live worker's cap, limit and reply size must be > 0")
        self.env = dict(env)
        self.code = supervisor.child_code(_CHILD.format(handlers=handlers))
        self.mem_cap_mb = mem_cap_mb
        self.time_limit_s = time_limit_s
        self.start_timeout_s = start_timeout_s
        self.reply_max_bytes = reply_max_bytes
        self.restarts = 0  # respawns after the first start
        self._lock = threading.Lock()
        self._child: supervisor.Child | None = None
        self._buf = bytearray()
        self._err = bytearray()
        self._err_lock = threading.Lock()
        self._next_id = 0
        self._started = False
        self._closed = False

    @property
    def pid(self) -> int:
        """The live worker's pid, starting it when none is up."""
        with self._lock:
            return self._ensure()[0].pid

    def child(self) -> supervisor.Child:
        """The running child, started (and ready) when none is up: a job-lane worker
        hands it to its job (JobContext.attach) so a cancel kills its group."""
        with self._lock:
            return self._ensure()[0]

    # -- lifecycle ---------------------------------------------------------------

    def _ensure(self) -> tuple[supervisor.Child, bool]:
        """Return the running child and whether it was spawned now (after waiting for
        its ready line). The caller holds the lock."""
        if self._closed:
            raise LiveFallback("closed", "the live worker was closed")
        child = self._child
        if child is not None and child.returncode is None:
            return child, False
        if child is not None:
            self._stop(child)
        if self._started:
            self.restarts += 1
        self._started = True
        try:
            child = supervisor.spawn(
                ["-I", "-c", self.code],
                env=self.env,
                stdin=True,
                mem_cap_mb=self.mem_cap_mb,
            )
        except (OSError, RuntimeError) as exc:
            # EAGAIN, ENOMEM, too many open files, a thread that cannot start: spawn
            # has already killed any child and closed its fds. The request becomes a
            # job; the next request tries a fresh start.
            raise LiveFallback("start_failed", repr(exc)) from None
        self._child = child
        if self._closed:  # BN FIX 6: close() came while this spawn ran
            self._stop(child)
            raise LiveFallback("closed", "the live worker was closed")
        self._buf = bytearray()
        with self._err_lock:
            self._err = bytearray()
        if child.stdout is None or child.stdin is None:  # spawn pipes both here
            self._stop(child)
            raise LiveFallback("start_failed", "the worker has no pipes")
        os.set_blocking(child.stdout, False)
        threading.Thread(
            target=self._drain_stderr,
            args=(child,),
            name=f"b2p-live-err-{child.pid}",
            daemon=True,
        ).start()
        try:
            ready = self._read_reply(child, time.monotonic() + self.start_timeout_s)
        except _Reply as bad:
            self._stop(child)
            raise LiveFallback("start_failed", bad.detail or bad.reason) from None
        if ready.get("ready") != child.pid:
            self._stop(child)
            raise LiveFallback("start_failed", "the worker did not say ready")
        return child, True

    def _drain_stderr(self, child: supervisor.Child) -> None:
        """Keep the last LIVE_STDERR_TAIL bytes of the worker's log (no pipe fills)."""
        fd = child.stderr
        if fd is None:
            return
        while True:
            try:
                chunk = os.read(fd, 1 << 16)
            except OSError:
                return
            if not chunk:
                # EOF: the whole group is gone. Only this thread closes the fd, so a
                # read never meets a number reused by another open.
                with contextlib.suppress(OSError):
                    os.close(fd)
                return
            with self._err_lock:
                if child is self._child:
                    self._err += chunk
                    if len(self._err) > 2 * LIVE_STDERR_TAIL:
                        del self._err[:-LIVE_STDERR_TAIL]

    def _stop(
        self, child: supervisor.Child, wait_s: float = supervisor.GONE_WAIT_S
    ) -> None:
        """Kill the worker's group (SIGKILL at once: a stuck evaluate holds no state
        worth a grace period) and close its pipes. The caller holds the lock. wait_s
        bounds each wait (empty group, leader reaped); close passes what is left."""
        supervisor.stop_child(child, grace_s=0.0, gone_s=wait_s)
        child.wait(wait_s)
        for name in ("stdin", "stdout"):
            fd = getattr(child, name)
            if fd is not None:
                setattr(child, name, None)
                with contextlib.suppress(OSError):
                    os.close(fd)
        # stderr is closed by its drain thread at EOF (never here: closing an fd
        # another thread reads could hand that read a reused number).
        child.stderr = None
        if self._child is child:
            self._child = None

    def close(self) -> None:
        """Stop the worker for good; later requests get LiveFallback("closed").

        Never waits for a busy request: the group is killed first (no fd is closed
        here), so that request reads EOF, falls back as crashed and releases the
        lock; then the pipes are closed under the lock. A request inside a worker
        start may hold the lock after its spawn but before it names the child, so the
        kill is repeated while waiting (BN FIX 6); that request then sees the close
        itself and stops its child. Every wait inside (lock, empty group, reap) gets
        only the time left, so close returns within about LIVE_CLOSE_S plus one 50 ms
        lock try (lead item B; kill_group alone could wait GONE_WAIT_S, 10 s)."""
        self._closed = True
        end = time.monotonic() + LIVE_CLOSE_S

        def left() -> float:
            return max(0.0, end - time.monotonic())

        while True:
            child = self._child
            if child is not None:
                supervisor.stop_child(child, grace_s=0.0, gone_s=left())
            if self._lock.acquire(timeout=0.05):
                try:
                    if self._child is not None:
                        self._stop(self._child, left())
                finally:
                    self._lock.release()
                return
            if time.monotonic() >= end:
                log.warning("live worker close: a request still holds the worker")
                return

    # -- requests ----------------------------------------------------------------

    def evaluate(
        self, args: Mapping[str, Any], *, time_limit_s: float | None = None
    ) -> Any:
        """Run the worker's evaluate on args (a JSON-serialisable mapping)."""
        return self.request("evaluate", args, time_limit_s=time_limit_s)

    def request(
        self,
        op: str,
        args: Mapping[str, Any],
        *,
        time_limit_s: float | None = None,
    ) -> Any:
        """Send one request and return its answer whole.

        Raise LiveError for the worker's refusal, LiveFallback when the request must
        become a job. The time limit (default self.time_limit_s) counts from the
        call: waiting for a busy worker uses it up too. A worker start counts
        against start_timeout_s, not the limit."""
        limit = self.time_limit_s if time_limit_s is None else time_limit_s
        start = time.monotonic()
        body = json.dumps({"op": op, "args": dict(args)})  # TypeError before any wait
        if not self._lock.acquire(timeout=limit):
            raise LiveFallback("busy", "the live worker is answering another request")
        try:
            self._next_id += 1
            req_id = self._next_id
            line = f'{{"id": {req_id}, {body[1:]}'.encode() + b"\n"
            child, spawned = self._ensure()
            deadline = (time.monotonic() if spawned else start) + limit
            try:
                self._write(child, line, deadline)
                reply = self._read_reply(child, deadline)
            except _Reply as bad:
                self._fail(child, bad.reason)
                raise LiveFallback(bad.reason, bad.detail) from None
            if reply.get("id") != req_id:
                self._fail(child, "bad_reply")
                raise LiveFallback("bad_reply", "the reply answered another request")
            if "error" in reply:
                raise LiveError(str(reply["error"]))
            if "ok" not in reply:
                self._fail(child, "bad_reply")
                raise LiveFallback("bad_reply", "the reply had no answer")
            return reply["ok"]
        finally:
            self._lock.release()

    def _fail(self, child: supervisor.Child, reason: str) -> None:
        with self._err_lock:
            tail = bytes(self._err[-2048:]).decode("utf-8", "replace").strip()
        log.warning(
            "live worker %d: %s; killed, respawned on the next request%s",
            child.pid,
            reason,
            f" ({tail.splitlines()[-1]})" if tail else "",
        )
        self._stop(child)

    def _reason_dead(self, child: supervisor.Child) -> str:
        child.wait(0.5)
        return "memory_cap" if child.mem_over is not None else "crashed"

    def _write(self, child: supervisor.Child, line: bytes, deadline: float) -> None:
        fd = child.stdin
        if fd is None:
            raise _Reply("crashed", "the worker's stdin is closed")
        view = memoryview(line)
        sent = 0
        os.set_blocking(fd, False)
        with selectors.DefaultSelector() as sel:
            sel.register(fd, selectors.EVENT_WRITE)
            while sent < len(view):
                left = deadline - time.monotonic()
                if left <= 0:
                    raise _Reply("time_limit", "the request was not taken in time")
                if not sel.select(left):
                    continue
                try:
                    sent += os.write(fd, view[sent:])
                except BlockingIOError:
                    continue
                except BrokenPipeError:
                    raise _Reply(self._reason_dead(child), "the worker ended") from None

    def _read_reply(self, child: supervisor.Child, deadline: float) -> dict[str, Any]:
        """Read one whole reply line before deadline, at most reply_max_bytes."""
        fd = child.stdout
        if fd is None:
            raise _Reply("crashed", "the worker's stdout is closed")
        with selectors.DefaultSelector() as sel:
            sel.register(fd, selectors.EVENT_READ)
            while b"\n" not in self._buf:
                if len(self._buf) > self.reply_max_bytes:
                    raise _Reply("bad_reply", "the reply is over its size cap")
                left = deadline - time.monotonic()
                if left <= 0:
                    raise _Reply("time_limit", "no whole answer within the limit")
                if not sel.select(left):
                    continue
                try:
                    chunk = os.read(fd, 1 << 16)
                except BlockingIOError:
                    continue
                if not chunk:
                    raise _Reply(self._reason_dead(child), "the worker ended")
                self._buf += chunk
        line, _, rest = bytes(self._buf).partition(b"\n")
        self._buf = bytearray(rest)
        if len(line) > self.reply_max_bytes:
            raise _Reply("bad_reply", "the reply is over its size cap")
        try:
            reply = json.loads(line)
        except ValueError:
            raise _Reply("bad_reply", "the reply is not JSON") from None
        if not isinstance(reply, dict):
            raise _Reply("bad_reply", "the reply is not an object")
        return reply
