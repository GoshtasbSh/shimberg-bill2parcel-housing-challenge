"""A1-2 key audit (lead, 2026-11-23): b2p compile with a user key, against a model that
echoes the key in a 401 body, in a 400 body naming response_format or inside its
answer, prints and writes the key nowhere (stdout, stderr, log records, the compile
log, the draft). Session V20-keyrule made it; the key is fake and the model a stub.
"""

import json
import logging
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest
from b2p.cli import main

KEY = "sk-test-not-real"
BILL = Path(__file__).parent / "fixtures/compiler/bills/synthetic-contradiction.txt"


@pytest.fixture(params=["401", "400-format", "answer"])
def echo(request: pytest.FixtureRequest) -> Iterator[tuple[int, list[str]]]:
    mode = request.param
    seen: list[str] = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            self.rfile.read(int(self.headers["Content-Length"]))
            seen.append(self.headers.get("Authorization", ""))
            status: int = 200
            if mode == "401":
                status = 401
                reply = {"error": {"message": f"Incorrect API key provided: {KEY}"}}
            elif mode == "400-format":
                status = 400
                reply = {"error": {"message": f"response_format bad for {KEY}"}}
            else:
                text = json.dumps({"rules": [], "note": KEY})
                reply = {"choices": [{"message": {"content": text}}]}
            payload = json.dumps(reply).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, format: str, *args: object) -> None:
            return

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield server.server_port, seen
    finally:
        server.shutdown()
        server.server_close()


def test_a_key_the_model_echoes_is_printed_and_written_nowhere(
    echo: tuple[int, list[str]],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    monkeypatch.chdir(tmp_path)  # no .env is read from the repo
    for name in ("B2P_LLM_BASE_URL", "B2P_LLM_API_KEY", "B2P_LLM_MODEL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("B2P_LOCAL_MODE", "1")
    monkeypatch.setenv("B2P_USER_LLM_KEY", KEY)
    out = tmp_path / "out"
    out.mkdir()
    argv = [
        "compile",
        str(BILL),
        "--out",
        str(out / "draft.yaml"),
        "--log",
        str(out / "compile-log.json"),
        "--provider",
        "local",
        "--model",
        "m",
        "--base-url",
        f"http://127.0.0.1:{echo[0]}/v1",
        "--force",
    ]
    main(argv)
    printed = capfd.readouterr()
    assert echo[1] and set(echo[1]) == {f"Bearer {KEY}"}  # the stub got the key
    assert KEY not in printed.out and KEY not in printed.err
    assert KEY not in caplog.text
    written = [p for p in tmp_path.rglob("*") if p.is_file()]
    assert [p for p in written if KEY.encode() in p.read_bytes()] == []
    assert len(KEY) == 16  # MIN_KEY_CHARS: a key the redaction would register
