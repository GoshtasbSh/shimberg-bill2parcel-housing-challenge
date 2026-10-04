"""This module writes a clearly synthetic DOR NAL roll and fakes the DOR portal listing.

The CSV has the real 165-column 2026 NAL header with made-up rows, and the server
answers SharePoint REST listings only when asked for JSON, as the real portal does.
Session 02 made it for the nal-dor layer tests; no fixture is committed as data.
"""

import csv
import io
import json
import zipfile
from typing import Any
from urllib.parse import unquote

from synth import SYN_PARCELS, _Routes

NAL = "/property/dataportal/Documents/PTO Data Portal/Tax Roll Data Files/NAL"
API = "/property/dataportal/_api/web/GetFolderByServerRelativeUrl('{}')/{}"
JSON = "application/json;odata=nometadata"


def _sales(n: int) -> list[str]:
    names = "MULTI_PAR_SAL QUAL_CD VI_CD SALE_PRC SALE_YR SALE_MO OR_BOOK OR_PAGE"
    return [f"{name}{n}" for name in (names + " CLERK_NO SAL_CHNG_CD").split()]


_VALUES = (
    "CO_NO PARCEL_ID FILE_T ASMNT_YR BAS_STRT ATV_STRT GRP_NO DOR_UC PA_UC SPASS_CD "
    "JV JV_CHNG JV_CHNG_CD AV_SD AV_NSD TV_SD TV_NSD JV_HMSTD AV_HMSTD "
    "JV_NON_HMSTD_RESD AV_NON_HMSTD_RESD JV_RESD_NON_RESD AV_RESD_NON_RESD "
    "JV_CLASS_USE AV_CLASS_USE JV_H2O_RECHRGE AV_H2O_RECHRGE JV_CONSRV_LND "
    "AV_CONSRV_LND JV_HIST_COM_PROP AV_HIST_COM_PROP JV_HIST_SIGNF AV_HIST_SIGNF "
    "JV_WRKNG_WTRFNT AV_WRKNG_WTRFNT NCONST_VAL DEL_VAL PAR_SPLT DISTR_CD DISTR_YR "
    "LND_VAL LND_UNTS_CD NO_LND_UNTS LND_SQFOOT DT_LAST_INSPT IMP_QUAL CONST_CLASS "
    "EFF_YR_BLT ACT_YR_BLT TOT_LVG_AREA NO_BULDNG NO_RES_UNTS SPEC_FEAT_VAL"
)
_PEOPLE = (
    "OWN_NAME OWN_ADDR1 OWN_ADDR2 OWN_CITY OWN_STATE OWN_ZIPCD OWN_STATE_DOM "
    "FIDU_NAME FIDU_ADDR1 FIDU_ADDR2 FIDU_CITY FIDU_STATE FIDU_ZIPCD FIDU_CD S_LEGAL "
    "APP_STAT CO_APP_STAT MKT_AR NBRHD_CD PUBLIC_LND TAX_AUTH_CD TWN RNG SEC CENSUS_BK "
    "PHY_ADDR1 PHY_ADDR2 PHY_CITY PHY_ZIPCD ALT_KEY ASS_TRNSFR_FG PREV_HMSTD_OWN "
    "ASS_DIF_TRNS CONO_PRV_HM PARCEL_ID_PRV_HMSTD YR_VAL_TRNSF"
)
_EXEMPT = [f"EXMPT_{n:02d}" for n in (*range(1, 47), 80, 81, 82)]
_TAIL = "SEQ_NO RS_ID MP_ID STATE_PAR_ID SPC_CIR_CD SPC_CIR_YR SPC_CIR_TXT"
# The 2026 NAL header in order (165 names), as opened on 2026-10-03.
NAL_HEADER = [*_VALUES.split(), *_sales(1), *_sales(2), *_PEOPLE.split(), *_EXEMPT]
NAL_HEADER += _TAIL.split()

# Synthetic owner text that must never reach Parquet.
OWNER, FIDUCIARY = "SYNTHETIC OWNER", "SYNTHETIC FIDUCIARY"
# EXMPT_01 by row number modulo 4: rows 0 and 2 have a homestead exemption.
EXEMPTIONS = ["25000", "", "50000", "0"]
USE_CODES = ["001", "000", "082", "003"]


def nal_ids(co_no: int, count: int = 20) -> list[str]:
    """Return county 11 ids from the synthetic parcels, else SYN-<co><nnn> ids."""
    if co_no == 11:
        return [pid for co, pid, _ in SYN_PARCELS if co == 11][:count]
    return [f"SYN-{co_no}{i:03d}" for i in range(count)]


