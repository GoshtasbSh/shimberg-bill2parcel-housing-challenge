"""This module keeps the vintage inputs of the backtest (06-DESIGN D-1.38): a backtest
origin t reads only inputs that existed before January 1 of t, so the parcel set is the
DOR Map Data {t-1}F PIN file and the county level comes from Data Book year t-1.
Session V11b made it; V15 (the vintage builder) calls inputs_for_origin, require_before
and sample_label, and the layer fetches store their catalogue in Parquet metadata.

A vintage layer (parcels-mapdata-dor, databook-dor) writes one catalogue per county
partition under the metadata key b2p_vintages: every fetched vintage object with its
URL, raw sha256 and as-of date from the source, and every vintage not fetched with the
reason. The registry turns the catalogue into one data.lock row per vintage object
(lock_rows) and b2p data verify compares those rows with it (verify_rows).

A Data Book workbook is dated per sheet (V11b review round): each County sheet has its
own as-of (its "Data Extract" line, else the portal listing's modified date, else NOT
FOUND), the workbook as-of (its data.lock date) is the max over its sheets, and the
origin rule is applied to every sheet, named <input id>#<sheet> (sheet_inputs).

Session V15 (vintage builder) added the labelled path inputs_with_label (team lead
option b: an as-of problem labels the origin pseudo-out-of-sample instead of raising;
a missing vintage or a later roll year still raises), the sheet scope SHEETS_READ
(lead option i: only the sheets the builder reads are checked) and a catalogue footer
that leaves out defaulted fields (catalogue_json). Its round 2 names missing
pre-registered inputs in the label (D-1.8), refuses a duplicated Census catalogue
entry, uses the BPS 11-month file of t-1 and adds the prior-year NAL layer (PRIOR_NAL).
Round 3 reads the annual BPS file of t-1 for origins 2020 to 2022 (census_files).
"""

from __future__ import annotations

import datetime as dt
import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

if TYPE_CHECKING:
    import pyarrow as pa  # type: ignore[import-untyped]

    from b2p.datalock import DataLock, LockRow, Pin

METADATA_KEY = b"b2p_vintages"
NOT_FOUND: Literal["NOT FOUND"] = "NOT FOUND"
PARCELS = "parcels-mapdata-dor"
DATABOOK = "databook-dor"
DATABOOK_FILES = ("just_value", "millage_taxes_levied", "new_construction")
CENSUS = "census-vintages"  # V15: ACS county lines and BPS county files by vintage
PRIOR_NAL = "nal-prior-dor"  # V15: prior-year NAL rolls, Alachua rows (2023F only)
# V20 WP2 (W1-12): the fit-year vintage inputs, H.15 bank prime of t-1 and the NFIP
# policies in force at the end of t-1 (one layer, its own licence text).
FIT = "fit-vintages"
# V20 WP2 (STATUS "V20 ACS 2018-2020 (A2)"): the ACS 5-year lines 2018 to 2020, whose
# table-based files answer 404, from the keyless sequence-based summary files.
SEQ = "census-seq-vintages"
# V20 WP3 (STATUS "V20 WP3 decisions" Q-W3-3): the Census PEP county housing-unit
# estimates, H0 of the stock-row numerator match (06-DESIGN D-1.4).
PEP = "housing-units-pep"
FIT_FILES = (("h15-prime", 1), ("nfip-flood", 1))
# V15 (D-1.38): (file, years back from the origin) of the Census vintage inputs: ACS
# 5-year ending t-2 (B25031, B25111) and the BPS county file of t-1 year to date
# through November (co<yy>11y.txt, "11-month"; team lead 2026-11-09, STATUS Decisions
# "V15 BPS file": posted before January 1 of t). Round 3 (team lead 2026-11-09, STATUS
# "V15 BPS 2020-2022"): co1911y.txt to co2111y.txt have no Alachua line, so origins
# 2020 to 2022 read the annual t-1 file (co<yyyy>a.txt), posted after January 1 of t
# and so named as a later input in the pseudo-out-of-sample label.
CENSUS_FILES = (("acs5-b25031", 2), ("acs5-b25111", 2), ("bps-11month", 1))
ANNUAL_BPS_ORIGINS = frozenset({2020, 2021, 2022})


def census_files(origin_year: int) -> tuple[tuple[str, int], ...]:
    """Return (file, years back) of an origin's Census inputs: CENSUS_FILES, with the
    annual BPS file in place of the 11-month one for ANNUAL_BPS_ORIGINS (round 3)."""
    if origin_year not in ANNUAL_BPS_ORIGINS:
        return CENSUS_FILES
    return tuple(
        ("bps-annual", back) if file == "bps-11month" else (file, back)
        for file, back in CENSUS_FILES
    )


