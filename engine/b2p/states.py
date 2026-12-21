"""This module is the state pack loader (06-DESIGN D-2.7, amendment A2-3, ARCH-11
order 7 "SP state pack"): every state constant the engine uses (state FIPS code and
name, metric CRS, county list, bill hosts, geo build sources) lives in states/<id>.yaml
and is read here, through b2p.rules.read_yaml, into one strict typed model. Session
V06 WP2 made it by moving the Florida literals out of store, parcels, rules,
eligibility, registry, pipeline, cli, manifests and the compiler; WP1's geo build
model moved here unchanged.

The active pack is picked by one setting, the B2P_STATE variable (default fl). Each pack
is read once per process (functools.cache), so no hot loop reads YAML.
"""

from __future__ import annotations

import functools
import hashlib
import os
import re
from pathlib import Path
from typing import Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    PrivateAttr,
    model_validator,
)

from b2p.rules import HttpsUrl, Slug, YamlError, parse_yaml

__all__ = [
    "DEFAULT_STATE",
    "STATES_DIR",
    "STATE_ENV",
    "ContextSpec",
    "County",
    "DisplaySpec",
    "GeoSpec",
    "PlanningRegion",
    "SourceSpec",
    "StatePack",
    "active",
    "active_id",
    "active_path",
    "active_sha256",
    "join_file",
    "load",
    "pack_ids",
    "pack_path",
]

STATE_ENV = "B2P_STATE"
DEFAULT_STATE = "fl"
# The repo's states/ folder (b2p.download.REPO / "states"). Tests point it elsewhere.
STATES_DIR = Path(__file__).resolve().parents[2] / "states"

_STRICT = ConfigDict(extra="forbid", frozen=True)


class SourceSpec(BaseModel):
    model_config = _STRICT

    source: Slug
    url: HttpsUrl
    id_field: str = Field(min_length=1)
    name_field: str = Field(min_length=1)
    # Point join files only: the other source columns kept in data/geo, before the id
    # and name (Session V07: counties keep STATEFP and COUNTYFP, districts GEOID).
    keep: list[str] = Field(default_factory=list)

    @property
    def file(self) -> str:
        return self.url.rsplit("/", 1)[1]


class ContextSpec(SourceSpec):
    """Session F3 (run 9): the out-of-state context band of the results maps, one
    national state file of the same cb series; only the listed state FIPS codes are
    kept, display only (no county rows, never joined)."""

    states: list[str] = Field(min_length=1)


class DisplaySpec(BaseModel):
    model_config = _STRICT

    tolerance_m: float = Field(gt=0)
    svg_tolerance_m: float = Field(gt=0)
    quantization: int = Field(ge=2)
    layers: dict[str, SourceSpec]
    context: ContextSpec | None = None


class GeoSpec(BaseModel):
    model_config = _STRICT

    licence: str = Field(min_length=1)
    max_bytes: int = Field(gt=0)
    display: DisplaySpec
    point_join: dict[str, SourceSpec]


class County(BaseModel):
    model_config = _STRICT

    co_no: int = Field(ge=1, le=99)
    fips: str = Field(pattern=r"^[0-9]{5}$")
    name: str = Field(min_length=1)


class PlanningRegion(BaseModel):
    """A regional planning council district (Session V13; Florida: s.186.512 F.S.)."""

    model_config = _STRICT

    id: Slug
    number: int = Field(ge=1)
    name: str = Field(min_length=1)
    counties: list[str] = Field(min_length=1)


class DeedStampRow(BaseModel):
    """A county row of the deed stamp tax: a rate per $100 that replaces the base
    rate (found) or no rate (not_found, never filled)."""

    model_config = _STRICT

    fips: str = Field(pattern=r"^[0-9]{5}$")
    name: str = Field(min_length=1)
    status: Literal["found", "not_found"]
    rate_per_100_usd: float | None = Field(default=None, ge=0)
    # 2026-12-21: a county surtax per $100 on top of the rate (Florida s.201.031:
    # Miami-Dade), not due on a parcel whose use code is in surtax_exempt_use_codes
    # (the statute's single-family residence); None: no surtax.
    surtax_per_100_usd: float | None = Field(default=None, ge=0)
    surtax_exempt_use_codes: list[str] = Field(default_factory=list)
    note: str = ""

    @model_validator(mode="after")
    def _rate_iff_found(self) -> DeedStampRow:
        if (self.status == "found") != (self.rate_per_100_usd is not None):
            raise ValueError("a found deed stamp row needs a rate; not_found has none")
        if self.surtax_per_100_usd is not None and self.status != "found":
            raise ValueError("a deed stamp surtax needs a found row")
        return self


class DeedStampTax(BaseModel):
    """The documentary stamp tax on deeds (Session V13, D-1.16; Florida: s.201.02)."""

    model_config = _STRICT

    rate_per_100_usd: float = Field(ge=0)
    source: str = Field(min_length=1)
    county_rows: list[DeedStampRow] = Field(default_factory=list)


