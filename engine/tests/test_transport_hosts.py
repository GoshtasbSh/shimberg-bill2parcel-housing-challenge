# These tests check that no spelling of an inside host gets a request: check_url
# refuses an inside IP literal before any connect, and the socket guard refuses every
# connection that reached a loopback address before a byte is sent, however the host
# was written. A name the resolver cannot find counts as a refusal too, since nothing
# was sent (some resolvers do not map the trailing-dot local name).
# Session 03 made them after a review found check_url's own host checks repeated it.
import socket
import threading

import pytest
from b2p import transport
from b2p.transport import check_url

# Each spelling reaches 127.0.0.1 (a legacy IPv4 form, a local name, or a soft hyphen
# the IDNA codec deletes); the review that removed check_url's host checks listed them.
LOOPBACK_SPELLINGS = [
    "127.0.0.1",
    "2130706433",
    "0x7f000001",
    "127.1",
    "localhost",
    "LocalHost.",
    "127\u00ad.0.0.1",
]


def _listen() -> tuple[socket.socket, bytearray, threading.Event]:
    """Listen on 127.0.0.1 and record every byte any connection sends until stopped."""
    listener = socket.create_server(("127.0.0.1", 0))
    listener.settimeout(0.05)
    seen, stop = bytearray(), threading.Event()

    def serve() -> None:
        while not stop.is_set():
            try:
                conn, _ = listener.accept()
            except OSError:
                continue
            with conn:
                conn.settimeout(0.5)
                try:
                    while chunk := conn.recv(4096):
                        seen.extend(chunk)
                except OSError:
                    continue

    threading.Thread(target=serve, daemon=True).start()
    return listener, seen, stop


def _refused(error: BaseException) -> bool:
    """True for the guard's refusal, or for a lookup that found no address at all."""
    if isinstance(error, ValueError):
        return "not a public address" in str(error)
    return isinstance(getattr(error, "reason", error), socket.gaierror)


def _refused_first(error: BaseException) -> bool:
    """Since V05b open_url runs check_url on the first url too, so a plain http url
    or a port other than 443 is refused there, before the socket guard is reached."""
    text = str(error)
    first = "only https" in text or "only port 443" in text
    return (isinstance(error, ValueError) and first) or _refused(error)


@pytest.mark.parametrize("host", LOOPBACK_SPELLINGS)
@pytest.mark.parametrize("scheme", ["http", "https"])
def test_no_spelling_of_a_loopback_host_gets_a_byte_when_local_is_off(
    host: str, scheme: str
) -> None:
    listener, seen, stop = _listen()
    url = f"{scheme}://{host}:{listener.getsockname()[1]}/secret"
    guard = transport.Guard(url, None, 1 << 20, False)
    try:
        with pytest.raises((ValueError, OSError)) as info:
            transport.open_url(url, {}, False, 5.0, guard)
    finally:
        guard.close()
        stop.set()
        listener.close()
    assert _refused_first(info.value)
    assert bytes(seen) == b""


@pytest.mark.parametrize("host", LOOPBACK_SPELLINGS)
def test_the_socket_guard_refuses_every_loopback_spelling_when_local_is_off(
    host: str,
) -> None:
    # The socket guard behind open_url, reached directly now that check_url on the
    # first url stops these spellings earlier (V05b); nothing may be sent.
    listener, seen, stop = _listen()
    url = f"https://{host}:{listener.getsockname()[1]}/secret"
    guard = transport.Guard(url, None, 1 << 20, False)
    try:
        with pytest.raises((ValueError, OSError)) as info:
            guard.connect((host, listener.getsockname()[1]), 5.0)
    finally:
        guard.close()
        stop.set()
        listener.close()
    assert _refused(info.value) or isinstance(info.value, UnicodeError)
    assert bytes(seen) == b""


def test_check_url_allows_https_loopback_only_when_local_is_allowed() -> None:
    check_url("https://127.0.0.1:8443/x.zip", allow_local_http=True)
    check_url("http://localhost:8080/x.zip", allow_local_http=True)


@pytest.mark.parametrize(
    "url",
    ["https://www2.census.gov/x.zip", "https://8.8.8.8/x", "https://[2001:4860::1]/x"],
)
def test_check_url_allows_https_to_a_public_host(url: str) -> None:
    check_url(url, allow_local_http=False)


@pytest.mark.parametrize(
    "url",
    ["http://www2.census.gov/x", "ftp://a.org/x", "https://u@a.org/x", "https:///x"],
)
def test_check_url_refuses_plain_http_another_scheme_a_user_or_no_host(
    url: str,
) -> None:
    with pytest.raises(ValueError, match="only https"):
        check_url(url, allow_local_http=False)


def test_check_url_refuses_plain_http_to_a_remote_host_even_in_tests() -> None:
    with pytest.raises(ValueError, match="only https"):
        check_url("http://10.0.0.1:8080/x", allow_local_http=True)


@pytest.mark.parametrize(
    "host",
    ["10.0.0.5", "169.254.169.254", "[fd00::1]", "[::ffff:10.0.0.5]", "0.0.0.0"],  # noqa: S104
)
def test_check_url_refuses_an_inside_ip_literal_before_any_connect(host: str) -> None:
    with pytest.raises(ValueError, match="not a public address"):
        check_url(f"https://{host}/x", allow_local_http=False)
