"""This module opens one HTTP exchange for download.py under a hard deadline and cap.

A watchdog shuts the socket when the deadline passes, even inside a header or chunk
read; each TCP connect waits at most the time left; and every byte read from the
server (status line, headers, chunk lines, trailers and body) counts against the cap.
check_url vets a URL's scheme, user name, port and any IP literal host, and vet_peer
refuses a socket that reached a non-public address before any byte is sent. Session
03 made it from download.py.
"""

import functools
import ipaddress
import socket
import ssl
import threading
import time
import urllib.error
import urllib.request
from http.client import HTTPConnection, HTTPResponse, HTTPSConnection
from typing import Any, cast
from urllib.parse import urljoin, urlsplit

__all__ = ["DeadlinePassed", "DownloadError", "Guard", "TooLarge", "check_url"]

_MAX_REDIRECTS = 5
_REDIRECT_CODES = frozenset({301, 302, 303, 307, 308})
# Chosen room for the bytes around a body: headers, chunk lines and trailers may add
# 1 MiB plus one byte per hundred of the body cap before the exchange is refused.
OVERHEAD_FLOOR = 1 << 20
_LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost"})
_NAT64 = ipaddress.IPv6Network("64:ff9b::/96")  # RFC 6052 well-known prefix
_IPV4_COMPAT = ipaddress.IPv6Network("::/96")  # RFC 4291 deprecated IPv4-compatible
_IPV4_TRANSLATED = ipaddress.IPv6Network("::ffff:0:0:0/96")  # RFC 2765 s2 (SIIT)
_HTTPS_PORT = 443


def check_url(url: str, allow_local_http: bool) -> None:
    """Allow https, and http to 127.0.0.1 or localhost only with allow_local_http.

    A user name in the address is refused, and so is a port other than 443 unless
    allow_local_http is set (the test servers use any port). A host written as an IP
    that is not public is refused before any connect (loopback only with
    allow_local_http). Other spellings are left to vet_peer, which checks the address
    every socket really reached before any byte is sent.
    """
    parts = urlsplit(url)
    scheme, host = parts.scheme.lower(), (parts.hostname or "").lower()
    plain_ok = scheme == "http" and allow_local_http and host in _LOCAL_HOSTS
    if "@" in parts.netloc or not host or not (scheme == "https" or plain_ok):
        raise ValueError(
            f"refusing {url!r}: only https, or http to 127.0.0.1 or localhost in tests,"
            " with no user name in the address"
        )
    if parts.port not in (None, _HTTPS_PORT) and not allow_local_http:
        raise ValueError(f"refusing {url!r}: only port 443 is allowed")
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return
    if not (_public(ip) or (allow_local_http and ip.is_loopback)):
        raise ValueError(f"refusing {url!r}: {host} is not a public address")


