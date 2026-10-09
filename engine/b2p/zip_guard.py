"""This module checks a downloaded zip before any layer unpacks it (a zip bomb guard).

check_zip refuses too many members, unsafe member names, compression other than stored
or deflate, and a member that unpacks to more or fewer bytes than it declares, reading
it a piece at a time. check_cells refuses an xlsx whose XML parts declare a DTD, are not
UTF-8 or pass caps on the cells, shared strings, other elements and attributes openpyxl
would parse. Session 02 made check_zip; Session 03 moved it here and added the size and
member count checks and check_cells.
"""

import copy
import posixpath
import re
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
    """Refuse a zip whose end record declares too many members or directory bytes,
    before zipfile reads the whole central directory (zipfile._EndRecData is the
    standard library's own end record reader; it also reads the ZIP64 record)."""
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
    """Return the most compressed bytes a deflate stream of size bytes may take: deflate
    adds at most 5 bytes per 65,535, so this chosen margin is never too small."""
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


class _Refused(Exception):
    """Raised inside the expat handlers when an element cap or the UTF-8 rule fails."""


def _stop(*_args: object) -> None:
    raise _HasDtd


# Chosen caps, not publisher figures. Counted 2026-10-05 over the real HUD, BEBR and DOR
# workbooks (2025 TACD ones included): a cell or shared string holds at most 15
# elements (DOR county file), and the other elements (rows and shared string runs
# included) number at most 96,122 (HUD FY27_safmrs.xlsx; 'Orange County City' 58,540).
# openpyxl keeps such elements in memory: a review measured 1.69 GB for 3,900,000 <xf/>;
# 199,000 <xf/> read in 1.5 s and 191 MB (2026-10-05).
MAX_ITEM_ELEMENTS = 100
MAX_OTHER_ELEMENTS = 200_000
# Chosen caps on attributes, which expat puts in one dict per element and openpyxl keeps
# for parts it reads whole (styles, workbook, content types). Counted 2026-10-09 over
# the real HUD FY27_FMRs and FY27_safmrs, BEBR projections_2026 and households_2025, DOR
# millage_taxes_levied and the seven 2025 DOR TACD workbooks: a cell or shared string
# holds at most 9 (DOR county file), and all other elements of one workbook at most
# 156,410 (FY27_safmrs). A review measured 1.02 GB for 4,190,000 in small styles tags.
MAX_ITEM_ATTRIBUTES = 100
MAX_OTHER_ATTRIBUTES = 400_000
# Chosen cap on the bytes between two '<' (one tag or text): it bounds the attributes
# expat puts in one dict (a review measured 1.2 GB for 4,250,000 on one row). Real HUD,
# BEBR and DOR county parts hold at most 642 such bytes (measured 2026-10-09); Excel's
# 32,767 character cell ("Excel specifications and limits", support.microsoft.com, read
# 2026-10-09) is at most 196,602 bytes even if every character is escaped as &quot;.
MAX_RUN_BYTES = 262_144
# In UTF-16 the byte 3C also sits inside other characters (U+013C is 3C 01), so the run
# count above holds only for UTF-8, and parts in any other encoding are refused. Real
# HUD, BEBR and DOR parts declare UTF-8 (read 2026-10-09). These are the first two bytes
# with which expat reads a part as UTF-16 and it can still be XML: a byte order mark,
# or '<' or white space as one UTF-16 character (expat xmltok.c, initScan).
_UTF16_STARTS = {b"\xfe\xff", b"\xff\xfe"} | {
    pair for c in b"< \t\r\n" for pair in (bytes([c, 0]), bytes([0, c]))
}


def _no_cdata() -> None:
    # expat hands each line of CDATA to Python as its own piece, so the run cap does
    # not bound it; real HUD, BEBR and DOR parts hold none (checked 2026-10-09).
    raise _Refused("a CDATA section, which no real workbook part holds")


def _utf8_only(_version: str, encoding: str | None, _standalone: int) -> None:
    if encoding is not None and encoding.lower() != "utf-8":
        raise _Refused(f"text declared as {encoding}; only UTF-8 parts are read")


_SHEETS = re.compile(r"xl/worksheets/[^/]+\.xml")


