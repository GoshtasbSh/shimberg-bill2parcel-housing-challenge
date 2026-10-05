"""This module opens one HTTP exchange for download.py under a hard deadline and cap.

A watchdog shuts the socket when the deadline passes, even inside a header or chunk
read, and every byte read from the server (status line, headers, chunk lines,
trailers and body) counts against the cap. Session 03 made it from download.py.
"""

import functools
import ipaddress
import re
import socket
import ssl
import threading
import time
import unicodedata
import urllib.error
import urllib.request
from http.client import HTTPConnection, HTTPResponse, HTTPSConnection
from typing import Any, cast
from urllib.parse import urljoin, urlsplit

_MAX_REDIRECTS = 5
_LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost"})
_NAT64 = ipaddress.IPv6Network("64:ff9b::/96")  # RFC 6052 well-known prefix
_REDIRECT_CODES = frozenset({301, 302, 303, 307, 308})
# Chosen room for the bytes around a body: headers, chunk lines and trailers may add
# 1 MiB plus one byte per hundred of the body cap before the exchange is refused.
OVERHEAD_FLOOR = 1 << 20


class DownloadError(Exception):
    """A download that failed for good: size limit, bad hash, client error, retries."""


class TooLarge(DownloadError):
    """A download refused because its body passed the byte limit it was given."""


class DeadlinePassed(DownloadError):
    """A download stopped because the deadline it was given passed."""


def check_url(url: str, allow_local_http: bool) -> None:
    """Allow https, and http to 127.0.0.1 or localhost only with allow_local_http.

    An https address written as a non-public IP (after the IDNA codec's own mapping
    of fullwidth digits and full stops) or a local name is refused too (a redirect
    from an official host to a metadata or internal address), except 127.0.0.1 and
    localhost in tests.
    """
    parts = urlsplit(url)
    scheme, host = parts.scheme.lower(), (parts.hostname or "").lower()
    plain_ok = scheme == "http" and allow_local_http and host in _LOCAL_HOSTS
    if "@" in parts.netloc or not host or not (scheme == "https" or plain_ok):
        raise ValueError(
            f"refusing {url!r}: only https, or http to 127.0.0.1 or localhost in tests,"
            " with no user name in the address"
        )
    if (_inside_address(_ascii_host(host)) or _local_name(host)) and not (
        allow_local_http and host in _LOCAL_HOSTS
    ):
        raise ValueError(
            f"refusing {url!r}: the address is in a private, loopback, link-local or"
            " reserved range, an IPv4 address in a non-standard spelling, or a local"
            " name (localhost, .localhost, .internal)"
        )


def _ascii_host(host: str) -> str:
    """Return host as the IDNA codec sends it: NFKC digits, any full stop as a dot."""
    host = unicodedata.normalize("NFKC", host)
    return re.sub("[\u3002\uff0e\uff61]", ".", host)


def _local_name(host: str) -> bool:
    """Return True for localhost, or a name under .localhost or .internal."""
    name = _ascii_host(host).rstrip(".")
    return name == "localhost" or name.endswith((".localhost", ".internal"))


def _inside_address(host: str) -> bool:
    """Return True when host is an IP literal that is not a public address.

    A legacy IPv4 spelling the system resolver accepts but ipaddress does not (one
    number, hex or octal parts, fewer than four parts, as in 2852039166 or 10.1) counts
    as inside whatever it points at, as does any other host of only digits and dots.
    Host names are not resolved, so a name that points inside is not caught here.
    """
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return _legacy_ipv4(host)
    if isinstance(ip, ipaddress.IPv6Address) and ip in _NAT64:
        return True  # ipaddress counts the NAT64 prefix as global
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return not ip.is_global


def _legacy_ipv4(host: str) -> bool:
    """Return True when host is an IPv4 address that is not in dotted-quad form."""
    if re.fullmatch(r"[0-9.]+", host):
        return True
    try:
        socket.inet_aton(host)
    except OSError:
        return False
    return True


def wire_budget(max_bytes: int) -> int:
    """Return the bytes one exchange may read in all for a body cap of max_bytes."""
    return max_bytes + max_bytes // 100 + OVERHEAD_FLOOR


class Guard:
    """Shuts every socket of one fetch attempt at the deadline and counts bytes read."""

    def __init__(self, url: str, deadline: float | None, budget: int) -> None:
        self.url, self.budget, self.read, self.fired = url, budget, 0, False
        self._socks: list[socket.socket] = []
        self._lock = threading.Lock()
        self._timer: threading.Timer | None = None
        if deadline is not None:
            self._timer = threading.Timer(
                max(0.0, deadline - time.monotonic()), self._fire
            )
            self._timer.daemon = True
            self._timer.start()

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
        create = conn._create_connection  # type: ignore[attr-defined]
        conn._create_connection = lambda *a, **k: guard.attach(create(*a, **k))  # type: ignore[attr-defined]
        connect = conn.connect

        def connect_then_attach() -> None:
            # HTTPSConnection.connect wraps the plain socket in TLS, which detaches it
            # (its fileno becomes -1), so the watchdog must also hold the TLS socket.
            # The TLS handshake itself runs under the socket timeout, which _exchange
            # never sets past the deadline.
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
    """Open url, following at most five redirects and checking each target first."""
    opener = _opener(guard)
    for _ in range(_MAX_REDIRECTS + 1):
        request = urllib.request.Request(url, headers=headers)  # noqa: S310 (check_url ran)
        try:
            return cast(HTTPResponse, opener.open(request, timeout=timeout_s))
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