def _public(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    """Return True when ip is a global, not multicast, address outside the IPv6 forms
    that hide IPv4."""
    if ip.is_multicast:
        return False
    if isinstance(ip, ipaddress.IPv6Address):
        hidden = (_NAT64, _IPV4_COMPAT, _IPV4_TRANSLATED)
        if any(ip in net for net in hidden) or ip.is_site_local:
            return False  # ipaddress counts these as global
        if ip.ipv4_mapped is not None:
            return ip.ipv4_mapped.is_global
    return ip.is_global


def vet_peer(sock: Any, url: str, allow_local: bool) -> None:
    """Close sock and raise ValueError unless it connected to a public address.

    A loopback peer is allowed only with allow_local (the test servers). This runs
    before any byte is sent, on the plain socket before TLS, so a name that resolves
    inside (DNS rebinding, 127.0.0.1.nip.io) or any spelling of an inside IP gets no
    request. It is the one address check: the opener has no proxy handler and every
    connection is made through it. Name lookup itself is not under the deadline,
    but each connect is (Guard.connect).
    """
    peer = str(sock.getpeername()[0])
    try:
        ip = ipaddress.ip_address(peer)
        ok = _public(ip) or (allow_local and ip.is_loopback)
    except ValueError:
        ok = False
    if not ok:
        sock.close()
        raise ValueError(
            f"refusing {url!r}: it connected to {peer}, which is not a public address"
        )


class DownloadError(Exception):
    """A download that failed for good: size limit, bad hash, client error, retries."""


class TooLarge(DownloadError):
    """A download refused because its body passed the byte limit it was given."""


class DeadlinePassed(DownloadError):
    """A download stopped because the deadline it was given passed."""


def wire_budget(max_bytes: int) -> int:
    """Return the bytes one exchange may read in all for a body cap of max_bytes."""
    return max_bytes + max_bytes // 100 + OVERHEAD_FLOOR


class Guard:
    """Shuts every socket of one fetch attempt at the deadline and counts bytes read.

    It also refuses a socket whose peer is not a public address (loopback only with
    allow_local), before any byte is sent on it.
    """

    def __init__(
        self, url: str, deadline: float | None, budget: int, allow_local: bool = False
    ) -> None:
        self.url, self.budget, self.read, self.fired = url, budget, 0, False
        self.allow_local, self.deadline = allow_local, deadline
        self._socks: list[socket.socket] = []
        self._lock = threading.Lock()
        self._timer: threading.Timer | None = None
        if deadline is not None:
            self._timer = threading.Timer(
                max(0.0, deadline - time.monotonic()), self._fire
            )
            self._timer.daemon = True
            self._timer.start()

    def time_left(self, timeout_s: float) -> float:
        """Return timeout_s, or the time left when the deadline is nearer; raise
        DeadlinePassed once it has passed."""
        if self.deadline is None:
            return timeout_s
        left = self.deadline - time.monotonic()
        if left <= 0:
            raise DeadlinePassed(f"{self.url} did not finish before its deadline")
        return min(timeout_s, left)

    def connect(
        self, address: tuple[str, int], timeout_s: float, source: Any = None
    ) -> socket.socket:
        """Try each address the host resolves to, each connect under the time left, and
        return the first socket that connects, vetted and held by the watchdog."""
        host, port = address
        last = OSError(f"{host} resolved to no address")
        for *_, addr in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM):
            spot = (str(addr[0]), int(addr[1]))
            try:
                sock = socket.create_connection(spot, self.time_left(timeout_s), source)
            except OSError as err:
                last = err
                continue
            vet_peer(sock, self.url, self.allow_local)
            return self.attach(sock)
        raise last

    def attach(self, sock: socket.socket) -> socket.socket:
        with self._lock:
            self._socks.append(sock)
            fired = self.fired
        if fired:
            _shut(sock)
        return sock

    def _fire(self) -> None:
        with self._lock:
            self.fired = True
            socks = list(self._socks)
        for sock in socks:
            _shut(sock)

    def count(self, n: int) -> None:
        self.read += n
        if self.read > self.budget:
            raise TooLarge(
                f"{self.url} sent more than {self.budget:,} bytes in all, over the "
                "byte limit with room for headers"
            )

    def close(self) -> None:
        if self._timer is not None:
            self._timer.cancel()


def _shut(sock: socket.socket) -> None:
    """Shut a socket at the OS level, so a blocked read returns at once.

    socket.socket.shutdown is called directly, so on a TLS socket the TLS layer is not
    torn down from this thread; the blocked read simply sees the connection end.
    """
    try:
        socket.socket.shutdown(sock, socket.SHUT_RDWR)
    except OSError:
        return


class _Counted:
    """A response file that reports every byte it returns to the guard."""

    def __init__(self, fp: Any, guard: Guard) -> None:
        self._fp, self._guard = fp, guard

    def _seen(self, data: bytes) -> bytes:
        self._guard.count(len(data))
        return data

    def read(self, n: int | None = -1) -> bytes:
        return self._seen(self._fp.read(n))

    def read1(self, n: int = -1) -> bytes:
        return self._seen(self._fp.read1(n))

    def readline(self, limit: int = -1) -> bytes:
        return self._seen(self._fp.readline(limit))

    def readinto(self, buffer: Any) -> int:
        n = cast(int, self._fp.readinto(buffer) or 0)
        self._guard.count(n)
        return n

    def __getattr__(self, name: str) -> Any:
        return getattr(self._fp, name)


