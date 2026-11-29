"""Tests for the bill routes: upload, paste and URL, and the request body size limit.

Session 08 made them. Uploads are sniffed by their bytes, stored under generated names,
and a body over its route's cap is refused with 413 without reading all of it.
"""

import asyncio
import hashlib
import http.client
import io
import shutil
import subprocess
import urllib.request
import urllib.response
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from b2p_api import app as app_module
from b2p_api import projects, store
from b2p_api.app import BodyLimitMiddleware, Settings, create_app
from b2p_api.store import DraftInfo, RulesVersion
from fastapi.testclient import TestClient

BILLS = Path(__file__).resolve().parents[2] / "engine/tests/fixtures/compiler/bills"
ADU = (BILLS / "synthetic-adu.txt").read_bytes()
PDF = (BILLS / "sb962-2026-filed.pdf").read_bytes()
MB50 = 50 * 1024 * 1024
KIB = 1024
ALLOWED = "https://www.flsenate.gov/Session/Bill/2026/962/BillText/Filed/PDF"


def new_project(client: TestClient) -> str:
    response = client.post("/api/projects", json={"title": "Bill test"})
    assert response.status_code == 201
    return str(response.json()["id"])


def upload(
    client: TestClient, pid: str, name: str, data: bytes, ctype: str = "text/plain"
) -> Any:
    return client.post(f"/api/projects/{pid}/bill", files={"file": (name, data, ctype)})


def bill_dir(settings: Settings, pid: str) -> Path:
    return settings.workspace / "projects" / pid / "bill"


# Direct ASGI calls: TestClient reads the whole body before the app sees it.


def scope(path: str, headers: dict[str, str]) -> dict[str, Any]:
    raw = [(k.encode(), v.encode()) for k, v in headers.items()]
    raw += [(b"host", b"127.0.0.1"), (b"x-b2p-client", b"app")]
    return {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "query_string": b"",
        "root_path": "",
        "headers": raw,
        "client": ("127.0.0.1", 1),
        "server": ("127.0.0.1", 8000),
    }


def run_asgi(
    app: Callable[..., Any], sc: dict[str, Any], chunks: Callable[[int], bytes | None]
) -> tuple[int, bytes, int]:
    """Call app; chunks(n) gives the n-th body chunk or None for the last (empty)."""
    handed = 0
    sent: list[dict[str, Any]] = []

    async def receive() -> dict[str, Any]:
        nonlocal handed
        handed += 1
        chunk = chunks(handed)
        if chunk is None:
            return {"type": "http.request", "body": b"", "more_body": False}
        return {"type": "http.request", "body": chunk, "more_body": True}

    async def send(message: dict[str, Any]) -> None:
        sent.append(message)

    asyncio.run(app(sc, receive, send))
    status = next(m["status"] for m in sent if m["type"] == "http.response.start")
    body = b"".join(
        m.get("body", b"") for m in sent if m["type"] == "http.response.body"
    )
    return status, body, handed


def reading_inner() -> tuple[Callable[..., Any], list[bytes]]:
    """An inner app that reads the whole body, keeps it and answers 200."""
    seen: list[bytes] = []

    async def inner(sc: dict[str, Any], receive: Any, send: Any) -> None:
        while True:
            message = await receive()
            seen.append(message.get("body", b""))
            if not message.get("more_body"):
                break
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})

    return inner, seen


def silent_inner() -> tuple[Callable[..., Any], list[int]]:
    """An inner app that answers 200 without reading the body."""
    calls: list[int] = []

    async def inner(sc: dict[str, Any], receive: Any, send: Any) -> None:
        calls.append(1)
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})

    return inner, calls


def test_uploading_a_fixture_pdf_stores_it_under_a_generated_name(
    client: TestClient, settings: Settings
) -> None:
    pid = new_project(client)
    response = upload(client, pid, "sb962.pdf", PDF, "application/pdf")
    assert response.status_code == 201
    info = response.json()
    digest = hashlib.sha256(PDF).hexdigest()
    assert info["kind"] == "pdf"
    assert info["stored_name"] == f"bill-{digest[:16]}.pdf"
    assert info["sha256"] == digest
    assert info["bytes"] == len(PDF)
    assert (bill_dir(settings, pid) / info["stored_name"]).read_bytes() == PDF
    assert client.get(f"/api/projects/{pid}").json()["bill"] == info


