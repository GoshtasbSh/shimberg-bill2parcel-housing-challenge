"""This script turns the hand table rules.yaml (today's zoning, ADU and parking rules
per Alachua jurisdiction x zoning district, D-1.40, D-1.22, D-1.28) into Parquet.

It checks every district and field (a cited value needs its ordinance section, URL and
access date; NOT FOUND has no value and a reason; ADU status is one of four words),
expands each district to one row per zoning-verified zone code and field and writes
co_no=11/part.parquet. Session V11a made it; b2p data fetch zoning-rules --counties 11
runs it, and it downloads nothing. Step 2 session C (team lead 2026-11-28) added the
other counties: on the statewide server (B2P_STATEWIDE=1) a county's table is
counties/<fips>.yaml, made from the data collector's CSV by tools/zoning_csv.py; a
county without one is skipped (its parcels keep the zoning-proxy fallback).
"""

import datetime as dt
import re
from pathlib import Path
from typing import Annotated, Literal

import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.parquet as pq  # type: ignore[import-untyped]
from b2p import fetch_scope
from b2p.download import snapshot_of
from b2p.manifests import Snapshot
from b2p.options import BY_NAME
from b2p.rules import read_yaml
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

TABLE = Path(__file__).with_name("rules.yaml")
# Step 2 C: the other counties' tables, counties/<county fips>.yaml.
COUNTY_TABLES = Path(__file__).with_name("counties")
LAYER = "zoning-rules"
# A jurisdiction key of another county (tools/zoning_csv.py): its fips, a colon and
# its order in the collector's table ("12003:01"); Alachua keeps the ZONECODE prefixes.
OTHER_KEY = re.compile(r"^12\d{3}:\d{2}$")
CLASSES = Path(__file__).parent.parent / "zoning-verified" / "classes.yaml"
ALACHUA = 11  # DOR CO_NO; 2026 NAL/SDF/NAP Users Guide, Field 1 county numbers
ALACHUA_FIPS = "12001"
# The ZONECODE prefixes of the Alachua ZoningCountyWide layer (layers/zoning-verified),
# one per jurisdiction: the county (unincorporated, s.125.01055) and the nine cities.
JURISDICTIONS: dict[str, str] = {
    "0100": "Alachua County (unincorporated)",
    "0101": "City of Alachua",
    "0102": "Archer",
    "0103": "Gainesville",
    "0104": "Hawthorne",
    "0105": "High Springs",
    "0106": "La Crosse",
    "0107": "Micanopy",
    "0108": "Newberry",
    "0109": "Waldo",
}
FieldName = Literal[
    "min_lot_size",
    "front_setback",
    "side_setback",
    "rear_setback",
    "max_height",
    "min_density",
    "max_density",
    "max_far",
    "adu_status",
    "adu_limits",
    "parking_sf",
    "parking_adu",
    "parking_mf",
    "max_units_by_right",
    "lot_coverage_max",
    "approval_by_right",
    "sf_detached_by_right",
    "permitted_options",
]
# V11e WP2b: optional fields, present only where read (a quoted use table saying a
# single-family dwelling is permitted by right, "true", or not, "false").
# V11e b1 (lead decision 2026-11-16): permitted_options, the unit options a quoted
# use table permits in the district, comma separated (b2p.options names); every
# other option is not allowed there.
OPTIONAL_FIELDS: tuple[str, ...] = ("sf_detached_by_right", "permitted_options")
FIELDS: tuple[str, ...] = tuple(
    f
    for f in FieldName.__args__  # type: ignore[attr-defined]
    if f not in OPTIONAL_FIELDS
)
# D-1.40: ADUs today are one of these four, and only from a found ordinance; a NOT FOUND
# adu_status reads as unknown.
ADU_WORDS = frozenset({"allowed", "allowed with limits", "not allowed", "unknown"})
Text = Annotated[str, StringConstraints(min_length=1)]
Https = Annotated[str, StringConstraints(pattern=r"^https://\S+$")]
_STRICT = ConfigDict(extra="forbid", allow_inf_nan=False, frozen=True)


