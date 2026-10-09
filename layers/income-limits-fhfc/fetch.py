"""This script fetches the Florida Housing 2026 income and rent limits, all 67 counties.

It downloads the published PDF, reads each county page with pypdf, writes one Parquet
row per county and limit category, and deletes the PDF. Session 03 made it; the
Florida Housing terms forbid republishing, so the table stays in the local data dir.
"""

import datetime as dt
import os
import re
import time
from pathlib import Path
from typing import Any

import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.parquet as pq  # type: ignore[import-untyped]
import pypdf
from b2p.download import download, safe_child, snapshot_of, source_date
from b2p.manifests import Snapshot
from b2p.pdf_forms import (
    Refused,
    TooManyFonts,
    TooManyForms,
    TooSlow,
    guarded_decoding,
    page_cost,
)
from b2p.registry import data_dir
from pypdf.errors import PyPdfError

# The 2026 table (eff. 5/1/2026), as listed in S03-sources.md and opened 2026-10-04.
DEFAULT_BASE = "https://www.floridahousing.org"
PDF_PATH = (
    "/docs/default-source/developers-and-property-managers/compliance/limits/"
    "florida-housing-rental-programs---2026-income-and-rent-limits-(eff-5-1-2026).pdf"
    "?sfvrsn=21bc8923_1"
)
MAX_PDF_BYTES = 20_000_000  # the 2026 file was 1,195,146 bytes on 2026-10-04
# Chosen reading limits above the real 2026 file, so a small PDF whose pages share one
# large content stream cannot run for hours. Measured 2026-10-04: 68 pages, 2,440,089
# decoded content bytes, 220,262 characters, read in 5.9 seconds.
MAX_PAGES = 100
# Decoded page and form content bytes plus font work (b2p.pdf_forms.font_units),
# summed over pages. Measured 2026-10-05 on the 2026 file: 2,844,188 units, of which
# 361,399 are /ToUnicode bytes of 427 font names (at most 7 on a page); read in 1.7 s.
# The same total with font arrays and /XObject entries charged (re-measured 2026-10-05).
MAX_CONTENT = 5_000_000
MAX_PAGE_FONTS = 200  # chosen, far above the 7 font names on one real page
MAX_TEXT = 1_000_000  # characters read, summed over the pages, counted while reading
MAX_SECONDS = 30.0  # checked before each stream decode, not inside it; see millage-dor
# Chosen cap on form XObject calls ('Do'), counted while reading: the real 2026 file
# has none (measured 2026-10-05), so a page cannot re-read one form without end.
MAX_FORM_CALLS = 1_000
# Census county codes for Florida, from
# https://www2.census.gov/geo/docs/reference/codes2020/cou/st12_fl_cou2020.txt
# (opened 2026-10-04). The PDF spells St. Johns and St. Lucie as Saint; see _key.
_CENSUS = (
    "001 Alachua;003 Baker;005 Bay;007 Bradford;009 Brevard;011 Broward;013 Calhoun;"
    "015 Charlotte;017 Citrus;019 Clay;021 Collier;023 Columbia;027 DeSoto;029 Dixie;"
    "031 Duval;033 Escambia;035 Flagler;037 Franklin;039 Gadsden;041 Gilchrist;"
    "043 Glades;045 Gulf;047 Hamilton;049 Hardee;051 Hendry;053 Hernando;"
    "055 Highlands;057 Hillsborough;059 Holmes;061 Indian River;063 Jackson;"
    "065 Jefferson;067 Lafayette;069 Lake;071 Lee;073 Leon;075 Levy;077 Liberty;"
    "079 Madison;081 Manatee;083 Marion;085 Martin;086 Miami-Dade;087 Monroe;"
    "089 Nassau;091 Okaloosa;093 Okeechobee;095 Orange;097 Osceola;099 Palm Beach;"
    "101 Pasco;103 Pinellas;105 Polk;107 Putnam;109 St. Johns;111 St. Lucie;"
    "113 Santa Rosa;115 Sarasota;117 Seminole;119 Sumter;121 Suwannee;123 Taylor;"
    "125 Union;127 Volusia;129 Wakulla;131 Walton;133 Washington"
)


def _key(name: str) -> str:
    """Return a county name as a lookup key: lower case, Saint as St., no County."""
    text = " ".join(name.lower().split()).removesuffix(" county")
    return re.sub(r"^saint ", "st. ", text)


COUNTY_FIPS_BY_NAME = {_key(item[4:]): "12" + item[:3] for item in _CENSUS.split(";")}
PERSONS, BEDROOMS = 10, 6
INCOME = [f"income_p{n}" for n in range(1, PERSONS + 1)]
RENT = [f"rent_{n}br" for n in range(BEDROOMS)]
_PCT = re.compile(r"(\d{1,3})%")
_NUMBER = re.compile(r"\d{1,3}(,\d{3})*")
_EFFECTIVE = re.compile(r"Effective:\s+(\d{1,2})/(\d{1,2})/(\d{4})")
_MEDIAN = re.compile(r"Median:\s+(\d{1,3}(?:,\d{3})*)$")


