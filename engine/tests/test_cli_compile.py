# These tests check the b2p compile command: its summary, its errors and key safety.
# Session 07 made them; each test checks one behavior of the compile command line.
import json
import threading
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest
from b2p import cli
from b2p.cli import main
from b2p.compiler import assemble, pdf
from b2p.compiler.extract import build_request
from b2p.compiler.ingest import IngestError, ingest
from b2p.compiler.provider import RECORDED_TARGET, ChatRequest
from b2p.compiler.split import split

FIXTURES = Path(__file__).parent / "fixtures" / "compiler"
BILLS = FIXTURES / "bills"
CONTRADICTION = BILLS / "synthetic-contradiction.txt"
HB1389 = BILLS / "hb1389-2026-er.pdf"
ENV = ("B2P_LLM_BASE_URL", "B2P_LLM_API_KEY", "B2P_LLM_MODEL")


def quoting_answer(text: str) -> dict[str, object]:
    rule = {
        "kind": "parameter",
        "field": "test_field",
        "value": True,
        "unit": "none",
        "evidence_quote": " ".join(text.split()[:6]),
        "confidence": 0.7,
    }
    return {"rules": [rule]}


def record_all(source: Path, folder: Path) -> Path:
    """Write a test recording per clause that quotes the clause's first words."""
    folder.mkdir(parents=True, exist_ok=True)
    for clause in split(ingest(source)):
        request = build_request(clause, RECORDED_TARGET)
        data = request.model_dump(exclude={"system", "user", "key"})
        data["request_sha256"] = request.key
        data["key_version"] = "2"  # Session V09: recording key v2
        data |= {
            "produced_by": "test recording written by test_cli_compile",
            "recorded_on": "2026-10-04",
            "answer": quoting_answer(clause.text),
        }
        (folder / f"{request.key}.json").write_text(json.dumps(data), "utf-8")
    return folder


def compile_args(
    tmp_path: Path, *extra: str, source: Path = CONTRADICTION
) -> list[str]:
    return ["compile", str(source), "--out", str(tmp_path / "draft.yaml"), *extra]


def run(argv: list[str], capsys: pytest.CaptureFixture[str]) -> tuple[int, str, str]:
    code = main(argv)
    out = capsys.readouterr()
    return code, out.out, out.err


def fake_args(tmp_path: Path, *extra: str, source: Path = CONTRADICTION) -> list[str]:
    recordings = record_all(source, tmp_path / "recordings")
    fake = ["--provider", "fake", "--recordings", str(recordings)]
    return compile_args(tmp_path, *fake, *extra, source=source)


@pytest.fixture
def navigator_env(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, sentinel: str
) -> pytest.MonkeyPatch:
    monkeypatch.chdir(tmp_path)  # no .env file is read from the repo
    monkeypatch.setenv("B2P_LLM_API_KEY", sentinel)
    monkeypatch.setenv("B2P_LLM_MODEL", "test-model")
    return monkeypatch


def quoting_server(servers: list[HTTPServer]) -> str:
    """Start a chat stub that answers each clause with a rule quoting it."""

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            text = body["messages"][1]["content"].rpartition("Clause text:\n")[2]
            content = json.dumps(quoting_answer(text))
            reply = json.dumps({"choices": [{"message": {"content": content}}]})
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(reply.encode())))
            self.end_headers()
            self.wfile.write(reply.encode())

        def log_message(self, format: str, *args: object) -> None:
            return

    server = HTTPServer(("127.0.0.1", 0), Handler)
    servers.append(server)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{server.server_port}/v1"


