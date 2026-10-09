"""This module writes small hostile PDFs whose pages draw form XObjects or name fonts.

In form_calls_pdf the text pypdf reads grows with every call of one form; in
dense_form_pdf one compressed form holds many operators; in shared_font_map_pdf many
fonts share one /ToUnicode stream; in one_font_pdf many names share one font with a
long /Differences, /W or /CharProcs; in shared_xobjects_pdf many forms share one
/Resources with a long /XObject dictionary; in chained_pdf one stream lists many
/FlateDecode filters; in object_stream_pdf the page fonts live in object streams
padded to a given size. These are the shapes the PDF readers' form call, character,
content, font, filter, decoded-byte and time caps refuse. Session 03 made it.
"""

import zlib


def form_calls_pdf(calls: int, text_len: int) -> bytes:
    """Return a one-page PDF whose page runs '/X0 Do' calls times.

    The form XObject X0 shows text_len letters A in Helvetica.
    """
    form = b"BT /F1 12 Tf 10 10 Td (" + b"A" * text_len + b") Tj ET"
    content = b"/X0 Do\n" * calls
    objects: list[bytes] = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [4 0 R] /Count 1 >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 5 0 R "
        b"/Resources << /Font << /F1 3 0 R >> /XObject << /X0 6 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(content), content),
        b"<< /Type /XObject /Subtype /Form /BBox [0 0 612 792] /Resources "
        b"<< /Font << /F1 3 0 R >> >> /Length %d >>\nstream\n%s\nendstream"
        % (len(form), form),
    ]
    return _file(objects)


def _file(objects: list[bytes]) -> bytes:
    """Return a PDF holding objects 1, 2, ... in order, with its xref table."""
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for n, obj in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (n, obj)
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\n" % (len(objects) + 1)
    out += b"startxref\n%d\n%%%%EOF\n" % xref
    return bytes(out)


def _flate_form(content: bytes, resources: bytes) -> bytes:
    packed = zlib.compress(content, 9)
    return (
        b"<< /Type /XObject /Subtype /Form /BBox [0 0 612 792] /Resources %s "
        b"/Filter /FlateDecode /Length %d >>\nstream\n%s\nendstream"
        % (resources, len(packed), packed)
    )


def dense_form_pdf(ops: int, nested: bool = False) -> bytes:
    """Return a one-page PDF whose page runs '/X0 Do' once.

    Form X0 holds ops moveto operators ('0 0 m', 6 bytes each), compressed. With
    nested, X0 only draws form X1, which holds them and lists X0 again (a cycle).
    """
    dense = b"0 0 m\n" * ops
    content = b"/X0 Do\n"
    if nested:
        x0 = _flate_form(b"/X1 Do", b"<< /XObject << /X1 6 0 R >> >>")
        x1 = _flate_form(dense, b"<< /XObject << /X0 5 0 R >> >>")
    else:
        x0, x1 = _flate_form(dense, b"<< >>"), _flate_form(b"", b"<< >>")
    objects: list[bytes] = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources << /XObject << /X0 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(content), content),
        x0,
        x1,
    ]
    return _file(objects)


def shared_font_map_pdf(fonts: int, cmap: bytes, in_form: bool = False) -> bytes:
    """Return a one-page PDF naming fonts F0 ... F(fonts-1), all with one /ToUnicode.

    Every font is its own Helvetica dictionary pointing at the same compressed
    /ToUnicode stream holding cmap. With in_form, the page lists no fonts itself and
    draws form X0, which lists them all.
    """
    names = b" ".join(b"/F%d %d 0 R" % (n, 7 + n) for n in range(fonts))
    content = b"/X0 Do\n" if in_form else b"BT /F0 12 Tf 10 10 Td (A) Tj ET\n"
    page_res = b"<< /XObject << /X0 5 0 R >> >>" if in_form else b"<< /Font << %s >> >>"
    form_res = b"<< /Font << %s >> >>" % names if in_form else b"<< >>"
    form = b"BT /F0 12 Tf 10 10 Td (A) Tj ET" if in_form else b""
    packed = zlib.compress(cmap, 9)
    objects: list[bytes] = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources " + (page_res if in_form else page_res % names) + b" >>",
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(content), content),
        _flate_form(form, form_res),
        b"<< /Filter /FlateDecode /Length %d >>\nstream\n%s\nendstream"
        % (len(packed), packed),
    ]
    objects += [
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /ToUnicode 6 0 R >>"
    ] * fonts
    return _file(objects)