class _Cap(ValueError):
    """A reading cap was passed; its message is kept as it is."""


# Errors pypdf can raise on a broken file; each becomes a clear 'not a readable PDF'.
_BROKEN = (
    PyPdfError,
    OSError,
    KeyError,
    TypeError,
    ValueError,
    IndexError,
    AttributeError,
    RecursionError,
    ZeroDivisionError,
)


def page_texts(path: Path) -> list[str]:
    """Return the text of every page of a PDF; refuse a file that is not a PDF.

    pypdf's plain mode is used: its layout mode runs two neighbouring rents together
    on 10 rows of the 2026 file (for example "1,0501,172" on page 8).
    """
    with path.open("rb") as handle:
        if handle.read(5) != b"%PDF-":
            raise ValueError(f"{path.name} is not a PDF; the old data is kept")
    deadline = time.monotonic() + MAX_SECONDS
    try:  # every stream pypdf decodes is checked first (b2p.pdf_forms)
        with guarded_decoding(deadline):
            return _capped_texts(pypdf.PdfReader(path), path.name, deadline)
    except _Cap:
        raise
    except (TooManyForms, TooManyFonts, Refused) as exc:
        raise _Cap(f"{path.name} {exc}") from exc
    except TooSlow as exc:
        late = f"{path.name}: reading took longer than {MAX_SECONDS} seconds"
        raise _Cap(late) from exc
    except _BROKEN as exc:
        raise ValueError(f"{path.name} is not a readable PDF: {exc}") from exc


def _capped_texts(reader: pypdf.PdfReader, name: str, deadline: float) -> list[str]:
    """Return each page's text within the page, content, text and time caps."""
    late = f"{name}: reading took longer than {MAX_SECONDS} seconds"
    if len(reader.pages) > MAX_PAGES:
        raise _Cap(f"{name} has more than {MAX_PAGES} pages")
    content = 0
    for page in reader.pages:  # forms and fonts too: pypdf builds them before reading
        left = MAX_CONTENT - content
        args = (page, left, MAX_FORM_CALLS, MAX_PAGE_FONTS)
        content += page_cost(*args, deadline=deadline)
        if content > MAX_CONTENT:
            raise _Cap(
                f"{name} has more than {MAX_CONTENT} content bytes, fonts included"
            )
        if time.monotonic() > deadline:
            raise _Cap(late)
    state: dict[str, Any] = {"cap": None, "chars": 0, "forms": 0}

    def stop(message: str) -> None:
        state["cap"] = message
        raise _Cap(message)

    def check(op: bytes, *_: Any) -> None:
        if state["cap"]:  # pypdf may swallow the error inside a form XObject
            raise _Cap(state["cap"])
        if time.monotonic() > deadline:
            stop(late)
        state["forms"] += op == b"Do"
        if state["forms"] > MAX_FORM_CALLS:
            stop(f"{name} draws forms more than {MAX_FORM_CALLS} times")

    def count(text: str, *_: Any) -> None:
        state["chars"] += len(text)  # a form's text is counted twice: a safe overcount
        if state["chars"] > MAX_TEXT:
            stop(f"{name} holds more than {MAX_TEXT} characters")

    out = []
    for page in reader.pages:  # a page with no operators never calls check
        out.append(page.extract_text(visitor_operand_before=check, visitor_text=count))
        if state["cap"] or time.monotonic() > deadline:
            raise _Cap(state["cap"] or late)
    return out


def _split_row(line: str, where: str) -> tuple[str, int, str, list[int]] | None:
    """Return (label, percent, suffix, 16 figures) of a table row, else None."""
    tokens = line.split()
    at = next((i for i, t in enumerate(tokens) if _PCT.fullmatch(t)), None)
    if at is None:
        return None
    rest, suffix = tokens[at + 1 :], ""
    if rest[:1] == ["-"] and len(rest) > 1:
        rest, suffix = rest[2:], tokens[at + 2]
    if len(rest) != PERSONS + BEDROOMS or not all(map(_NUMBER.fullmatch, rest)):
        raise ValueError(
            f"{where}: the {tokens[at]} row does not hold {PERSONS} incomes and "
            f"{BEDROOMS} rents as separate figures: {line!r}"
        )
    figures = [int(t.replace(",", "")) for t in rest]
    return " ".join(tokens[:at]), int(tokens[at][:-1]), suffix, figures