_STRICT = ConfigDict(extra="forbid", allow_inf_nan=False, frozen=True)

AsOf = dt.date | Literal["NOT FOUND"]
Scope = Literal["all", "read"]

# Lead option (i), V15: the County sheets the vintage builder reads from each Data
# Book workbook, so the only sheets the origin rule checks on the labelled path.
# just_value: the "{year} Real Property Just Value" column of the "Just Value All
# Property Types" sheet (parcels are real property; the Real Property Just Value sheet
# repeats the same number but was re-uploaded for 2022 without its extract line).
# millage_taxes_levied: "Total Millage Rate" and "Sub Total (County Wide Millage)" of
# the "Millage Rates" sheet (the rate in mills; Taxes Levied is dollars, not a rate).
# new_construction: the "{year}" column of the "Just Value New Construction" sheet.
SHEETS_READ: dict[str, tuple[str, ...]] = {
    "just_value": ("Just Value All Property Types",),
    "millage_taxes_levied": ("Millage Rates",),
    "new_construction": ("Just Value New Construction",),
}


class LaterVintage(ValueError):
    """An input's as-of date is on or after January 1 of the origin, or not known."""


class MissingVintage(LookupError):
    """The D-1.38 vintage of an input was not fetched; nothing stands in for it."""


class DuplicateVintage(ValueError):
    """A catalogue lists one vintage object more than once; none of them is used."""


class SheetAsOf(BaseModel):
    """The as-of date of one County sheet of a Data Book workbook and its source."""

    model_config = _STRICT

    sheet: str
    asof: AsOf
    asof_source: Literal["data extract line", "portal modified date", "NOT FOUND"]
    asof_evidence: str  # the cell and its text, or the listing URL, field and date
    rows: int = Field(ge=0)  # tidy rows the sheet gave

    @model_validator(mode="after")
    def _source_matches(self) -> SheetAsOf:
        if (self.asof == NOT_FOUND) != (self.asof_source == NOT_FOUND):
            raise ValueError(f"sheet {self.sheet!r}: as-of and its source disagree")
        return self


class SupportFile(BaseModel):
    """A raw file a vintage object was read through (V20: the ACS sequence lookup and
    geography file), deleted after parsing; data.lock keeps a row with its sha256."""

    model_config = _STRICT

    source: str = Field(pattern=r"^[a-z0-9][a-z0-9-]*$")  # its data.lock source
    url: str
    bytes: int = Field(ge=0)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")  # of the raw file as downloaded
    asof: AsOf


class VintageInput(BaseModel):
    """One fetched vintage object: a Map Data PIN zip or one Data Book workbook."""

    model_config = _STRICT

    input_id: str = Field(pattern=r"^[a-z0-9][a-z0-9-]*$")  # its data.lock source
    layer: str
    kind: Literal[
        "mapdata-pin",
        "databook",
        "acs-county-line",
        "bps-annual",
        "bps-11month",
        "nal-roll",
        "h15-month",
        "nfip-window",
        "pep-housing-units",
    ]
    vintage: str  # 2019F (Map Data folder) or 2019 (Data Book year)
    roll_year: int
    file: str  # pin, just_value, millage_taxes_levied or new_construction
    url: str
    bytes: int = Field(ge=0)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")  # of the raw file as downloaded
    asof: AsOf
    asof_evidence: str
    rows: int = Field(ge=0)
    distinct_ids: int = Field(ge=0)
    portal_modified: str = ""  # the portal listing's TimeLastModified, not the as-of
    http_last_modified: str = ""  # the Last-Modified header, not the as-of
    details: dict[str, str | int | list[str]] = Field(default_factory=dict)
    sheets: list[SheetAsOf] = Field(default_factory=list)  # databook: one per sheet
    support: list[SupportFile] = Field(default_factory=list)  # V20: lookup, geo file

    @model_validator(mode="after")
    def _asof_is_max_of_sheets(self) -> VintageInput:
        """The workbook as-of must be NOT FOUND when a sheet's is, else the max over
        its sheets; the sheet rows must add up to the workbook rows."""
        if not self.sheets:
            return self
        dates = [s.asof for s in self.sheets]
        known = [d for d in dates if isinstance(d, dt.date)]
        want: AsOf = NOT_FOUND if len(known) < len(dates) else max(known)
        if self.asof != want:
            raise ValueError(
                f"{self.input_id}: as-of {self.asof} is not the max over its sheets "
                f"({want}; NOT FOUND when a sheet is)"
            )
        if sum(s.rows for s in self.sheets) != self.rows:
            raise ValueError(
                f"{self.input_id}: sheet rows do not add up to {self.rows}"
            )
        return self