class _Response(HTTPResponse):
    def __init__(
        self, sock: socket.socket, *args: Any, guard: Guard, **kw: Any
    ) -> None:
        super().__init__(sock, *args, **kw)
        self.fp = cast(Any, _Counted(self.fp, guard))


def _maker(base: type[HTTPConnection], guard: Guard) -> Any:
    """Return a connection factory whose sockets and responses report to guard."""

    def make(host: str, **kwargs: Any) -> HTTPConnection:
        conn = base(host, **kwargs)
        # The peer is checked on the plain socket, before TLS sends a ClientHello.
        conn._create_connection = guard.connect  # type: ignore[attr-defined]
        connect = conn.connect

        def connect_then_attach() -> None:
            # HTTPSConnection.connect wraps the plain socket in TLS, which detaches it
            # (its fileno becomes -1), so the watchdog must also hold the TLS socket.
            # The TLS handshake itself runs under the socket timeout, which
            # Guard.connect never sets past the deadline.
            connect()
            if conn.sock is not None:
                guard.attach(conn.sock)

        conn.connect = connect_then_attach  # type: ignore[method-assign]
        conn.response_class = functools.partial(_Response, guard=guard)  # type: ignore[assignment]
        return conn

    return make


class _HttpHandler(urllib.request.HTTPHandler):
    def __init__(self, guard: Guard) -> None:
        super().__init__()
        self.guard = guard

    def http_open(self, req: urllib.request.Request) -> HTTPResponse:
        return self.do_open(_maker(HTTPConnection, self.guard), req)


def tls_context() -> ssl.SSLContext:
    """Return the TLS context for https: system trust store, hostname checked.

    Tests replace this function to trust a throwaway certificate made in tmp_path.
    """
    return ssl.create_default_context()


class _HttpsHandler(urllib.request.HTTPSHandler):
    def __init__(self, guard: Guard) -> None:
        self.ctx = tls_context()
        super().__init__(context=self.ctx)
        self.guard = guard

    def https_open(self, req: urllib.request.Request) -> HTTPResponse:
        make = _maker(HTTPSConnection, self.guard)
        return self.do_open(make, req, context=self.ctx)


def _opener(guard: Guard) -> urllib.request.OpenerDirector:
    """Return an opener for http and https only, with no automatic redirect or proxy."""
    opener = urllib.request.OpenerDirector()
    handlers: list[urllib.request.BaseHandler] = [
        _HttpHandler(guard),
        _HttpsHandler(guard),
        urllib.request.HTTPDefaultErrorHandler(),
        urllib.request.HTTPErrorProcessor(),
        urllib.request.UnknownHandler(),
    ]
    for handler in handlers:
        opener.add_handler(handler)
    return opener


def open_url(
    url: str, headers: dict[str, str], allow_local: bool, timeout_s: float, guard: Guard
) -> HTTPResponse:
    """Open url, following at most five redirects and checking each target first;
    each hop's socket timeout is timeout_s or the time left, whichever is less."""
    opener = _opener(guard)
    for _ in range(_MAX_REDIRECTS + 1):
        request = urllib.request.Request(url, headers=headers)  # noqa: S310 (check_url ran)
        try:
            hop_s = guard.time_left(timeout_s)
            return cast(HTTPResponse, opener.open(request, timeout=hop_s))
        except urllib.error.HTTPError as err:
            location = (
                err.headers.get("Location") if err.code in _REDIRECT_CODES else None
            )
            if location is None:
                raise
            err.close()
            url = urljoin(url, location)
            check_url(url, allow_local)
    raise DownloadError(f"more than {_MAX_REDIRECTS} redirects")