def _area_name(labels: list[str]) -> str | None:
    """Return the HUD area name printed in brackets under the county, else None.

    A long name wraps over two row labels, as "(Palm Bay-Melbourne-" then
    "Titusville MSA)" on the Brevard page; the pieces are joined.
    """
    if not labels or not labels[0].startswith("("):
        return None
    parts = []
    for label in labels:
        parts.append(label)
        if label.endswith(")"):
            return re.sub(r"-\s+", "-", " ".join(parts))[1:-1]
    return None


def _county_rows(text: str, page_no: int) -> list[dict[str, Any]]:
    """Return the rows of one county page; [] for the USDA rural page."""
    where = f"page {page_no}"
    rows = [r for ln in text.splitlines() if (r := _split_row(ln, where)) is not None]
    if not rows or all(r[2] == "R" for r in rows):
        return []  # the USDA-eligible rural limits belong to no county
    name = rows[0][0]
    fips = COUNTY_FIPS_BY_NAME.get(_key(name))
    if fips is None or not name.endswith("County"):
        raise ValueError(f"{where}: no Florida county name before the first row")
    effective = _EFFECTIVE.search(text)
    if effective is None:
        raise ValueError(f"{where} ({name}): no 'Effective: m/d/yyyy' line")
    month, day, year = map(int, effective.groups())
    medians = [
        int(m.group(1).replace(",", "")) for r in rows if (m := _MEDIAN.match(r[0]))
    ]
    metro = _area_name([r[0] for r in rows[1:3]])
    if len(medians) != 1:
        raise ValueError(f"{where} ({name}): expected one median income line")
    out = []
    for _, pct, suffix, figures in rows:
        if suffix not in ("", "HS"):
            raise ValueError(f"{where} ({name}): unexpected category {pct}% - {suffix}")
        out.append(
            {
                "county": name,
                "county_fips": fips,
                "hud_area_name": metro,
                "median_income": medians[0],
                "category_pct": pct,
                "hera_special": suffix == "HS",
                **dict(zip(INCOME + RENT, figures, strict=True)),
                "effective_date": dt.date(year, month, day),
            }
        )
    return out


def parse_pages(texts: list[str]) -> list[dict[str, Any]]:
    """Return every county row of the PDF pages; refuse odd or repeated counties."""
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for page_no, text in enumerate(texts, start=1):
        page = _county_rows(text, page_no)
        if not page:
            continue
        name = page[0]["county"]
        if name in seen:
            raise ValueError(f"{name} is printed twice (again on page {page_no})")
        keys = {(r["category_pct"], r["hera_special"]) for r in page}
        if len(keys) != len(page) or not {(80, False), (120, False)} <= keys:
            raise ValueError(f"{name}: a repeated category or no 80% or 120% row")
        seen.add(name)
        rows += page
    return rows


def _table(rows: list[dict[str, Any]]) -> pa.Table:
    """Return the rows as a typed table sorted by county, HERA flag and category."""
    rows = sorted(
        rows, key=lambda r: (r["county_fips"], r["hera_special"], r["category_pct"])
    )
    types = {
        "county": pa.string(),
        "county_fips": pa.string(),
        "hud_area_name": pa.string(),
        "median_income": pa.int32(),
        "category_pct": pa.int16(),
        "hera_special": pa.bool_(),
        **{c: pa.int32() for c in INCOME + RENT},
        "effective_date": pa.date32(),
    }
    return pa.table({c: pa.array([r[c] for r in rows], t) for c, t in types.items()})


def fetch(out_dir: Path, counties: list[int] | None = None) -> Snapshot:
    """Write out_dir/income-limits-fhfc.parquet; counties is ignored (always all 67)."""
    base = os.environ.get("B2P_INCOME_LIMITS_FHFC_BASE_URL", "").strip()
    base = base or DEFAULT_BASE
    root = data_dir()
    dest = safe_child(root, "tmp/income-limits-fhfc.pdf")
    dest.with_name(dest.name + ".part").unlink(missing_ok=True)  # no stale resume
    got = download(
        base.rstrip("/") + PDF_PATH,
        dest,
        root=root,
        max_bytes=MAX_PDF_BYTES,
        allow_local_http=base != DEFAULT_BASE,
    )
    try:  # an undated PDF is refused, and deleted, before it is read
        when = source_date(got, "income-limits-fhfc.pdf")
        rows = parse_pages(page_texts(got.path))
    finally:
        got.path.unlink(missing_ok=True)
    found = {r["county_fips"] for r in rows}
    missing = sorted(set(COUNTY_FIPS_BY_NAME.values()) - found)
    if missing:
        raise ValueError(
            f"the PDF holds {len(found)} of {len(COUNTY_FIPS_BY_NAME)} counties; "
            f"missing {', '.join(missing)}; the old data is kept"
        )
    pq.write_table(_table(rows), out_dir / "income-limits-fhfc.parquet")
    return snapshot_of(out_dir, when)
