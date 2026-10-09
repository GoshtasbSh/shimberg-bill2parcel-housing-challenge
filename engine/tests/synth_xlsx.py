"""This module edits the sheet XML of a synthetic xlsx workbook for the reader tests.

It can state a different sheet size, put a cell far to the right of every row or add a
row far below the data, the shapes that make openpyxl pad rows, or pad it so it unpacks
larger than a cap, or add many cells, shared strings, other elements or a DTD, or
re-encode it.
Session 03 made it.
"""

import io
import re
import zipfile
from collections.abc import Callable

_DIMENSION = re.compile(rb"<dimension [^>]*/>")


def _edit(
    xlsx: bytes, change: Callable[[bytes], bytes], prefix: str = "xl/worksheets/sheet"
) -> bytes:
    """Return the workbook with change applied to every part whose name starts with
    prefix (by default every worksheet XML part)."""
    source = zipfile.ZipFile(io.BytesIO(xlsx))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as target:
        for item in source.infolist():
            body = source.read(item)
            if item.filename.startswith(prefix):
                body = change(body)
            target.writestr(item, body)
    return out.getvalue()


def with_dimension(xlsx: bytes, ref: str | None) -> bytes:
    """State the sheet size as ref (for example A1:XFD10), or drop it when None.

    A write-only openpyxl workbook states no size, so the element is then added where
    the sheet schema puts it: after sheetPr, or first inside the worksheet element.
    """
    new = b"" if ref is None else b'<dimension ref="%s"/>' % ref.encode()

    def change(body: bytes) -> bytes:
        body = _DIMENSION.sub(b"", body, count=1)
        if b"</sheetPr>" in body:
            return body.replace(b"</sheetPr>", b"</sheetPr>" + new, 1)
        return re.sub(rb"(<worksheet[^>]*>)", lambda m: m[1] + new, body, count=1)

    return _edit(xlsx, change)


def with_far_cells(xlsx: bytes) -> bytes:
    """Drop the stated size and end every row with a number in the last column, XFD."""

    def change(body: bytes) -> bytes:
        body = _DIMENSION.sub(b"", body, count=1)
        return re.sub(
            rb'(<row r="(\d+)"[^>]*>.*?)</row>',
            lambda m: m[1] + b'<c r="XFD%s"><v>7</v></c></row>' % m[2],
            body,
            flags=re.S,
        )

    return _edit(xlsx, change)


def with_row_below(xlsx: bytes, row_no: int, text: str = "late") -> bytes:
    """Add one row holding text in column A at row_no, below the data."""
    cell = b'<row r="%d"><c r="A%d" t="inlineStr"><is><t>%s</t></is></c></row>' % (
        row_no,
        row_no,
        text.encode(),
    )
    return _edit(
        xlsx, lambda body: body.replace(b"</sheetData>", cell + b"</sheetData>")
    )


