# These tests check that list_models offers chat models only (live test 2026-11-30
# BUG-3): a host's own type field drops a non-chat model when the host gives one,
# else a name list of known non-chat families (image, speech, embedding) does.
import json
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from b2p.compiler.provider import ProviderConfig, list_models
from pydantic import SecretStr

LISTED = [
    {"id": "gemma-4-31b-it"},
    {"id": "llama-3.3-70b-instruct"},
    {"id": "flux.1-dev"},
    {"id": "flux.1-schnell"},
    {"id": "kokoro"},
    {"id": "whisper-large-v3"},
    {"id": "nomic-embed-text-v1.5"},
    {"id": "sfr-embedding-mistral"},
    {"id": "text-embedding-3-small"},
    {"id": "tts-1"},
    {"id": "gpt-4o-mini-tts"},
    {"id": "dall-e-3"},
    {"id": "gpt-image-1"},
    {"id": "omni-moderation-latest"},
    {"id": "gpt-4o-transcribe"},
    {"id": "mixtral-8x7b", "type": "chat"},
    {"id": "m2-bert-80M", "type": "embedding"},
    {"id": "plain-name", "type": "image"},
    {"id": "claude-opus-5-5", "type": "model"},
    {"id": "mistral-large", "capabilities": {"completion_chat": True}},
    {"id": "mistral-ocr", "capabilities": {"completion_chat": False}},
    {"id": "or-text", "architecture": {"output_modalities": ["text"]}},
    {"id": "or-image", "architecture": {"output_modalities": ["image"]}},
]
CHAT = [
    "claude-opus-5-5",
    "gemma-4-31b-it",
    "llama-3.3-70b-instruct",
    "mistral-large",
    "mixtral-8x7b",
    "or-text",
]


@pytest.fixture
def local_host(monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            payload = json.dumps({"data": LISTED}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, format: str, *args: object) -> None:
            return

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("B2P_LOCAL_MODE", "1")
    yield f"http://127.0.0.1:{server.server_port}/v1"
    server.shutdown()
    server.server_close()


def test_list_models_keeps_chat_models_only(local_host: str) -> None:
    config = ProviderConfig(base_url=local_host, model="list", api_key=SecretStr(""))
    assert list_models(config) == CHAT
