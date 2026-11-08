"""This helper reads one worksheet of an xlsx workbook for the bebr-projections and
millage-dor fetches (the HUD rents fetch that also used it was retired in V12),
within row, column and element caps.
check_cells first counts every element with expat, because openpyxl expands DTD
entities, parses whole rows before a column cap cuts them and keeps what it reads.
Session 03 made it (check_cells moved here from zip_guard.py).
"""

import posixpath
import re
import xml.parsers.expat
import zipfile
import zlib
from pathlib import Path
from typing import Any

import openpyxl  # type: ignore[import-untyped]

_PIECE = 1 << 16


class _HasDtd(Exception):
    """A part declares a DTD or an entity (raised inside the expat handlers)."""


class _Refused(Exception):
    """A part passes a cap or is not UTF-8 (raised inside the expat handlers)."""


def _stop(*_args: object) -> None:
    raise _HasDtd


# Chosen caps. Counted 2026-10-05 over the real HUD, BEBR and DOR workbooks: at most 15
# elements in a cell or shared string (DOR county file) and 96,122 other elements (HUD
# Small Area rent workbook, FY2027). A review measured 1.69 GB for 3,900,000 <xf/>
# (2026-10-05).
MAX_ITEM_ELEMENTS = 100
MAX_OTHER_ELEMENTS = 200_000
# Chosen attribute caps. Counted 2026-10-09 over the real HUD, BEBR and DOR workbooks:
# at most 9 in a cell or shared string (DOR county file) and 156,410 on all other
# elements (HUD Small Area rent workbook). A review measured 1.02 GB for 4,190,000 in
# styles tags.
MAX_ITEM_ATTRIBUTES = 100
MAX_OTHER_ATTRIBUTES = 400_000
# Chosen cap on the bytes between two '<', which bounds one element's attributes (a
# review measured 1.2 GB for 4,250,000 on one row). Real parts hold at most 642
# (2026-10-09); Excel's 32,767 character cell ("Excel specifications and limits",
# support.microsoft.com, read 2026-10-09) is at most 196,602 bytes escaped as &quot;.
MAX_RUN_BYTES = 262_144
# The run count holds only for UTF-8 (in UTF-16, U+013C is 3C 01), and real parts
# declare UTF-8 (2026-10-09). These first two bytes make expat read UTF-16: a byte order
# mark, or '<' or white space as one UTF-16 character (expat xmltok.c, initScan).
_UTF16_STARTS = {b"\xfe\xff", b"\xff\xfe"} | {
    pair for c in b"< \t\r\n" for pair in (bytes([c, 0]), bytes([0, c]))
}


def _no_cdata() -> None:
    # The run cap does not bound CDATA; real parts hold none (checked 2026-10-09).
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
    """Refuse an override or relationship that gives a streamed part another type, so
    openpyxl would read it whole. Each spelling openpyxl resolves is tried: as given,
    without its first '/', and joined to the folder above the .rels file's folder."""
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

    openpyxl streams only xl/worksheets/*.xml and xl/sharedStrings.xml, so cells and
    shared strings count only there; elsewhere the same names are other elements. Open
    rows are kept on a stack (a nested row) and names are compared without a prefix.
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
    an entity, is not UTF-8, holds CDATA, or passes a cap: max_row_cells cells in a row,
    max_cells cells and shared strings in all, the MAX_ constants above.

    Each member is fed to expat a piece at a time; one expat cannot parse is left alone,
    as openpyxl would stop there too. Callers run check_zip first (it caps the bytes).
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


def _blank(row: tuple[Any, ...]) -> bool:
    return all(v in (None, "") for v in row)


def read_rows(
    path: Path, sheet: str, max_rows: int, max_cols: int, max_cells: int | None = None
) -> list[tuple[Any, ...]]:
    """Return the first max_rows rows of a sheet, each max_cols cells wide.

    The caller runs check_zip first; check_cells runs here with max_cols cells a row and
    max_cells (default max_rows * max_cols) in all. A sheet is refused when it states
    more than max_cols columns, holds a non-blank row below max_rows or more than twice
    max_rows rows (real HUD and BEBR sheets hold no blank rows, 2026-10-05), is missing
    or cannot be read; blank rows between the two limits are ignored.
    """
    check_cells(path, max_cols, max_rows * max_cols if max_cells is None else max_cells)
    names: list[str] = []
    rows: list[tuple[Any, ...]] | None = None
    problem = ""
    try:
        book = openpyxl.load_workbook(path, read_only=True, data_only=True)
        try:
            names = list(book.sheetnames)
            if sheet in names:
                ws = book[sheet]
                stated = ws.max_column  # from the sheet's <dimension>; None if absent
                if stated is not None and stated > max_cols:
                    problem = (
                        f"states {stated} columns, more than the cap of {max_cols}"
                    )
                else:
                    ws.reset_dimensions()  # read every row, not only the stated ones
                    rows = []
                    cells = ws.iter_rows(max_col=max_cols, values_only=True)
                    for n, row in enumerate(cells):
                        if n < max_rows:
                            rows.append(tuple(row))
                        elif not _blank(row):
                            problem = f"has more than {max_rows} rows of data"
                            break
                        elif n >= 2 * max_rows:
                            problem = f"has more than {2 * max_rows} rows, blank or not"
                            break
        finally:
            book.close()
    except Exception as exc:  # openpyxl raises many types for broken XML
        raise ValueError(
            f"{path.name} could not be read as an Excel workbook "
            f"({type(exc).__name__}: {exc}); the old data is kept"
        ) from exc
    if problem:
        raise ValueError(f"{path.name} sheet {sheet!r} {problem}; the old data is kept")
    if rows is None:
        raise ValueError(f"{path.name} has no sheet {sheet!r} (sheets: {names})")
    return rows