def char_map(entries: int) -> bytes:
    """Return a /ToUnicode CMap of entries bfchar lines, about 16 bytes each."""
    lines = b"".join(
        b"<%04X> <%04X>\n" % (n % 65536, 65 + n % 26) for n in range(entries)
    )
    return (
        b"begincmap\n1 begincodespacerange\n<0000> <FFFF>\nendcodespacerange\n"
        b"%d beginbfchar\n%sendbfchar\nendcmap\n" % (entries, lines)
    )


def one_font_pdf(names: int, font: bytes, part: bytes, pages: int = 1) -> bytes:
    """Return a PDF of pages pages, each naming one font object names times.

    Object 4 is the font dictionary font and object 5 is part, which font can point at
    as 5 0 R (an /Encoding, a descendant font or a /CharProcs dictionary). Every page
    shares one content stream, empty when pages is more than 1.
    """
    named = b" ".join(b"/F%d 4 0 R" % n for n in range(names))
    content = b"BT /F0 12 Tf 10 10 Td (A) Tj ET\n" if pages == 1 else b""
    kids = b" ".join(b"%d 0 R" % (6 + n) for n in range(pages))
    objects: list[bytes] = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [%s] /Count %d >>" % (kids, pages),
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(content), content),
        font,
        part,
    ]
    objects += [
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 3 0 R "
        b"/Resources << /Font << %s >> >> >>" % named
    ] * pages
    return _file(objects)


def shared_xobjects_pdf(junk: int, forms: int) -> bytes:
    """Return a one-page PDF whose resources list junk names and forms empty forms.

    The page and every form share one /Resources dictionary (object 5). Its /XObject
    dictionary names one image object junk times, then forms forms, and each form
    lists that same /Resources again, so a reader that walks the dictionary once per
    form walks it forms + 1 times.
    """
    names = b" ".join(b"/J%d 6 0 R" % n for n in range(junk))
    names += b"".join(b" /X%d %d 0 R" % (n, 7 + n) for n in range(forms))
    objects: list[bytes] = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources 5 0 R >>",
        b"<< /Length 0 >>\nstream\n\nendstream",
        b"<< /XObject << %s >> >>" % names,
        b"<< /Type /XObject /Subtype /Image /Width 1 /Height 1 /ColorSpace "
        b"/DeviceGray /BitsPerComponent 8 /Length 1 >>\nstream\n\x00\nendstream",
    ]
    objects += [
        b"<< /Type /XObject /Subtype /Form /BBox [0 0 1 1] /Resources 5 0 R "
        b"/Length 0 >>\nstream\n\nendstream"
    ] * forms
    return _file(objects)


def _stream(data: bytes, stages: int, head: bytes = b"", ref: int = 0) -> bytes:
    """Return a stream object holding data compressed stages times, one filter each.

    With ref, /Filter points at object ref, which must hold the filter array.
    """
    for _ in range(stages):
        data = zlib.compress(data)
    chain = b"/Filter [%s ] " % (b" /FlateDecode" * stages) if stages else b""
    chain = b"/Filter %d 0 R " % ref if stages and ref else chain
    return b"<< %s%s/Length %d >>\nstream\n%s\nendstream" % (
        head,
        chain,
        len(data),
        data,
    )


FORM_HEAD = b"/Type /XObject /Subtype /Form /BBox [0 0 1 1] "


