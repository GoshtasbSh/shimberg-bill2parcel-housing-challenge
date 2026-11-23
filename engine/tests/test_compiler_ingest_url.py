# These tests check URL ingest in the compiler ingest stage.
# Session 07 made them; each test checks one behavior of b2p.compiler.ingest.
# URL tests answer from a fake HTTPS handler and real sockets are blocked.
import http.client
import io
import socket
import urllib.error
import urllib.request
import urllib.response
from collections.abc import Callable
from pathlib import Path

import pytest
from b2p.compiler import ingest
from b2p.compiler.ingest import IngestError

FIX = Path(__file__).parent / "fixtures" / "compiler"
BILLS = FIX / "bills"
HOME = "https://www.flsenate.gov/Laws/Statutes/2026/166.04151"
Reply = Callable[[urllib.request.Request], urllib.response.addinfourl]


@pytest.fixture(autouse=True)
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*args: object, **kwargs: object) -> None:
        raise AssertionError("a test tried to open a real socket")

    monkeypatch.setattr(socket, "socket", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)


def response(
    body: bytes, url: str, code: int = 200, headers: dict[str, str] | None = None
) -> urllib.response.addinfourl:
    msg = http.client.HTTPMessage()
    for key, value in (headers or {}).items():
        msg[key] = value
    resp = urllib.response.addinfourl(io.BytesIO(body), msg, url, code)
    resp.msg = "fake"  # type: ignore[attr-defined]
    return resp


class FakeHTTPS(urllib.request.HTTPSHandler):
    """Answers every https request with the reply function instead of the network."""

    def __init__(self, reply: Reply) -> None:
        super().__init__()
        self.reply = reply

    def https_open(self, req: urllib.request.Request) -> urllib.response.addinfourl:  # type: ignore[override]
        return self.reply(req)


def serve(body: bytes) -> FakeHTTPS:
    return FakeHTTPS(lambda req: response(body, req.full_url))


def redirect_to(target: str) -> FakeHTTPS:
    return FakeHTTPS(lambda req: response(b"", req.full_url, 302, {"Location": target}))


def url_code(url: str, *handlers: urllib.request.BaseHandler) -> str:
    with pytest.raises(IngestError) as err:
        ingest.ingest_url(url, handlers=handlers)
    return err.value.code


def test_an_http_url_is_refused_with_code_url_not_allowed() -> None:
    assert url_code("http://www.flsenate.gov/Laws/Statutes/2026/166.04151") == (
        "url_not_allowed"
    )


def test_a_url_on_another_host_is_refused() -> None:
    assert url_code("https://example.com/bill.pdf") == "url_not_allowed"


def test_a_host_that_only_ends_with_flsenate_gov_is_refused() -> None:
    assert url_code("https://evilflsenate.gov/x") == "url_not_allowed"
    assert url_code("https://flsenate.gov.evil.com/x") == "url_not_allowed"


def test_a_url_with_user_info_or_a_port_is_refused() -> None:
    assert url_code("https://www.flsenate.gov@evil.com/x") == "url_not_allowed"
    assert url_code("https://www.flsenate.gov:8443/x") == "url_not_allowed"


def test_a_file_url_is_refused() -> None:
    assert url_code("file:///etc/passwd") == "url_not_allowed"


def test_a_redirect_to_another_host_is_refused() -> None:
    assert url_code(HOME, redirect_to("https://example.com/")) == "url_not_allowed"


def test_a_redirect_is_re_checked_even_when_a_test_opener_is_supplied() -> None:
    plain = urllib.request.HTTPRedirectHandler()
    code = url_code(
        "https://leg.state.fl.us/x", plain, redirect_to("https://example.com/")
    )
    assert code == "url_not_allowed"


def test_the_final_response_url_is_checked_after_the_open() -> None:
    off_list = FakeHTTPS(lambda req: response(b"text", "https://example.com/x"))
    assert url_code(HOME, off_list) == "url_not_allowed"