def _key_ok(key: str) -> bool:
    """An Alachua ZONECODE prefix (JURISDICTIONS) or another county's key."""
    return key in JURISDICTIONS or OTHER_KEY.fullmatch(key) is not None


class Rule(BaseModel):
    """One field of one district: a cited value, or NOT FOUND with the reason."""

    model_config = _STRICT

    status: Literal["cited", "NOT FOUND"]
    value: Text | None = None
    number: float | None = None
    unit: Text | None = None
    section: Text | None = None
    url: Https | None = None
    access_date: dt.date | None = None
    reason: Text | None = None
    # V11d: "none" on max_units_by_right only, beside a quote (value) showing the
    # district sets no dwelling count per lot; density x lot area then governs.
    per_lot_cap: Literal["none"] | None = None
    # V11e WP3a: "none" on lot_coverage_max only, beside a quote (value) showing the
    # district sets no (residential) lot coverage maximum; setbacks then bound the
    # footprint, or the whole lot where they are NOT FOUND (labelled).
    coverage: Literal["none"] | None = None
    # V11d: max_units_by_right only, beside a quote (value, note or reason) of the
    # cited per-building unit limit (Gainesville U2 small-scale multi-family 2 to 4
    # per building); options of larger multi-unit buildings are not allowed.
    per_building_max: float | None = Field(default=None, gt=0)
    checked_url: Https | None = None
    note: Text | None = None
    rechecked: Text | None = None
    prep_line: int | None = None

    @model_validator(mode="after")
    def _fits_status(self) -> "Rule":
        if self.per_building_max is not None:
            text = f"{self.value or ''} {self.note or ''} {self.reason or ''}"
            if '"' not in text:
                raise ValueError("per_building_max needs a quote of the cited limit")
        if self.status == "cited":
            if None in (self.value, self.section, self.url, self.access_date):
                raise ValueError(
                    "a cited value needs value, section, url and access_date"
                )
            if self.reason is not None:
                raise ValueError("a cited value has no NOT FOUND reason")
            if self.per_lot_cap is not None and self.number is not None:
                raise ValueError("per_lot_cap none is a quote, never a number")
            if self.per_lot_cap is not None and not str(self.value).strip():
                raise ValueError("per_lot_cap none needs a quote, not blank text")
            if self.coverage is not None and self.number is not None:
                raise ValueError("coverage none is a quote, never a number")
            if self.coverage is not None and not str(self.value).strip():
                raise ValueError("coverage none needs a quote, not blank text")
            if self.number is not None:
                plain = str(self.value).replace(",", "")
                try:
                    same = float(plain) == self.number
                except ValueError:
                    same = False
                if not same:
                    raise ValueError(
                        f"number {self.number} is not value {self.value!r}"
                    )
        else:
            given = (
                self.value,
                self.number,
                self.unit,
                self.section,
                self.url,
                self.per_lot_cap,
                self.coverage,
            )
            if any(v is not None for v in given):
                raise ValueError(
                    "a NOT FOUND field has no value, unit, section, url, per_lot_cap "
                    "or coverage"
                )
            if self.reason is None:
                raise ValueError("a NOT FOUND field needs a reason")
        return self