def chained_pdf(stages: int, where: str, by_ref: bool = False) -> bytes:
    """Return a one-page PDF whose where stream lists stages /FlateDecode filters.

    where is 'contents' (the page content), 'form' (form X0, which the page draws),
    'font' (the /ToUnicode of font F0, which the page shows A in) or 'xref' (the
    cross-reference stream). Every other stream is stored without a filter. With
    by_ref (not for 'xref') the chain's /Filter is a reference to object 8, an array.
    """
    on = {name: stages if name == where else 0 for name in ("contents", "form", "font")}
    ref = 8 if by_ref else 0
    text = b"BT /F0 12 Tf 10 10 Td (A) Tj ET\n/X0 Do\n"
    objects: list[bytes] = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources << /Font << /F0 5 0 R >> /XObject << /X0 6 0 R >> >> >>",
        _stream(text, on["contents"], ref=ref),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /ToUnicode 7 0 R >>",
        _stream(b"", on["form"], FORM_HEAD, ref),
        _stream(char_map(1), on["font"], ref=ref),
    ]
    if by_ref:
        objects.append(b"[%s ]" % (b" /FlateDecode" * stages))
    if where != "xref":
        return _file(objects)
    out, offsets = bytearray(b"%PDF-1.5\n"), []
    for n, obj in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (n, obj)
    offsets.append(len(out))  # the cross-reference stream is the last object
    rows = b"\x00\x00\x00\x00\x00\xff\xff"
    rows += b"".join(b"\x01" + o.to_bytes(4, "big") + b"\x00\x00" for o in offsets)
    size = len(offsets) + 1
    head = b"/Type /XRef /Size %d /W [1 4 2] /Root 1 0 R " % size
    out += b"%d 0 obj\n%s\nendobj\n" % (size - 1, _stream(rows, stages, head))
    out += b"startxref\n%d\n%%%%EOF\n" % offsets[-1]
    return bytes(out)


def _xref_stream_file(objects: dict[int, bytes], packed: dict[int, int]) -> bytes:
    """Return a PDF holding objects by number and a cross-reference stream.

    packed maps an object number to the object stream that holds it.
    """
    out, offsets = bytearray(b"%PDF-1.5\n"), {}
    for num in sorted(objects):
        offsets[num] = len(out)
        out += b"%d 0 obj\n%s\nendobj\n" % (num, objects[num])
    size = max([*objects, *packed]) + 2
    offsets[size - 1] = len(out)  # the cross-reference stream is the last object
    rows = bytearray()
    for i in range(size):
        kind, where = (1, offsets[i]) if i in offsets else (2, packed.get(i, 0))
        kind = 0 if where == 0 else kind  # a free entry
        rows += bytes([kind]) + where.to_bytes(4, "big") + b"\x00\x00"
    head = b"/Type /XRef /Size %d /W [1 4 2] /Root 1 0 R " % size
    out += b"%d 0 obj\n%s\nendobj\n" % (size - 1, _stream(bytes(rows), 0, head))
    out += b"startxref\n%d\n%%%%EOF\n" % offsets[size - 1]
    return bytes(out)


def object_stream_pdf(streams: int, pad: int) -> bytes:
    """Return a one-page PDF naming streams Helvetica fonts, each in its own object
    stream (/Type /ObjStm, /FlateDecode) that inflates to pad bytes of 'x' padding."""
    fonts = b" ".join(b"/F%d %d 0 R" % (k, 100 + k) for k in range(streams))
    content = b"BT /F0 12 Tf 72 700 Td (ALACHUA) Tj ET"
    objects = {
        1: b"<< /Type /Catalog /Pages 2 0 R >>",
        2: b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        3: b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources << /Font << %s >> >> >>" % fonts,
        4: _stream(content, 0),
    }
    font = b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"
    for k in range(streams):
        head = b"%d 0 " % (100 + k)
        raw = head + font + b"x" * (pad - len(head) - len(font))
        meta = b"/Type /ObjStm /N 1 /First %d " % len(head)
        objects[100 + streams + k] = _stream(raw, 1, meta)
    packed = {100 + k: 100 + streams + k for k in range(streams)}
    return _xref_stream_file(objects, packed)