def test_uploading_a_text_bill_detects_its_metadata(client: TestClient) -> None:
    pid = new_project(client)
    info = upload(client, pid, "adu.txt", ADU).json()
    assert info["kind"] == "text"
    assert info["stored_name"].endswith(".txt")
    assert info["metadata"]["title"].startswith("An act relating to a synthetic")
    assert info["metadata"]["created_sections"] == ["163.9901"]


@pytest.mark.parametrize(
    "name",
    [
        "../../etc/passwd",
        "..\\x.pdf",
        "a/b.pdf",
        "evil\x00.pdf",
        "n" * 4000,
        "n" * 5000,
    ],
    ids=["dotdot", "backslash", "slash", "nul", "long", "longer-than-a-part-header"],
)
def test_a_filename_with_path_traversal_is_stored_under_a_generated_name_only(
    client: TestClient, settings: Settings, tmp_path: Path, name: str
) -> None:
    pid = new_project(client)
    before = {p for p in tmp_path.rglob("*") if p.is_file()}
    response = upload(client, pid, name, ADU)
    after = {p for p in tmp_path.rglob("*") if p.is_file()}
    new_files = {p.relative_to(settings.workspace) for p in after - before}
    if len(name) > 4096:
        # python-multipart refuses a part header line over 4224 bytes.
        assert response.status_code == 400
        assert response.json()["code"] == "bad_request"
        assert new_files == set()
        return
    assert response.status_code == 201, response.text
    info = response.json()
    assert info["stored_name"] == f"bill-{hashlib.sha256(ADU).hexdigest()[:16]}.txt"
    assert new_files <= {
        Path("projects", pid, "bill", info["stored_name"]),
        Path("projects", pid, "project.json"),
    }
    assert len(info["original_name"]) <= 200


def test_the_original_name_is_kept_for_display_without_control_characters(
    client: TestClient,
) -> None:
    pid = new_project(client)
    # A raw body, since httpx percent-encodes control characters in file names.
    name = "my\x07 bill\x1b\u202e.txt" + "x" * 300
    body = (
        b"--b2pboundary\r\n"
        b'Content-Disposition: form-data; name="file"; filename="'
        + name.encode("utf-8")
        + b'"\r\nContent-Type: text/plain\r\n\r\n'
        + ADU
        + b"\r\n--b2pboundary--\r\n"
    )
    response = client.post(
        f"/api/projects/{pid}/bill",
        content=body,
        headers={"Content-Type": "multipart/form-data; boundary=b2pboundary"},
    )
    assert response.status_code == 201, response.text
    shown = response.json()["original_name"]
    assert shown.startswith("my bill.txt")
    assert len(shown) == 200
    assert all(ord(c) >= 32 and c != "\u202e" for c in shown)


def test_a_png_renamed_to_pdf_is_refused_as_unsupported_type(
    client: TestClient,
) -> None:
    pid = new_project(client)
    png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
    response = upload(client, pid, "bill.pdf", png, "application/pdf")
    assert response.status_code == 415
    assert response.json()["code"] == "unsupported_type"
    assert response.json()["reason"] == "Only PDF or plain text bills can be uploaded."


def test_a_zip_file_is_refused_as_unsupported_type(client: TestClient) -> None:
    pid = new_project(client)
    # A stored zip of a short text decodes as UTF-8; its NUL and C0 bytes refuse it.
    data = b"PK\x03\x04\x0a\x00\x00\x00\x00\x00a.txtHello"
    response = upload(client, pid, "bill.zip", data, "application/zip")
    assert response.status_code == 415
    assert response.json()["code"] == "unsupported_type"


def test_an_empty_file_is_refused_with_code_empty(client: TestClient) -> None:
    pid = new_project(client)
    response = upload(client, pid, "empty.txt", b"")
    assert response.status_code == 400
    assert response.json()["code"] == "empty"


def test_a_60_mb_content_length_is_refused_with_413_before_any_body_message_is_received(
    settings: Settings,
) -> None:
    app = create_app(settings)
    sc = scope("/api/projects/p-000000/bill", {"content-length": str(60 * 1024**2)})
    status, body, handed = run_asgi(app, sc, lambda n: b"x" * KIB)
    assert status == 413
    assert b'"too_large"' in body
    assert handed == 0