def padded(xlsx: bytes, size: int) -> bytes:
    """Return a workbook with one more member of size zero bytes, so it unpacks larger.

    Zeros compress to almost nothing, so the file stays small and unpacks past a cap.
    """
    buffer = io.BytesIO(xlsx)
    with zipfile.ZipFile(buffer, "a", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("xl/pad.bin", bytes(size))
    return buffer.getvalue()


def with_value(xlsx: bytes, old: str, new: str) -> bytes:
    """Replace the first stored cell value old with new, as written in the sheet XML.

    The new text is kept as written, so <v>1E999</v> reaches openpyxl, which reads it
    as float('inf').
    """
    before, after = b"<v>%s</v>" % old.encode(), b"<v>%s</v>" % new.encode()
    return _edit(xlsx, lambda body: body.replace(before, after, 1))


def with_entity(xlsx: bytes, comment: int = 0, encoding: str = "utf-8") -> bytes:
    """Give every sheet a DTD that declares one internal entity, and use it in a cell.

    comment bytes of an XML comment go before the DTD, so the DTD sits past the start
    of the part; encoding re-encodes the part (for example utf-16) with a matching
    declaration. The entity is tiny: the test only needs the DTD to be present.
    """
    head = b"<!--" + b"x" * comment + b"-->" if comment else b""
    dtd = b'<!DOCTYPE worksheet [<!ENTITY e "boom">]>'
    cell = b'<row r="9"><c r="A9" t="inlineStr"><is><t>&e;</t></is></c></row>'

    def change(body: bytes) -> bytes:
        body = re.sub(rb"^<\?xml[^>]*\?>\s*", b"", body)
        body = body.replace(b"</sheetData>", cell + b"</sheetData>")
        text = (head + dtd + body).decode("utf-8")
        declaration = f'<?xml version="1.0" encoding="{encoding}"?>'
        return (declaration + text).encode(encoding)

    return _edit(xlsx, change)


def encoded(xlsx: bytes, encoding: str) -> bytes:
    """Re-encode every sheet in encoding (such as utf-16), declaring it."""

    def change(body: bytes) -> bytes:
        text = re.sub(rb"^<\?xml[^>]*\?>\s*", b"", body).decode("utf-8")
        return (f'<?xml version="1.0" encoding="{encoding}"?>' + text).encode(encoding)

    return _edit(xlsx, change)


def with_wide_row(xlsx: bytes, cells: int, row_no: int = 50) -> bytes:
    """Add one row of cells empty <c/> elements at row_no, below the data.

    Each empty cell is 4 bytes of XML, so a million of them pack to a few KB.
    """
    row = b'<row r="%d">%s</row>' % (row_no, b"<c/>" * cells)
    return _edit(
        xlsx, lambda body: body.replace(b"</sheetData>", row + b"</sheetData>")
    )


def with_rows(xlsx: bytes, rows: int, cells: int) -> bytes:
    """Add rows rows of cells empty <c/> elements each, below the data (from row 50)."""
    body = b"".join(
        b'<row r="%d">%s</row>' % (50 + n, b"<c/>" * cells) for n in range(rows)
    )
    return _edit(
        xlsx, lambda part: part.replace(b"</sheetData>", body + b"</sheetData>")
    )


def with_member(xlsx: bytes, name: str, body: bytes) -> bytes:
    """Return a workbook with one more member name holding body."""
    buffer = io.BytesIO(xlsx)
    with zipfile.ZipFile(buffer, "a", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(name, body)
    return buffer.getvalue()


def with_strings(xlsx: bytes, count: int) -> bytes:
    """Add a shared string table of count empty <si/> items.

    openpyxl writes no table for these workbooks, so the member is added; the guard
    reads every member, so it need not be listed in the content types.
    """
    ns = b"http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    table = b'<sst xmlns="%s">%s</sst>' % (ns, b"<si/>" * count)
    return with_member(xlsx, "xl/sharedStrings.xml", table)


def with_doctype(xlsx: bytes, doctype: bytes) -> bytes:
    """Put doctype (a DOCTYPE with no entity declaration) at the top of every sheet."""

    def change(body: bytes) -> bytes:
        body = re.sub(rb"^<\?xml[^>]*\?>\s*", b"", body)
        return b'<?xml version="1.0" encoding="utf-8"?>' + doctype + body

    return _edit(xlsx, change)


def with_part(xlsx: bytes, name: str, old: bytes, new: bytes) -> bytes:
    """Replace the first old with new in the existing member name (for example put a
    flood of <xf/> elements into xl/styles.xml)."""
    return _edit(xlsx, lambda body: body.replace(old, new, 1), prefix=name)


def in_sheet_data(xlsx: bytes, body: bytes) -> bytes:
    """Put body directly inside every sheet's sheetData, after its rows."""
    return _edit(
        xlsx, lambda part: part.replace(b"</sheetData>", body + b"</sheetData>")
    )
