# These tests check that the FGIO parcels fetch does not hang when the process that
# hashes the geodatabase dies (kill -9, out of memory, a crash): the fetch writes the
# same bytes, keeps no ids under a hash it never got, and on the kept-ids path falls
# back to the CO_NO pass. Session 03 made them after a review found the old pool
# waited forever; every geodatabase is synthetic, written into tmp_path.
import multiprocessing
import signal
from pathlib import Path
from typing import Any

import pytest
from b2p import fingerprint as fp
from test_layer_parcels_cache import _script, counting, gdb, run

__all__ = ["gdb"]  # the fixture, imported so pytest finds it here


def _kill_hash() -> None:
    """Kill -9 every child of this process (the hash process) and check it was alive."""
    children = multiprocessing.active_children()
    assert children, "no hash process to kill"
    for child in children:
        child.kill()
        child.join()
        assert child.exitcode == -signal.SIGKILL, "the hash ended before the kill"


def test_a_killed_hash_on_a_first_fetch_writes_the_same_bytes_and_keeps_nothing(
    gdb: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    script = _script()
    honest = run(script, tmp_path / "a", [11, 12])
    cache = tmp_path / "data" / "tmp" / script.CACHE_NAME
    cache.unlink()
    real = script._county_rows

    def kill_first(path: Path, layer: str, numbers: list[int]) -> Any:
        _kill_hash()
        return real(path, layer, numbers)

    monkeypatch.setattr(script, "_county_rows", kill_first)
    assert run(script, tmp_path / "b", [11, 12]) == honest
    assert not cache.exists()  # no hash, so nothing is kept
    assert multiprocessing.active_children() == []


def test_a_killed_hash_on_the_kept_ids_path_falls_back_to_the_pass(
    gdb: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    script = _script()
    calls = counting(script, monkeypatch)
    honest = run(script, tmp_path / "a", [11, 12])
    cache = tmp_path / "data" / "tmp" / script.CACHE_NAME
    kept = cache.read_bytes()
    real, killed = script._write, []

    def kill_then_write(*args: Any) -> Any:
        if not killed:
            killed.append(True)
            _kill_hash()
        return real(*args)

    monkeypatch.setattr(script, "_write", kill_then_write)
    assert run(script, tmp_path / "b", [11, 12]) == honest
    assert calls == [[0, 11, 12], [0, 11, 12]]  # the kept ids were not trusted
    assert cache.read_bytes() == kept  # and the kept file was left as it was


def test_fingerprint_apart_returns_the_digest_or_none_and_raises_its_errors(
    tmp_path: Path,
) -> None:
    (tmp_path / "a").write_bytes(b"abc")
    files = [tmp_path / "a"]
    with fp.FingerprintApart(files, "salt", 1) as hashing:
        assert hashing.result() == fp.fingerprint(files, "salt", 1)
    with (
        fp.FingerprintApart([tmp_path / "missing"], "salt", 1) as hashing,
        pytest.raises(FileNotFoundError),
    ):
        hashing.result()
    with fp.FingerprintApart(files, "salt", 1) as hashing:
        hashing.process.kill()
        assert hashing.result() is None
    assert not hashing.process.is_alive()