# The type endings that keep a streamed part streamed (openpyxl reads a relationship
# whose type holds 'chartsheet' whole, openpyxl.reader.excel.read_worksheets).
_TYPES = {
    "sheet": ("/worksheet", ".worksheet+xml"),
    "strings": ("/sharedStrings", ".sharedStrings+xml"),
}


def _streamed(name: str) -> str:
    """Return 'sheet' or 'strings' for the parts openpyxl streams, else ''."""
    if _SHEETS.fullmatch(name):
        return "sheet"
    return "strings" if name == "xl/sharedStrings.xml" else ""


def _check_route(member: str, local: str, attrs: dict[str, str]) -> None:
    """Refuse a content type override or relationship that names a streamed part with
    another type, which openpyxl would read whole (as the workbook part, a chartsheet
    or an external link). Every spelling openpyxl resolves is tried: the raw target,
    without its first '/', and joined to the folder above the .rels file's folder
    (openpyxl.packaging.relationship.get_dependents)."""
    over = local == "Override"
    kind = attrs.get("ContentType" if over else "Type", "")
    target = attrs.get("PartName" if over else "Target", "")
    folder = posixpath.dirname(posixpath.dirname(member))
    for name in {
        target,
        target[1:],
        posixpath.normpath(posixpath.join(folder, target)),
    }:
        streamed = _streamed(name)
        if streamed and ("chartsheet" in kind or not kind.endswith(_TYPES[streamed])):
            raise _Refused(f"a {kind!r} reference to {name}, a part read as it streams")


class _Cells:
    """Count, as expat reads, the cells of each row, all cells and shared strings, the
    elements and attributes inside each one, and every other element and attribute.

    openpyxl streams only worksheets and the shared string table; it reads other parts
    whole. So a cell counts only inside a row of a part named xl/worksheets/*.xml, and a
    shared string only in xl/sharedStrings.xml; the same names anywhere else count as
    other elements. A content type or relationship that would make openpyxl read one of
    those two parts whole is refused. Open rows are kept on a stack, so a cell after a
    nested row still counts toward the outer row. Names are compared without a prefix.
    """

    def __init__(self, max_row_cells: int, max_cells: int) -> None:
        self.max_row_cells, self.max_cells = max_row_cells, max_cells
        self.total = self.other = self.other_attrs = 0
        self.part("")

    def part(self, name: str) -> None:
        """Start member name: no open row, and not inside a cell or shared string."""
        self.name, self.kind = name, _streamed(name)
        self.rows: list[int] = []
        self.depth = self.inside = 0  # depth in the current cell or <si>; its elements
        self.attrs = 0  # attributes in the current cell or <si>
        self.string = False

    def start(self, name: str, attrs: dict[str, str]) -> None:
        if self.depth:
            self.depth += 1
            self.inside += 1
            if self.inside > MAX_ITEM_ELEMENTS:
                raise _Refused(
                    f"a cell or shared string of more than {MAX_ITEM_ELEMENTS} elements"
                )
            self._item_attrs(len(attrs))
            if self.string:  # openpyxl keeps every shared string's runs
                self._other(0)
            return
        local = name.rpartition(":")[2]
        if local == "c" and self.rows and self.kind == "sheet":
            self.rows[-1] += 1
            if self.rows[-1] > self.max_row_cells:
                raise _Refused(f"a row of more than {self.max_row_cells:,} cells")
            self._item(string=False, attrs=len(attrs))
        elif local == "si" and self.kind == "strings":
            self._item(string=True, attrs=len(attrs))
        else:
            if local == "row" and self.kind == "sheet":
                self.rows.append(0)
            elif local in ("Override", "Relationship"):
                _check_route(self.name, local, attrs)
            self._other(len(attrs))

    def end(self, name: str) -> None:
        if self.depth:
            self.depth -= 1
        elif name.rpartition(":")[2] == "row" and self.rows and self.kind == "sheet":
            self.rows.pop()

    def _item(self, string: bool, attrs: int) -> None:
        self.depth, self.inside, self.string, self.attrs = 1, 0, string, 0
        self._item_attrs(attrs)
        self.total += 1
        if self.total > self.max_cells:
            raise _Refused(
                f"more than {self.max_cells:,} cells and shared strings in all"
            )

    def _item_attrs(self, attrs: int) -> None:
        self.attrs += attrs
        if self.attrs > MAX_ITEM_ATTRIBUTES:
            raise _Refused(
                f"a cell or shared string of more than {MAX_ITEM_ATTRIBUTES} attributes"
            )

    def _other(self, attrs: int) -> None:
        self.other += 1
        self.other_attrs += attrs
        if self.other > MAX_OTHER_ELEMENTS:
            raise _Refused(
                f"more than {MAX_OTHER_ELEMENTS:,} elements outside cells and shared "
                "strings in all"
            )
        if self.other_attrs > MAX_OTHER_ATTRIBUTES:
            raise _Refused(
                f"more than {MAX_OTHER_ATTRIBUTES:,} attributes outside cells and "
                "shared strings in all"
            )