class District(BaseModel):
    """One zoning district of one jurisdiction with all sixteen fields."""

    model_config = _STRICT

    jurisdiction: Text
    district: Text
    name: Text
    zone_codes: tuple[Text, ...]
    code_version: Text
    fields: dict[FieldName, Rule]

    @model_validator(mode="after")
    def _complete(self) -> "District":
        if not _key_ok(self.jurisdiction):
            raise ValueError(f"unknown jurisdiction key {self.jurisdiction!r}")
        missing = [f for f in FIELDS if f not in self.fields]
        if missing:
            raise ValueError(f"{self.district}: fields {missing} are missing")
        building = [n for n, r in self.fields.items() if r.per_building_max is not None]
        if building not in ([], ["max_units_by_right"]):
            raise ValueError(
                f"{self.district}: per_building_max is for max_units_by_right only"
            )
        capped = [n for n, r in self.fields.items() if r.per_lot_cap is not None]
        if capped not in ([], ["max_units_by_right"]):
            raise ValueError(
                f"{self.district}: per_lot_cap is for max_units_by_right only, not "
                f"{[n for n in capped if n != 'max_units_by_right']}"
            )
        covered = [n for n, r in self.fields.items() if r.coverage is not None]
        if covered not in ([], ["lot_coverage_max"]):
            raise ValueError(
                f"{self.district}: coverage none is for lot_coverage_max only, not "
                f"{[n for n in covered if n != 'lot_coverage_max']}"
            )
        sf = self.fields.get("sf_detached_by_right")
        cited = sf is not None and sf.status == "cited"
        if cited and sf.value not in ("true", "false"):  # type: ignore[union-attr]
            raise ValueError(
                f"{self.district}: sf_detached_by_right is true or false, not "
                f"{sf.value!r}"
            )
        listed = self.fields.get("permitted_options")
        if listed is not None and listed.status == "cited":
            names = [s.strip() for s in str(listed.value).split(",")]
            unknown = [s for s in names if s not in BY_NAME]
            if not all(names) or unknown:
                raise ValueError(
                    f"{self.district}: permitted_options lists unknown options "
                    f"{unknown or names}; use {sorted(BY_NAME)}"
                )
        adu = self.fields["adu_status"]
        if adu.status == "cited" and adu.value not in ADU_WORDS:
            raise ValueError(
                f"{self.district}: adu_status {adu.value!r} is not one of "
                f"{sorted(ADU_WORDS)}"
            )
        return self


class ZoningMap(BaseModel):
    model_config = _STRICT

    url: Https
    checked_url: Https
    access_date: dt.date
    licence_class: Literal["unknown"]
    note: Text


class Jurisdiction(BaseModel):
    model_config = _STRICT

    key: Text
    name: Text
    # Step 2 C: another county's jurisdiction may have no cited map (NOT FOUND).
    zoning_map: ZoningMap | None = None

    @model_validator(mode="after")
    def _known(self) -> "Jurisdiction":
        if self.key in JURISDICTIONS:
            if JURISDICTIONS[self.key] != self.name or self.zoning_map is None:
                raise ValueError(f"unknown jurisdiction {self.key!r} {self.name!r}")
        elif OTHER_KEY.fullmatch(self.key) is None:
            raise ValueError(f"unknown jurisdiction {self.key!r} {self.name!r}")
        return self


class ParkingStall(BaseModel):
    """A jurisdiction's cited minimum surface parking stall (V11e WP2), in ft."""

    model_config = _STRICT

    jurisdiction: Text
    width_ft: float = Field(gt=0)
    depth_ft: float = Field(gt=0)
    # WP2c: the two-way drive aisle at 90 degrees; half of it per space when shared
    # by two rows of stalls (estimate), for spaces above 4 units.
    aisle_ft: float | None = Field(default=None, gt=0)
    section: Text
    url: Https
    access_date: dt.date
    quote: Text

    @model_validator(mode="after")
    def _known(self) -> "ParkingStall":
        if not _key_ok(self.jurisdiction):
            raise ValueError(f"unknown jurisdiction key {self.jurisdiction!r}")
        if '"' not in self.quote:
            raise ValueError("a parking stall needs a quote of the code")
        return self


class Compatibility(BaseModel):
    """A cited development-compatibility rule (V11e WP3 rest; Gainesville Sec. 30-4.8):
    lots of the jurisdiction within distance_ft of a neighbour-district parcel take at
    most units_per_building_max units per building and stories_max stories."""

    model_config = _STRICT

    jurisdiction: Text
    neighbour_codes: tuple[Text, ...] = Field(min_length=1)
    distance_ft: float = Field(gt=0)
    units_per_building_max: float = Field(gt=0)
    stories_max: float = Field(gt=0)
    height_ft_max: float | None = Field(default=None, gt=0)
    section: Text
    url: Https
    access_date: dt.date
    quote: Text

    @model_validator(mode="after")
    def _known_jurisdiction(self) -> "Compatibility":
        if not _key_ok(self.jurisdiction):
            raise ValueError(f"unknown jurisdiction key {self.jurisdiction!r}")
        return self