class SkippedVintage(BaseModel):
    """A vintage the fetch did not take, with the reason (NOT FOUND, over the cap)."""

    model_config = _STRICT

    layer: str
    vintage: str
    file: str
    reason: str
    url: str | None
    bytes: int | None


class Catalogue(BaseModel):
    model_config = _STRICT

    inputs: list[VintageInput]
    skipped: list[SkippedVintage]


def cutoff(origin_year: int) -> dt.date:
    """Return January 1 of the origin year: an input must be dated before it."""
    return dt.date(origin_year, 1, 1)


def _known(asof: AsOf | None) -> dt.date | None:
    return asof if isinstance(asof, dt.date) else None


def require_before(input_id: str, vintage_asof: AsOf | None, origin_year: int) -> None:
    """Raise LaterVintage unless the input's as-of date is before January 1 of the
    origin year; an unknown date (None or NOT FOUND) is refused (fail closed)."""
    known = _known(vintage_asof)
    if known is None:
        raise LaterVintage(
            f"{input_id}: as-of date NOT FOUND, so it is refused for origin "
            f"{origin_year} (fail closed)"
        )
    if known >= cutoff(origin_year):
        raise LaterVintage(
            f"{input_id}: as-of date {known.isoformat()} is not before "
            f"{cutoff(origin_year).isoformat()}, the start of origin {origin_year}"
        )


def sheet_inputs(item: VintageInput) -> list[tuple[str, AsOf]]:
    """Return (id, as-of) of what the origin rule checks: each sheet of a Data Book
    workbook as <input id>#<sheet>, else the vintage object itself."""
    if item.kind == "databook":
        return [(f"{item.input_id}#{s.sheet}", s.asof) for s in item.sheets]
    return [(item.input_id, item.asof)]


def read_sheet_inputs(item: VintageInput) -> list[tuple[str, AsOf]]:
    """Return (id, as-of) of what the builder reads (SHEETS_READ): for a Data Book
    workbook only its read sheets, each with its own as-of (a blank extract line never
    takes another sheet's line); a read sheet the catalogue lacks is NOT FOUND."""
    if item.kind != "databook":
        return sheet_inputs(item)
    have = {s.sheet: s.asof for s in item.sheets}
    return [
        (f"{item.input_id}#{name}", have.get(name, NOT_FOUND))
        for name in SHEETS_READ.get(item.file, ())
    ]


def _checked(item: VintageInput, scope: Scope) -> list[tuple[str, AsOf]]:
    return read_sheet_inputs(item) if scope == "read" else sheet_inputs(item)


def require_roll_year(item: VintageInput, origin_year: int) -> None:
    """Raise LaterVintage when the vintage's roll year is later than origin - 1, or a
    Data Book workbook has no per-sheet as-of: these never become a label."""
    if item.roll_year > origin_year - 1:
        raise LaterVintage(
            f"{item.input_id}: roll year {item.roll_year} is later than "
            f"{origin_year - 1}, the latest roll origin {origin_year} may read"
        )
    if item.kind == "databook" and not item.sheets:
        raise LaterVintage(
            f"{item.input_id}: no per-sheet as-of in the catalogue, so it is refused "
            f"for origin {origin_year} (fail closed; re-fetch databook-dor)"
        )


def require_vintage(item: VintageInput, origin_year: int, scope: Scope = "all") -> None:
    """Apply the D-1.38 rule to one vintage: its roll year is at most origin - 1 and
    its as-of date is before the origin (both must hold). A Data Book workbook is
    checked sheet by sheet; the error names every refused sheet, and a workbook with
    no per-sheet as-of (a catalogue from before the review round) is refused. scope
    "read" (V15) checks only the sheets the builder reads (SHEETS_READ)."""
    require_roll_year(item, origin_year)
    refused = []
    for input_id, asof in _checked(item, scope):
        try:
            require_before(input_id, asof, origin_year)
        except LaterVintage as err:
            refused.append(str(err))
    if refused:
        raise LaterVintage("; ".join(refused))


