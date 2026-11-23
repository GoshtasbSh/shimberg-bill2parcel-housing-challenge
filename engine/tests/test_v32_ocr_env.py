"""These tests check that the OCR tools the bill reader starts (pdftoppm, tesseract)
get a short allowlisted environment, never the caller's model keys, tokens or
proxies, as the API's own children do. Session V32 made them (F6); the tools are
planted shell scripts that write out the environment they were given."""

import os
import stat
from pathlib import Path

import pytest
from b2p.compiler import pdf
from b2p.compiler.ingest import IngestError
from test_compiler_ingest_hostile import blank_pdf

PLANTED = {
    "B2P_LLM_API_KEY": "planted",
    "B2P_USER_LLM_KEY": "planted",
    "GITHUB_TOKEN": "planted",
    "AWS_SECRET_ACCESS_KEY": "planted",
    "HTTPS_PROXY": "http://planted.example:3128",
}


def test_the_ocr_tools_never_see_a_planted_key_or_proxy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dump = tmp_path / "env.txt"
    tool = tmp_path / "pdftoppm"
    tool.write_text(f"#!/bin/sh\n/usr/bin/env > '{dump}'\nexit 1\n")
    tool.chmod(tool.stat().st_mode | stat.S_IXUSR)
    for k, v in PLANTED.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(pdf.shutil, "which", lambda name: str(tmp_path / name))
    with pytest.raises(IngestError):
        pdf.ocr_pdf(blank_pdf(tmp_path / "s.pdf"))
    names = {line.split("=", 1)[0] for line in dump.read_text().splitlines()}
    assert not names & set(PLANTED), names
    assert "PATH" in names
    assert names <= set(pdf.OCR_ENV) | {"PWD", "SHLVL", "_"}, names
    assert os.environ["B2P_LLM_API_KEY"] == "planted"  # the caller's env is untouched