def nal_row(co_no: int, i: int, parcel_id: str) -> dict[str, str]:
    """Return one synthetic NAL row as header name -> text."""
    vacant = USE_CODES[i % 4] == "000"
    row = dict.fromkeys(NAL_HEADER, "")
    row |= {
        "CO_NO": str(co_no),
        "PARCEL_ID": parcel_id,
        "FILE_T": "R",
        "ASMNT_YR": "2026",
        "DOR_UC": USE_CODES[i % 4],
        "JV": str(100_000 + 1_000 * i),
        "LND_VAL": str(30_000 + i),
        "LND_SQFOOT": str(6_000 + 10 * i),
        "TOT_LVG_AREA": "" if vacant else str(1_200 + i),
        "ACT_YR_BLT": "" if vacant else "1990",
        "EFF_YR_BLT": "" if vacant else "1995",
        "NO_BULDNG": "" if vacant else "1",
        "NO_RES_UNTS": "" if vacant else "1",
        "OWN_NAME": f"{OWNER} {i}",
        "OWN_ADDR1": f"{i} {OWNER} WAY",
        "OWN_CITY": "SYNTHETIC OWNER CITY",
        "FIDU_NAME": FIDUCIARY,
        "FIDU_ADDR1": f"{i} {FIDUCIARY} ROAD",
        "TAX_AUTH_CD": "0100",
        "PHY_ADDR1": f"{i} SYNTHETIC ST",
        "PHY_CITY": "SYNTHETIC CITY A",
        "PHY_ZIPCD": "09999",
        "EXMPT_01": EXEMPTIONS[i % 4],
        "STATE_PAR_ID": f"C{co_no}-SYN-{i:04d}",
    }
    return row


def nal_csv(co_no: int, ids: list[str] | None = None) -> bytes:
    """Return a synthetic NAL CSV (CRLF, quoted text) with one row per parcel id."""
    out = io.StringIO()
    writer = csv.DictWriter(out, NAL_HEADER, quoting=csv.QUOTE_NONNUMERIC)
    writer.writeheader()
    for i, pid in enumerate(nal_ids(co_no) if ids is None else ids):
        writer.writerow(nal_row(co_no, i, pid))
    return out.getvalue().encode("utf-8")


def nal_zip(co_no: int, roll: str = "P", ids: list[str] | None = None) -> bytes:
    """Return a zip holding one synthetic CSV named like NAL11P202601.csv."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(f"NAL{co_no:02d}{roll}202601.csv", nal_csv(co_no, ids))
    return buffer.getvalue()


def listing_entry(
    name: str, url: str, size: int = 0, modified: str = ""
) -> dict[str, Any]:
    entry = {"Name": name, "ServerRelativeUrl": url, "Length": str(size)}
    return entry | {"TimeLastModified": modified or "2026-07-27T11:05:21Z"}


def portal_routes(
    files: dict[str, tuple[bytes, str]],
    extra: dict[str, list[dict[str, Any]]] | None = None,
) -> dict[str, bytes]:
    """Return routes for a fake NAL portal from {"2026P/<name>": (zip, modified)}.

    extra adds raw listing entries per folder ("" is the NAL folder itself), so a
    test can plant hostile names or urls next to the good ones.
    """
    listing: dict[str, list[dict[str, Any]]] = {"": []}
    routes: dict[str, bytes] = {}
    for rel, (body, modified) in files.items():
        folder, name = rel.split("/", 1)
        if folder not in listing:
            listing[folder] = []
            listing[""].append(listing_entry(folder, f"{NAL}/{folder}"))
        url = f"{NAL}/{folder}/{name}"
        listing[folder].append(listing_entry(name, url, len(body), modified))
        routes[url] = body
    for folder, entries in (extra or {}).items():
        listing.setdefault(folder, []).extend(entries)
    for folder, entries in listing.items():
        path = f"{NAL}/{folder}".rstrip("/")
        kind = "Folders" if folder == "" else "Files"
        routes[API.format(path, kind)] = json.dumps({"value": entries}).encode()
    return routes


class Portal(_Routes):
    """Decodes the path, and answers listings with XML unless JSON is asked for."""

    def do_GET(self) -> None:
        self.path = unquote(self.path)
        if "/_api/" in self.path and self.headers.get("Accept") != JSON:
            body = b'<?xml version="1.0" encoding="utf-8"?><feed/>'
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        super().do_GET()
