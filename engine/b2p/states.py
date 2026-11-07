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
import os
import re
from pathlib import Path

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    PrivateAttr,
    model_validator,
)

from b2p.rules import HttpsUrl, Slug, read_yaml

__all__ = [
    "DEFAULT_STATE",
    "STATES_DIR",
    "STATE_ENV",
    "County",
    "DisplaySpec",
    "GeoSpec",
    "SourceSpec",
    "StatePack",
    "active",
    "active_id",
    "join_file",
    "load",
    "pack_ids",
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


class DisplaySpec(BaseModel):
    model_config = _STRICT

    tolerance_m: float = Field(gt=0)
    svg_tolerance_m: float = Field(gt=0)
    quantization: int = Field(ge=2)
    layers: dict[str, SourceSpec]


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


class StatePack(BaseModel):
    """A state pack (states/<id>.yaml). Derived lookups are built once, at load."""

    model_config = _STRICT

    id: Slug
    state_fips: str = Field(pattern=r"^[0-9]{2}$")
    name: str = Field(min_length=1)
    # A projected CRS in metres (parcels.transit_dist_m and the geo build measure in
    # it); checked by _metric_crs_is_projected_metres below.
    metric_crs: str = Field(min_length=1)
    bill_hosts: list[str] = Field(min_length=1)
    counties: list[County] = Field(min_length=1)
    geo: GeoSpec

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
def _load(path: Path) -> StatePack:
    return StatePack.model_validate(read_yaml(path))


def load(state_id: str, directory: Path | None = None) -> StatePack:
    """Return the pack states/<state_id>.yaml (read once per process and path)."""
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", state_id):
        raise ValueError(f"state pack id {state_id!r} is not a slug")
    folder = STATES_DIR if directory is None else directory
    return _load(folder / f"{state_id}.yaml")


@functools.cache
def _checked_crs(value: str) -> str:
    """Return value when it is a projected CRS in metres, else raise ValueError."""
    from pyproj import CRS  # noqa: PLC0415 (pyproj import is slow; only users pay)
    from pyproj.exceptions import CRSError  # noqa: PLC0415

    try:
        crs = CRS.from_user_input(value)
    except CRSError as err:
        raise ValueError(f"metric_crs {value!r} is not a CRS: {err}") from None
    units = {axis.unit_name for axis in crs.axis_info}
    if not crs.is_projected or units != {"metre"}:
        raise ValueError(
            f"metric_crs {value!r} must be a projected CRS in metres"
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


def active_id() -> str:
    """The active state pack id: B2P_STATE, else fl."""
    return os.environ.get(STATE_ENV) or DEFAULT_STATE


def active() -> StatePack:
    """The active state pack (B2P_STATE, default fl), cached."""
    return load(active_id())


def pack_ids(directory: Path | None = None) -> list[str]:
    """The ids of the packs in the states folder, sorted."""
    folder = STATES_DIR if directory is None else directory
    return sorted(p.stem for p in folder.glob("*.yaml"))
