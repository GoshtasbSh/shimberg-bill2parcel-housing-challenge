# These tests check the address guard of transport.py from two sides. check_url reads a
# host the way the IDNA codec sends it, so invisible characters cannot hide an inside
# IP, and it refuses odd IPv6 forms and non-443 ports. The connection guard then checks
# the address each socket actually reached, which also covers names that resolve
# inside. Session 03 made them after a review (2026-10-05) found that one soft hyphen
# in '127<U+00AD>.0.0.1' let a redirect reach the loopback port.
import socket
import threading
from typing import Any

import pytest
from b2p import transport

# Each host resolved to the inside address in the comment on the reviewer's machine
# (socket.getaddrinfo, 2026-10-05); Python's IDNA codec deletes the hidden characters.
HIDDEN = [
    "https://127­.0.0.1/x",  # soft hyphen, 127.0.0.1
    "https://127.0.0.1​/x",  # zero width space at the end
    "https://​127.0.0.1/x",  # zero width space at the start
    "https://127.0.0.1﻿/x",  # zero width no-break space
    "https://169.254.169.254⁠/x",  # word joiner, 169.254.169.254
    "https://127.0.0.1͏/x",  # combining grapheme joiner
    "https://local­host/x",  # soft hyphen, ::1
]


@pytest.mark.parametrize("url", HIDDEN)
def test_check_url_refuses_an_inside_host_with_an_invisible_character(
    url: str,
) -> None:
    with pytest.raises(ValueError, match="refusing"):
        transport.check_url(url, allow_local_http=False)


def test_check_url_refuses_a_non_ascii_host_the_idna_codec_cannot_encode() -> None:
    with pytest.raises(ValueError, match="refusing"):
        transport.check_url("https://café..org/x", allow_local_http=False)


@pytest.mark.parametrize(
    "url", ["https://[::127.0.0.1]/x", "https://[::7f00:1]/x", "https://[fec0::1]/x"]
)
def test_check_url_refuses_an_ipv4_compatible_or_site_local_ipv6_address(
    url: str,
) -> None:
    with pytest.raises(ValueError, match="refusing"):
        transport.check_url(url, allow_local_http=False)


def test_check_url_refuses_a_port_other_than_443_unless_local_is_allowed() -> None:
    with pytest.raises(ValueError, match="port"):
        transport.check_url("https://1.1.1.1:22/x", allow_local_http=False)
    transport.check_url("https://www2.census.gov:443/x", allow_local_http=False)
    transport.check_url("https://127.0.0.1:8443/x", allow_local_http=True)


class _Sock:
    """A socket stand-in whose peer is a fixed address; it records being closed."""

    def __init__(self, peer: tuple[Any, ...]) -> None:
        self.peer, self.closed = peer, False

    def getpeername(self) -> tuple[Any, ...]:
        return self.peer

    def close(self) -> None:
        self.closed = True


REFUSED_PEERS = [
    ("169.254.169.254", 443),
    ("10.0.0.1", 443),
    ("::ffff:10.0.0.1", 443, 0, 0),
    ("64:ff9b::a9fe:a9fe", 443, 0, 0),
    ("::ffff:0:a9fe:a9fe", 443, 0, 0),
    ("fe80::1%en0", 443, 0, 4),
    ("::7f00:1", 443, 0, 0),
]


@pytest.mark.parametrize("peer", REFUSED_PEERS, ids=lambda p: p[0])
def test_the_guard_refuses_and_closes_a_socket_connected_inside(
    peer: tuple[Any, ...],
) -> None:
    for local in (False, True):
        sock = _Sock(peer)
        guard = transport.Guard("https://x.org/", None, 10, local)
        with pytest.raises(ValueError, match="refusing"):
            guard.vet(sock)  # type: ignore[arg-type]
        assert sock.closed


def test_the_guard_allows_loopback_only_when_local_is_allowed() -> None:
    for peer in [("127.0.0.1", 8443), ("::1", 8443, 0, 0)]:
        allowed = _Sock(peer)
        transport.Guard("u", None, 10, True).vet(allowed)  # type: ignore[arg-type]
        assert not allowed.closed
        refused = _Sock(peer)
        with pytest.raises(ValueError, match="refusing"):
            transport.Guard("u", None, 10, False).vet(refused)  # type: ignore[arg-type]
        assert refused.closed


def test_the_guard_allows_a_public_peer() -> None:
    sock = _Sock(("8.8.8.8", 443))
    transport.Guard("u", None, 10, False).vet(sock)  # type: ignore[arg-type]
    assert not sock.closed


def test_a_connection_that_reaches_loopback_sends_nothing_when_local_is_off() -> None:
    # open_url checks only redirect targets, so this reaches the socket guard directly.
    listener = socket.create_server(("127.0.0.1", 0))
    listener.settimeout(5)
    port, seen = listener.getsockname()[1], bytearray()

    def serve() -> None:
        try:
            conn, _ = listener.accept()
        except OSError:
            return
        with conn:
            conn.settimeout(2)
            try:
                while chunk := conn.recv(4096):
                    seen.extend(chunk)
            except OSError:
                return

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    url = f"https://127.0.0.1:{port}/secret"
    guard = transport.Guard(url, None, 1 << 20, False)
    try:
        with pytest.raises(ValueError, match="refusing"):
            transport.open_url(url, {}, False, 5.0, guard)
    finally:
        guard.close()
        thread.join(5)
        listener.close()
    assert bytes(seen) == b""
