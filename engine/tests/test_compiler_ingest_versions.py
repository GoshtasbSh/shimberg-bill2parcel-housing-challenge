# These tests check that bill metadata reads the bill number, version, status and
# session year from Senate and House headers, filed and committee substitute alike.
# The Session 07 recheck made them; snippets copy page 1 of the real PDFs,
# fetched 2026-10-11 from the URLs named above each one.
from pathlib import Path

import pytest
from b2p.compiler import ingest

BILLS = Path(__file__).parent / "fixtures" / "compiler" / "bills"
BODY = (
    "CODING: Words stricken are deletions; words underlined are additions.\n"
    "A bill to be entitled 1\n"
    "An act relating to affordable housing; amending ss. 2\n"
    "125.01055 and 166.04151, F.S.; requiring counties and 3\n"
)
# https://www.flsenate.gov/Session/Bill/2025/1730/BillText/c1/PDF page 1.
SB1730_C1 = (
    "Florida Senate - 2025 CS for SB 1730\n"
    "By the Committee on Community Affairs; and Senator Calatayud\n"
    "578-03104-25 20251730c1\n Page 1 of 22\n" + BODY
)
# https://www.flsenate.gov/Session/Bill/2025/1730/BillText/c2/PDF page 1.
SB1730_C2 = (
    "Florida Senate - 2025 CS for CS for SB 1730\n"
    "By the Committees on Rules; and Community Affairs; and Senator\n"
    "595-03360-25 20251730c2\n Page 1 of 23\n" + BODY
)
# https://www.flsenate.gov/Session/Bill/2026/1389/BillText/c1/PDF page 1 (House c1).
HB1389_C1 = (
    "CS/HB 1389  2026\n" + BODY.splitlines()[0] + "\nhb1389-01-c1\nPage 1 of 16\n"
    "F L O R I D A  H O U S E  O F  R E P R E S E N T A T I V E S\n"
    + "\n".join(BODY.splitlines()[1:])
)


def fields(text: str) -> dict[str, object]:
    meta = ingest.ingest_text(text).metadata
    return meta.model_dump(include={"bill_number", "session_year", "status", "version"})


@pytest.mark.parametrize(
    ("text", "number", "version"),
    [(SB1730_C1, "CS/SB 1730", "c1"), (SB1730_C2, "CS/CS/SB 1730", "c2")],
)
def test_a_senate_committee_substitute_reads_its_number_version_and_year(
    text: str, number: str, version: str
) -> None:
    assert fields(text) == {
        "bill_number": number,
        "session_year": 2025,
        "status": None,
        "version": version,
    }


def test_a_house_committee_substitute_reads_its_session_year() -> None:
    assert fields(HB1389_C1) == {
        "bill_number": "CS/HB 1389",
        "session_year": 2026,
        "status": None,
        "version": "c1",
    }


def test_the_filed_senate_962_pdf_reads_session_year_2026() -> None:
    assert fields(ingest.ingest(BILLS / "sb962-2026-filed.pdf").text) == {
        "bill_number": "SB 962",
        "session_year": 2026,
        "status": "filed",
        "version": "filed",
    }


def test_the_enrolled_senate_1730_keeps_its_committee_substitute_number() -> None:
    meta = ingest.ingest(BILLS / "sb1730-2025-er.pdf").metadata
    assert (meta.bill_number, meta.session_year, meta.version, meta.status) == (
        "CS/CS/SB 1730",
        2025,
        "er",
        "enrolled",
    )
