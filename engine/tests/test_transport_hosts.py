# These tests check that check_url, which also vets every redirect target, refuses an
# https address written as a private, loopback, link-local or reserved IP, so an
# official host cannot redirect a fetch to a cloud metadata or internal address.
# Session 03 made them after a review; host names are not resolved, so a DNS name that
# points inside is still a known limit.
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