def later_inputs(
    origin_year: int, inputs: Iterable[tuple[str, AsOf | None]]
) -> list[str]:
    """Return, in order, the inputs dated on or after the origin or not dated."""
    found = []
    for input_id, asof in inputs:
        known = _known(asof)
        if known is None or known >= cutoff(origin_year):
            found.append(input_id)
    return found


def sample_label(
    origin_year: int,
    inputs: Iterable[tuple[str, AsOf | None]],
    missing: Sequence[str] = (),
) -> str:
    """Return out-of-sample only when no input is later and none is missing; else
    pseudo-out-of-sample naming the later inputs and, apart, the missing pre-registered
    inputs (D-1.8, V15 round 2): "pseudo-out-of-sample (later inputs: a; missing
    inputs: b)", each part only when it has a name."""
    later = later_inputs(origin_year, inputs)
    parts = [f"later inputs: {', '.join(later)}"] if later else []
    parts += [f"missing inputs: {', '.join(missing)}"] if missing else []
    if not parts:
        return "out-of-sample"
    return f"pseudo-out-of-sample ({'; '.join(parts)})"


def _wanted(origin_year: int) -> list[tuple[str, str, str]]:
    """Return (layer, vintage, file) of the D-1.38 inputs of an origin."""
    year = origin_year - 1
    wanted = [(PARCELS, f"{year}F", "pin")]
    return wanted + [(DATABOOK, str(year), f) for f in DATABOOK_FILES]


def _pick(origin_year: int, cats: Mapping[str, Catalogue]) -> list[VintageInput]:
    """Return the D-1.38 vintages of an origin; MissingVintage when one is absent."""
    chosen = []
    for layer, vintage, file in _wanted(origin_year):
        cat = cats.get(layer)
        hits = [
            v
            for v in (cat.inputs if cat else [])
            if (v.vintage, v.file) == (vintage, file)
        ]
        if len(hits) != 1:
            why = [
                s.reason
                for s in (cat.skipped if cat else [])
                if (s.vintage, s.file) == (vintage, file)
            ]
            detail = f": {'; '.join(why)}" if why else ""
            raise MissingVintage(
                f"{layer} {vintage} {file} is not fetched for origin {origin_year}"
                f"{detail}; no other vintage stands in"
            )
        chosen.append(hits[0])
    return chosen


def census_for_origin(
    origin_year: int, catalogues: Mapping[str, Catalogue]
) -> tuple[list[VintageInput], list[tuple[str, str]]]:
    """Return the Census vintage inputs of an origin (census_files) that were fetched,
    each held to the roll-year rule, and (file and vintage, reason) for each one that
    was not: the builder leaves it NOT DONE, another vintage never stands in. An ACS
    vintage census-vintages lacks is read from census-seq-vintages (V20, the same
    vintage from another file layout, never another vintage); one in both layers is
    refused (DuplicateVintage)."""
    files = census_files(origin_year)
    found, missing = layer_for_origin(origin_year, catalogues, CENSUS, files)
    acs = [(f, b) for f, b in files if f.startswith("acs5-")]
    extra, _ = layer_for_origin(origin_year, catalogues, SEQ, acs)
    have = {(v.file, v.vintage) for v in found}
    both = sorted(f"{v.file} {v.vintage}" for v in extra if (v.file, v.vintage) in have)
    if both:
        raise DuplicateVintage(
            f"{', '.join(both)} listed in both {CENSUS} and {SEQ} for origin "
            f"{origin_year}; refused (one layout per vintage)"
        )
    filled = {f"{CENSUS} {v.file} {v.vintage}" for v in extra}
    return found + extra, [(m, r) for m, r in missing if m not in filled]


def fit_for_origin(
    origin_year: int, catalogues: Mapping[str, Catalogue]
) -> tuple[list[VintageInput], list[tuple[str, str]]]:
    """Return the fit-year vintage inputs of an origin (FIT_FILES, V20) as
    census_for_origin does: found ones held to the roll-year rule, the rest named."""
    return layer_for_origin(origin_year, catalogues, FIT, FIT_FILES)


