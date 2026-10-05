"""This module writes clearly synthetic DOR millage files and fakes their portal folder.

It builds a county millage workbook shaped like the 2025 Data Book millage_taxes_levied
file, taxing authority code (TACD) files as a PDF or an xlsx, and the portal listing.
Session 03 made it for the millage-dor layer tests; no fixture is committed as data.
"""

import io
import json
from typing import Any

import openpyxl
from synth_nal import API, listing_entry

PORTAL = "/property/dataportal/Documents/PTO Data Portal"
COUNTY_FILE = f"{PORTAL}/Databook Historical Data/2025DataBookFiles"
COUNTY_FILE += "/millage_taxes_levied.xlsx"
TACD = f"{PORTAL}/TACD History/2025 Taxing Authority Code Descriptions"
MODIFIED = "2026-02-05T16:01:40Z"

# The 2025 sheet's header rows, as opened on 2026-10-04.
GROUPS = [None, "County-Wide Levies"] + [None] * 6 + ["Less Than County-Wide Levies"]
HEADER = [
    "County",
    "County Government Operating",
    "County Government Debt Service",
    "County Government Dependent Special District",
    "School Board Operating",
    "School Board Debt Service",
    "Independent Special Districts",
    "Sub Total (County Wide Millage)",
    "County Government Operating",
    "County Government Dependent Special District",
    "Independent Special Districts",
    "MSTU",
    "Municipal",
    "Sub Total (Aggregate Millage)",
    "Total Millage Rate",
]
# County names as the sheet spells them, in DOR county number order 11 to 77.
_SHEET = (
    "Alachua,Baker,Bay,Bradford,Brevard,Broward,Calhoun,Charlotte,Citrus,Clay,Collier,"
    "Columbia,Dade,DeSoto,Dixie,Duval,Escambia,Flagler,Franklin,Gadsden,Gilchrist,"
    "Glades,Gulf,Hamilton,Hardee,Hendry,Hernando,Highlands,Hillsborough,Holmes,"
    "Indian River,Jackson,Jefferson,Lafayette,Lake,Lee,Leon,Levy,Liberty,Madison,"
    "Manatee,Marion,Martin,Monroe,Nassau,Okaloosa,Okeechobee,Orange1,Osceola1,"
    "Palm Beach,Pasco,Pinellas,Polk,Putnam,Saint Johns,Saint Lucie,Santa Rosa,Sarasota,"
    "Seminole,Sumter,Suwannee,Taylor,Union,Volusia,Wakulla,Walton,Washington"
)
SHEET_NAMES = _SHEET.split(",")
# The Alachua 2025 row as published (S03-sources.md, read 2026-10-04).
ALACHUA = [7.6, None, None, 6.251, None, 1.3874, 15.2384]
ALACHUA += [None, None, 0.2107, 1.4492, 3.9911, 5.651, 20.8894]


def county_values(i: int) -> list[float | None]:
    """Return a synthetic row that adds up; row i has its debt service cell blank."""
    county_wide = [5.0 + i / 100, None, 0.5, 6.0, None, 0.25]
    lower = [None, 0.1, 0.2, 1.0, 2.0 + i / 1000]
    cw_sub = round(sum(v for v in county_wide if v is not None), 4)
    low_sub = round(sum(v for v in lower if v is not None), 4)
    return [*county_wide, cw_sub, *lower, low_sub, round(cw_sub + low_sub, 4)]


def county_rows() -> list[list[Any]]:
    """Return the 67 county rows: real Alachua values, synthetic values elsewhere."""
    rows = [["Alachua", *ALACHUA]]
    rows += [[name, *county_values(i)] for i, name in enumerate(SHEET_NAMES[1:], 1)]
    return rows


def county_xlsx(
    rows: list[list[Any]] | None = None, header: list[str] = HEADER
) -> bytes:
    """Return a workbook shaped like millage_taxes_levied.xlsx (2025)."""
    book = openpyxl.Workbook()
    book.active.title = "Report Index"
    sheet = book.create_sheet("Millage Rates")
    sheet.append(["Millage Rates by County"])
    sheet.append([2025])
    sheet.append(GROUPS)
    sheet.append(header)
    for row in county_rows() if rows is None else rows:
        sheet.append(row)
    sheet.append([])
    sheet.append(["*Aggregate millage rates calculated by dividing total taxes ..."])
    book.create_sheet("Taxes Levied").append(["Taxes Levied by County"])
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


