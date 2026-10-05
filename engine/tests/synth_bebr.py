"""This module builds synthetic BEBR workbooks shaped like Bulletins 203 and 202.

The layout copies the real files read on 2026-10-04 (title rows, padded upper-case
county names, a blank column, a state total and a footnote); the numbers are made up
except Alachua, which uses the published values. Session 03 made it for test_layer_bebr.
"""

import io
from typing import Any

import openpyxl

PROJECTION_SHEET = "2030-2050 County L-M-H Project"
HOUSEHOLD_SHEET = "Table 1"
YEARS = [2030, 2035, 2040, 2045, 2050]
# DOR county names in county number order 11 to 77 (2026 NAL users guide, field 1).
_NAMES = (
    "Alachua,Baker,Bay,Bradford,Brevard,Broward,Calhoun,Charlotte,Citrus,Clay,Collier,"
    "Columbia,Miami-Dade,DeSoto,Dixie,Duval,Escambia,Flagler,Franklin,Gadsden,"
    "Gilchrist,Glades,Gulf,Hamilton,Hardee,Hendry,Hernando,Highlands,Hillsborough,"
    "Holmes,Indian River,Jackson,Jefferson,Lafayette,Lake,Lee,Leon,Levy,Liberty,"
    "Madison,Manatee,Marion,Martin,Monroe,Nassau,Okaloosa,Okeechobee,Orange,Osceola,"
    "Palm Beach,Pasco,Pinellas,Polk,Putnam,Saint Johns,Saint Lucie,Santa Rosa,"
    "Sarasota,Seminole,Sumter,Suwannee,Taylor,Union,Volusia,Wakulla,Walton,Washington"
)
DOR_NAMES = _NAMES.split(",")
# Alachua in Bulletin 203 (February 2026) and Bulletin 202 (December 2025).
ALACHUA_EST = 298_485
ALACHUA_SERIES = {
    "Low": [295_400, 294_900, 291_100, 285_700, 279_600],
    "Medium": [314_600, 326_500, 334_700, 340_500, 345_200],
    "High": [333_900, 358_100, 378_200, 395_400, 410_700],
}
ALACHUA_HOUSEHOLDS, ALACHUA_SIZE = 120_809, 2.32


def bebr_name(dor: str, upper: bool) -> str:
    """Return a DOR county name spelled as BEBR spells it (St. Johns, Miami-Dade)."""
    name = dor.replace("Saint ", "St. ")
    return name.upper() if upper else name


def county_rows() -> list[tuple[int, str]]:
    """Return (co_no, DOR name) sorted the BEBR way, alphabetically by BEBR name."""
    rows = list(zip(range(11, 78), DOR_NAMES, strict=True))
    return sorted(rows, key=lambda r: bebr_name(r[1], True))


def series(co_no: int) -> tuple[int, dict[str, list[int | None]]]:
    """Return the estimate and three series of a county (made up, except Alachua)."""
    if co_no == 11:
        return ALACHUA_EST, {k: list(v) for k, v in ALACHUA_SERIES.items()}
    est = 1_000 * co_no + 485
    step = {"Low": 0, "Medium": 100, "High": 200}
    return est, {k: [est + s + 10 * i for i in range(1, 6)] for k, s in step.items()}


def _save(book: Any) -> bytes:
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def projections_xlsx(
    skip: frozenset[int] = frozenset(),
    extra: list[tuple[Any, ...]] | None = None,
    blank: tuple[int, str, int] | None = None,
    years: list[int] = YEARS,
    sheet: str = PROJECTION_SHEET,
) -> bytes:
    """Return a Bulletin 203 style workbook; skip drops counties, blank empties a cell.

    blank is (co_no, series, index of the year); extra rows are added before the state.
    """
    book = openpyxl.Workbook()
    ws = book.active
    ws.title = sheet
    ws.append(["County", "Estimates", None, "Projections, April 1"])
    ws.append(["and State", "April 1, 2025", None, *years])
    ws.append([])
    for co_no, dor in county_rows():
        if co_no in skip:
            continue
        est, values = series(co_no)
        ws.append([bebr_name(dor, True).ljust(12), est])
        for label in ("Low", "Medium", "High"):
            row: list[Any] = list(values[label])
            if blank and blank[:2] == (co_no, label):
                row[blank[2]] = None
            ws.append([f"  {label}".ljust(14), None, None, *row])
        ws.append([])
    for row in extra or []:
        ws.append(list(row))
    ws.append(["FLORIDA".ljust(12), 23_000_000])
    for label in ("Low", "Medium", "High"):
        ws.append([f"  {label}".ljust(14), None, None, *([24_000_000] * 5)])
    return _save(book)


def households_xlsx(
    skip: frozenset[int] = frozenset(), header: str = "Estimates, April 1, 2025"
) -> bytes:
    """Return a Bulletin 202 style workbook with Table 1 and an unused Table 2."""
    book = openpyxl.Workbook()
    ws = book.active
    ws.title = HOUSEHOLD_SHEET
    ws.append([None, header, None, None, " Census, April 1, 2020   "])
    ws.append([None, None, "Average", None, None, "Average"])
    ws.append(["State", None, "Household", None, None, "Household"])
    ws.append(["and County", "Households", "Size", None, "Households", "Size"])
    ws.append([None, None, " "])
    ws.append(["FLORIDA *", 9_292_338, 2.46, None, 8_529_067, 2.47])
    ws.append([])
    for co_no, dor in county_rows():
        if co_no in skip:
            continue
        name = bebr_name(dor, False) + (" *" if dor == "Miami-Dade" else "")
        if co_no == 11:
            ws.append([name, ALACHUA_HOUSEHOLDS, ALACHUA_SIZE, None, 112_723, 2.31])
        else:
            ws.append([name, 400 * co_no, 2.5, None, 390 * co_no, 2.5])
    ws.append([])
    ws.append(["* Includes Census corrections as of February 11, 2014"])
    book.create_sheet("Table 2").append(["State", "Households"])
    return _save(book)
