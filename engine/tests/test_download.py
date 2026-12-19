# These tests check the HTTP fetch helper and the layer snapshot fingerprint.
# Session 02 made them; a local server on 127.0.0.1 stands in for the network.
import datetime as dt
import hashlib
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from b2p import download as dl
from b2p.download import DownloadError, download, safe_child, snapshot_of

BODY = bytes(i % 251 for i in range(200_000))
DAY = dt.date(2026, 10, 3)


class Handler(BaseHTTPRequestHandler):
    """Serves server.config: a body with Range, failures, drops and redirects."""

    def do_GET(self) -> None:
        cfg: dict[str, Any] = self.server.config  # type: ignore[attr-defined]
        cfg["seen"].append(
            {
                "path": self.path,
                "range": self.headers.get("Range"),
                "accept": self.headers.get("Accept"),
                "agent": self.headers.get("User-Agent"),
            }
        )
        number = len(cfg["seen"])
        if number <= cfg["fail_first"]:
            self.send_error(500, "synthetic failure")
            return
        if cfg["redirect"] is not None and self.path == "/start":
            self.send_response(302)
            self.send_header("Location", cfg["redirect"])
            self.end_headers()
            return
        body, start = cfg["body"], 0
        asked = self.headers.get("Range")
        if asked and cfg["honor_range"]:
            start = int(asked.removeprefix("bytes=").rstrip("-"))
            self.send_response(206)
            self.send_header(
                "Content-Range", f"bytes {start}-{len(body) - 1}/{len(body)}"
            )
        else:
            self.send_response(200)
        rest = body[start:]
        if cfg["send_length"]:
            self.send_header("Content-Length", str(len(rest)))
        self.end_headers()
        if number == cfg["drop_on"]:
            rest = rest[: len(rest) // 2]
        self.wfile.write(rest)

    def log_message(self, format: str, *args: Any) -> None:
        return


@pytest.fixture
def server() -> Iterator[dict[str, Any]]:
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    cfg: dict[str, Any] = {
        "body": BODY,
        "fail_first": 0,
        "honor_range": True,
        "send_length": True,
        "drop_on": None,
        "redirect": None,
        "seen": [],
        "url": f"http://127.0.0.1:{httpd.server_address[1]}/file.zip",
    }
    httpd.config = cfg  # type: ignore[attr-defined]
    thread = threading.Thread(target=httpd.serve_forever, args=(0.05,), daemon=True)
    thread.start()
    yield cfg
    httpd.shutdown()
    httpd.server_close()


@pytest.fixture(autouse=True)
def no_backoff(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(dl, "BACKOFF_S", 0.0)


def fetch(cfg: dict[str, Any], root: Path, **options: Any) -> dl.Downloaded:
    options.setdefault("max_bytes", 1_000_000)
    options.setdefault("allow_local_http", True)
    return download(cfg["url"], root / "raw" / "file.zip", root=root, **options)


def part_of(root: Path) -> Path:
    return root / "raw" / "file.zip.part"


def test_download_writes_file_and_returns_its_sha256(
    server: dict[str, Any], tmp_path: Path
) -> None:
    got = fetch(server, tmp_path)
    assert got.path == (tmp_path / "raw" / "file.zip").resolve()
    assert got.path.read_bytes() == BODY
    assert got.sha256 == hashlib.sha256(BODY).hexdigest()
    assert got.bytes == len(BODY)
    assert not part_of(tmp_path).exists()


def test_download_sends_the_accept_header_it_is_given(
    server: dict[str, Any], tmp_path: Path
) -> None:
    fetch(server, tmp_path, accept="application/json;odata=nometadata")
    fetch(server, tmp_path)
    accepts = [seen["accept"] for seen in server["seen"]]
    assert accepts == ["application/json;odata=nometadata", None]


def test_download_sends_the_user_agent_it_is_given(
    server: dict[str, Any], tmp_path: Path
) -> None:
    fetch(server, tmp_path, user_agent="Mozilla/5.0 (compatible; syn)")
    fetch(server, tmp_path)
    agents = [seen["agent"] for seen in server["seen"]]
    assert agents == ["Mozilla/5.0 (compatible; syn)", "bill2parcel-b2p"]


def test_download_never_resumes_a_part_file_left_by_an_earlier_call(
    server: dict[str, Any], tmp_path: Path
) -> None:
    # The file may have changed upstream since; with no If-Range check a resume
    # would join old bytes to new ones with no error, so it starts from byte 0.
    part_of(tmp_path).parent.mkdir(parents=True)
    part_of(tmp_path).write_bytes(b"X" * 1000)
    got = fetch(server, tmp_path)
    assert server["seen"][0]["range"] is None
    assert got.path.read_bytes() == BODY
    assert got.sha256 == hashlib.sha256(BODY).hexdigest()
    assert not part_of(tmp_path).exists()


def test_download_resumes_after_the_connection_drops_mid_body(
    server: dict[str, Any], tmp_path: Path
) -> None:
    server["drop_on"] = 1
    got = fetch(server, tmp_path)
    assert server["seen"][1]["range"] == f"bytes={len(BODY) // 2}-"
    assert got.path.read_bytes() == BODY


def test_download_restarts_when_server_ignores_range(
    server: dict[str, Any], tmp_path: Path
) -> None:
    server["honor_range"] = False
    server["drop_on"] = 1
    got = fetch(server, tmp_path)
    assert server["seen"][1]["range"] == f"bytes={len(BODY) // 2}-"
    assert got.path.read_bytes() == BODY
    assert got.bytes == len(BODY)
    assert got.sha256 == hashlib.sha256(BODY).hexdigest()


def test_download_retries_after_server_errors_then_succeeds(
    server: dict[str, Any], tmp_path: Path
) -> None:
    server["fail_first"] = 2
    got = fetch(server, tmp_path, retries=3)
    assert len(server["seen"]) == 3
    assert got.path.read_bytes() == BODY


def test_download_gives_up_after_the_retry_limit_and_leaves_no_final_file(
    server: dict[str, Any], tmp_path: Path
) -> None:
    server["fail_first"] = 99
    with pytest.raises(DownloadError, match="3 attempts"):
        fetch(server, tmp_path, retries=2)
    assert len(server["seen"]) == 3
    assert not (tmp_path / "raw" / "file.zip").exists()


@pytest.mark.parametrize("send_length", [True, False])
def test_download_refuses_bodies_over_the_size_limit(
    server: dict[str, Any], tmp_path: Path, send_length: bool
) -> None:
    server["send_length"] = send_length
    with pytest.raises(DownloadError, match="limit"):
        fetch(server, tmp_path, max_bytes=50_000)
    assert not (tmp_path / "raw" / "file.zip").exists()
    assert not part_of(tmp_path).exists()


def test_download_refuses_a_wrong_expected_hash(
    server: dict[str, Any], tmp_path: Path
) -> None:
    with pytest.raises(DownloadError, match="sha256"):
        fetch(server, tmp_path, expected_sha256="0" * 64)
    assert not (tmp_path / "raw" / "file.zip").exists()
    assert not part_of(tmp_path).exists()


def test_download_refuses_destination_outside_the_data_folder(
    server: dict[str, Any], tmp_path: Path
) -> None:
    root = tmp_path / "data"
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    root.mkdir()
    (root / "link").symlink_to(outside, target_is_directory=True)
    for dest in (root / ".." / "x.zip", outside / "x.zip", root / "link" / "x.zip"):
        with pytest.raises(ValueError, match="not inside"):
            download(
                server["url"], dest, root=root, max_bytes=10, allow_local_http=True
            )
    assert server["seen"] == []
    assert list(outside.iterdir()) == []


def test_download_refuses_plain_http_to_a_remote_host(tmp_path: Path) -> None:
    for url in ("http://example.com/x.zip", "http://127.0.0.1@example.com/x.zip"):
        with pytest.raises(ValueError, match="refusing"):
            download(
                url,
                tmp_path / "x.zip",
                root=tmp_path,
                max_bytes=10,
                allow_local_http=True,
            )


def test_download_refuses_local_http_without_the_test_flag(
    server: dict[str, Any], tmp_path: Path
) -> None:
    with pytest.raises(ValueError, match="refusing"):
        download(server["url"], tmp_path / "x.zip", root=tmp_path, max_bytes=10)
    assert server["seen"] == []


@pytest.mark.parametrize("url", ["file:///etc/passwd", "ftp://example.com/x.zip"])
def test_download_refuses_file_and_ftp_urls(url: str, tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="refusing"):
        download(
            url, tmp_path / "x.zip", root=tmp_path, max_bytes=10, allow_local_http=True
        )


@pytest.mark.parametrize("target", ["file:///etc/passwd", "ftp://example.com/x.zip"])
def test_download_refuses_a_redirect_to_another_scheme(
    server: dict[str, Any], tmp_path: Path, target: str
) -> None:
    server["redirect"] = target
    server["url"] = server["url"].replace("/file.zip", "/start")
    with pytest.raises(ValueError, match="refusing"):
        fetch(server, tmp_path)
    assert len(server["seen"]) == 1
    assert not (tmp_path / "raw" / "file.zip").exists()


def test_download_follows_a_redirect_to_an_allowed_url(
    server: dict[str, Any], tmp_path: Path
) -> None:
    server["redirect"] = "/file.zip"
    server["url"] = server["url"].replace("/file.zip", "/start")
    got = fetch(server, tmp_path)
    assert [s["path"] for s in server["seen"]] == ["/start", "/file.zip"]
    assert got.path.read_bytes() == BODY


@pytest.mark.parametrize(
    "name", ["../x", "a/../../x", "/etc/passwd", "", ".", "a\\..\\x", "x\nrm -rf"]
)
def test_safe_child_refuses_parent_and_absolute_names(
    name: str, tmp_path: Path
) -> None:
    with pytest.raises(ValueError, match="unsafe|not inside"):
        safe_child(tmp_path, name)


def test_safe_child_returns_a_path_inside_the_root(tmp_path: Path) -> None:
    got = safe_child(tmp_path, "co_no=11/Alachua 11 Final NAL 2026; echo.zip")
    assert (
        got == tmp_path.resolve() / "co_no=11" / "Alachua 11 Final NAL 2026; echo.zip"
    )


def write_parquet(path: Path, rows: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    table = pa.table({"parcel_id": [f"SYN-{i:04d}" for i in range(rows)]})
    pq.write_table(table, path)


def test_snapshot_hash_changes_when_a_parquet_file_changes(tmp_path: Path) -> None:
    write_parquet(tmp_path / "co_no=11" / "part.parquet", 3)
    before = snapshot_of(tmp_path, DAY)
    assert snapshot_of(tmp_path, DAY).sha256 == before.sha256
    write_parquet(tmp_path / "co_no=11" / "part.parquet", 4)
    assert snapshot_of(tmp_path, DAY).sha256 != before.sha256


def test_snapshot_rows_sum_all_parquet_files(tmp_path: Path) -> None:
    write_parquet(tmp_path / "co_no=11" / "part.parquet", 3)
    write_parquet(tmp_path / "co_no=1" / "part.parquet", 5)
    (tmp_path / "notes.txt").write_text("not parquet", encoding="utf-8")
    snap = snapshot_of(tmp_path, DAY)
    assert snap.rows == 8
    assert snap.date == DAY


def test_the_statewide_server_waits_longer_for_a_host_that_is_away(
    server: dict[str, Any], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 2026-12-19: one failed file stops its whole layer in the statewide download
    monkeypatch.setenv("B2P_STATEWIDE", "1")
    server["fail_first"] = 6
    got = fetch(server, tmp_path)
    assert len(server["seen"]) == 7
    assert got.path.read_bytes() == BODY


def test_off_the_server_the_retry_limit_is_the_one_given(
    server: dict[str, Any], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("B2P_STATEWIDE", raising=False)
    server["fail_first"] = 6
    with pytest.raises(DownloadError, match="4 attempts"):
        fetch(server, tmp_path)
    assert dl.SERVER_RETRIES == 8


def test_on_the_server_a_caller_keeps_the_retries_it_names(
    server: dict[str, Any], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("B2P_STATEWIDE", "1")
    server["fail_first"] = 6
    with pytest.raises(DownloadError, match="2 attempts"):
        fetch(server, tmp_path, retries=1)