def layer_for_origin(
    origin_year: int,
    catalogues: Mapping[str, Catalogue],
    layer: str,
    files: Sequence[tuple[str, int]],
) -> tuple[list[VintageInput], list[tuple[str, str]]]:
    """Return the inputs of one vintage layer an origin reads ((file, years back)),
    and (layer file vintage, reason) for each one not fetched."""
    cat = catalogues.get(layer)
    found, missing = [], []
    for file, back in files:
        vintage = str(origin_year - back)
        hits = [
            v
            for v in (cat.inputs if cat else [])
            if (v.vintage, v.file) == (vintage, file)
        ]
        if len(hits) > 1:
            raise DuplicateVintage(
                f"{layer} {file} {vintage} is listed {len(hits)} times in the "
                f"catalogue for origin {origin_year}; refused (re-fetch {layer})"
            )
        if len(hits) == 1:
            require_roll_year(hits[0], origin_year)
            found.append(hits[0])
            continue
        why = [
            s.reason
            for s in (cat.skipped if cat else [])
            if (s.vintage, s.file) == (vintage, file)
        ]
        missing.append((f"{layer} {file} {vintage}", "; ".join(why) or "not fetched"))
    return found, missing


@dataclass(frozen=True)
class OriginInputs:
    """The accepted D-1.38 inputs of an origin with what the rule checked and the
    sample label (team lead option b, V15)."""

    origin: int
    inputs: list[VintageInput]
    checked: list[tuple[str, AsOf]]  # every checked id (sheet ids for Data Book)
    later: list[str]  # the checked ids dated on or after the origin, or undated
    label: str
    missing: list[str] = field(default_factory=list)  # pre-registered, not fetched


def inputs_with_label(
    origin_year: int,
    catalogues: Mapping[str, Catalogue] | None = None,
    extra: Sequence[tuple[str, AsOf | None]] = (),
    scope: Scope = "read",
    missing: Sequence[str] = (),
) -> OriginInputs:
    """Return the D-1.38 inputs of an origin plus its sample label, never raising for
    an as-of problem: a later or undated input (a read sheet for Data Book, scope
    "read") is named in the pseudo-out-of-sample label instead. A missing vintage
    (MissingVintage) and a later roll year (LaterVintage) still raise, so nothing ever
    stands in. extra adds the as-of of other inputs (ACS, BPS) to the label; missing
    names the pre-registered inputs that were not fetched (H.15, NFIP, an absent
    Census vintage), which make the label pseudo-out-of-sample too (D-1.8)."""
    cats = dict(catalogues) if catalogues is not None else read_catalogues()
    chosen = _pick(origin_year, cats)
    checked: list[tuple[str, AsOf]] = []
    for item in chosen:
        require_roll_year(item, origin_year)
        checked += _checked(item, scope)
    checked += [(i, NOT_FOUND if a is None else a) for i, a in extra]
    return OriginInputs(
        origin=origin_year,
        inputs=chosen,
        checked=checked,
        later=later_inputs(origin_year, checked),
        label=sample_label(origin_year, checked, missing),
        missing=list(missing),
    )


def inputs_for_origin(
    origin_year: int,
    catalogues: Mapping[str, Catalogue] | None = None,
    scope: Scope = "all",
) -> list[VintageInput]:
    """Return the D-1.38 inputs of an origin (parcel set {t-1}F, the three Data Book
    files of year t-1), each checked by require_vintage (strict: an as-of problem
    raises LaterVintage). A vintage not in the catalogue raises MissingVintage (with
    the fetch's reason when it skipped it); another vintage never stands in.
    catalogues defaults to the pinned data; scope "read" checks only SHEETS_READ."""
    cats = dict(catalogues) if catalogues is not None else read_catalogues()
    chosen = _pick(origin_year, cats)
    for item in chosen:
        require_vintage(item, origin_year, scope)
    return chosen


def catalogue_json(catalogue: Catalogue) -> str:
    """Return the footer text of a catalogue: sorted keys, and fields at their default
    left out (V15), so adding a defaulted field never changes an old layer's bytes;
    read_catalogue_file validates footers written with or without them."""
    return json.dumps(
        catalogue.model_dump(mode="json", exclude_defaults=True), sort_keys=True
    )


def with_catalogue(schema: pa.Schema, catalogue: Catalogue) -> pa.Schema:
    """Return schema with the catalogue in its metadata (key b2p_vintages)."""
    body = catalogue_json(catalogue)
    return schema.with_metadata({**(schema.metadata or {}), METADATA_KEY: body})


def read_catalogue_file(path: Path) -> Catalogue | None:
    """Return the catalogue of one Parquet file, None when it has none or is absent."""
    import pyarrow.parquet as pq  # type: ignore[import-untyped]  # loaded when used

    if not path.is_file():
        return None
    meta = pq.read_schema(path).metadata or {}
    if METADATA_KEY not in meta:
        return None
    try:
        return Catalogue.model_validate_json(meta[METADATA_KEY])
    except ValidationError as err:
        raise ValueError(f"{path}: unreadable vintage catalogue: {err}") from None


