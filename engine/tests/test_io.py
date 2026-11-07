# These tests check b2p.io, the one atomic writer (ARCH-6): a write leaves the old
# file or the new one, never a torn one or a stray temp file, and the data and the
# folder entry are flushed with fsync. Session V05a made them.
import errno
import os
import stat
from pathlib import Path

import pytest
from b2p import io as b2p_io


def _fsyncs(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Record what each os.fsync call flushed: 'dir' or 'file'."""
    seen: list[str] = []
    real = os.fsync

    def record(fd: int) -> None:
        seen.append("dir" if stat.S_ISDIR(os.fstat(fd).st_mode) else "file")
        real(fd)

    monkeypatch.setattr(b2p_io.os, "fsync", record)
    return seen


def _umask() -> int:
    old = os.umask(0)
    os.umask(old)
    return old


def test_atomic_write_writes_bytes_and_str(tmp_path: Path) -> None:
    b2p_io.atomic_write(tmp_path / "a.bin", b"\x00\x01")
    b2p_io.atomic_write(tmp_path / "b.txt", "hé")
    assert (tmp_path / "a.bin").read_bytes() == b"\x00\x01"
    assert (tmp_path / "b.txt").read_bytes() == "hé".encode()
    assert sorted(p.name for p in tmp_path.iterdir()) == ["a.bin", "b.txt"]


def test_atomic_write_replaces_an_existing_file(tmp_path: Path) -> None:
    path = tmp_path / "x.json"
    path.write_text("old", encoding="utf-8")
    b2p_io.atomic_write(path, "new")
    assert path.read_text(encoding="utf-8") == "new"


def test_atomic_write_fsyncs_the_file_then_the_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen = _fsyncs(monkeypatch)
    b2p_io.atomic_write(tmp_path / "x", b"1")
    assert seen == ["file", "dir"]


def test_a_crash_mid_write_keeps_the_old_file_and_leaves_no_temp(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "x.json"
    path.write_text("old", encoding="utf-8")

    def crash(fd: int) -> None:
        raise OSError(errno.EIO, "disk gone")

    monkeypatch.setattr(b2p_io.os, "fsync", crash)
    with pytest.raises(OSError, match="disk gone"):
        b2p_io.atomic_write(path, "new")
    assert path.read_text(encoding="utf-8") == "old"
    assert [p.name for p in tmp_path.iterdir()] == ["x.json"]


def test_a_failed_rename_leaves_no_temp(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(src: object, dst: object) -> None:
        raise PermissionError("no")

    monkeypatch.setattr(b2p_io.os, "replace", refuse)
    with pytest.raises(PermissionError):
        b2p_io.atomic_write(tmp_path / "x", b"1")
    assert list(tmp_path.iterdir()) == []


def test_default_mode_follows_the_umask_like_open(tmp_path: Path) -> None:
    b2p_io.atomic_write(tmp_path / "x", b"1")
    assert stat.S_IMODE((tmp_path / "x").stat().st_mode) == 0o666 & ~_umask()


def test_an_explicit_mode_is_set_exactly(tmp_path: Path) -> None:
    b2p_io.atomic_write(tmp_path / "p", b"1", mode=0o600)
    b2p_io.atomic_write(tmp_path / "s", b"1", mode=0o644)
    assert stat.S_IMODE((tmp_path / "p").stat().st_mode) == 0o600
    assert stat.S_IMODE((tmp_path / "s").stat().st_mode) == 0o644


def test_atomic_path_yields_an_unborn_path_and_moves_it_in(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    final = tmp_path / "cache.npz"
    final.write_bytes(b"old")
    seen = _fsyncs(monkeypatch)
    with b2p_io.atomic_path(final) as temp:
        assert not temp.exists()
        assert temp.name == final.name  # writers that add a suffix keep the name
        assert temp.parent.parent == tmp_path  # same file system as final
        temp.write_bytes(b"new")
        (temp.parent / "cache.npz.wal").write_bytes(b"sidecar")
    assert final.read_bytes() == b"new"
    assert [p.name for p in tmp_path.iterdir()] == ["cache.npz"]
    assert seen == ["file", "dir"]


def test_atomic_path_keeps_the_old_file_when_the_writer_fails(tmp_path: Path) -> None:
    final = tmp_path / "x.parquet"
    final.write_bytes(b"old")
    with pytest.raises(RuntimeError), b2p_io.atomic_path(final) as temp:
        temp.write_bytes(b"half")
        raise RuntimeError("writer died")
    assert final.read_bytes() == b"old"
    assert [p.name for p in tmp_path.iterdir()] == ["x.parquet"]


def test_atomic_path_refuses_a_writer_that_wrote_nothing(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError), b2p_io.atomic_path(tmp_path / "x"):
        pass
    assert list(tmp_path.iterdir()) == []


def test_move_file_fsyncs_and_moves_into_another_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    src = tmp_path / "a" / "t.tmp"
    src.write_bytes(b"1")
    seen = _fsyncs(monkeypatch)
    b2p_io.move_file(src, tmp_path / "b" / "f")
    assert (tmp_path / "b" / "f").read_bytes() == b"1"
    assert not src.exists()
    assert seen == ["file", "dir"]


def test_move_dir_moves_a_finished_folder_and_fsyncs_its_parent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    src = tmp_path / ".tmp-run"
    src.mkdir()
    (src / "run.json").write_text("{}", encoding="utf-8")
    seen = _fsyncs(monkeypatch)
    b2p_io.move_dir(src, tmp_path / "run")
    assert (tmp_path / "run" / "run.json").is_file()
    assert not src.exists()
    assert seen == ["dir"]


def test_move_dir_refuses_a_non_empty_target(tmp_path: Path) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "dst").mkdir()
    (tmp_path / "dst" / "keep").write_bytes(b"1")
    with pytest.raises(OSError):
        b2p_io.move_dir(tmp_path / "src", tmp_path / "dst")
    assert (tmp_path / "dst" / "keep").is_file()


def test_swap_dir_puts_new_in_place_and_drops_old(tmp_path: Path) -> None:
    final, new = tmp_path / "layer", tmp_path / "scratch"
    final.mkdir()
    (final / "old.parquet").write_bytes(b"o")
    new.mkdir()
    (new / "new.parquet").write_bytes(b"n")
    b2p_io.swap_dir(new, final)
    assert [p.name for p in final.iterdir()] == ["new.parquet"]
    assert sorted(p.name for p in tmp_path.iterdir()) == ["layer"]


def test_swap_dir_into_a_missing_final(tmp_path: Path) -> None:
    new = tmp_path / "scratch"
    new.mkdir()
    b2p_io.swap_dir(new, tmp_path / "deep" / "layer")
    assert (tmp_path / "deep" / "layer").is_dir()


def test_swap_dir_rolls_back_when_the_second_rename_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    final, new = tmp_path / "layer", tmp_path / "scratch"
    final.mkdir()
    (final / "old.parquet").write_bytes(b"o")
    new.mkdir()
    real = os.replace
    calls: list[object] = []

    def second_fails(src: object, dst: object) -> None:
        calls.append(src)
        if len(calls) == 2:
            raise OSError(errno.EXDEV, "cross device")
        real(src, dst)  # type: ignore[arg-type]

    monkeypatch.setattr(b2p_io.os, "replace", second_fails)
    with pytest.raises(OSError, match="cross device"):
        b2p_io.swap_dir(new, final)
    assert [p.name for p in final.iterdir()] == ["old.parquet"]
    assert new.is_dir()  # the caller still owns and removes its scratch folder


def test_write_once_never_replaces_and_leaves_no_temp(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "v1.yaml"
    seen = _fsyncs(monkeypatch)
    b2p_io.write_once(path, "a: 1\n")
    assert seen == ["file", "dir"]
    assert stat.S_IMODE(path.stat().st_mode) == 0o444
    with pytest.raises(FileExistsError):
        b2p_io.write_once(path, "a: 2\n")
    assert path.read_text(encoding="utf-8") == "a: 1\n"
    assert [p.name for p in tmp_path.iterdir()] == ["v1.yaml"]


@pytest.mark.parametrize("code", [errno.EINVAL, errno.ENOTSUP, errno.EBADF])
def test_sync_dir_tolerates_a_folder_that_cannot_be_fsynced(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, code: int
) -> None:
    def refuse(fd: int) -> None:
        raise OSError(code, os.strerror(code))

    monkeypatch.setattr(b2p_io.os, "fsync", refuse)
    b2p_io.sync_dir(tmp_path)  # no error: the platform cannot flush a folder


def test_sync_dir_raises_a_real_io_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(fd: int) -> None:
        raise OSError(errno.EIO, "io error")

    monkeypatch.setattr(b2p_io.os, "fsync", broken)
    with pytest.raises(OSError, match="io error"):
        b2p_io.sync_dir(tmp_path)


def test_importing_the_facade_loads_no_io_and_exports_the_writers() -> None:
    import subprocess
    import sys

    code = (
        "import sys, b2p.public as p\n"
        "assert 'b2p.io' not in sys.modules\n"
        "from b2p import io\n"
        "assert p.atomic_write is io.atomic_write and p.move_file is io.move_file\n"
        "assert p.write_once is io.write_once and p.move_dir is io.move_dir\n"
    )
    subprocess.run([sys.executable, "-c", code], check=True)  # noqa: S603


def test_temp_names_start_with_tmp_dash_so_api_listings_skip_them(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # api/b2p_api projects.py and store.py skip (and never delete) ".tmp-" entries.
    seen: list[str] = []
    real = os.replace

    def spy(src: str, dst: Path) -> None:
        seen.append(Path(src).name)
        real(src, dst)

    monkeypatch.setattr(b2p_io.os, "replace", spy)
    b2p_io.atomic_write(tmp_path / "out.yaml", "a: 1\n")
    with b2p_io.atomic_path(tmp_path / "x.parquet") as temp:
        temp.write_bytes(b"1")
    assert seen[0].startswith(".tmp-out.yaml.") and seen[0].endswith(".tmp")
    assert temp.parent.name.startswith(".tmp-x.parquet.")


def test_an_overwrite_with_no_mode_keeps_the_old_file_mode(tmp_path: Path) -> None:
    # V05b: a private file (0o600) stays private when rewritten without a mode.
    path = tmp_path / "secret.json"
    b2p_io.atomic_write(path, b"1", mode=0o600)
    b2p_io.atomic_write(path, b"2")
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert path.read_bytes() == b"2"
    os.chmod(path, 0o640)
    b2p_io.atomic_write(path, "3")
    assert stat.S_IMODE(path.stat().st_mode) == 0o640
    b2p_io.atomic_write(path, b"4", mode=0o644)  # an explicit mode still wins
    assert stat.S_IMODE(path.stat().st_mode) == 0o644


# Session V04 (ARCH-4 FA2'): a run folder is published by a rename that never takes
# an existing target, not even an empty folder (os.replace would).
def test_move_dir_new_moves_a_folder_to_a_free_name(tmp_path: Path) -> None:
    src = tmp_path / ".tmp-run"
    src.mkdir()
    (src / "a").write_text("1")
    b2p_io.move_dir_new(src, tmp_path / "run")
    assert not src.exists() and (tmp_path / "run" / "a").read_text() == "1"


@pytest.mark.parametrize("kind", ["empty", "full", "file"])
def test_move_dir_new_never_takes_an_existing_target(tmp_path: Path, kind: str) -> None:
    src = tmp_path / ".tmp-run"
    src.mkdir()
    (src / "a").write_text("1")
    dst = tmp_path / "run"
    if kind == "file":
        dst.write_text("x")
    else:
        dst.mkdir()
        if kind == "full":
            (dst / "b").write_text("2")
    with pytest.raises(FileExistsError):
        b2p_io.move_dir_new(src, dst)
    assert (src / "a").read_text() == "1"
    if kind == "empty":
        assert dst.is_dir() and list(dst.iterdir()) == []
