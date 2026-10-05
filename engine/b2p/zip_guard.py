"""This module checks a downloaded zip before any layer unpacks it (a zip bomb guard).

check_zip refuses too many members, unsafe member names, compression other than stored
or deflate, and a member that unpacks to more or fewer bytes than it declares, reading
it a piece at a time. refuse_dtd refuses an xlsx whose XML parts declare a DTD before
openpyxl reads it. Session 02 made check_zip; Session 03 moved it here and added the
size and member count checks and refuse_dtd.
"""

import copy
import xml.parsers.expat
import zipfile
import zlib
from pathlib import Path, PurePosixPath, PureWindowsPath

from b2p.transport import DownloadError

_PIECE = 1 << 16
_SAFE_METHODS = frozenset({zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED})
# Chosen caps on the member list, checked before zipfile builds it. The largest real
# archive, measured 2026-10-05 from its end record (HUD FY27_FMRs.xlsx), has 26 members
# and a 1,718 byte central directory; TIGER, BEBR and RTS GTFS archives have fewer.
MAX_MEMBERS = 10_000
MAX_CENTRAL_BYTES = 1 << 20


def _check_end_record(name: str, path: Path) -> None:
    """Refuse a zip whose end record declares too many members or directory bytes.

    zipfile reads the whole central directory when it opens a zip, so a directory of
    many tiny (or overlapping) entries is refused here first. zipfile._EndRecData is
    the standard library's own end record reader; it also reads the ZIP64 record.
    """
    with path.open("rb") as handle:
        end = zipfile._EndRecData(handle)  # type: ignore[attr-defined]
    if end is None:
        raise zipfile.BadZipFile("no end of central directory record")
    entries, size = end[zipfile._ECD_ENTRIES_TOTAL], end[zipfile._ECD_SIZE]  # type: ignore[attr-defined]
    if size > MAX_CENTRAL_BYTES:
        raise DownloadError(
            f"{name} has a {size:,} byte central directory, over the "
            f"{MAX_CENTRAL_BYTES:,} limit"
        )
    if entries > MAX_MEMBERS:
        raise DownloadError(f"{name} has more than {MAX_MEMBERS:,} members")


def _deflate_room(size: int) -> int:
    """Return the most compressed bytes a deflate stream of size bytes may take.

    Deflate adds at most 5 bytes per 65,535 stored bytes, so this chosen margin (one
    byte per thousand plus 1,024) is never too small for a real stream.
    """
    return size + size // 1000 + 1024


def _check_header(name: str, member: zipfile.ZipInfo) -> None:
    """Refuse a member whose method, encryption or sizes cannot be read safely."""
    if member.compress_type not in _SAFE_METHODS:
        raise DownloadError(
            f"{name} member {member.filename!r} uses compression method "
            f"{member.compress_type}; only stored (0) and deflate (8) are read"
        )
    if member.flag_bits & 0x1:
        raise DownloadError(f"{name} member {member.filename!r} is encrypted")
    stored = member.compress_type == zipfile.ZIP_STORED
    if stored and member.compress_size != member.file_size:
        raise DownloadError(
            f"{name} member {member.filename!r} is stored but holds "
            f"{member.compress_size:,} bytes, not the {member.file_size:,} it declares"
        )
    if member.compress_size > _deflate_room(member.file_size):
        raise DownloadError(
            f"{name} member {member.filename!r} has {member.compress_size:,} packed "
            f"bytes, too many for the {member.file_size:,} it declares"
        )


def _check_deflate(
    name: str, archive: zipfile.ZipFile, member: zipfile.ZipInfo
) -> None:
    """Inflate the raw stream a piece at a time and require exactly the declared size.

    The raw bytes are read as a stored copy of the member with no CRC check, so no
    library call ever inflates more than one piece at once.
    """
    raw = copy.copy(member)
    raw.compress_type, raw.file_size = zipfile.ZIP_STORED, member.compress_size
    raw.CRC = None  # type: ignore[assignment]  # the raw stream has no CRC of its own
    inflate, made = zlib.decompressobj(-zlib.MAX_WBITS), 0
    with archive.open(raw) as stream:
        while piece := stream.read(_PIECE):
            while piece:
                made += len(inflate.decompress(piece, _PIECE))
                piece = inflate.unconsumed_tail
                if made > member.file_size:
                    raise DownloadError(
                        f"{name} member {member.filename!r} unpacks past the "
                        f"{member.file_size:,} bytes it declares"
                    )
    made += len(inflate.flush())
    if not inflate.eof or made != member.file_size:
        raise DownloadError(
            f"{name} member {member.filename!r} unpacks to {made:,} bytes, not the "
            f"{member.file_size:,} it declares"
        )


