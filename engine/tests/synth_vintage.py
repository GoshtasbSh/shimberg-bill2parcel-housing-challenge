"""This module fakes the DOR data portal for the vintage layers: Map Data PIN zips
(a shapefile of squares with PARCELNO and a synthetic owner column) and Data Book
workbooks (xlsx written by openpyxl, and one xls made by xlwt 1.3.0). Session V11b made
it for the parcels-mapdata-dor and databook-dor tests; every value is synthetic.
"""

import base64
import datetime as dt
import io
import json
import zipfile
from pathlib import Path
from typing import Any

import openpyxl
import pyarrow as pa
import pyogrio
import shapely
from synth_nal import API

MAPDATA = "/property/dataportal/Documents/PTO Data Portal/Map Data"
DATABOOK = "/property/dataportal/Documents/PTO Data Portal/Databook Historical Data"
# Florida North state plane (US feet), the projection of the real Alachua PIN files.
CRS = "EPSG:2238"
# A synthetic Data Book xls (sheets Report Index, Just Value All Property Types and
# Taxes Levied; Alachua 1000 and 1500, extract text "Data Extract: Novmeber 2019" with
# the misspelling the real 2019 millage sheet has), written once by xlwt 1.3.0, which
# the repo does not depend on, and kept here as base64.
SYN_XLS = base64.b64decode(
    "0M8R4KGxGuEAAAAAAAAAAAAAAAAAAAAAPgADAP7/CQAGAAAAAAAAAAAAAAABAAAACQAAAAAAAAAAEAAA/v//"
    "/wAAAAD+////AAAAAAgAAAD/////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////"
    "//////////8JCBAAAAYFALsNzAcAAAAABgAAAOEAAgCwBMEAAgAAAOIAAABcAHAATm9uZSAgICAgICAgICAg"
    "ICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAg"
    "ICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgIEIAAgCwBGEBAgAAAD0BBgABAAIAAwCcAAIADgAZ"
    "AAIAAAASAAIAAABjAAIAAAATAAIAAACvAQIAAAC8AQIAAABAAAIAAACNAAIAAAA9ABIA4AFaAM8/Tio4AAAA"
    "AAABAFgCIgACAAAADgACAAEAtwECAAAA2gACAAAAMQAVAMgAAAD/f5ABAAAAAAEABQBBcmlhbDEAFQDIAAAA"
    "/3+QAQAAAAABAAUAQXJpYWwxABUAyAAAAP9/kAEAAAAAAQAFAEFyaWFsMQAVAMgAAAD/f5ABAAAAAAEABQBB"
    "cmlhbDEAFQDIAAAA/3+QAQAAAAABAAUAQXJpYWwxABUAyAAAAP9/kAEAAAAAAQAFAEFyaWFsMQAVAMgAAAD/"
    "f5ABAAAAAAEABQBBcmlhbB4EDACkAAcAAEdlbmVyYWzgABQABgCkAPX/IAAA9AAAAAAAAAAAwCDgABQABgCk"
    "APX/IAAA9AAAAAAAAAAAwCDgABQABgCkAPX/IAAA9AAAAAAAAAAAwCDgABQABgCkAPX/IAAA9AAAAAAAAAAA"
    "wCDgABQABgCkAPX/IAAA9AAAAAAAAAAAwCDgABQABgCkAPX/IAAA9AAAAAAAAAAAwCDgABQABgCkAPX/IAAA"
    "9AAAAAAAAAAAwCDgABQABgCkAPX/IAAA9AAAAAAAAAAAwCDgABQABgCkAPX/IAAA9AAAAAAAAAAAwCDgABQA"
    "BgCkAPX/IAAA9AAAAAAAAAAAwCDgABQABgCkAPX/IAAA9AAAAAAAAAAAwCDgABQABgCkAPX/IAAA9AAAAAAA"
    "AAAAwCDgABQABgCkAPX/IAAA9AAAAAAAAAAAwCDgABQABgCkAPX/IAAA9AAAAAAAAAAAwCDgABQABgCkAPX/"
    "IAAA9AAAAAAAAAAAwCDgABQABgCkAPX/IAAA9AAAAAAAAAAAwCDgABQABgCkAAEAIAAA+AAAAAAAAAAAwCDg"
    "ABQABwCkAAEAIAAA+AAAAAAAAAAAwCCTAgQAAIAA/2ABAgABAIUAFAAIBQAAAAAMAFJlcG9ydCBJbmRleIUA"
    "JQBeBgAAAAAdAEp1c3QgVmFsdWUgQWxsIFByb3BlcnR5IFR5cGVzhQAUAAAJAAAAAAwAVGF4ZXMgTGV2aWVk"
    "/AAYARIAAAAQAAAAEAAAU3ludGhldGljIFJlcG9ydB0AAEp1c3QgVmFsdWUgQWxsIFByb3BlcnR5IFR5cGVz"
    "BgAAQ291bnR5BgAAU3RhdHVzHgAAMjAxOSBSZWFsIFByb3BlcnR5CiBKdXN0IFZhbHVlFgAAMjAxOSBUb3Rh"
    "bAogSnVzdCBWYWx1ZQcAAEFsYWNodWEGAABSLU5WQUIFAABCYWtlcgcAAFItRmluYWwJAABTdGF0ZXdpZGUb"
    "AABEYXRhIEV4dHJhY3Q6IE5vdm1lYmVyIDIwMTkWAABUYXhlcyBMZXZpZWQgYnkgQ291bnR5GwAAQ291bnR5"
    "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"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAQAAAAIAAAADAAAABAAAAAUAAAAGAAAABwAAAP7////9/////v//////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////////////////////"
    "//////////////////////9SAG8AbwB0ACAARQBuAHQAcgB5AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAFgAFAf//////////AQAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAP7///8AAAAAAAAAAFcAbwByAGsAYgBvAG8AawAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAASAAIB////////////////AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAQAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAH///////////////8AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAD+////AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAf///////////////wAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAP7///8AAAAAAAAAAA=="
)