def test_a_response_over_the_size_cap_is_refused_with_code_too_large(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(ingest, "MAX_BYTES", 100)
    assert url_code(HOME, serve(b"x" * 101)) == "too_large"


def test_a_network_failure_becomes_fetch_failed_with_the_url_but_no_headers() -> None:
    def fail(req: urllib.request.Request) -> urllib.response.addinfourl:
        return response(b"", req.full_url, 500, {"Set-Cookie": "secret-cookie"})

    with pytest.raises(IngestError) as err:
        ingest.ingest_url(HOME, handlers=[FakeHTTPS(fail)])
    assert err.value.code == "fetch_failed"
    assert HOME in str(err.value)
    assert "secret-cookie" not in str(err.value)


def test_an_unreachable_host_becomes_fetch_failed() -> None:
    def down(req: urllib.request.Request) -> urllib.response.addinfourl:
        raise urllib.error.URLError("connection refused")

    assert url_code(HOME, FakeHTTPS(down)) == "fetch_failed"


def test_a_redirect_to_another_allowed_host_is_followed() -> None:
    def reply(req: urllib.request.Request) -> urllib.response.addinfourl:
        if req.host == "leg.state.fl.us":
            return response(b"Statute text here.", req.full_url)
        return response(
            b"", req.full_url, 302, {"Location": "https://leg.state.fl.us/s"}
        )

    result = ingest.ingest_url(HOME, handlers=[FakeHTTPS(reply)])
    assert result.text == "Statute text here."


def test_an_html_response_is_read_through_html_to_text() -> None:
    body = b"<!doctype html><html><body><p>kept <s>gone</s></p></body></html>"
    assert ingest.ingest_url(HOME, handlers=[serve(body)]).text == "kept"


def test_a_download_that_runs_past_the_total_deadline_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ticks = iter(range(0, 10_000, 100))
    monkeypatch.setattr(ingest, "_clock", lambda: float(next(ticks)))
    monkeypatch.setattr(ingest, "_CHUNK", 1)
    monkeypatch.setattr(ingest, "FETCH_TOTAL_S", 250)
    assert url_code(HOME, serve(b"slow drip body")) == "fetch_failed"


def test_a_pdf_response_is_routed_to_pdf_ingest_by_its_magic_bytes() -> None:
    pdf = (BILLS / "hb1389-2026-er.pdf").read_bytes()
    result = ingest.ingest_url("https://flsenate.gov/bill", handlers=[serve(pdf)])
    assert result.metadata.bill_number == "CS/CS/HB 1389"
    assert result.source == "https://flsenate.gov/bill"


class Drip(io.RawIOBase):
    """A body that costs one fake second per byte, like a server sending a trickle."""

    def __init__(self, clock: list[float], size: int) -> None:
        self.clock, self.left, self.sent = clock, size, 0

    def readable(self) -> bool:
        return True

    def readinto(self, buf: "memoryview | bytearray") -> int:  # type: ignore[override]
        if not self.left:
            return 0
        self.clock[0] += 1
        self.left, self.sent = self.left - 1, self.sent + 1
        buf[0] = ord("x")
        return 1


def test_a_slow_drip_download_is_stopped_near_the_total_deadline(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clock = [0.0]
    drip = Drip(clock, 1000)
    monkeypatch.setattr(ingest, "_clock", lambda: clock[0])
    monkeypatch.setattr(ingest, "FETCH_TOTAL_S", 5)
    resp = response(b"", HOME)
    resp.fp = resp.file = io.BufferedReader(drip)  # type: ignore[attr-defined]
    slow = FakeHTTPS(lambda req: resp)
    assert url_code(HOME, slow) == "fetch_failed"
    assert drip.sent <= 10


def test_a_url_with_an_empty_port_is_refused() -> None:
    assert url_code("https://www.flsenate.gov:/x") == "url_not_allowed"


def test_a_url_with_a_line_break_is_refused_without_echoing_the_break() -> None:
    with pytest.raises(IngestError) as err:
        ingest.check_url("https://www.flsenate.gov/x\r\nX-Evil: 1")
    assert err.value.code == "url_not_allowed"
    assert "\n" not in str(err.value)


def test_a_supplied_early_redirect_handler_never_sends_an_off_list_request() -> None:
    sent: list[str] = []

    def reply(req: urllib.request.Request) -> urllib.response.addinfourl:
        if req.host != "www.flsenate.gov":
            sent.append(req.full_url)
            return response(b"text", req.full_url)
        return response(b"", req.full_url, 302, {"Location": "https://example.com/"})

    early = urllib.request.HTTPRedirectHandler()
    early.handler_order = 1
    assert url_code(HOME, early, FakeHTTPS(reply)) == "url_not_allowed"
    assert sent == []


def test_a_redirect_to_a_file_url_is_refused_with_code_url_not_allowed() -> None:
    assert url_code(HOME, redirect_to("file:///etc/passwd")) == "url_not_allowed"


def test_a_url_missing_its_slashes_is_refused_with_code_url_not_allowed() -> None:
    with pytest.raises(IngestError) as err:
        ingest.ingest("https:www.flsenate.gov/x")
    assert err.value.code == "url_not_allowed"


# The check page flsenate.gov served on 2026-10-11 for
# https://www.flsenate.gov/Laws/Statutes/2026/166.04151 (S07 recheck R2-2).
SITE_CHECK = (
    b'<!DOCTYPE html><html><head><meta charset="utf-8"><title>Florida Statutes'
    b"</title><script>document.cookie='fls_st=9f90268fbe433707eb54f4f215c988fb0cc65138;"
    b" Path=/; Max-Age=3600; SameSite=Lax; Secure';location.replace(location.href);"
    b"</script></head><body><p>Loading Florida Statutes&hellip;</p><noscript>Please "
    b"enable JavaScript to view Florida Statutes.</noscript></body></html>"
)
CHECK_COOKIE = "fls_st=9f90268fbe433707eb54f4f215c988fb0cc65138"


def test_the_site_check_page_is_passed_by_retrying_once_with_its_cookie() -> None:
    seen: list[tuple[str, str | None]] = []

    def reply(req: urllib.request.Request) -> urllib.response.addinfourl:
        cookie = req.get_header("Cookie")
        seen.append((req.full_url, cookie))
        body = b"Statute text here." if cookie == CHECK_COOKIE else SITE_CHECK
        return response(body, req.full_url)

    assert ingest.ingest_url(HOME, handlers=[FakeHTTPS(reply)]).text == (
        "Statute text here."
    )
    assert seen == [(HOME, None), (HOME, CHECK_COOKIE)]


def test_a_site_check_page_served_again_after_the_retry_is_fetch_failed() -> None:
    calls: list[str] = []

    def reply(req: urllib.request.Request) -> urllib.response.addinfourl:
        calls.append(req.full_url)
        return response(SITE_CHECK, req.full_url)

    with pytest.raises(IngestError) as err:
        ingest.ingest_url(HOME, handlers=[FakeHTTPS(reply)])
    assert err.value.code == "fetch_failed"
    assert "site check" in err.value.message
    assert len(calls) == 2


def test_a_site_check_cookie_with_odd_characters_is_not_sent() -> None:
    odd = SITE_CHECK.replace(b"fls_st=9f90", b"fls_st=\\r\\nX-Evil: 1;9f90")
    calls: list[str | None] = []

    def reply(req: urllib.request.Request) -> urllib.response.addinfourl:
        calls.append(req.get_header("Cookie"))
        return response(odd, req.full_url)

    with pytest.raises(IngestError) as err:
        ingest.ingest_url(HOME, handlers=[FakeHTTPS(reply)])
    assert err.value.code == "fetch_failed"
    assert calls == [None]


def test_the_site_check_cookie_is_not_carried_across_a_redirect() -> None:
    seen: list[tuple[str | None, str | None]] = []

    def reply(req: urllib.request.Request) -> urllib.response.addinfourl:
        cookie = req.get_header("Cookie")
        seen.append((req.host, cookie))
        if req.host == "leg.state.fl.us":
            return response(b"Statute text here.", req.full_url)
        if cookie:
            return response(
                b"", req.full_url, 302, {"Location": "https://leg.state.fl.us/s"}
            )
        return response(SITE_CHECK, req.full_url)

    assert ingest.ingest_url(HOME, handlers=[FakeHTTPS(reply)]).text == (
        "Statute text here."
    )
    assert seen[-1] == ("leg.state.fl.us", None)


def test_ordinary_text_naming_fls_st_is_not_mistaken_for_the_site_check() -> None:
    body = b"Statute text mentions document.cookie='fls_st=abc' once."
    assert ingest.ingest_url(HOME, handlers=[serve(body)]).text == body.decode()


def test_a_bill_fetch_names_bill2parcel_as_its_user_agent() -> None:
    # Lead walk 2026-11-23: flsenate.gov answers 403 to Python's default agent
    # (Python-urllib/3.x), so "Fetch the bill" failed for every real bill URL.
    seen: list[str | None] = []

    def reply(req: urllib.request.Request) -> urllib.response.addinfourl:
        seen.append(req.get_header("User-agent"))
        return response(b"Section 1. A bill text.", req.full_url)

    url = "https://www.flsenate.gov/Session/Bill/2025/1730/BillText/er/HTML"
    ingest.fetch_url(url, handlers=[FakeHTTPS(reply)])
    assert seen and all(a and a.startswith("bill2parcel") for a in seen), seen
