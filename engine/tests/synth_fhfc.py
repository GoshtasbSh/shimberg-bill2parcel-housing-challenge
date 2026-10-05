"""This module writes a clearly synthetic copy of the Florida Housing income limits PDF.

Each page carries the header and one county block placed at the x positions of the real
2026 table, so pypdf reads it the same way. Session 03 made it for the
income-limits-fhfc tests; every number is made up except the two Alachua rows checked.
"""

import zlib

# (column x, text) per segment of a line; rows step down 13.6 points as in the PDF.
Line = list[tuple[float, str]]
HEADER: list[Line] = [
    [(14.8, "HUD release:  5/1/2026 2026 Income Limits and Rent Limits")],
    [(14.8, "Effective:  5/1/2026 Florida Housing Finance Corporation")],
    [(14.8, "Implement on/before: 6/14/2026")],
    [(14.6, "County (Metro)"), (153.5, "Category 1 2 3 4 5 6 7 8 9 10 0 1 2 3 4 5")],
]
STANDARD = (20, 25, 28, 30, 33, 35, 40, 45, 50, 60, 70, 80, 90, 100, 110, 120, 140)
HERA = (25, 28, 30, 33, 35, 40, 45, 50, 60, 80)
# Alachua rows as read from the real PDF and S03-sources.md (opened 2026-10-04).
ALACHUA = {
    80: "55,520 63,440 71,360 79,280 85,680 92,000 98,320 104,720 110,992 117,334 "
    "1,388 1,487 1,784 2,062 2,300 2,538",
    120: "83,280 95,160 107,040 118,920 128,520 138,000 147,480 157,080 166,488 "
    "176,002 2,082 2,230 2,676 3,093 3,450 3,807",
}
# The 67 Florida county names as printed in the 2026 PDF (Saint, not St.).
COUNTIES = (
    "Alachua",
    "Baker",
    "Bay",
    "Bradford",
    "Brevard",
    "Broward",
    "Calhoun",
    "Charlotte",
    "Citrus",
    "Clay",
    "Collier",
    "Columbia",
    "DeSoto",
    "Dixie",
    "Duval",
    "Escambia",
    "Flagler",
    "Franklin",
    "Gadsden",
    "Gilchrist",
    "Glades",
    "Gulf",
    "Hamilton",
    "Hardee",
    "Hendry",
    "Hernando",
    "Highlands",
    "Hillsborough",
    "Holmes",
    "Indian River",
    "Jackson",
    "Jefferson",
    "Lafayette",
    "Lake",
    "Lee",
    "Leon",
    "Levy",
    "Liberty",
    "Madison",
    "Manatee",
    "Marion",
    "Martin",
    "Miami-Dade",
    "Monroe",
    "Nassau",
    "Okaloosa",
    "Okeechobee",
    "Orange",
    "Osceola",
    "Palm Beach",
    "Pasco",
    "Pinellas",
    "Polk",
    "Putnam",
    "Saint Johns",
    "Saint Lucie",
    "Santa Rosa",
    "Sarasota",
    "Seminole",
    "Sumter",
    "Suwannee",
    "Taylor",
    "Union",
    "Volusia",
    "Wakulla",
    "Walton",
    "Washington",
)


def numbers(seed: int) -> str:
    """Return 16 made-up figures: ten incomes then six rents, comma grouped."""
    incomes = [f"{1_000 * seed + 900 * i:,}" for i in range(10)]
    rents = [f"{10 * seed + 50 * i:,}" for i in range(6)]
    return " ".join(incomes + rents)


def county_lines(name: str, hera: bool = True, median: str = "99,100") -> list[Line]:
    """Return the lines of one county block, with the real Alachua 80 and 120 rows."""
    lines: list[Line] = []
    for i, pct in enumerate(STANDARD):
        figures = ALACHUA[pct] if name == "Alachua" and pct in ALACHUA else numbers(pct)
        row = f"{pct}% {figures}"
        if i == 0:
            lines.append([(14.6, f"{name} County {row}")])
        elif i == 1:
            lines.append([(25.9, f"(Synthetic {name} HMFA) {row}")])
        elif pct == 80:
            lines.append([(14.6, f"Median: {median} {row}")])
        else:
            lines.append([(160.6, row)])
    notes = ["HERA Special Limits", "per Section 142(d)(2)(E)"]
    for i, pct in enumerate(HERA if hera else ()):
        label = [(48.5, notes[i])] if i < len(notes) else []
        lines.append([*label, (151.9, f"{pct}% - HS {numbers(pct + 1)}")])
    return lines


def rural_lines() -> list[Line]:
    """Return the first page block: USDA rural limits, which belong to no county."""
    lines: list[Line] = [
        [(14.6, f"USDA-Eligible Rural Addresses 20% - R {numbers(3)}")]
    ]
    lines += [[(160.6, f"{pct}% - R {numbers(pct)}")] for pct in (25, 30, 80)]
    return lines


def _escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _stream(lines: list[Line]) -> bytes:
    """Return a page content stream drawing each line at its column x positions."""
    ops = []
    for row, line in enumerate(HEADER + lines):
        y = 572.3 - 13.6 * row
        for x, text in line:
            ops.append(f"BT /F1 6 Tf 1 0 0 1 {x} {y:.1f} Tm ({_escape(text)}) Tj ET")
    return "\n".join(ops).encode("latin-1")


def pdf_bytes(pages: list[list[Line]]) -> bytes:
    """Return a valid PDF with one landscape page per block, in Helvetica."""
    count = len(pages)
    kids = " ".join(f"{4 + 2 * i} 0 R" for i in range(count))
    objects: list[bytes] = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [{kids}] /Count {count} >>".encode(),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    for i, lines in enumerate(pages):
        body = _stream(lines)
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 792 612] /Contents "
            f"{5 + 2 * i} 0 R /Resources << /Font << /F1 3 0 R >> >> >>".encode()
        )
        objects.append(b"<< /Length %d >>\nstream\n%s\nendstream" % (len(body), body))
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


def fhfc_pdf(names: list[str] | None = None) -> bytes:
    """Return the synthetic limits PDF: the rural page, then one page per county."""
    blocks = [county_lines(n, hera=i % 3 == 0) for i, n in enumerate(names or COUNTIES)]
    return pdf_bytes([rural_lines(), *blocks])


def shared_stream_pdf(count: int, content: bytes) -> bytes:
    """Return a PDF of count pages that all draw one Flate-compressed content stream.

    The file stays small however large the content is, the shape of a decompression
    and reparse bomb.
    """
    body = zlib.compress(content, 9)
    kids = " ".join(f"{5 + i} 0 R" for i in range(count))
    objects: list[bytes] = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [{kids}] /Count {count} >>".encode(),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length %d /Filter /FlateDecode >>\nstream\n%s\nendstream"
        % (len(body), body),
    ]
    page = (
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 792 612] /Contents 4 0 R "
        b"/Resources << /Font << /F1 3 0 R >> >> >>"
    )
    objects += [page] * count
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
