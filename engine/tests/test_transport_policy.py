# These tests check the host policy of transport.open_url (ARCH-6: one HTTP guard).
# A caller's policy runs on the first URL and on every redirect target before any
# socket opens; check_url still refuses an inside address on every redirect hop; and
# the test seam (extra urllib handlers) replaces only the socket layer, so a supplied
# redirect handler can never send a request the policy has not passed.
# Session V05a made them.
import http.client
import http.server
import io
import threading
import urllib.error
import urllib.request
import urllib.response
from collections.abc import Callable, Iterator
from contextlib import contextmanager

import pytest
from b2p import transport


class OffList(Exception):
    """The test policy's refusal."""


def only(*hosts: str) -> Callable[[str], None]:
    def policy(url: str) -> None:
        host = urllib.request.urlparse(url).hostname
        if host not in hosts:
            raise OffList(url)

    return policy


@contextmanager
def server(
    routes: dict[str, tuple[int, dict[str, str], bytes]],
) -> Iterator[tuple[int, list[str]]]:
    """Serve routes on 127.0.0.1 and record every path asked for."""
    asked: list[str] = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802 (http.server name)
            asked.append(self.path)
            code, headers, body = routes.get(self.path, (404, {}, b""))
            self.send_response(code)
            for key, value in headers.items():
                self.send_header(key, value)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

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


def fetch(url: str, policy: Callable[[str], None] | None, **kw: object) -> bytes:
    guard = transport.Guard(url, None, 1 << 20, True)
    try:
        with transport.open_url(
            url,
            {},
            True,
            5.0,
            guard,
            policy=policy,
            **kw,  # type: ignore[arg-type]
        ) as resp:
            return resp.read()
    finally:
        guard.close()


def test_an_on_list_host_is_fetched_through_the_guard() -> None:
    with server({"/a": (200, {}, b"hello")}) as (port, asked):
        body = fetch(f"http://127.0.0.1:{port}/a", only("127.0.0.1"))
    assert body == b"hello"
    assert asked == ["/a"]


def test_an_off_list_host_is_refused_before_any_connect() -> None:
    with server({"/a": (200, {}, b"hello")}) as (port, asked), pytest.raises(OffList):
        fetch(f"http://127.0.0.1:{port}/a", only("localhost"))
    assert asked == []


def test_a_redirect_to_an_off_list_host_is_refused_before_it_is_followed() -> None:
    with server({}) as (other, other_asked):
        target = f"http://localhost:{other}/b"
        routes = {"/a": (302, {"Location": target}, b"")}
        with server(routes) as (port, asked), pytest.raises(OffList):
            fetch(f"http://127.0.0.1:{port}/a", only("127.0.0.1"))
    assert asked == ["/a"]
    assert other_asked == []


def test_a_redirect_to_a_private_address_is_refused_even_if_the_policy_allows_it() -> (
    None
):
    seen: list[str] = []

    def policy(url: str) -> None:
        seen.append(url)

    hop = {"Location": "http://10.0.0.1/inside"}
    refused = pytest.raises(ValueError, match="refusing")
    with server({"/a": (302, hop, b"")}) as (port, asked), refused:
        fetch(f"http://127.0.0.1:{port}/a", policy)
    assert asked == ["/a"]
    assert seen[-1] == "http://10.0.0.1/inside"


def test_an_on_list_redirect_is_followed() -> None:
    with server({"/b": (200, {}, b"moved")}) as (port, asked):
        routes = {"/a": (301, {"Location": f"http://127.0.0.1:{port}/b"}, b"")}
        with server(routes) as (first, first_asked):
            body = fetch(f"http://127.0.0.1:{first}/a", only("127.0.0.1"))
    assert body == b"moved"
    assert first_asked == ["/a"] and asked == ["/b"]


def _fake(reply: Callable[[urllib.request.Request], object]) -> object:
    class Fake(urllib.request.HTTPSHandler):
        def https_open(self, req: urllib.request.Request) -> object:  # type: ignore[override]
            return reply(req)

    return Fake()


def _response(
    url: str, code: int = 200, headers: dict[str, str] | None = None
) -> urllib.response.addinfourl:
    msg = http.client.HTTPMessage()
    for key, value in (headers or {}).items():
        msg[key] = value
    resp = urllib.response.addinfourl(io.BytesIO(b"ok"), msg, url, code)
    resp.msg = "fake"  # type: ignore[attr-defined]
    return resp


def test_the_handler_seam_still_runs_the_policy_on_the_first_url() -> None:
    sent: list[str] = []

    def reply(req: urllib.request.Request) -> object:
        sent.append(req.full_url)
        return _response(req.full_url)

    url = "https://example.com/x"
    guard = transport.Guard(url, None, 1 << 20, False)
    with pytest.raises(OffList):
        transport.open_url(
            url, {}, False, 5.0, guard, policy=only("ok.org"), handlers=[_fake(reply)]
        )
    guard.close()
    assert sent == []


def test_a_supplied_early_redirect_handler_never_sends_an_off_list_request() -> None:
    sent: list[str] = []

    def reply(req: urllib.request.Request) -> object:
        if req.host != "ok.org":
            sent.append(req.full_url)
            return _response(req.full_url)
        return _response(req.full_url, 302, {"Location": "https://evil.org/"})

    early = urllib.request.HTTPRedirectHandler()
    early.handler_order = -10
    url = "https://ok.org/x"
    guard = transport.Guard(url, None, 1 << 20, False)
    with pytest.raises(OffList):
        transport.open_url(
            url,
            {},
            False,
            5.0,
            guard,
            policy=only("ok.org"),
            handlers=[early, _fake(reply)],
        )
    guard.close()
    assert sent == []


def test_a_malformed_redirect_target_is_a_bad_redirect() -> None:
    def reply(req: urllib.request.Request) -> object:
        return _response(req.full_url, 302, {"Location": "https://[::1/x"})

    url = "https://ok.org/x"
    guard = transport.Guard(url, None, 1 << 20, False)
    with pytest.raises(transport.BadRedirect):
        transport.open_url(url, {}, False, 5.0, guard, handlers=[_fake(reply)])
    guard.close()


def test_first_hop_headers_are_not_carried_across_a_redirect() -> None:
    seen: list[tuple[str, str | None]] = []

    def reply(req: urllib.request.Request) -> object:
        seen.append((req.full_url, req.get_header("Cookie")))
        if req.full_url.endswith("/x"):
            return _response(req.full_url, 302, {"Location": "/y"})
        return _response(req.full_url)

    url = "https://ok.org/x"
    guard = transport.Guard(url, None, 1 << 20, False)
    with transport.open_url(
        url,
        {},
        False,
        5.0,
        guard,
        handlers=[_fake(reply)],
        first_hop_headers={"Cookie": "a=b"},
    ):
        pass
    guard.close()
    assert seen == [("https://ok.org/x", "a=b"), ("https://ok.org/y", None)]


def test_an_http_error_that_is_not_a_redirect_is_raised() -> None:
    failed = pytest.raises(urllib.error.HTTPError)
    with server({"/a": (500, {}, b"")}) as (port, _), failed as err:
        fetch(f"http://127.0.0.1:{port}/a", None)
    assert err.value.code == 500