# Alachua TACD rows copied from the 2025 Alachua TACD PDF (opened 2026-10-04).
TACD_ROWS = [
    "0200 7,826 Unincorporated 7.6000 0.4500 3.5678 0.9374 3.0030 3.2480 0.1793"
    " 18.9855",
    "3600 35,076 Gainesville 7.6000 0.4500 0.9374 3.0030 3.2480 6.7297 0.1793 22.1474",
    "3700 4,093 Gainesville 7.6000 0.4500 0.9374 3.0030 3.2480 6.7297 0.2812 22.2493",
    "5700 4,172 High Springs 7.6000 0.4500 0.9374 3.0030 3.2480 6.9900 0.2812 22.5096",
]


def tacd_lines(county: str = "ALACHUA", rows: list[str] = TACD_ROWS) -> list[str]:
    """Return the text lines of a TACD page in the order pypdf reads the real one."""
    head = "Operating Children's Trust MSTU-Unincorp MSTU-Law MSTU-Fire Operating"
    return [
        "City",
        head + " Debt Required Local Discretionary Debt Operating Suwannee Saint Johns",
        *rows,
        f"TAXING AUTHORITY CODE DESCRIPTION - {county} COUNTY",
        "2025 FINAL TAX ROLL",
        "TAXAUTH COUNT (RSID) Taxing Authority County Library School WMD TOTAL",
    ]


