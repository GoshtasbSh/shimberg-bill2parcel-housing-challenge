# These tests check the V05b additions to transport.open_url (ARCH-6: one HTTP guard):
# a request body with a method (the NaviGator POST), follow_redirects=False (a redirect
# is refused and its target never sees the request), check_url on the first URL too,
# and a read that a fired watchdog cut short raises DeadlinePassed instead of looking
# like a clean end of body. Session V05b made them.
import http.server
import socket
import threading
import time
import urllib.request
from collections.abc import Iterator
from contextlib import contextmanager

import pytest
from b2p import transport


@contextmanager
def server(
    routes: dict[str, tuple[int, dict[str, str], bytes]],
) -> Iterator[tuple[int, list[tuple[str, str, bytes, str | None]]]]:
    """Serve routes on 127.0.0.1; record (method, path, body, Authorization)."""
    asked: list[tuple[str, str, bytes, str | None]] = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def _answer(self) -> None:
            size = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(size) if size else b""
            auth = self.headers.get("Authorization")
            asked.append((self.command, self.path, body, auth))
            code, headers, reply = routes.get(self.path, (404, {}, b""))
            self.send_response(code)
            for key, value in headers.items():
                self.send_header(key, value)
            self.send_header("Content-Length", str(len(reply)))
            self.end_headers()
            self.wfile.write(reply)

        do_GET = do_POST = _answer  # noqa: N815 (http.server names)

        def log_message(self, *args: object) -> None:
            return

    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        yield httpd.server_address[1], asked
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_a_post_body_and_method_reach_the_server_through_the_guard() -> None:
    with server({"/v1/chat": (200, {}, b'{"ok": 1}')}) as (port, asked):
        url = f"http://127.0.0.1:{port}/v1/chat"
        guard = transport.Guard(url, time.monotonic() + 5, 1 << 20, True)
        try:
            with transport.open_url(
                url,
                {"Content-Type": "application/json"},
                True,
                5.0,
                guard,
                data=b'{"q": 1}',
                follow_redirects=False,
                first_hop_headers={"Authorization": "Bearer t"},
            ) as resp:
                body = resp.read()
        finally:
            guard.close()
    assert body == b'{"ok": 1}'
    assert asked == [("POST", "/v1/chat", b'{"q": 1}', "Bearer t")]
    assert guard.read > 0  # the guarded socket layer counted the bytes


def test_without_a_body_open_url_still_sends_a_get() -> None:
    with server({"/a": (200, {}, b"hi")}) as (port, asked):
        url = f"http://127.0.0.1:{port}/a"
        guard = transport.Guard(url, None, 1 << 20, True)
        try:
            with transport.open_url(url, {}, True, 5.0, guard) as resp:
                assert resp.read() == b"hi"
        finally:
            guard.close()
    assert [a[:2] for a in asked] == [("GET", "/a")]


def test_follow_redirects_false_refuses_a_redirect_and_the_target_sees_nothing() -> (
    None
):
    with server({"/steal": (200, {}, b"x")}) as (other, other_asked):
        hop = {"Location": f"http://127.0.0.1:{other}/steal"}
        with server({"/a": (307, hop, b"")}) as (port, asked):
            url = f"http://127.0.0.1:{port}/a"
            guard = transport.Guard(url, None, 1 << 20, True)
            with pytest.raises(transport.RedirectRefused) as info:
                transport.open_url(
                    url,
                    {},
                    True,
                    5.0,
                    guard,
                    data=b"secret body",
                    follow_redirects=False,
                    first_hop_headers={"Authorization": "Bearer t"},
                )
            guard.close()
    assert isinstance(info.value, transport.DownloadError)
    assert len(asked) == 1
    assert other_asked == []


def test_a_body_with_redirects_followed_is_refused_before_any_request() -> None:
    guard = transport.Guard("https://example.org/", None, 1 << 20)
    with pytest.raises(ValueError, match="follow_redirects"):
        transport.open_url("https://example.org/", {}, False, 5.0, guard, data=b"x")
    guard.close()


def test_check_url_runs_on_the_first_url_before_any_handler_is_called() -> None:
    called: list[str] = []

    class Fake(urllib.request.HTTPHandler):
        def http_open(self, req: urllib.request.Request) -> object:  # type: ignore[override]
            called.append(req.full_url)
            raise AssertionError("no request may be sent")

    for url, local in (
        ("http://example.org/a", False),  # plain http without allow_local
        ("http://10.0.0.1/a", True),  # an inside address
    ):
        guard = transport.Guard(url, None, 1 << 20, local)
        with pytest.raises(ValueError, match="refusing"):
            transport.open_url(url, {}, local, 5.0, guard, handlers=[Fake()])
        guard.close()
    assert called == []


def _stall_server() -> tuple[socket.socket, threading.Event]:
    """Send headers for a long body, then a few bytes, then stall."""
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    stop = threading.Event()

    def stall() -> None:
        conn, _ = listener.accept()
        conn.recv(65536)
        conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 100000\r\n\r\nabc")
        stop.wait(10)
        conn.close()

    threading.Thread(target=stall, daemon=True).start()
    return listener, stop


@pytest.mark.parametrize("method", ["read1", "read"])
def test_a_read_cut_short_by_the_watchdog_raises_deadline_passed(method: str) -> None:
    listener, stop = _stall_server()
    url = f"http://127.0.0.1:{listener.getsockname()[1]}/"
    guard = transport.Guard(url, time.monotonic() + 0.5, 1 << 20, True)
    started = time.monotonic()
    try:
        with (
            transport.open_url(url, {}, True, 30.0, guard) as resp,
            pytest.raises(transport.DeadlinePassed),
        ):
            read = getattr(resp, method)
            while read(65536):
                pass
    finally:
        guard.close()
        stop.set()
        listener.close()
    assert time.monotonic() - started < 5


class _Ended:
    """A response file at its end: every read returns no bytes."""

    def read(self, n: int | None = -1) -> bytes:
        return b""

    read1 = readline = read

    def readinto(self, buffer: bytearray) -> int:
        return 0


@pytest.mark.parametrize("method", ["read", "read1", "readline", "readinto"])
def test_an_empty_read_after_the_watchdog_fired_raises_deadline_passed(
    method: str,
) -> None:
    guard = transport.Guard("https://example.org/", None, 1 << 20)
    counted = transport._Counted(_Ended(), guard)
    arg = bytearray(8) if method == "readinto" else 8
    assert not getattr(counted, method)(arg)  # not fired: a clean end of body
    guard.fired = True
    with pytest.raises(transport.DeadlinePassed):
        getattr(counted, method)(arg)
    assert counted.read(0) == b""  # asking for no bytes is never a cut


def test_an_empty_read_without_the_watchdog_is_a_plain_end_of_body() -> None:
    with server({"/a": (200, {}, b"")}) as (port, _):
        url = f"http://127.0.0.1:{port}/a"
        guard = transport.Guard(url, time.monotonic() + 5, 1 << 20, True)
        try:
            with transport.open_url(url, {}, True, 5.0, guard) as resp:
                assert resp.read1(10) == b""
                assert resp.read(0) == b""
        finally:
            guard.close()