def _check_names(name: str, members: list[zipfile.ZipInfo], max_unzipped: int) -> None:
    """Refuse a member name that could leave the folder, or too many bytes in all."""
    for member in members:
        rel = PurePosixPath(member.filename.replace("\\", "/"))
        if (
            rel.is_absolute()
            or ".." in rel.parts
            or PureWindowsPath(member.filename).drive
        ):
            raise DownloadError(f"{name} has an unsafe member name {member.filename!r}")
    total = sum(m.file_size for m in members)
    if total > max_unzipped:
        raise DownloadError(
            f"{name} unpacks to {total:,} bytes, over the {max_unzipped:,} limit"
        )


def check_zip(path: Path, max_unzipped: int) -> list[str]:
    """Return the member names of a zip; raise DownloadError when it is not a safe zip.

    It is refused when unreadable, when it has more than MAX_MEMBERS members or a
    central directory over MAX_CENTRAL_BYTES, when a member name is absolute or has a
    drive or .., when the members would unpack to more than max_unzipped bytes, or
    when a member is not stored or deflate or does not unpack to its declared size.
    """
    try:
        _check_end_record(path.name, path)
        with zipfile.ZipFile(path) as archive:
            members = archive.infolist()
            if len(members) > MAX_MEMBERS:
                raise DownloadError(
                    f"{path.name} has more than {MAX_MEMBERS:,} members"
                )
            _check_names(path.name, members, max_unzipped)
            for member in members:
                _check_header(path.name, member)
            for member in members:
                if member.compress_type == zipfile.ZIP_DEFLATED:
                    _check_deflate(path.name, archive, member)
    except (zipfile.BadZipFile, zlib.error, OSError, EOFError) as exc:
        raise DownloadError(f"{path.name} is not a readable zip: {exc}") from exc
    return [m.filename for m in members]


class _HasDtd(Exception):
    """Raised inside the expat handlers when a part declares a DTD or an entity."""


def _stop(*_args: object) -> None:
    raise _HasDtd


def refuse_dtd(path: Path) -> None:
    """Raise ValueError when a member of a zip declares a DTD (before openpyxl reads).

    openpyxl parses workbook XML with the standard library, which expands internal
    entities, so a tiny part could grow to gigabytes in memory. Real Office Open XML
    parts never carry a DTD. Each member is fed to expat a piece at a time (expat reads
    the part's own encoding, so a UTF-16 part is checked too) and refused at the first
    DOCTYPE or entity declaration. A member expat cannot parse is left alone: openpyxl
    uses the same parser, so it would stop at the same place before any DTD.
    """
    try:
        with zipfile.ZipFile(path) as archive:
            for member in archive.infolist():
                _scan(path.name, archive, member)
    except (zipfile.BadZipFile, zlib.error, OSError, EOFError) as exc:
        raise ValueError(f"{path.name} is not a readable zip: {exc}") from exc


def _scan(name: str, archive: zipfile.ZipFile, member: zipfile.ZipInfo) -> None:
    """Feed one member to expat; raise ValueError at a DOCTYPE or entity declaration."""
    parser = xml.parsers.expat.ParserCreate()
    parser.StartDoctypeDeclHandler = _stop
    parser.EntityDeclHandler = _stop
    try:
        with archive.open(member) as stream:
            while piece := stream.read(_PIECE):
                parser.Parse(piece, False)
            parser.Parse(b"", True)
    except _HasDtd:
        raise ValueError(
            f"{name} member {member.filename!r} declares a DTD or an entity, which "
            "no real workbook part does; the old data is kept"
        ) from None
    except xml.parsers.expat.ExpatError:
        return