def pin_zip(
    folder: Path,
    name: str,
    ids: list[str],
    dbf_date: dt.date | None,
    member_date: tuple[int, int, int, int, int, int] = (2019, 4, 4, 11, 18, 24),
    z: bool = False,
) -> bytes:
    """Return a zipped PIN shapefile of squares with PARCELNO and a synthetic OWNER
    column; dbf_date is written into the dbf header (None writes month 0, invalid)."""
    boxes = [
        shapely.box(1000.0 * i, 0.0, 1000.0 * i + 900.0, 900.0) for i in range(len(ids))
    ]
    if z:  # the real 2016F to 2024F Alachua files are Polygon Z
        boxes = [shapely.force_3d(b, 5.0) for b in boxes]
    table = pa.table(
        {
            "PARCELNO": ids,
            "OWNER": [f"SYNTHETIC OWNER {i}" for i in range(len(ids))],
            "geometry": pa.array(shapely.to_wkb(boxes), pa.binary()),
        }
    )
    folder.mkdir(parents=True, exist_ok=True)
    shp = folder / f"{name}.shp"
    pyogrio.write_arrow(
        table, shp, geometry_name="geometry", crs=CRS,
        geometry_type="Polygon Z" if z else "Polygon",
        driver="ESRI Shapefile",
    )  # fmt: skip
    dbf = bytearray(shp.with_suffix(".dbf").read_bytes())
    if dbf_date is None:
        dbf[1:4] = bytes([119, 0, 0])
    else:
        dbf[1:4] = bytes([dbf_date.year - 1900, dbf_date.month, dbf_date.day])
    shp.with_suffix(".dbf").write_bytes(bytes(dbf))
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(folder.glob(f"{name}.*")):
            info = zipfile.ZipInfo(path.name, member_date)
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, path.read_bytes())
    return buffer.getvalue()


def databook_xlsx(
    year: int,
    file: str,
    extract: str | None = None,
    sheets: dict[str, str | None] | None = None,
) -> bytes:
    """Return a synthetic Data Book xlsx in the real layout: a Report Index sheet, a
    sheet with a County header row, an Alachua row and a Data Extract line. sheets
    maps each County sheet title to its extract text (None: the sheet has no line)."""
    book = openpyxl.Workbook()
    index = book.active
    index.title = "Report Index"
    index["A2"] = "Synthetic report"
    title = {
        "just_value": "Just Value All Property Types",
        "millage_taxes_levied": "Millage Rates",
        "new_construction": "Just Value New Construction",
    }[file]
    default = {title: extract or f"Data Extract: November {year}"}
    for name, line in (sheets or default).items():
        _county_sheet(book.create_sheet(name), year, file, line)
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def _county_sheet(sheet: Any, year: int, file: str, extract: str | None) -> None:
    sheet["A1"] = sheet.title
    sheet["A2"] = year
    headers = ["County", "Status", f"{year} Total\n Just Value", f"{year - 1} Value"]
    if file == "millage_taxes_levied":  # one header under two group headings
        headers = ["County", "Operating", "MSTU", "Operating"]
        sheet["B3"], sheet["D3"] = "County-Wide Levies", "Less Than County-Wide Levies"
    for c, text in enumerate(headers, start=1):
        sheet.cell(row=4, column=c, value=text)
    for c, value in enumerate(["Alachua", "R-NVAB", 100.0 + year, None], start=1):
        sheet.cell(row=5, column=c, value=value)
    for c, value in enumerate(["Baker", "R-Final", 7.0, 6.0], start=1):
        sheet.cell(row=6, column=c, value=value)
    if extract is not None:
        sheet.cell(row=8, column=1, value=extract)


def entry(
    name: str, url: str, size: int, modified: str = "2022-09-27T22:43:56Z"
) -> dict[str, Any]:
    return {
        "Name": name,
        "ServerRelativeUrl": url,
        "Length": str(size),
        "TimeLastModified": modified,
    }


def portal(
    root: str,
    files: dict[str, bytes],
    sizes: dict[str, int] | None = None,
    modified: dict[str, str] | None = None,
) -> dict[str, bytes]:
    """Return routes of a fake portal folder from {"<folder>[/<sub>]/<name>": body};
    sizes overrides the listed Length of a file (a big file that is never served) and
    modified its listed TimeLastModified ("" lists none)."""
    listing: dict[str, list[dict[str, Any]]] = {"": []}
    folders: dict[str, list[dict[str, Any]]] = {"": []}
    routes: dict[str, bytes] = {}
    for rel, body in files.items():
        *parts, name = rel.split("/")
        for depth in range(1, len(parts) + 1):
            here, parent = "/".join(parts[:depth]), "/".join(parts[: depth - 1])
            if here not in folders:
                folders[here] = []
                listing[here] = []
                folders[parent].append(entry(parts[depth - 1], f"{root}/{here}", 0))
        folder = "/".join(parts)
        url = f"{root}/{folder}/{name}"
        size = (sizes or {}).get(rel, len(body))
        if rel in (modified or {}):
            listing[folder].append(entry(name, url, size, (modified or {})[rel]))
        else:
            listing[folder].append(entry(name, url, size))
        if rel not in (sizes or {}):
            routes[url] = body
    for folder in folders:
        path = f"{root}/{folder}".rstrip("/")
        routes[API.format(path, "Folders")] = json.dumps(
            {"value": folders[folder]}
        ).encode()
        routes[API.format(path, "Files")] = json.dumps(
            {"value": listing[folder]}
        ).encode()
    return routes
