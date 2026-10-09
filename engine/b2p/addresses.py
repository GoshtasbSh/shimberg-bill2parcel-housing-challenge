"""This module decides which addresses a download may reach, for transport.py.

check_url vets the scheme, user name and port of a URL before any request and every
redirect target; vet_peer checks the address each socket actually connected to, so a
name or IP spelling that leads inside is refused before any byte is sent. Session 03
moved them here from transport.py.
"""

import ipaddress
from typing import Any
from urllib.parse import urlsplit

_LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost"})
_NAT64 = ipaddress.IPv6Network("64:ff9b::/96")  # RFC 6052 well-known prefix
_IPV4_COMPAT = ipaddress.IPv6Network("::/96")  # RFC 4291 deprecated IPv4-compatible
_IPV4_TRANSLATED = ipaddress.IPv6Network("::ffff:0:0:0/96")  # RFC 2765 s2 (SIIT)
_HTTPS_PORT = 443


def check_url(url: str, allow_local_http: bool) -> None:
    """Allow https, and http to 127.0.0.1 or localhost only with allow_local_http.

    A user name in the address is refused, and so is a port other than 443 unless
    allow_local_http is set (the test servers use any port). Where the address leads
    is not judged here: vet_peer checks the address every socket really reached,
    before any byte is sent, so no spelling of a host can reach an inside address.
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
    connection is made through it. Name lookup itself is not under the deadline.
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
