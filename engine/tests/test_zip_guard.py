# These tests check the zip bomb guard check_zip: only stored and deflated members are
# read, and each member must unpack to exactly the size it declares, checked a piece at
# a time. Session 03 made them after a review found a bzip2 member and a deflate member
# that declared 100 bytes passing the guard and then filling memory.
import os
import struct
import zipfile
from pathlib import Path

import pytest
from b2p.download import DownloadError, check_zip

CENTRAL = b"PK\x01\x02"
LOCAL = b"PK\x03\x04"


def declare_size(path: Path, size: int) -> None:
    """Rewrite the unpacked size of the only member in both of its headers."""
    raw = bytearray(path.read_bytes())
    for mark, at in ((LOCAL, 22), (CENTRAL, 24)):
        start = raw.index(mark)
        raw[start + at : start + at + 4] = struct.pack("<I", size)
    path.write_bytes(bytes(raw))


def one_member(path: Path, body: bytes, method: int) -> Path:
    with zipfile.ZipFile(path, "w", method) as archive:
        archive.writestr("stops.txt", body)
    return path


def test_check_zip_refuses_a_bzip2_member(tmp_path: Path) -> None:
    path = one_member(tmp_path / "b.zip", b"stop_id\n1\n", zipfile.ZIP_BZIP2)
    with pytest.raises(DownloadError, match="compression method 12"):
        check_zip(path, 1000)


def test_check_zip_refuses_an_lzma_member(tmp_path: Path) -> None:
    path = one_member(tmp_path / "l.zip", b"stop_id\n1\n", zipfile.ZIP_LZMA)
    with pytest.raises(DownloadError, match="compression method 14"):
        check_zip(path, 1000)


def test_check_zip_refuses_a_deflate_member_much_larger_than_its_declared_size(
    tmp_path: Path,
) -> None:
    body = os.urandom(50_000)  # does not compress, so the stream is about 50,000 bytes
    path = one_member(tmp_path / "d.zip", body, zipfile.ZIP_DEFLATED)
    declare_size(path, 100)
    with pytest.raises(DownloadError, match="packed bytes"):
        check_zip(path, 100_000_000)


def test_check_zip_refuses_a_deflate_member_that_unpacks_past_its_declared_size(
    tmp_path: Path,
) -> None:
    body = bytes(1_000_000)  # a million zeros compress to about a thousand bytes
    path = one_member(tmp_path / "z.zip", body, zipfile.ZIP_DEFLATED)
    declare_size(path, 50_000)
    with pytest.raises(DownloadError, match="unpacks past"):
        check_zip(path, 100_000_000)


def test_check_zip_refuses_a_deflate_member_that_unpacks_short_of_its_size(
    tmp_path: Path,
) -> None:
    path = one_member(tmp_path / "s.zip", bytes(10_000), zipfile.ZIP_DEFLATED)
    declare_size(path, 20_000)
    with pytest.raises(DownloadError, match="unpacks to 10,000"):
        check_zip(path, 100_000_000)


def test_check_zip_refuses_a_stored_member_whose_sizes_differ(tmp_path: Path) -> None:
    path = one_member(tmp_path / "t.zip", bytes(5_000), zipfile.ZIP_STORED)
    declare_size(path, 100)
    with pytest.raises(DownloadError, match="stored"):
        check_zip(path, 100_000_000)


def test_check_zip_accepts_stored_and_deflated_members_of_their_declared_size(
    tmp_path: Path,
) -> None:
    path = tmp_path / "ok.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("a.txt", bytes(70_000), zipfile.ZIP_STORED)
        archive.writestr("b.txt", os.urandom(200_000), zipfile.ZIP_DEFLATED)
        archive.writestr("c.txt", b"", zipfile.ZIP_DEFLATED)
        archive.writestr("d/", b"")
    assert check_zip(path, 1_000_000) == ["a.txt", "b.txt", "c.txt", "d/"]
