"""This module is the one HTTP guard (ARCH-6): it opens every HTTP exchange under a hard
deadline and a cap on every byte read, with a watchdog that shuts the socket when the
deadline passes. check_url and vet_peer refuse a URL or a connected socket that is not
public https before any byte is sent, and a caller's host policy runs on the first URL
and every redirect target before any connect. Session 03 made it from download.py;
session V05a added the host policy and moved the bill fetch of ingest.py onto it;
session V05b added request bodies and follow_redirects=False for the NaviGator call;
session V05d made a local endpoint (allow_local) mean a loopback peer only.
"""

import contextlib
import contextvars
import functools
import ipaddress
import socket
import ssl
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from http.client import HTTPConnection, HTTPResponse, HTTPSConnection
from typing import Any, cast
from urllib.parse import urljoin, urlsplit

__all__ = [
    "BadRedirect",
    "DeadlinePassed",
    "DownloadError",
    "Guard",
    "HostPolicy",
    "RedirectRefused",
    "TooLarge",
    "check_url",
    "current_layer_hosts",
    "is_loopback_url",
    "layer_hosts",
    "open_url",
    "redirect_domain",
    "redirect_policy",
]

# A caller's host check: it raises to refuse a URL and returns None to allow it.
HostPolicy = Callable[[str], None]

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


def is_loopback_url(url: str) -> bool:
    """True when url's host is 127.0.0.1 or localhost: the only bases (test servers)
    for which a caller should pass allow_local_http. A malformed url is not one."""
    try:
        host = urlsplit(url).hostname
    except ValueError:
        return False
    return (host or "").lower() in _LOCAL_HOSTS


def check_url(url: str, allow_local_http: bool) -> None:
    """Allow https, and http to 127.0.0.1 or localhost only with allow_local_http.

    A user name, a port other than 443 (unless allow_local_http) and an IP host that is
    not public (not loopback, with allow_local_http) are refused; other spellings are
    left to vet_peer, which checks the address each socket really reached.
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
    # V05d gate note: with allow_local_http an IP host must be loopback (a local
    # endpoint means the loopback machine); without it, a public address.
    if not (ip.is_loopback if allow_local_http else _public(ip)):
        want = "a loopback address" if allow_local_http else "a public address"
        raise ValueError(f"refusing {url!r}: {host} is not {want}")


def _public(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    """Return True for a global, not multicast, address not in an IPv4-hiding form."""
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
    """Close sock and raise ValueError unless it connected to a public address, or,
    with allow_local, to a loopback address (Session V05d: then a public peer is
    refused too, so a "localhost" that resolves outside gets no request). It runs on
    the plain socket before TLS, so a name that resolves inside (DNS rebinding) gets
    no request; the opener has no proxy handler, so every connection passes here.
    Name lookup is not under the deadline.
    """
    peer = str(sock.getpeername()[0])
    try:
        ip = ipaddress.ip_address(peer)
        ok = ip.is_loopback if allow_local else _public(ip)
    except ValueError:
        ok = False
    if not ok:
        sock.close()
        want = "a loopback address" if allow_local else "a public address"
        raise ValueError(
            f"refusing {url!r}: it connected to {peer}, which is not {want}"
        )


class DownloadError(Exception):
    """A download that failed for good: size limit, bad hash, client error, retries."""


class TooLarge(DownloadError):
    """A download refused because its body passed the byte limit it was given."""


class DeadlinePassed(DownloadError):
    """A download stopped because the deadline it was given passed."""


class BadRedirect(DownloadError):
    """A redirect whose Location cannot be parsed as a URL; nothing was sent to it."""


class RedirectRefused(DownloadError):
    """A redirect answered to a request opened with follow_redirects=False; nothing
    was sent to its target."""


def wire_budget(max_bytes: int) -> int:
    """Return the bytes one exchange may read in all for a body cap of max_bytes."""
    return max_bytes + max_bytes // 100 + OVERHEAD_FLOOR


class Guard:
    """Shuts every socket of one fetch attempt at the deadline, counts bytes read and
    vets each socket's peer (vet_peer) before any byte is sent."""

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
    """Shut a socket at the OS level (not the TLS layer), so a blocked read ends."""
    try:
        socket.socket.shutdown(sock, socket.SHUT_RDWR)
    except OSError:
        return