class StoryHeight(BaseModel):
    """The labelled estimate of feet per residential story (V11e WP3 rest): a height
    cited in feet only becomes floor(feet / value) stories; sensitivity is the sweep."""

    model_config = _STRICT

    value: float = Field(gt=0)
    sensitivity: float = Field(gt=0)
    kind: Literal["estimate"]
    note: Text


class RulesTable(BaseModel):
    model_config = _STRICT

    # Step 2 C: the county the table covers (Alachua's rules.yaml leaves it out).
    county_fips: Annotated[str, StringConstraints(pattern=r"^12\d{3}$")] = ALACHUA_FIPS
    researched_on: dt.date
    checked_on: dt.date
    jurisdictions: tuple[Jurisdiction, ...]
    districts: tuple[District, ...]
    # V11e WP2: cited stall sizes; a jurisdiction not listed has none (NOT FOUND).
    parking_stalls: tuple[ParkingStall, ...] = ()
    # V11e WP3 rest: cited compatibility rules and the feet-per-story estimate (none:
    # a height cited in feet only stays without a story count).
    compatibility: tuple[Compatibility, ...] = ()
    story_height_ft: StoryHeight | None = None


def verified_codes(path: Path = CLASSES) -> set[str]:
    """Return every ZONECODE that layers/zoning-verified/classes.yaml maps."""
    codes = read_yaml(path)["codes"]
    if not isinstance(codes, dict):
        raise ValueError(f"{path.name} has no codes mapping")
    return {str(code) for code in codes}


def read_table(path: Path = TABLE, classes: Path = CLASSES) -> RulesTable:
    """Return the checked table; raise ValueError on a duplicate or unknown key."""
    table = RulesTable.model_validate(read_yaml(path))
    keys = [j.key for j in table.jurisdictions]
    if len(keys) != len(set(keys)):
        raise ValueError(f"a jurisdiction appears twice in {path.name}")
    alachua = table.county_fips == ALACHUA_FIPS
    if any((k in JURISDICTIONS) != alachua for k in keys):
        raise ValueError(f"{path.name}: jurisdiction keys of another county")
    if not alachua and any(not k.startswith(table.county_fips + ":") for k in keys):
        raise ValueError(f"{path.name}: every key starts with {table.county_fips}:")
    # Alachua's zone codes join the zoning-verified classes; another county's codes
    # are its zoning map's district codes (no verified classes yet).
    known = verified_codes(classes) if alachua else None
    seen, codes = set(), set()
    for d in table.districts:
        if not alachua and d.jurisdiction not in keys:
            raise ValueError(f"{d.district}: jurisdiction {d.jurisdiction} not listed")
        if (d.jurisdiction, d.district) in seen:
            raise ValueError(f"{d.jurisdiction} {d.district} appears twice")
        seen.add((d.jurisdiction, d.district))
        for code in d.zone_codes:
            full = d.jurisdiction + code
            if known is not None and full not in known:
                raise ValueError(f"zone code {full} is not in zoning-verified classes")
            if full in codes:
                raise ValueError(f"zone code {full} is joined by two districts")
            codes.add(full)
    return table


def join_coverage(table: RulesTable, classes: Path = CLASSES) -> tuple[int, int]:
    """Return (zoning-verified codes with a rules row, all zoning-verified codes)."""
    joined = {d.jurisdiction + c for d in table.districts for c in d.zone_codes}
    known = verified_codes(classes)
    return len(joined & known), len(known)


