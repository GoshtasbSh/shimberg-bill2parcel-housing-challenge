# These tests check that the schema export of the CLI and the funnel file of a run are
# written through b2p.io.atomic_write (ARCH-6), so a crash never leaves a torn file.
# Session V05b made them (carried in from the V05a review).
import json
from pathlib import Path
from typing import Any

import pytest
from b2p import cli, io, pipeline


def _spy(monkeypatch: pytest.MonkeyPatch, module: Any) -> list[Path]:
    seen: list[Path] = []
    real = io.atomic_write

    def spy(path: Path, data: bytes | str, **kw: Any) -> None:
        seen.append(Path(path))
        real(path, data, **kw)

    monkeypatch.setattr(module, "atomic_write", spy, raising=False)
    return seen


def test_export_schemas_writes_every_file_through_atomic_write(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    seen = _spy(monkeypatch, cli)
    written = cli.export_schemas(tmp_path)
    assert written and sorted(seen) == sorted(written)
    for path in written:
        json.loads(path.read_text(encoding="utf-8"))
    assert not list(tmp_path.glob(".tmp-*"))


def test_the_funnel_file_is_written_through_atomic_write(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    seen = _spy(monkeypatch, pipeline)
    path = tmp_path / "funnel.json"
    pipeline._write_funnel(path, {"a": 1})
    assert seen == [path]
    assert path.read_text(encoding="utf-8") == json.dumps({"a": 1}, indent=2) + "\n"