def _esc(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def pdf(lines: list[str]) -> bytes:
    """Return a one-page PDF (Helvetica text, one line each) built by hand."""
    text = " ".join(f"({_esc(ln)}) Tj T*" for ln in lines)
    return pdf_page(f"BT /F1 6 Tf 20 580 Td 9 TL {text} ET")


# Column labels of the 2025 Alachua TACD PDF and their left x (points), read with pypdf
# from the real file on 2026-10-04; RIGHT is where a column's numbers end there (the
# real file had no number in columns 2, 4, 6 and 9, so those four are made up).
LABELS = "Operating,Children's Trust,MSTU-Unincorp,MSTU-Law,MSTU-Fire,Operating,Debt"
LABELS += ",Required Local,Discretionary,Debt,Operating,Suwannee,Saint Johns"
LEFT = [196.9, 236.0, 291.4, 347.0, 385.9, 424.2, 460.2, 481.0, 532.8, 579.1, 599.2]
LEFT += [635.9, 673.7]
RIGHT = [230.2, 285.6, 341.0, 380.8, 419.0, 455.9, 476.0, 527.8, 574.9, 595.0, 630.9]
RIGHT += [669.0, 709.0]
TOTAL_RIGHT = 737.0
# The column of each part of the TACD_ROWS codes, as placed in the real PDF.
COLUMNS = {
    "0200": [0, 1, 3, 5, 7, 8, 12],
    "3600": [0, 1, 5, 7, 8, 10, 12],
    "3700": [0, 1, 5, 7, 8, 10, 11],
    "5700": [0, 1, 5, 7, 8, 10, 11],
}
SIZE, GLYPH = 7.3, 450  # synthetic font size and glyph width (1/1000 of the size)


def _width(text: str) -> float:
    return len(text) * GLYPH / 1000 * SIZE


def _at(x: float, y: float, text: str) -> str:
    return f"BT /F1 {SIZE} Tf 1 0 0 1 {x:.1f} {y:.1f} Tm ({_esc(text)}) Tj ET"


def _numbers(y: float, words: list[str], ends: list[float]) -> str:
    """Return one TJ that right-aligns each word to its end x, as DOR spaces them."""
    starts = [end - _width(w) for end, w in zip(ends, words, strict=True)]
    parts = [f"({words[0]})"]
    for i in range(1, len(words)):
        gap = starts[i] - (starts[i - 1] + _width(words[i - 1]))
        parts.append(f"{-gap / SIZE * 1000:.1f} ({words[i]})")
    return (
        f"BT /F1 {SIZE} Tf 1 0 0 1 {starts[0]:.1f} {y:.1f} Tm [{' '.join(parts)}] TJ ET"
    )


def tacd_pdf(
    county: str = "ALACHUA",
    rows: list[str] = TACD_ROWS,
    labels: str = LABELS,
    columns: dict[str, list[int]] = COLUMNS,
    right: list[float] = RIGHT,
) -> bytes:
    """Return a one-page TACD PDF laid out like the 2025 Alachua file: each piece at
    its real x, the parts of a row in one TJ spaced by adjustments, as DOR draws it."""
    ops = [_at(302.8, 550.1, f"TAXING AUTHORITY CODE DESCRIPTION - {county} COUNTY")]
    ops.append(_at(362.6, 540.4, "2025 FINAL TAX ROLL"))
    for x, word in [(296.8, "County"), (438.7, "Library"), (526.7, "School")]:
        ops.append(_at(x, 520.6, word))
    ops += [_at(608.6, 520.6, "City"), _at(663.0, 520.6, "WMD")]
    ops += [_at(53.6, 515.5, "TAXAUTH COUNT (RSID) Taxing Authority")]
    ops += [_at(715.0, 515.5, "TOTAL")]
    ops += [_at(x, 510.4, w) for x, w in zip(LEFT, labels.split(","), strict=True)]
    for i, line in enumerate(rows):
        y = 500.0 - 9.7 * i
        words = line.split(" ")
        tail = len(words)
        while tail > 3 and "." in words[tail - 1]:
            tail -= 1
        numbers = words[tail:]
        cols = columns.get(words[0], list(range(len(numbers) - 1)))
        ops += [_at(61.3, y, words[0]), _at(121.4 - _width(words[1]), y, words[1])]
        ops += [_at(136.9, y, " ".join(words[2:tail]))]
        ends = [right[c] if c < len(right) else 0.0 for c in cols] + [TOTAL_RIGHT]
        ops += [_numbers(y, numbers, ends[-len(numbers) :])] if numbers else []
    return pdf_page("\n".join(ops), widths=True)


def pdf_page(stream_text: str, widths: bool = False) -> bytes:
    """Return a one-page PDF with the given content stream, built by hand."""
    stream = stream_text.encode("latin-1")
    font = b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica"
    if widths:
        font += b" /FirstChar 32 /LastChar 126 /Widths [%s]" % (b"450 " * 95)
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 792 612] /Contents 4 0 R"
        b" /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
        font + b" >>",
    ]
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for n, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % n + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\n" % (len(objects) + 1)
    return bytes(out + b"startxref\n%d\n%%%%EOF\n" % xref)


def tacd_xlsx(rows: list[list[Any]] | None = None) -> bytes:
    """Return a TACD workbook in the 2025 Lee layout: code, name, millage, one column
    per authority (row 2 names them, row 3 gives their millage)."""
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = "Auth Matrix"
    sheet.append(["District Code", "District Name", "Millage", "002", "004", "005"])
    sheet.append([None, None, None, "SYN FIRE", "SYN SCHOOL", "SYN COUNTY"])
    sheet.append([None, None, None, 3.75, 2.248, 3.7623])
    default = [
        ["001", "SYN NORTH", 9.7603, 3.75, 2.248, 3.7623],
        ["002", "SYN SOUTH", 6.0103, None, 2.248, 3.7623],
    ]
    for row in default if rows is None else rows:
        sheet.append(row)
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def millage_routes(
    county: bytes, tacd: dict[str, bytes], county_path: str = COUNTY_FILE
) -> dict[str, bytes]:
    """Return fake portal routes: the county workbook, TACD files and their listing."""
    entries = [
        listing_entry(name, f"{TACD}/{name}", len(body), MODIFIED)
        for name, body in tacd.items()
    ]
    routes = {county_path: county}
    routes |= {f"{TACD}/{name}": body for name, body in tacd.items()}
    routes[API.format(TACD, "Files")] = json.dumps({"value": entries}).encode()
    return routes