SCHEMA = pa.schema(
    [
        ("co_no", pa.int16()),
        ("county_fips", pa.string()),
        ("jurisdiction_key", pa.string()),
        ("jurisdiction", pa.string()),
        ("district", pa.string()),
        ("district_name", pa.string()),
        ("zone_code", pa.string()),
        ("field", pa.string()),
        ("status", pa.string()),
        ("value", pa.string()),
        ("number", pa.float64()),
        ("unit", pa.string()),
        ("ordinance_section", pa.string()),
        ("url", pa.string()),
        ("access_date", pa.date32()),
        ("code_version", pa.string()),
        ("reason", pa.string()),
        ("checked_url", pa.string()),
        ("note", pa.string()),
        ("rechecked", pa.string()),
        ("per_lot_cap", pa.string()),  # V11d: "none" (cited, no per-lot cap) or NULL
        ("per_building_max", pa.float64()),  # V11d: cited units per building or NULL
        ("coverage", pa.string()),  # V11e: "none" (cited, no coverage maximum) or NULL
    ]
)


def rule_rows(table: RulesTable) -> pa.Table:
    """Return one row per district, zone code (NULL when none joins) and field."""
    records = []
    fips = getattr(table, "county_fips", ALACHUA_FIPS)
    co_no = fetch_scope.county_no(fips)
    names_of = JURISDICTIONS | {
        j.key: j.name for j in getattr(table, "jurisdictions", ())
    }
    for d in table.districts:
        base = {
            "co_no": co_no,
            "county_fips": fips,
            "jurisdiction_key": d.jurisdiction,
            "jurisdiction": names_of[d.jurisdiction],
            "district": d.district,
            "district_name": d.name,
            "code_version": d.code_version,
        }
        joined: list[str | None] = [d.jurisdiction + c for c in d.zone_codes]
        names = [*FIELDS, *(f for f in OPTIONAL_FIELDS if f in d.fields)]
        for code in joined or [None]:
            for name in names:
                r = d.fields[name]  # type: ignore[index]
                records.append(
                    base
                    | {
                        "zone_code": code,
                        "field": name,
                        "status": r.status,
                        "value": r.value,
                        "number": r.number,
                        "unit": r.unit,
                        "ordinance_section": r.section,
                        "url": r.url,
                        "access_date": r.access_date,
                        "reason": r.reason,
                        "checked_url": r.checked_url,
                        "note": r.note,
                        "rechecked": r.rechecked,
                        "per_lot_cap": r.per_lot_cap,
                        "per_building_max": r.per_building_max,
                        "coverage": r.coverage,
                    }
                )
    return pa.Table.from_pylist(records, schema=SCHEMA)


def table_of(co_no: int, folder: Path = COUNTY_TABLES) -> Path | None:
    """The rules table of a county: Alachua's rules.yaml, another county's
    counties/<fips>.yaml, or None when the collector has not covered it."""
    if co_no == ALACHUA:
        return TABLE
    path = folder / f"{fetch_scope.county_fips(co_no)}.yaml"
    return path if path.exists() else None


def fetch(out_dir: Path, counties: list[int] | None = None,
          folder: Path = COUNTY_TABLES) -> Snapshot:  # fmt: skip
    """Write out_dir/co_no=NN/part.parquet for every asked county with a table;
    Alachua only off the statewide server (A3). A county with no table is skipped
    (zoning-proxy covers it); none written is refused."""
    wanted = fetch_scope.fetch_counties(LAYER, [ALACHUA] if counties is None
                                        else counties)  # fmt: skip
    written: list[RulesTable] = []
    for co in wanted:
        path = table_of(co, folder)
        if path is None:
            continue
        table = read_table(path)
        if table.county_fips != fetch_scope.county_fips(co):
            raise ValueError(f"{path.name} is the table of {table.county_fips}")
        part = out_dir / f"co_no={co:02d}" / "part.parquet"
        try:
            part.parent.mkdir(parents=True)
        except FileExistsError as err:
            raise ValueError(f"{out_dir} already has co_no={co:02d}") from err
        pq.write_table(rule_rows(table), part)
        written.append(table)
    if not written:
        raise ValueError(
            f"zoning-rules has no table for counties {wanted}; the old data is kept"
        )
    return snapshot_of(out_dir, max(t.checked_on for t in written))
