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


def pdf(lines: list[str]) -> bytes:
    """Return a one-page PDF (Helvetica text, one line each) built by hand."""
    esc = [
        ln.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)") for ln in lines
    ]
    text = " ".join(f"({ln}) Tj T*" for ln in esc)
    stream = f"BT /F1 6 Tf 20 580 Td 9 TL {text} ET".encode("latin-1")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 792 612] /Contents 4 0 R"
        b" /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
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