def check_cells(path: Path, max_row_cells: int, max_cells: int) -> None:
    """Raise ValueError, before openpyxl reads an xlsx, when a member declares a DTD or
    an entity, is not UTF-8, holds CDATA, or passes a count cap.

    openpyxl parses with the standard library, which expands internal entities, and it
    parses every cell of a row before a column cap cuts it, loads the whole shared
    string table and style list, and keeps elements it does not use, so a few KB of zip
    can cost gigabytes (reviews, 2026-10-05). Each member is fed to expat a piece at a
    time. The caps: max_row_cells cells in a row, max_cells cells and shared strings in
    all, MAX_ITEM_ELEMENTS elements or MAX_ITEM_ATTRIBUTES attributes in one of them,
    MAX_OTHER_ELEMENTS other elements and MAX_OTHER_ATTRIBUTES other attributes, and
    MAX_RUN_BYTES bytes between two '<'. A member expat cannot parse is left alone, as
    openpyxl would stop at the same place. check_zip must have passed the file first
    (it caps the unpacked bytes); every caller in this repository runs it first.
    """
    cells = _Cells(max_row_cells, max_cells)
    try:
        with zipfile.ZipFile(path) as archive:
            for member in archive.infolist():
                _scan(path.name, archive, member, cells)
    except (zipfile.BadZipFile, zlib.error, OSError, EOFError) as exc:
        raise ValueError(f"{path.name} is not a readable zip: {exc}") from exc


def _scan(
    name: str, archive: zipfile.ZipFile, member: zipfile.ZipInfo, cells: _Cells
) -> None:
    """Feed one member to expat; raise ValueError at a DOCTYPE or entity declaration,
    or when cells passes a cap."""
    parser = xml.parsers.expat.ParserCreate()
    parser.StartDoctypeDeclHandler = _stop
    parser.EntityDeclHandler = _stop
    parser.XmlDeclHandler = _utf8_only
    parser.StartCdataSectionHandler = _no_cdata
    cells.part(member.filename)
    parser.StartElementHandler = cells.start
    parser.EndElementHandler = cells.end
    run = 0  # bytes since the last '<'; a piece (64 KiB) is shorter than the cap,
    try:  # so only a run that crosses pieces can pass it
        with archive.open(member) as stream:
            if (piece := stream.read(_PIECE))[:2] in _UTF16_STARTS:
                raise _Refused("UTF-16 text; only UTF-8 parts are read")
            while piece:
                parser.Parse(piece, False)
                first = piece.find(b"<")
                ended = run + (len(piece) if first < 0 else first)
                run = ended if first < 0 else len(piece) - piece.rfind(b"<") - 1
                if max(ended, run) > MAX_RUN_BYTES:
                    raise _Refused(f"more than {MAX_RUN_BYTES:,} bytes between two '<'")
                piece = stream.read(_PIECE)
            parser.Parse(b"", True)
    except _HasDtd:
        raise ValueError(
            f"{name} member {member.filename!r} declares a DTD or an entity, which "
            "no real workbook part does; the old data is kept"
        ) from None
    except _Refused as exc:
        raise ValueError(
            f"{name} member {member.filename!r} holds {exc}; the old data is kept"
        ) from None
    except xml.parsers.expat.ExpatError:
        return
