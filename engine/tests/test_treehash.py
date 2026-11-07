# These tests check the engine tree hash (ARCH-4): it covers every .py file and package
# data file of b2p plus the embedded uv.lock digest, ignores caches and dotfiles, and is
# the same for the built wheel as for the source. Session V04 made them; every package
# tree they edit is a copy in tmp_path.
import hashlib
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest
from b2p import treehash
from b2p.treehash import (
    UV_LOCK_DIGEST,
    check_uv_lock_digest,
    package_tree_hash,
    read_uv_lock_digest,
    render_uv_lock_digest,
    tree_hash,
)

REPO = Path(__file__).resolve().parents[2]
PACKAGE = REPO / "engine" / "b2p"
TOOL = REPO / "tools" / "uv_lock_digest.py"


@pytest.fixture
def pkg(tmp_path: Path) -> Path:
    """Return a copy of the b2p package without caches."""
    copy = tmp_path / "b2p"
    shutil.copytree(PACKAGE, copy, ignore=shutil.ignore_patterns("__pycache__"))
    return copy


def test_tree_hash_is_64_lowercase_hex_and_stable(pkg: Path) -> None:
    first = tree_hash(pkg)
    assert len(first) == 64 and first == first.lower()
    int(first, 16)
    assert tree_hash(pkg) == first


def test_copy_hashes_like_the_source(pkg: Path) -> None:
    assert tree_hash(pkg) == tree_hash(PACKAGE)


def test_package_accessor_is_computed_once_and_matches_the_source() -> None:
    assert package_tree_hash() == tree_hash(PACKAGE)
    assert package_tree_hash.cache_info().currsize == 1  # type: ignore[attr-defined]


def test_editing_one_engine_py_file_changes_the_tree_hash(pkg: Path) -> None:
    before = tree_hash(pkg)
    target = pkg / "runs.py"
    target.write_bytes(target.read_bytes() + b"\n# edit\n")
    assert tree_hash(pkg) != before


def test_editing_a_nested_py_file_changes_the_tree_hash(pkg: Path) -> None:
    before = tree_hash(pkg)
    target = next((pkg / "compiler").glob("*.py"))
    target.write_bytes(target.read_bytes() + b"\n")
    assert tree_hash(pkg) != before


def test_editing_the_package_data_sql_changes_the_tree_hash(pkg: Path) -> None:
    before = tree_hash(pkg)
    sql = pkg / "parcels_view.sql"
    sql.write_bytes(sql.read_bytes() + b"\n-- edit\n")
    assert tree_hash(pkg) != before


def test_editing_the_uv_lock_digest_changes_the_tree_hash(pkg: Path) -> None:
    before = tree_hash(pkg)
    (pkg / UV_LOCK_DIGEST).write_text(render_uv_lock_digest("0" * 64))
    assert tree_hash(pkg) != before


def test_adding_or_renaming_a_file_changes_the_tree_hash(pkg: Path) -> None:
    before = tree_hash(pkg)
    (pkg / "extra.py").write_bytes(b"")
    added = tree_hash(pkg)
    assert added != before
    (pkg / "extra.py").rename(pkg / "extra2.py")
    assert tree_hash(pkg) not in (before, added)


def test_framing_tells_moved_bytes_apart(tmp_path: Path) -> None:
    """Moving bytes from one file's end to the next file's name never collides."""
    a, b = tmp_path / "a" / "b2p", tmp_path / "b" / "b2p"
    for root in (a, b):
        root.mkdir(parents=True)
        (root / UV_LOCK_DIGEST).write_text(render_uv_lock_digest("1" * 64))
    (a / "x.py").write_bytes(b"ab")
    (a / "y.py").write_bytes(b"")
    (b / "x.py").write_bytes(b"a")
    (b / "y.py").write_bytes(b"b")
    assert tree_hash(a) != tree_hash(b)


def test_pyc_and_pycache_present_or_absent_give_the_same_hash(pkg: Path) -> None:
    clean = tree_hash(pkg)
    cache = pkg / "__pycache__"
    cache.mkdir()
    (cache / "runs.cpython-312.pyc").write_bytes(b"\x00compiled")
    (pkg / "stray.pyc").write_bytes(b"\x00stray")
    nested = pkg / "compiler" / "__pycache__"
    nested.mkdir()
    (nested / "x.cpython-312.pyc").write_bytes(b"\x01")
    assert tree_hash(pkg) == clean


def test_dotfiles_and_dot_folders_are_ignored(pkg: Path) -> None:
    clean = tree_hash(pkg)
    (pkg / ".DS_Store").write_bytes(b"finder")
    (pkg / ".hidden").mkdir()
    (pkg / ".hidden" / "x.py").write_bytes(b"x = 1\n")
    (pkg / "compiler" / ".swp.py").write_bytes(b"y")
    assert tree_hash(pkg) == clean


def test_a_package_without_the_uv_lock_digest_is_refused(pkg: Path) -> None:
    (pkg / UV_LOCK_DIGEST).unlink()
    with pytest.raises(ValueError, match="^refused:"):
        tree_hash(pkg)