def _partitions(folder: Path) -> list[tuple[int, Path]]:
    from b2p.store import partitions  # store imports datalock, which imports this

    return [(int(p.parent.name.removeprefix("co_no=")), p) for p in partitions(folder)]


def read_catalogues(
    data: Path | None = None,
    pin: Pin | None = None,
    layers: tuple[str, ...] = (PARCELS, DATABOOK),
    co_no: int = 11,
) -> dict[str, Catalogue]:
    """Return the catalogue of county co_no (default 11, Alachua) of each vintage
    layer in the pinned data; the builder adds CENSUS (V15), inputs_for_origin reads
    only what it checks."""
    from b2p.datalock import layer_dir

    found = {}
    for layer in layers:
        for part_co, part in _partitions(layer_dir(layer, data, pin)):
            cat = read_catalogue_file(part)
            if part_co == co_no and cat is not None:
                found[layer] = cat
    return found


def locked_sha(input_id: str, county_fips: str = "12001") -> str | None:
    """Return the sha256 data.lock holds for a vintage object, None when it has none:
    a vintage is a fixed past file, so a re-fetch must bring the same bytes."""
    from b2p.datalock import current_rows, lock_path, read_lock

    row = current_rows(read_lock(lock_path())).get((input_id, county_fips))
    return None if row is None else row.sha256


def lock_rows(folder: Path, layer_id: str, licence_text: str) -> list[LockRow]:
    """Return one data.lock row per vintage object in a fetched layer folder: source
    the input id, url the file's own URL, last_edit_date its as-of date from the
    source (NOT FOUND when none), sha256 of the raw file. [] when it has none."""
    from b2p.datalock import LockRow
    from b2p.manifests import classify_licence
    from b2p.store import COUNTY_FIPS

    now = dt.datetime.now(dt.UTC).replace(microsecond=0)
    rows = []
    seen: dict[str, str] = {}  # support source -> sha256 (one row per raw file)
    for co_no, part in _partitions(folder):
        cat = read_catalogue_file(part)
        for item in cat.inputs if cat else []:
            if not item.input_id.startswith(f"{layer_id}-"):
                raise ValueError(
                    f"{part}: vintage {item.input_id} is not named for {layer_id}"
                )
            rows.append(
                LockRow(
                    source=item.input_id,
                    county_fips=COUNTY_FIPS[co_no],
                    url=item.url,
                    last_edit_date=item.asof,
                    rows=item.rows,
                    distinct_ids=item.distinct_ids,
                    sha256=item.sha256,
                    licence_text=licence_text,
                    licence_class=classify_licence(licence_text),
                    fetched_at=now,
                )
            )
            for f in item.support:
                if not f.source.startswith(f"{layer_id}-"):
                    raise ValueError(f"{part}: support {f.source} is not named for "
                                     f"{layer_id}")  # fmt: skip
                if f.source in seen:
                    if seen[f.source] != f.sha256:
                        raise ValueError(f"{part}: support {f.source} has two shas")
                    continue
                seen[f.source] = f.sha256
                rows.append(
                    LockRow(
                        source=f.source, county_fips=COUNTY_FIPS[co_no], url=f.url,
                        last_edit_date=f.asof, rows=0, distinct_ids=0,
                        sha256=f.sha256, licence_text=licence_text,
                        licence_class=classify_licence(licence_text), fetched_at=now,
                    )
                )  # fmt: skip
    return rows


_COMPARED = ("url", "last_edit_date", "rows", "distinct_ids", "sha256")


def verify_rows(lock: DataLock, data: Path, pin: Pin) -> list[str]:
    """Return one line per vintage object of the current generation whose data.lock
    row is missing or differs (url, as-of date, rows, ids, sha256)."""
    from b2p.datalock import current_rows, gen_entries, layer_dir

    if pin.gen is None:
        return []
    current = current_rows(lock)
    problems = []
    for layer in sorted(gen_entries(pin.gen)):
        folder = layer_dir(layer, data, pin)
        expected = lock_rows(folder, layer, "x")
        for want in expected:
            have = current.get((want.source, want.county_fips))
            label = f"{want.source} {want.county_fips}"
            if have is None:
                problems.append(f"{label}: vintage object has no data.lock row")
                continue
            for name in _COMPARED:
                if str(getattr(have, name)) != str(getattr(want, name)):
                    problems.append(
                        f"{label}: data.lock {name} {getattr(have, name)} but the "
                        f"{layer} catalogue says {getattr(want, name)}"
                    )
    return problems