class LoanTaxes(BaseModel):
    """Taxes paid once on a construction loan (Session V14b, D-1.17; Florida: the
    mortgage documentary stamp tax s.201.08(1)(b) and the nonrecurring intangible
    tax s.199.133(1))."""

    model_config = _STRICT

    mortgage_stamp_rate_per_100_usd: float = Field(ge=0)
    mortgage_stamp_source: str = Field(min_length=1)
    intangible_tax_mills: float = Field(ge=0)
    intangible_tax_source: str = Field(min_length=1)

    @property
    def rate(self) -> float:
        """Return the taxes per dollar of loan: stamp / 100 + mills / 1000."""
        return (
            self.mortgage_stamp_rate_per_100_usd / 100.0
            + self.intangible_tax_mills / 1000.0
        )


class StatePack(BaseModel):
    """A state pack (states/<id>.yaml). Derived lookups are built once, at load."""

    model_config = _STRICT

    id: Slug
    state_fips: str = Field(pattern=r"^[0-9]{2}$")
    name: str = Field(min_length=1)
    # A projected CRS in metres (parcels.transit_dist_m and the geo build measure in
    # it); checked by _metric_crs_is_projected_metres below.
    metric_crs: str = Field(min_length=1)
    # Session V27 (ARCH-19, FA6): the CRS of the published 1 km grid, projected in
    # metres and checked by grid_crs below. None means the pack names none; then the
    # static grid export is refused.
    grid_crs: str | None = None
    bill_hosts: list[str] = Field(min_length=1)
    counties: list[County] = Field(min_length=1)
    geo: GeoSpec
    # Session V13 (D-1.11): the hard-cost fallback pools counties by these regions.
    # Empty means the pack has none; then that fallback level is skipped.
    regional_planning_councils: list[PlanningRegion] = Field(default_factory=list)
    # Session V13 (D-1.16): the deed stamp tax added to the acquisition floor. None
    # means the pack has none; then no rate is known (NOT FOUND, never 0).
    deed_stamp_tax: DeedStampTax | None = None
    # Session V14b (D-1.17): the taxes on a construction loan. None means the pack has
    # none; then the loan taxes are NOT FOUND and the pro forma does not compute.
    loan_taxes: LoanTaxes | None = None

    _county_fips: dict[int, str] = PrivateAttr()
    _county_pattern: re.Pattern[str] = PrivateAttr()
    _municipality_pattern: re.Pattern[str] = PrivateAttr()

    @model_validator(mode="after")
    def _counties_belong(self) -> StatePack:
        numbers = [c.co_no for c in self.counties]
        codes = [c.fips for c in self.counties]
        if len(set(numbers)) != len(numbers):
            raise ValueError("counties: a county number repeats")
        if len(set(codes)) != len(codes):
            raise ValueError("counties: a county FIPS code repeats")
        bad = [f for f in codes if not f.startswith(self.state_fips)]
        if bad:
            raise ValueError(f"counties outside state {self.state_fips}: {bad}")
        regions = self.regional_planning_councils
        if regions:
            listed = [f for r in regions for f in r.counties]
            if sorted(listed) != sorted(codes):
                raise ValueError(
                    "regional_planning_councils must list every county exactly once"
                )
        return self

    def model_post_init(self, context: object, /) -> None:
        st = re.escape(self.state_fips)
        self._county_fips = {c.co_no: c.fips for c in self.counties}
        self._county_pattern = re.compile(rf"^{st}\d{{3}}$")
        self._municipality_pattern = re.compile(rf"^{st}\d{{5}}$")

    @property
    def county_fips(self) -> dict[int, str]:
        """County number -> five digit FIPS code, in pack order (do not mutate)."""
        return self._county_fips

    @property
    def county_region(self) -> dict[str, str]:
        """County FIPS -> regional planning council id (empty: the pack has none)."""
        return {f: r.id for r in self.regional_planning_councils for f in r.counties}

    def deed_stamp_rate(self, fips: str) -> float:
        """Return the deed stamp tax per dollar of consideration in a county (the pack
        rate per $100 / 100); NaN when the pack has none or the county row is
        not_found."""
        stamp = self.deed_stamp_tax
        if stamp is None:
            return float("nan")
        for row in stamp.county_rows:
            if row.fips == fips:
                if row.rate_per_100_usd is None:
                    return float("nan")
                return row.rate_per_100_usd / 100.0
        return stamp.rate_per_100_usd / 100.0

    def deed_stamp_surtax(self, fips: str) -> tuple[float, frozenset[str]]:
        """Return a county's deed stamp surtax per dollar of consideration and the use
        codes it is not due on; (0.0, empty) when the county has none."""
        stamp = self.deed_stamp_tax
        for row in [] if stamp is None else stamp.county_rows:
            if row.fips == fips and row.surtax_per_100_usd is not None:
                return row.surtax_per_100_usd / 100.0, frozenset(
                    row.surtax_exempt_use_codes
                )
        return 0.0, frozenset()

    def loan_tax_rate(self) -> float:
        """Return the loan closing taxes per dollar of loan; NaN when the pack has
        none (NOT FOUND, never 0)."""
        return float("nan") if self.loan_taxes is None else self.loan_taxes.rate

    @property
    def county_numbers(self) -> tuple[int, int]:
        """The lowest and highest county number of the pack."""
        return min(self._county_fips), max(self._county_fips)

    @property
    def jurisdiction_patterns(self) -> dict[str, re.Pattern[str]]:
        """The county and municipality code patterns of rules file scopes (A2-3)."""
        return {
            "county": self._county_pattern,
            "municipality": self._municipality_pattern,
        }


