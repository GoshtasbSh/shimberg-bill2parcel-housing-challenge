"""This script fetches the OIR average premium per county from the Property Insurance
Stability Report PDF and writes it as a fetch-only table (never shipped, R-3.15).

It downloads the PDF through b2p.download (b2p.transport.open_url under its Guard),
reads its text with pypdf under the b2p.pdf_forms decoding guard, parses the "Average
Premiums Charged for Homeowners and Condominium Unit Owners" table and writes
co_no=NN/part.parquet. Session V14b made it (D-1.18). The PDF is deleted after.
"""

import datetime as dt
import os
import re
import sys
import unicodedata
from dataclasses import dataclass
from pathlib import Path

import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.parquet as pq  # type: ignore[import-untyped]
from b2p import download as dl
from b2p import states
from b2p.download import DownloadError, is_loopback_url, safe_child
from b2p.io import atomic_path
from b2p.manifests import Snapshot
from b2p.registry import data_dir

DEFAULT_URL = (
    "https://floir.gov/docs-sf/default-source/property-and-casualty/"
    "stability-unit-reports/july-2026-isu-report.pdf"
)
# A guard: the July 2026 PDF was 1,410,972 bytes on 2026-11-09; far below 100 MB.
MAX_PDF_BYTES = 50_000_000
PDF_SECONDS = 120.0
# V32 F1 (lead decision Q3, `estimate`): the FHFC reader's caps, so this reader has
# the same shared bound (b2p.pdf_forms.capped_page_texts). The real July 2026 PDF was
# not measured against them in V32 (no download); a refusal names the cap passed.
MAX_PAGES = 100
MAX_CONTENT = 5_000_000
MAX_PAGE_FONTS = 200
MAX_TEXT = 1_000_000
MAX_FORM_CALLS = 1_000
TITLE = "Average Premiums Charged for Homeowners and Condominium Unit Owners"
_MONEY = r"(\$[\d,]+|N/A)"
_ROW = re.compile(
    rf"^\s*([A-Za-z][A-Za-z .'-]*?)\s+{_MONEY}\s+{_MONEY}\s+{_MONEY}\s+{_MONEY}\s*$"
)
_PAGE_NO = re.compile(r"^\s*(\d{1,3})\s*$")
_AS_OF = re.compile(
    r"data reported in MIR as of\s+([A-Z][a-z]+ \d{1,2}, \d{4})", re.IGNORECASE
)
SCHEMA = pa.schema(
    [
        ("co_no", pa.int16()),
        ("county", pa.string()),
        ("ho_avg_incl_wind", pa.float64()),
        ("ho_avg_ex_wind", pa.float64()),
        ("condo_avg_incl_wind", pa.float64()),
        ("condo_avg_ex_wind", pa.float64()),
        ("printed_page", pa.int16()),
        ("mir_as_of", pa.date32()),
        ("report", pa.string()),
    ]
)


@dataclass(frozen=True)
class Row:
    county: str
    values: tuple[float | None, float | None, float | None, float | None]
    page: int


def _warn(text: str) -> None:
    print(f"oir-premiums: {text}", file=sys.stderr)


def name_key(name: str) -> str:
    """Return a county name's match key: letters only, casefolded, Saint as st."""
    folded = unicodedata.normalize("NFKC", name).casefold()
    folded = re.sub(r"\bsaint\b", "st", folded)
    return re.sub(r"[^a-z]", "", folded)


def _money(text: str) -> float | None:
    return None if text == "N/A" else float(text[1:].replace(",", ""))


def parse_pages(pages: list[str]) -> tuple[list[Row], dt.date]:
    """Return the county rows of the premium table and its MIR as-of date.

    The table starts on the page that holds TITLE and runs while pages hold rows; a
    page's printed number is its first line that is only digits."""
    start = next((i for i, t in enumerate(pages) if TITLE in t), None)
    if start is None:
        raise ValueError(f"no page holds the table {TITLE!r}")
    found = _AS_OF.search(" ".join(pages[start].split()))
    if found is None:
        raise ValueError("the table page names no MIR as-of date")
    as_of = dt.datetime.strptime(found[1], "%B %d, %Y").date()
    rows: list[Row] = []
    for text in pages[start:]:
        lines = text.splitlines()
        printed = next(
            (int(m[1]) for m in map(_PAGE_NO.match, lines) if m is not None), -1
        )
        here = [m for m in map(_ROW.match, lines) if m is not None]
        if not here and rows:
            break
        for m in here:
            values = tuple(_money(m[k]) for k in range(2, 6))
            rows.append(Row(m[1].strip(), values, printed))  # type: ignore[arg-type]
    return rows, as_of


def by_county(rows: list[Row]) -> dict[int, Row]:
    """Return the rows per state pack county number; every county must be there."""
    pack = states.active()
    keys = {name_key(c.name): c.co_no for c in pack.counties}
    out: dict[int, Row] = {}
    for row in rows:
        co_no = keys.get(name_key(row.county))
        if co_no is None:
            raise ValueError(f"table county {row.county!r} is not a state pack county")
        if co_no in out:
            raise ValueError(f"table county {row.county!r} appears twice")
        out[co_no] = row
    missing = sorted(set(keys.values()) - set(out))
    if missing:
        raise ValueError(f"the table lacks counties {missing}")
    return out


def read_pdf(path: Path) -> list[str]:
    """Return each page's text under the shared PDF bound (V32 F1): the %PDF- check,
    the decoding guard, the page, content, font, form-call and text caps and a
    per-operator deadline (b2p.pdf_forms.capped_page_texts)."""
    from b2p.pdf_forms import capped_page_texts

    return capped_page_texts(
        path,
        max_pages=MAX_PAGES,
        max_content=MAX_CONTENT,
        max_page_fonts=MAX_PAGE_FONTS,
        max_text=MAX_TEXT,
        max_seconds=PDF_SECONDS,
        max_form_calls=MAX_FORM_CALLS,
    )


def fetch(out_dir: Path, counties: list[int] | None = None) -> Snapshot:
    """Write out_dir/co_no=NN/part.parquet for each asked county (None: all)."""
    url = os.environ.get("B2P_OIR_PDF_URL", "").strip() or DEFAULT_URL
    root = data_dir()
    dest = safe_child(root, "tmp/oir-premiums.pdf")
    got = dl.download(
        url,
        dest,
        root=root,
        max_bytes=MAX_PDF_BYTES,
        allow_local_http=is_loopback_url(url),
    )
    try:
        pages = read_pdf(got.path)
    finally:
        got.path.unlink(missing_ok=True)  # the PDF never stays
    rows, as_of = parse_pages(pages)
    table = by_county(rows)
    wanted = sorted(table) if counties is None else sorted(set(counties))
    for co_no in wanted:
        if co_no not in table:
            raise DownloadError(f"no OIR row for CO_NO {co_no}")
        row = table[co_no]
        record = {
            "co_no": co_no,
            "county": row.county,
            "ho_avg_incl_wind": row.values[0],
            "ho_avg_ex_wind": row.values[1],
            "condo_avg_incl_wind": row.values[2],
            "condo_avg_ex_wind": row.values[3],
            "printed_page": row.page,
            "mir_as_of": as_of,
            "report": url,
        }
        part = out_dir / f"co_no={co_no:02d}" / "part.parquet"
        part.parent.mkdir(parents=True)
        with atomic_path(part) as temp:
            pq.write_table(pa.Table.from_pylist([record], schema=SCHEMA), temp)
        _warn(f"CO_NO {co_no}, printed page {row.page}")
    return dl.snapshot_of(out_dir, as_of)
