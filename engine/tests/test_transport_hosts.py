# These tests check that check_url, which also vets every redirect target, refuses an
# https address written as a private, loopback, link-local or reserved IP, so an
# official host cannot redirect a fetch to a cloud metadata or internal address.
# Session 03 made them after a review. Host names are not resolved here; the address a
# socket really reached is checked by the guard (test_transport_peer.py).
import pytest
from b2p.transport import check_url

INSIDE = [
    "https://169.254.169.254/latest/meta-data",
    "https://10.0.0.1/x.zip",
    "https://172.16.5.4/x.zip",
    "https://192.168.1.1/x.zip",
    "https://127.0.0.1/x.zip",
    "https://0.0.0.0/x.zip",
    "https://[::1]/x.zip",
    "https://[fe80::1]/x.zip",
    "https://[::ffff:10.0.0.1]/x.zip",
    "https://[fd00::1]/x.zip",
]


@pytest.mark.parametrize("url", INSIDE)
def test_check_url_refuses_an_https_address_inside_a_private_network(url: str) -> None:
    with pytest.raises(ValueError, match="private"):
        check_url(url, allow_local_http=False)


def test_check_url_allows_https_loopback_only_when_local_is_allowed() -> None:
    check_url("https://127.0.0.1:8443/x.zip", allow_local_http=True)
    check_url("http://localhost:8080/x.zip", allow_local_http=True)


@pytest.mark.parametrize(
    "url",
    ["https://www2.census.gov/x.zip", "https://8.8.8.8/x", "https://[2001:4860::1]/x"],
)
def test_check_url_allows_https_to_a_public_host(url: str) -> None:
    check_url(url, allow_local_http=False)


def test_check_url_refuses_a_private_address_even_when_local_is_allowed() -> None:
    with pytest.raises(ValueError, match="private"):
        check_url("https://169.254.169.254/x", allow_local_http=True)


# Legacy IPv4 spellings that ipaddress rejects but the system resolver accepts; each
# resolved to the address in the comment on this machine (getaddrinfo, 2026-10-05).
LEGACY = [
    "https://2852039166/x",  # 169.254.169.254
    "https://0xa9.0xfe.0xa9.0xfe/x",  # 169.254.169.254
    "https://0251.0376.0251.0376/x",  # 169.254.169.254
    "https://10.1/x",  # 10.0.0.1
    "https://2130706433/",  # 127.0.0.1
    "https://0x7f000001/",  # 127.0.0.1
    "https://127.1/",  # 127.0.0.1
    "https://08.1.1.1/",  # 8.1.1.1, but not a standard spelling
]


@pytest.mark.parametrize("url", LEGACY)
def test_check_url_refuses_an_ip_written_in_a_legacy_ipv4_spelling(url: str) -> None:
    with pytest.raises(ValueError, match="refusing"):
        check_url(url, allow_local_http=False)
    with pytest.raises(ValueError, match="refusing"):
        check_url(url, allow_local_http=True)


def test_check_url_still_allows_a_host_name_made_of_hex_letters() -> None:
    check_url("https://bad.ad/x", allow_local_http=False)


# Spellings of an inside host that the review found passing check_url (2026-10-05).
# The IDNA codec turns the fullwidth digits and full stops into 127.0.0.1.
NAMED_INSIDE = [
    "https://localhost/x",
    "https://LocalHost./x",
    "https://printer.localhost/x",
    "https://metadata.google.internal/x",
    "https://１２７。０。０。１/x",
    "https://１２７．０．０．１/x",
    "https://[64:ff9b::a9fe:a9fe]/x",  # NAT64 for 169.254.169.254
    "https://[::ffff:0:a9fe:a9fe]/x",  # IPv4-translated (SIIT) for 169.254.169.254
]


@pytest.mark.parametrize("url", NAMED_INSIDE)
def test_check_url_refuses_a_local_name_a_unicode_ip_or_a_nat64_address(
    url: str,
) -> None:
    with pytest.raises(ValueError, match="refusing"):
        check_url(url, allow_local_http=False)


@pytest.mark.parametrize("url", ["https://224.0.0.1/x", "https://[ff02::1]/x"])
def test_check_url_refuses_a_multicast_address(url: str) -> None:
    with pytest.raises(ValueError, match="multicast"):
        check_url(url, allow_local_http=False)