def test_a_chunked_body_without_content_length_stops_being_read_once_over_the_cap(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(app_module, "DEFAULT_CAP", 8 * KIB)
    inner, _ = reading_inner()
    sc = scope("/api/projects", {})
    status, body, handed = run_asgi(
        BodyLimitMiddleware(inner), sc, lambda n: b"x" * KIB
    )
    assert status == 413
    assert b'"too_large"' in body
    assert handed <= 9


def test_a_body_of_exactly_the_cap_is_passed_on(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(app_module, "DEFAULT_CAP", 8 * KIB)
    inner, seen = reading_inner()
    sc = scope("/api/projects", {"content-length": str(8 * KIB)})
    status, _, _ = run_asgi(
        BodyLimitMiddleware(inner), sc, lambda n: b"x" * KIB if n <= 8 else None
    )
    assert status == 200
    assert len(b"".join(seen)) == 8 * KIB


def test_a_body_one_byte_over_the_cap_is_refused_with_too_large(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(app_module, "DEFAULT_CAP", 8 * KIB)
    chunks: Callable[[int], bytes | None] = lambda n: (  # noqa: E731
        b"x" * KIB if n <= 8 else b"x" if n == 9 else None
    )
    for headers in ({"content-length": str(8 * KIB + 1)}, {}):
        inner, _ = reading_inner()
        status, body, _ = run_asgi(
            BodyLimitMiddleware(inner), scope("/api/projects", headers), chunks
        )
        assert status == 413
        assert b'"too_large"' in body


def test_the_real_bill_cap_is_50_mb_plus_64_kib() -> None:
    path = "/api/projects/p-000000/bill"
    inner, calls = silent_inner()
    at_cap = scope(path, {"content-length": str(MB50 + 64 * KIB)})
    status, _, handed = run_asgi(BodyLimitMiddleware(inner), at_cap, lambda n: None)
    assert (status, calls, handed) == (200, [1], 0)
    over = scope(path, {"content-length": str(MB50 + 64 * KIB + 1)})
    status, body, handed = run_asgi(BodyLimitMiddleware(inner), over, lambda n: None)
    assert (status, calls, handed) == (413, [1], 0)
    assert b"The file is larger than 50 MB." in body


def test_a_broken_pdf_is_refused_with_unreadable_and_paste_text_instead(
    client: TestClient, settings: Settings
) -> None:
    pid = new_project(client)
    response = upload(client, pid, "broken.pdf", (BILLS / "broken.pdf").read_bytes())
    assert response.status_code == 422
    assert response.json()["code"] == "unreadable"
    assert response.json()["reason"].endswith("Paste text instead.")
    assert not bill_dir(settings, pid).exists() or not any(
        bill_dir(settings, pid).iterdir()
    )
    assert client.get(f"/api/projects/{pid}").json()["bill"] is None


def test_pasted_text_is_stored_as_a_text_bill(
    client: TestClient, settings: Settings
) -> None:
    pid = new_project(client)
    text = ADU.decode("utf-8")
    response = client.post(f"/api/projects/{pid}/bill/text", json={"text": text})
    assert response.status_code == 201
    info = response.json()
    assert info["kind"] == "text"
    assert info["stored_name"].endswith(".txt")
    assert info["sha256"] == hashlib.sha256(ADU).hexdigest()
    assert (bill_dir(settings, pid) / info["stored_name"]).read_bytes() == ADU


def test_a_3_mib_paste_is_accepted_by_the_text_route(client: TestClient) -> None:
    pid = new_project(client)
    text = ADU.decode("utf-8") + "\n" + ("Filler line of plain words.\n" * 120_000)
    assert len(text.encode("utf-8")) > 3 * 1024**2
    response = client.post(f"/api/projects/{pid}/bill/text", json={"text": text})
    assert response.status_code == 201
    assert response.json()["bytes"] == len(text.encode("utf-8"))


def test_a_paste_over_50_mb_as_utf_8_is_refused_with_too_large(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(projects, "PASTE_LIMIT", 4 * KIB)
    pid = new_project(client)
    wide = "An act relating to " + "€" * 2000
    response = client.post(f"/api/projects/{pid}/bill/text", json={"text": wide})
    assert response.status_code == 413
    assert response.json()["code"] == "too_large"
    # two bill marks (a title and a numbered section), so only the size is tested
    narrow = "An act relating to " + "e" * 1981 + "\nSection 1. e"
    response = client.post(f"/api/projects/{pid}/bill/text", json={"text": narrow})
    assert response.status_code == 201


class FakeHTTPS(urllib.request.HTTPSHandler):
    """Answers every https request from memory and records the URLs asked."""

    def __init__(self, body: bytes) -> None:
        super().__init__()
        self.body = body
        self.asked: list[str] = []

    def https_open(self, req: urllib.request.Request) -> urllib.response.addinfourl:  # type: ignore[override]
        self.asked.append(req.full_url)
        resp = urllib.response.addinfourl(
            io.BytesIO(self.body), http.client.HTTPMessage(), req.full_url, 200
        )
        resp.msg = "fake"  # type: ignore[attr-defined]
        return resp


def test_a_url_outside_the_allowed_hosts_is_refused_without_a_fetch(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeHTTPS(ADU)
    monkeypatch.setattr(projects, "URL_HANDLERS", (fake,))
    pid = new_project(client)
    for url in (
        "https://example.com/bill.pdf",
        "http://www.flsenate.gov/x",
        "https://www.flsenate.gov:8443/x",
        "https://user@www.flsenate.gov/x",
    ):
        response = client.post(f"/api/projects/{pid}/bill/url", json={"url": url})
        assert response.status_code == 400
        assert response.json()["code"] == "url_not_allowed"
    assert fake.asked == []


def test_an_allowed_url_is_fetched_through_a_fake_handler_and_stored(
    client: TestClient, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeHTTPS(PDF)
    monkeypatch.setattr(projects, "URL_HANDLERS", (fake,))
    pid = new_project(client)
    response = client.post(f"/api/projects/{pid}/bill/url", json={"url": ALLOWED})
    assert response.status_code == 201
    info = response.json()
    assert fake.asked == [ALLOWED]
    assert (info["kind"], info["url"]) == ("url", ALLOWED)
    assert info["stored_name"].endswith(".pdf")
    assert (bill_dir(settings, pid) / info["stored_name"]).read_bytes() == PDF


def test_a_pasted_url_with_surrounding_spaces_is_fetched_trimmed(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A copied address often carries a space or newline around it (live test
    2026-11-28); the server trims it before the host check, never inside it."""
    fake = FakeHTTPS(PDF)
    monkeypatch.setattr(projects, "URL_HANDLERS", (fake,))
    pid = new_project(client)
    response = client.post(f"/api/projects/{pid}/bill/url",
                           json={"url": f"  {ALLOWED}\n"})  # fmt: skip
    assert response.status_code == 201
    assert fake.asked == [ALLOWED] and response.json()["url"] == ALLOWED


def test_a_refused_url_says_what_an_allowed_one_looks_like(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A mistyped scheme (ttps://, live test 2026-11-28) is refused with the form an
    allowed address takes, not only "not allowed"."""
    monkeypatch.setattr(projects, "URL_HANDLERS", (FakeHTTPS(PDF),))
    pid = new_project(client)
    typo = "ttps://www.flsenate.gov/Session/Bill/2024/328"
    response = client.post(f"/api/projects/{pid}/bill/url", json={"url": typo})
    assert response.status_code == 400
    body = response.json()
    assert body["code"] == "url_not_allowed"
    assert "https://" in body["reason"] and "www.flsenate.gov" in body["reason"]


HANDBOOK = (
    "Housing Challenge handbook, Benchmark Policy Scenarios, 1. Accessory Dwelling "
    "Units (ADUs).\nAssume detached and semi-detached ADUs of at least 600 square "
    "feet are allowed, and no additional parking is required.\n"
)
TEXAS = (
    "SYNTHETIC TEST BILL\nBy: Example H.B. No. 9999\nA BILL TO BE ENTITLED\n"
    "AN ACT relating to accessory dwelling units.\n"
    "BE IT ENACTED BY THE LEGISLATURE OF THE STATE OF TEXAS:\n"
    "SECTION 1. Chapter 211, Local Government Code, is amended.\n"
    "SECTION 2. This Act takes effect September 1, 2027.\n"
)


def test_a_text_that_is_not_a_bill_is_refused_with_the_reason(
    client: TestClient,
) -> None:
    """Two handbook sentences are not a bill (live test 2026-11-28): refused, with
    the marks a bill has, and nothing is stored."""
    pid = new_project(client)
    response = client.post(f"/api/projects/{pid}/bill/text", json={"text": HANDBOOK})
    assert response.status_code == 422
    assert response.json()["code"] == "not_a_bill"
    assert "does not read as a bill" in response.json()["reason"]
    assert client.get(f"/api/projects/{pid}").json()["bill"] is None


def test_a_bill_web_page_url_points_to_its_bill_text_link(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A bill's web page names its number but holds no text (live test 2026-11-28):
    refused as not a bill, with a pointer to the page's Bill Text PDF link."""
    page = b"<html><body><h1>SB 962</h1><p>Bill status and history</p></body></html>"
    monkeypatch.setattr(projects, "URL_HANDLERS", (FakeHTTPS(page),))
    pid = new_project(client)
    url = "https://www.flsenate.gov/Session/Bill/2025/962"
    response = client.post(f"/api/projects/{pid}/bill/url", json={"url": url})
    assert response.status_code == 422
    body = response.json()
    assert body["code"] == "not_a_bill" and "/BillText/" in body["reason"]
    assert client.get(f"/api/projects/{pid}").json()["bill"] is None


def test_another_states_bill_is_named_and_refused_until_its_pack_exists(
    client: TestClient,
) -> None:
    pid = new_project(client)
    response = client.post(f"/api/projects/{pid}/bill/text", json={"text": TEXAS})
    assert response.status_code == 422
    body = response.json()
    assert body["code"] == "state_not_supported"
    assert "Texas" in body["reason"] and "Florida" in body["reason"]


def test_a_stored_bill_carries_its_check(client: TestClient) -> None:
    pid = new_project(client)
    info = upload(client, pid, "adu.txt", ADU).json()
    assert info["check"]["kind"] == "bill" and info["check"]["state"] == "Florida"
    assert "bill title" in info["check"]["marks"]


def test_replacing_the_bill_clears_the_draft_but_keeps_committed_versions(
    client: TestClient, settings: Settings
) -> None:
    pid = new_project(client)
    upload(client, pid, "adu.txt", ADU)
    folder = settings.workspace / "projects" / pid
    (folder / "drafts").mkdir()
    (folder / "rules").mkdir()
    (folder / "drafts" / f"{pid}.yaml").write_text("draft", encoding="utf-8")
    committed = folder / "rules" / f"{pid}-1.0.0.yaml"
    committed.write_text("committed", encoding="utf-8")
    project = store.read_project(settings, pid)
    now = project.created_at
    project.draft = DraftInfo(
        rules_id=pid,
        file=f"drafts/{pid}.yaml",
        hash="h",
        compiled_at=now,
        log_file=f"drafts/{pid}.log.json",
    )
    project.rules_versions = [
        RulesVersion(
            version="1.0.0",
            hash="h",
            file=f"rules/{pid}-1.0.0.yaml",
            note="first",
            committed_at=now,
            reviewer=None,
        )
    ]
    store.save_project(settings, project)
    response = upload(client, pid, "sb962.pdf", PDF, "application/pdf")
    assert response.status_code == 201
    after = client.get(f"/api/projects/{pid}").json()
    assert after["draft"] is None
    assert [v["version"] for v in after["rules_versions"]] == ["1.0.0"]
    assert committed.read_text(encoding="utf-8") == "committed"
    assert not (folder / "drafts" / f"{pid}.yaml").exists()
    assert [p.name for p in bill_dir(settings, pid).iterdir()] == [
        after["bill"]["stored_name"]
    ]


def test_a_multipart_body_with_two_file_fields_is_refused_with_bad_request(
    client: TestClient,
) -> None:
    pid = new_project(client)
    response = client.post(
        f"/api/projects/{pid}/bill",
        files=[("file", ("a.txt", ADU, "text/plain")), ("file", ("b.txt", ADU, "x"))],
    )
    assert response.status_code == 400
    assert response.json()["code"] == "bad_request"


def test_a_text_content_type_with_pdf_bytes_is_stored_as_a_pdf(
    client: TestClient,
) -> None:
    pid = new_project(client)
    info = upload(client, pid, "bill.txt", PDF, "text/plain").json()
    assert info["kind"] == "pdf"
    assert info["stored_name"].endswith(".pdf")


def test_a_utf_8_bom_text_file_is_accepted(client: TestClient) -> None:
    pid = new_project(client)
    response = upload(client, pid, "bom.txt", b"\xef\xbb\xbf" + ADU)
    assert response.status_code == 201
    assert response.json()["metadata"]["created_sections"] == ["163.9901"]


def test_a_text_file_with_invalid_utf_8_in_its_last_byte_is_refused(
    client: TestClient,
) -> None:
    pid = new_project(client)
    response = upload(client, pid, "bad.txt", ADU + b"\xc3")
    assert response.status_code == 415
    assert response.json()["code"] == "unsupported_type"


def test_an_html_bill_is_stored_with_an_html_name(client: TestClient) -> None:
    pid = new_project(client)
    html = (BILLS / "synthetic-struck.html").read_bytes()
    info = upload(client, pid, "struck.html", html, "text/html").json()
    assert (info["kind"], info["stored_name"][-5:]) == ("text", ".html")


def test_a_paste_with_a_lone_surrogate_is_refused_as_unreadable(
    client: TestClient,
) -> None:
    pid = new_project(client)
    body = b'{"text": "An act relating to \\ud800"}'
    response = client.post(
        f"/api/projects/{pid}/bill/text",
        content=body,
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 400
    assert response.json()["code"] == "unreadable"


def test_a_bill_for_a_missing_project_is_refused_with_no_project(
    client: TestClient,
) -> None:
    response = upload(client, "p-000000", "adu.txt", ADU)
    assert response.status_code == 404
    assert response.json()["code"] == "no_project"


def no_fork(*args: object, **kwargs: object) -> None:
    raise AssertionError("a child process was started with fork")


def refuse_in_process(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make reading a bill in this process fail, and fork too, so a bill can only be
    read by a child process started with posix_spawn."""

    def refuse(*args: object, **kwargs: object) -> None:
        raise AssertionError("the bill was read in the server process")

    monkeypatch.setattr(projects.ingest, "ingest_bytes", refuse)
    monkeypatch.setattr(subprocess, "_fork_exec", no_fork)


def test_a_text_bill_over_1_mib_is_read_in_a_child_process_with_the_same_metadata(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    data = ADU + b"\n" + b"Filler line of plain words.\n" * 40_000
    assert len(data) > projects.INLINE_INGEST_MAX
    expected = projects.ingest.ingest_bytes(data, "x")
    refuse_in_process(monkeypatch)
    pid = new_project(client)
    response = upload(client, pid, "big.txt", data)
    assert response.status_code == 201, response.text
    info = response.json()
    assert info["metadata"] == expected.metadata.model_dump(mode="json")
    assert info["warnings"] == expected.warnings


def test_a_pdf_bill_of_any_size_is_read_in_a_child_process(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    expected = projects.ingest.ingest_bytes(PDF, "x")
    refuse_in_process(monkeypatch)
    pid = new_project(client)
    response = upload(client, pid, "sb962.pdf", PDF, "application/pdf")
    assert response.status_code == 201, response.text
    assert response.json()["metadata"] == expected.metadata.model_dump(mode="json")


def test_a_broken_pdf_read_in_a_child_process_keeps_its_code_and_reason(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    broken = (BILLS / "broken.pdf").read_bytes()
    stored = f"bill-{hashlib.sha256(broken).hexdigest()[:16]}.pdf"
    try:
        projects.ingest.ingest_bytes(broken, stored)
    except projects.IngestError as exc:
        expected = projects._ingest_refusal(exc)
    refuse_in_process(monkeypatch)
    pid = new_project(client)
    response = upload(client, pid, "broken.pdf", broken)
    assert response.status_code == expected.status
    assert response.json() == expected.error.model_dump()


def test_a_bill_that_takes_longer_than_the_read_limit_is_refused_as_unreadable(
    client: TestClient, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(projects, "INLINE_INGEST_MAX", 0)
    monkeypatch.setattr(projects, "TEXT_INGEST_TIMEOUT_S", 0.001)
    pid = new_project(client)
    response = upload(client, pid, "adu.txt", ADU)
    assert response.status_code == 422
    body = response.json()
    assert body["code"] == "unreadable"
    assert "took over" in body["reason"]
    assert body["reason"].endswith("Paste text instead.")
    assert client.get(f"/api/projects/{pid}").json()["bill"] is None


@pytest.mark.skipif(
    not (shutil.which("pdftoppm") and shutil.which("tesseract")),
    reason="OCR tools are not installed",
)
def test_a_scanned_pdf_is_read_by_ocr_in_a_child_process_never_by_fork(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    scanned = (BILLS / "scanned-page.pdf").read_bytes()
    refuse_in_process(monkeypatch)
    pid = new_project(client)
    response = upload(client, pid, "scanned.pdf", scanned)
    assert response.status_code == 201, response.text
    assert response.json()["kind"] == "pdf"