def test_committed_uv_lock_digest_matches_uv_lock() -> None:
    lock = REPO / "uv.lock"
    want = hashlib.sha256(lock.read_bytes()).hexdigest()
    assert read_uv_lock_digest(PACKAGE / UV_LOCK_DIGEST) == want
    assert check_uv_lock_digest(lock, PACKAGE / UV_LOCK_DIGEST) is None


def test_uv_lock_digest_check_fails_on_mismatch(tmp_path: Path) -> None:
    lock = tmp_path / "uv.lock"
    lock.write_bytes(b"version = 1\n")
    digest = tmp_path / UV_LOCK_DIGEST
    digest.write_text(render_uv_lock_digest(hashlib.sha256(b"other").hexdigest()))
    problem = check_uv_lock_digest(lock, digest)
    assert problem is not None and "uv.lock" in problem
    digest.write_text(
        render_uv_lock_digest(hashlib.sha256(b"version = 1\n").hexdigest())
    )
    assert check_uv_lock_digest(lock, digest) is None


def test_uv_lock_digest_check_fails_on_a_malformed_or_missing_file(
    tmp_path: Path,
) -> None:
    lock = tmp_path / "uv.lock"
    lock.write_bytes(b"x")
    digest = tmp_path / UV_LOCK_DIGEST
    assert check_uv_lock_digest(lock, digest) is not None
    digest.write_text("# header only\n")
    assert check_uv_lock_digest(lock, digest) is not None
    digest.write_text("NOTHEX\n")
    assert check_uv_lock_digest(lock, digest) is not None


def _tool(*args: str, lock: Path, digest: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 - fixed interpreter and repo script
        [
            sys.executable,
            "-I",
            str(TOOL),
            *args,
            "--lock",
            str(lock),
            "--digest",
            str(digest),
        ],
        capture_output=True,
        text=True,
        check=False,
    )


def test_tool_check_exits_1_on_mismatch_and_write_fixes_it(tmp_path: Path) -> None:
    lock = tmp_path / "uv.lock"
    lock.write_bytes(b"version = 1\n")
    digest = tmp_path / UV_LOCK_DIGEST
    digest.write_text(render_uv_lock_digest("0" * 64))
    bad = _tool("--check", lock=lock, digest=digest)
    assert bad.returncode == 1, bad.stdout + bad.stderr
    assert "uv.lock" in bad.stderr
    fixed = _tool("--write", lock=lock, digest=digest)
    assert fixed.returncode == 0, fixed.stderr
    good = _tool("--check", lock=lock, digest=digest)
    assert good.returncode == 0, good.stderr
    assert read_uv_lock_digest(digest) == hashlib.sha256(lock.read_bytes()).hexdigest()


def test_wheel_tree_hash_equals_source_tree_hash(tmp_path: Path) -> None:
    uv = shutil.which("uv")
    if uv is None:
        pytest.skip("uv is not on PATH, so the wheel cannot be built here")
    out = tmp_path / "dist"
    built = subprocess.run(  # noqa: S603 - fixed uv arguments
        [uv, "build", "--wheel", "--offline", "--package", "b2p", "-o", str(out)],
        cwd=REPO,
        capture_output=True,
        text=True,
        check=False,
    )
    assert built.returncode == 0, built.stderr
    (wheel,) = out.glob("b2p-*.whl")
    unpacked = tmp_path / "unpacked"
    with zipfile.ZipFile(wheel) as zf:
        zf.extractall(unpacked)
    assert (unpacked / "b2p" / UV_LOCK_DIGEST).is_file()
    assert (unpacked / "b2p" / "parcels_view.sql").is_file()
    assert tree_hash(unpacked / "b2p") == tree_hash(PACKAGE)


def test_tree_hash_does_not_read_git(
    monkeypatch: pytest.MonkeyPatch, pkg: Path
) -> None:
    def no_git(*args: object, **kwargs: object) -> None:
        raise AssertionError("tree_hash ran a process")

    monkeypatch.setattr(subprocess, "run", no_git)
    monkeypatch.setattr(subprocess, "Popen", no_git)
    assert tree_hash(pkg) == treehash.tree_hash(pkg)


# Session V04 hardening (WP1 checker L1): a symbolic link inside the package would make
# the hash depend on content outside it, so the tree hash refuses one.
def test_a_symlinked_file_in_the_package_is_refused(pkg: Path, tmp_path: Path) -> None:
    outside = tmp_path / "outside.py"
    outside.write_text("x = 1\n")
    os.symlink(outside, pkg / "linked.py")
    with pytest.raises(ValueError, match="^refused:.*symbolic link"):
        tree_hash(pkg)


def test_a_symlinked_folder_in_the_package_is_refused(
    pkg: Path, tmp_path: Path
) -> None:
    (tmp_path / "elsewhere").mkdir()
    os.symlink(tmp_path / "elsewhere", pkg / "linked")
    with pytest.raises(ValueError, match="^refused:.*symbolic link"):
        tree_hash(pkg)