def test_b2p_compile_with_the_fake_provider_exits_zero_and_prints_the_step_summary(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, out, _ = run(fake_args(tmp_path), capsys)
    assert code == 0
    for step in ("split", "resolve_statute", "extract", "attach_quotes", "score"):
        assert f"{step}:" in out
    assert (tmp_path / "draft.yaml").is_file()


def test_b2p_compile_on_an_unreadable_pdf_exits_one_and_says_paste_text_instead(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    args = compile_args(tmp_path, "--provider", "fake", source=BILLS / "broken.pdf")
    code, _, err = run(args + ["--recordings", str(tmp_path)], capsys)
    assert code == 1
    assert "ERROR unreadable:" in err and "Paste text instead." in err


def test_b2p_compile_when_ocr_is_unavailable_says_paste_text_instead(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(pdf.shutil, "which", lambda name: None)
    source = BILLS / "scanned-page.pdf"
    args = compile_args(tmp_path, "--provider", "fake", source=source)
    code, _, err = run(args + ["--recordings", str(tmp_path)], capsys)
    assert code == 1
    assert "ERROR ocr_unavailable:" in err and "Paste text instead." in err


def test_b2p_compile_on_a_disallowed_url_exits_one_with_url_not_allowed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    argv = ["compile", "https://example.com/bill.html", "--provider", "fake"]
    argv += ["--recordings", str(tmp_path), "--out", str(tmp_path / "d.yaml")]
    code, _, err = run(argv, capsys)
    assert code == 1 and "ERROR url_not_allowed:" in err


def test_b2p_compile_with_navigator_and_missing_env_exits_one_naming_the_variable(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    for name in ENV:
        monkeypatch.delenv(name, raising=False)
    code, _, err = run(compile_args(tmp_path, "--provider", "navigator"), capsys)
    assert code == 1 and "B2P_LLM_BASE_URL" in err


def test_b2p_compile_against_an_unreachable_endpoint_exits_one_and_leaves_no_draft(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    navigator_env: pytest.MonkeyPatch,
    route_cli: Callable[[str], None],
    dead_port: int,
) -> None:
    route_cli(f"http://127.0.0.1:{dead_port}/v1")
    code, _, err = run(compile_args(tmp_path, "--provider", "navigator"), capsys)
    assert code == 1
    assert "could not reach provider at api.ai.it.ufl.edu" in err
    assert not (tmp_path / "draft.yaml").exists()
    assert list(tmp_path.glob(".tmp-*.tmp")) == []  # b2p.io temp names


def test_the_api_key_sentinel_never_appears_in_stdout_stderr_the_log_or_the_draft(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    navigator_env: pytest.MonkeyPatch,
    route_cli: Callable[[str], None],
    servers: list[HTTPServer],
    dead_port: int,
    sentinel: str,
) -> None:
    texts = []
    for url in (quoting_server(servers), f"http://127.0.0.1:{dead_port}/v1"):
        route_cli(url)
        log = tmp_path / "log.json"
        argv = compile_args(tmp_path, "--provider", "navigator", "--log", str(log))
        argv.append("--force")  # the second run replaces the first run's files
        _, out, err = run(argv, capsys)
        texts += [out, err, log.read_text(encoding="utf-8")]
    texts.append((tmp_path / "draft.yaml").read_text(encoding="utf-8"))
    assert all(sentinel not in text for text in texts)


def test_an_unexpected_exception_prints_error_internal_and_no_traceback(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def broken(request: ChatRequest) -> dict[str, object]:
        raise RuntimeError("detail that must not print")

    monkeypatch.setattr(cli, "fake_provider", lambda folder: broken)
    code, out, err = run(fake_args(tmp_path), capsys)
    assert code == 1
    assert "ERROR internal: RuntimeError" in err
    assert "Traceback" not in out + err and "must not print" not in out + err


def test_an_exception_outside_the_compile_job_prints_only_its_type(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def broken(folder: Path) -> None:
        raise RuntimeError("detail that must not print")

    monkeypatch.setattr(cli, "fake_provider", broken)
    code, out, err = run(fake_args(tmp_path), capsys)
    assert code == 1
    assert err.strip() == "ERROR internal: RuntimeError"


def test_b2p_compile_with_dump_requests_writes_one_request_file_per_clause_and_no_draft(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = tmp_path / "requests"
    argv = compile_args(tmp_path, "--provider", "fake", "--dump-requests", str(folder))
    code, _, _ = run(argv, capsys)
    files = list(folder.glob("*.json"))
    assert code == 0 and len(files) == 5
    request = json.loads(files[0].read_text(encoding="utf-8"))
    assert {"key", "system", "user", "clause_id"} <= set(request)
    assert not (tmp_path / "draft.yaml").exists()


def test_a_failed_dump_leaves_no_partial_request_folder(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[int] = []
    real = assemble.build_request

    def flaky(clause: object) -> ChatRequest:
        calls.append(1)
        if len(calls) == 3:
            raise OSError("disk full")
        return real(clause)  # type: ignore[arg-type]

    monkeypatch.setattr(assemble, "build_request", flaky)
    folder = tmp_path / "requests"
    argv = compile_args(tmp_path, "--provider", "fake", "--dump-requests", str(folder))
    code, _, _ = run(argv, capsys)
    assert code == 1
    assert not folder.exists() and list(tmp_path.glob(".b2p-*.tmp")) == []


def test_b2p_compile_with_record_writes_one_recording_per_clause_without_the_key(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    navigator_env: pytest.MonkeyPatch,
    route_cli: Callable[[str], None],
    servers: list[HTTPServer],
    sentinel: str,
) -> None:
    route_cli(quoting_server(servers))
    folder = tmp_path / "recorded"
    argv = compile_args(tmp_path, "--provider", "navigator", "--record", str(folder))
    code, _, _ = run(argv, capsys)
    files = list(folder.glob("*.json"))
    assert code == 0 and len(files) == 5
    data = json.loads(files[0].read_text(encoding="utf-8"))
    assert data["produced_by"] == (
        "UF NaviGator test-model (api.ai.it.ufl.edu), prompt extract-v2"
    )
    assert all(sentinel not in f.read_text(encoding="utf-8") for f in files)


def test_the_struck_text_possible_warning_is_printed_for_a_pdf_bill_that_amends_law(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def offline(section: str, year: int, **options: object) -> str:
        raise IngestError("fetch_failed", f"{section} is not cached (test)")

    monkeypatch.setattr(assemble, "fetch_statute", offline)
    code, out, _ = run(fake_args(tmp_path, source=HB1389), capsys)
    assert code == 0 and "struck_text_possible" in out


def test_b2p_validate_on_a_fresh_draft_says_runnable_no_and_lists_pending_rules(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run(fake_args(tmp_path), capsys)
    code, out, _ = run(["validate", str(tmp_path / "draft.yaml")], capsys)
    assert code == 0
    assert "runnable: no" in out and "is pending review" in out


def test_b2p_compile_refuses_an_out_path_in_a_missing_folder_without_a_traceback(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    argv = fake_args(tmp_path) + ["--log", str(tmp_path / "missing" / "log.json")]
    code, out, err = run(argv, capsys)
    assert code == 1 and "ERROR unwritable:" in err and "Traceback" not in out + err
    assert not (tmp_path / "draft.yaml").exists()


def test_b2p_compile_with_fake_and_no_recordings_folder_exits_one(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, _, err = run(compile_args(tmp_path, "--provider", "fake"), capsys)
    assert code == 1 and "--recordings" in err