class _Counted:
    """A response file that reports every byte it returns to the guard."""

    def __init__(self, fp: Any, guard: Guard) -> None:
        self._fp, self._guard = fp, guard

    def _cut(self, err: OSError | None = None) -> DeadlinePassed:
        """The error for a read the deadline ended: the watchdog shut the socket (an
        empty read that would look like a clean end of body) or the socket timeout,
        which is the time left, beat the watchdog to it."""
        exc = DeadlinePassed(f"{self._guard.url} did not finish before its deadline")
        exc.__cause__ = err
        return exc

    def _passed(self) -> bool:
        guard = self._guard
        return guard.fired or (
            guard.deadline is not None and time.monotonic() >= guard.deadline
        )

    def _call(self, read: Callable[..., Any], arg: Any, wanted: bool) -> Any:
        try:
            got = read(arg)
        except OSError as err:
            if self._passed():
                raise self._cut(err) from err
            raise
        if wanted and not got and self._guard.fired:
            raise self._cut()
        return got

    def _seen(self, data: bytes) -> bytes:
        self._guard.count(len(data))
        return data

    def read(self, n: int | None = -1) -> bytes:
        return self._seen(self._call(self._fp.read, n, n != 0))

    def read1(self, n: int = -1) -> bytes:
        return self._seen(self._call(self._fp.read1, n, n != 0))

    def readline(self, limit: int = -1) -> bytes:
        return self._seen(self._call(self._fp.readline, limit, limit != 0))

    def readinto(self, buffer: Any) -> int:
        n = cast(int, self._call(self._fp.readinto, buffer, len(buffer) > 0) or 0)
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
            # TLS detaches the plain socket, so the watchdog also holds the TLS one;
            # the handshake runs under a socket timeout never past the deadline.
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
    """Return the system trust store TLS context (tests replace this function)."""
    return ssl.create_default_context()


class _HttpsHandler(urllib.request.HTTPSHandler):
    def __init__(self, guard: Guard) -> None:
        self.ctx = tls_context()
        super().__init__(context=self.ctx)
        self.guard = guard

    def https_open(self, req: urllib.request.Request) -> HTTPResponse:
        make = _maker(HTTPSConnection, self.guard)
        return self.do_open(make, req, context=self.ctx)


class _StopRedirect(urllib.request.BaseHandler):
    """Turns every redirect into an HTTPError for open_url's checked loop, so no
    supplied handler (the test seam) can follow a redirect on its own."""

    def http_error_302(
        self, req: urllib.request.Request, fp: Any, code: int, msg: str, hdrs: Any
    ) -> None:
        raise urllib.error.HTTPError(req.full_url, code, msg, hdrs, fp)

    http_error_301 = http_error_303 = http_error_307 = http_error_308 = http_error_302


def _opener(
    guard: Guard, extra: Sequence[urllib.request.BaseHandler] = ()
) -> urllib.request.OpenerDirector:
    """Return an opener for http and https only, with no automatic redirect or proxy.

    extra is the test seam: a handler with an http_open or https_open replaces the
    guarded socket layer for that scheme only; redirects and host checks stay in
    open_url, and a redirect stopper ordered before every extra handler runs first.
    """
    opener = urllib.request.OpenerDirector()
    handlers: list[urllib.request.BaseHandler] = [
        urllib.request.HTTPDefaultErrorHandler(),
        urllib.request.HTTPErrorProcessor(),
        urllib.request.UnknownHandler(),
    ]
    if not any(hasattr(h, "http_open") for h in extra):
        handlers.append(_HttpHandler(guard))
    if not any(hasattr(h, "https_open") for h in extra):
        handlers.append(_HttpsHandler(guard))
    if extra:
        order = min(h.handler_order for h in extra) - 1
        handlers.append(
            type("_StopFirst", (_StopRedirect,), {"handler_order": order})()
        )
        handlers.extend(extra)
    for handler in handlers:
        opener.add_handler(handler)
    return opener


# V32 F4 (lead decision Q2 (a)): a fetcher follows a redirect only within the domain
# of the URL it asked for and, while a layer fetch runs, the domain of its manifest's
# source_url. A domain is the last two labels of the host, or three under a ".us" state
# code or a country code's known second-level label (gainesville.fl.us,
# example.co.uk); an IP literal or "localhost" is its own domain. The rule is an
# `estimate`: no public suffix list is shipped.
_LAYER_HOSTS: contextvars.ContextVar[tuple[str, ...]] = contextvars.ContextVar(
    "b2p_layer_hosts", default=()
)


