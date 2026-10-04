# These tests check URL ingest and metadata detection in the compiler ingest stage.
# Session 07 made them; each test checks one behavior of b2p.compiler.ingest.
# URL tests answer from a fake HTTPS handler and real sockets are blocked.
import datetime as dt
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
STATUTES = FIX / "statutes"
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


def statute_metadata() -> ingest.BillMetadata:
    text = (STATUTES / "166.04151-2026.txt").read_text(encoding="utf-8")
    return ingest.detect_metadata(text, "statute")


def test_metadata_on_the_live_local_statute_text_finds_its_section_number() -> None:
    meta = statute_metadata()
    assert meta.amended_sections == ["166.04151"]
    assert meta.title == "Affordable housing"


def test_metadata_guesses_applies_to_state_for_a_statute_section() -> None:
    assert statute_metadata().applies_to == "state"


def hb1389_metadata() -> ingest.BillMetadata:
    return ingest.ingest(BILLS / "hb1389-2026-er.pdf").metadata


def test_metadata_on_hb_1389_finds_its_bill_number() -> None:
    assert hb1389_metadata().bill_number == "CS/CS/HB 1389"


def test_metadata_on_hb_1389_finds_session_year_2026() -> None:
    assert hb1389_metadata().session_year == 2026


def test_metadata_on_hb_1389_finds_the_enrolled_version() -> None:
    assert hb1389_metadata().version == "er"


def test_metadata_on_hb_1389_lists_the_amended_sections() -> None:
    assert hb1389_metadata().amended_sections == [
        "125.01055",
        "166.04151",
        "196.1978",
        "333.03",
        "760.22",
        "760.26",
        "760.35",
        "420.615",
    ]


def test_metadata_on_hb_1389_finds_the_effective_date() -> None:
    assert hb1389_metadata().effective_date == dt.date(2026, 7, 1)


def test_metadata_on_a_synthetic_bill_lists_the_created_section() -> None:
    text = (BILLS / "synthetic-adu.txt").read_text(encoding="utf-8")
    meta = ingest.detect_metadata(text, "bill")
    assert meta.created_sections == ["163.9901"]
    assert meta.amended_sections == []


def test_metadata_finds_effective_and_sunset_dates_written_as_month_day_year() -> None:
    text = (
        "This subsection expires October 1, 2033.\nThis act takes effect July 1, 2026."
    )
    meta = ingest.detect_metadata(text, "bill")
    assert meta.effective_date == dt.date(2026, 7, 1)
    assert meta.sunset_date == dt.date(2033, 10, 1)


def test_unknown_metadata_stays_none_instead_of_a_guess() -> None:
    meta = ingest.detect_metadata("Some notes about housing.", "statute")
    assert meta == ingest.BillMetadata()


def test_metadata_prefers_a_subsection_sunset_over_a_subparagraph_sunset() -> None:
    text = (STATUTES / "125.01055-2026.txt").read_text(encoding="utf-8")
    assert ingest.detect_metadata(text, "statute").sunset_date == dt.date(2033, 10, 1)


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