def join_file(pack: StatePack, key: str) -> str:
    """Return the data/geo/<pack id> file name of point join layer key (Session V07):
    tl_2025_us_county.zip gives tl_2025_county.parquet, and a state file such as
    tl_2025_<state>_sldl.zip gives tl_2025_sldl.parquet (the state code dropped)."""
    stem = Path(pack.geo.point_join[key].file).stem.replace("_us_", "_")
    return stem.replace(f"_{pack.state_fips}_", "_") + ".parquet"


@functools.cache
def _read(path: Path) -> tuple[StatePack, str]:
    """Return the pack at path and the SHA-256 of the exact bytes it was parsed from
    (one read, so the run identity hashes the pack the engine uses; gate round 1 of
    V14b, 2026-11-09). Same guards as b2p.rules.read_yaml."""
    raw = path.read_bytes()
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise YamlError(f"{path.name} is not UTF-8 text: {exc}") from exc
    pack = StatePack.model_validate(parse_yaml(text, path.name))
    return pack, hashlib.sha256(raw).hexdigest()


def _load(path: Path) -> StatePack:
    return _read(path)[0]


def pack_path(state_id: str, directory: Path | None = None) -> Path:
    """Return the file states/<state_id>.yaml (state_id must be a slug)."""
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", state_id):
        raise ValueError(f"state pack id {state_id!r} is not a slug")
    folder = STATES_DIR if directory is None else directory
    return folder / f"{state_id}.yaml"


def load(state_id: str, directory: Path | None = None) -> StatePack:
    """Return the pack states/<state_id>.yaml (read once per process and path)."""
    return _load(pack_path(state_id, directory))


@functools.cache
def _checked_crs(value: str, name: str = "metric_crs") -> str:
    """Return value when it is a projected CRS in metres, else raise ValueError naming
    the pack field name."""
    from pyproj import CRS  # noqa: PLC0415 (pyproj import is slow; only users pay)
    from pyproj.exceptions import CRSError  # noqa: PLC0415

    try:
        crs = CRS.from_user_input(value)
    except CRSError as err:
        raise ValueError(f"{name} {value!r} is not a CRS: {err}") from None
    units = {axis.unit_name for axis in crs.axis_info}
    if not crs.is_projected or units != {"metre"}:
        raise ValueError(
            f"{name} {value!r} must be a projected CRS in metres"
            f" (projected={crs.is_projected}, axis units={sorted(units)})"
        )
    return value


def metric_crs(pack: StatePack | None = None) -> str:
    """Return the metric CRS of pack (default the active pack), checked to be a
    projected CRS in metres (a geographic one would make distances degrees).

    The check runs here, where the CRS is used (parcels, geo build), not when a pack
    loads, so a simulate run never imports pyproj (V06 bench fix, 2026-11-07).
    """
    return _checked_crs((active() if pack is None else pack).metric_crs)


def grid_crs(pack: StatePack | None = None) -> str:
    """Return the grid CRS of pack (default the active pack) for the static 1 km grid
    export (ARCH-19, FA6), checked to be projected in metres; refuse a pack naming none.
    Session V27 added it."""
    pack = active() if pack is None else pack
    if pack.grid_crs is None:
        raise ValueError(f"refused: state pack {pack.id} names no grid_crs (ARCH-19)")
    return _checked_crs(pack.grid_crs, "grid_crs")


def active_id() -> str:
    """The active state pack id: B2P_STATE, else fl."""
    return os.environ.get(STATE_ENV) or DEFAULT_STATE


def active() -> StatePack:
    """The active state pack (B2P_STATE, default fl), cached."""
    return load(active_id())


def active_path() -> Path:
    """The file of the active state pack."""
    return pack_path(active_id())


def active_sha256() -> str:
    """SHA-256 of the active pack's bytes as loaded (a run input, V14b round 1)."""
    return _read(active_path())[1]


def pack_ids(directory: Path | None = None) -> list[str]:
    """The ids of the packs in the states folder, sorted."""
    folder = STATES_DIR if directory is None else directory
    return sorted(p.stem for p in folder.glob("*.yaml"))
