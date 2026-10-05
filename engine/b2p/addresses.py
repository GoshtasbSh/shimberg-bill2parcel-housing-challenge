"""This module decides which addresses a download may reach, for transport.py.

check_url vets a URL before any request and every redirect target; vet_peer checks the
address a socket actually connected to, which also catches a public-looking name that
resolves to an inside address. Session 03 moved them here from transport.py.
"""

import ipaddress
import re
import socket
import unicodedata
from typing import Any
from urllib.parse import urlsplit

_LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost"})
_NAT64 = ipaddress.IPv6Network("64:ff9b::/96")  # RFC 6052 well-known prefix
_IPV4_COMPAT = ipaddress.IPv6Network("::/96")  # RFC 4291 deprecated IPv4-compatible
_IPV4_TRANSLATED = ipaddress.IPv6Network("::ffff:0:0:0/96")  # RFC 2765 s2 (SIIT)
_HTTPS_PORT = 443


def check_url(url: str, allow_local_http: bool) -> None:
    """Allow https, and http to 127.0.0.1 or localhost only with allow_local_http.

    The host is read as the IDNA codec sends it (hidden characters deleted, fullwidth
    digits and full stops mapped), and an https address that is then a non-public IP or
    a local name is refused (a redirect from an official host to a metadata or
    internal address), except 127.0.0.1 and localhost in tests. A port other than 443
    is refused unless allow_local_http is set (the test servers use any port).
    """
    parts = urlsplit(url)
    scheme, host = parts.scheme.lower(), (parts.hostname or "").lower()
    plain_ok = scheme == "http" and allow_local_http and host in _LOCAL_HOSTS
    if "@" in parts.netloc or not host or not (scheme == "https" or plain_ok):
        raise ValueError(
            f"refusing {url!r}: only https, or http to 127.0.0.1 or localhost in tests,"
            " with no user name in the address"
        )
    sent = _sent_host(url, host)
    if (_inside_address(sent) or _local_name(sent)) and not (
        allow_local_http and host in _LOCAL_HOSTS
    ):
        raise ValueError(
            f"refusing {url!r}: the address is in a private, loopback, link-local,"
            " multicast or reserved range, an IPv4 address in a non-standard"
            " spelling, or a local name (localhost, .localhost, .internal)"
        )
    if parts.port not in (None, _HTTPS_PORT) and not allow_local_http:
        raise ValueError(f"refusing {url!r}: only port 443 is allowed")


def _sent_host(url: str, host: str) -> str:
    """Return host as Python's IDNA codec sends it to the resolver.

    The codec's nameprep deletes the characters mapped to nothing (soft hyphen, zero
    width joiners, variation selectors, word joiner, byte order mark) and folds
    fullwidth digits and full stops, so '127<U+00AD>.0.0.1' reaches 127.0.0.1.
    """
    if host.isascii():
        return host
    try:
        return host.encode("idna").decode("ascii").lower()
    except UnicodeError as err:
        raise ValueError(
            f"refusing {url!r}: the host is not plain ASCII or a valid IDNA name"
        ) from err


def _local_name(host: str) -> bool:
    """Return True for localhost, or a name under .localhost or .internal."""
    name = unicodedata.normalize("NFKC", host).rstrip(".")
    return name == "localhost" or name.endswith((".localhost", ".internal"))


def _inside_address(host: str) -> bool:
    """Return True when host is an IP literal that is not a public address.

    A legacy IPv4 spelling the system resolver accepts but ipaddress does not (one
    number, hex or octal parts, fewer than four parts, as in 2852039166 or 10.1) counts
    as inside whatever it points at, as does any other host of only digits and dots.
    Host names are not resolved here; vet_peer checks where a name really led.
    """
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return _legacy_ipv4(host)
    return not _public(ip)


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


def _legacy_ipv4(host: str) -> bool:
    """Return True when host is an IPv4 address that is not in dotted-quad form."""
    if re.fullmatch(r"[0-9.]+", host):
        return True
    try:
        socket.inet_aton(host)
    except OSError:
        return False
    return True


def vet_peer(sock: Any, url: str, allow_local: bool) -> None:
    """Close sock and raise ValueError unless it connected to a public address.

    A loopback peer is allowed only with allow_local (the test servers). This runs
    before any byte is sent, on the plain socket before TLS, so a name that resolves
    inside (DNS rebinding, 127.0.0.1.nip.io) or a spelling check_url missed gets no
    request. Name lookup itself is not under the download deadline.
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