# Second-level labels under which a country-code domain registers its names (`estimate`:
# the common ones of the Public Suffix List, not the list itself).
_COUNTRY_SECOND_LEVEL = frozenset(
    {
        "ac",
        "co",
        "com",
        "edu",
        "gob",
        "go",
        "gov",
        "mil",
        "ne",
        "net",
        "nic",
        "or",
        "org",
    }
)


def redirect_domain(host: str) -> str:
    """Return the domain a redirect from or to host must stay inside."""
    name = host.strip().rstrip(".").lower()
    try:
        ipaddress.ip_address(name.strip("[]"))
        return name
    except ValueError:
        pass
    labels = name.split(".")
    if len(labels) <= 2:
        return name
    tld, second = labels[-1], labels[-2]
    # V32 checker LOW: three labels only under a state code of .us (gainesville.fl.us)
    # or a known second-level label of a country code (example.co.uk); a two-label
    # domain behind www (www.alachuacounty.us, www.abc.de) is its two labels.
    if tld == "us":
        three = len(second) == 2
    else:
        three = len(tld) == 2 and second in _COUNTRY_SECOND_LEVEL
    return ".".join(labels[-3:] if three else labels[-2:])


def _within(host: str, domain: str) -> bool:
    return host == domain or host.endswith("." + domain)


@contextlib.contextmanager
def layer_hosts(urls: Iterable[str]) -> Iterator[None]:
    """While open, every redirect_policy also allows the domains of urls (a layer
    manifest's source_url); b2p.registry.fetch_layer opens it around a fetch."""
    token = _LAYER_HOSTS.set(tuple(urls))
    try:
        yield
    finally:
        _LAYER_HOSTS.reset(token)


def current_layer_hosts() -> tuple[str, ...]:
    """The manifest URLs layer_hosts set for the fetch running now, else ()."""
    return _LAYER_HOSTS.get()


def redirect_policy(url: str, extra: Iterable[str] = ()) -> HostPolicy:
    """Return a HostPolicy that refuses any hop outside the domain of url, of the
    extra URLs and of the running layer's manifest URLs."""
    domains = {
        redirect_domain(urlsplit(u).hostname or "")
        for u in (url, *extra, *_LAYER_HOSTS.get())
    }

    def policy(target: str) -> None:
        parts = urlsplit(target)
        if parts.scheme not in ("http", "https"):
            return  # check_url refuses another scheme with its own message
        host = (parts.hostname or "").rstrip(".").lower()
        if not any(_within(host, d) for d in domains):
            allowed = ", ".join(sorted(domains))
            raise RedirectRefused(
                f"{url} redirected to another host: {target} (allowed: {allowed})"
            )

    return policy


def open_url(
    url: str,
    headers: Mapping[str, str],
    allow_local: bool,
    timeout_s: float,
    guard: Guard,
    *,
    policy: HostPolicy | None = None,
    handlers: Sequence[urllib.request.BaseHandler] = (),
    first_hop_headers: Mapping[str, str] | None = None,
    data: bytes | None = None,
    method: str | None = None,
    follow_redirects: bool = True,
) -> HTTPResponse:
    """Open url, following at most five redirects and checking each target first;
    each hop's socket timeout is timeout_s or the time left, whichever is less.

    policy (when given) runs on url and on every redirect target before any socket
    opens; check_url runs on url and every redirect target; vet_peer runs on every
    socket. first_hop_headers go on the first request only, never across a redirect.
    data is a request body (method defaults to POST with it, else GET); a body needs
    follow_redirects=False, so it is never sent twice or to a second host. With
    follow_redirects=False a redirect raises RedirectRefused and is not followed.
    handlers is the test seam described in _opener.
    """
    if data is not None and follow_redirects:
        raise ValueError("a request body needs follow_redirects=False")
    opener = _opener(guard, handlers)
    for hop in range(_MAX_REDIRECTS + 1):
        if policy is not None:
            policy(url)
        if hop == 0:
            check_url(url, allow_local)
        request = urllib.request.Request(  # noqa: S310 (checked)
            url, data=data, headers=dict(headers), method=method
        )
        if hop == 0 and first_hop_headers:
            for key, value in first_hop_headers.items():
                request.add_unredirected_header(key, value)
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
            if not follow_redirects:
                refused = f"{url} redirected; redirects are refused"
                raise RedirectRefused(refused) from None
            try:
                url = urljoin(url, location)
            except ValueError as exc:
                raise BadRedirect(f"{url} sent a malformed redirect URL") from exc
            if policy is not None:
                policy(url)
            check_url(url, allow_local)
    raise DownloadError(f"more than {_MAX_REDIRECTS} redirects")
