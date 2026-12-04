"""This module holds the Live Local set-aside rent cap of D-1.21 and TL8: on the share
of units a rule sets aside (40 % under s.166.04151(7)(a)1. and s.125.01055(7)(a)1.),
rent is the lower of the market rent and the cap rent. Session V19 (WP1, B11a) made it.

TL8 (LEAD DECISION 2026-11-15, STATUS.md): the cap is rent at or below 30 % of 120 % of
the greater of the state or MSA median income (s.420.0004(3), (12)), sized at 1.5
persons per bedroom (FHFC convention, PROXY). Lead decision W1-1: the values come from
the HUD FY2026 Income Limits (public), derived in rules/livelocal-rent-cap.yaml and
checked on load; the FHFC 2026 chart is a cross-check only.
A county without a row (team lead 2026-12-03: only Alachua's row is derived) keeps the
market rent on the set-aside share: the set-aside is not modelled there, and the run
names those counties (pipeline rule_flags, NOT_MODELLED_TEXT); it is never a made-up
cap and never drops the option.
The utility allowance is NOT FOUND: a run setting labelled `estimate`, default 0 (the
gross limit itself, the upper bound of the cap rent). A county without a row is NOT
FOUND: a set-aside option on its parcels is not computed (no substitute rent).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from b2p.rules import read_yaml

Array = NDArray[np.float64]
RENT_CAP_FILE = (
    Path(__file__).resolve().parents[2] / "rules" / "livelocal-rent-cap.yaml"
)
BEDROOMS = 6  # FHFC rent limits by bedrooms 0 to 5
UTILITY_ALLOWANCE_LABEL = (
    "utility allowance NOT FOUND: `estimate`, default 0 USD per month (the gross "
    "rent limit itself, the upper bound of the cap rent)"
)
NOT_FOUND_TEXT = "set-aside rent cap NOT FOUND for the county"
NOT_MODELLED_TEXT = (
    "set-aside rent cap NOT FOUND for the county: the set-aside is not modelled "
    "(market rent on every unit), so the bill's effect there is an upper bound"
)
FLAG_KEY = RENT_CAP_FILE.stem  # the rule_flags key naming those counties


class CapRow(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    county_fips: str = Field(pattern=r"^\d{5}$")
    name: str
    median_income: float = Field(gt=0)
    vlil_50: tuple[float, ...] = Field(min_length=8, max_length=8)
    income_120: tuple[float, ...] = Field(min_length=8, max_length=8)
    rent_120: tuple[float, ...] = Field(min_length=BEDROOMS, max_length=BEDROOMS)
    page: str

    @field_validator("rent_120", "income_120", "vlil_50")
    @classmethod
    def _positive(cls, v: tuple[float, ...]) -> tuple[float, ...]:
        if not all(math.isfinite(x) and x > 0 for x in v):
            raise ValueError("limits must be finite and positive")
        return v


class RentCapTable(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str
    title: str
    source: str
    url: str
    state_url: str
    accessed: str
    effective: str
    derivation: str
    persons_per_bedroom: float
    persons_per_bedroom_label: str
    utility_allowance_label: str
    cross_check: str
    state_median_income: float = Field(gt=0)
    state_vlil_50: tuple[float, ...] = Field(min_length=8, max_length=8)
    rows: tuple[CapRow, ...]

    @model_validator(mode="after")
    def _derived(self) -> RentCapTable:
        """Every row's 120 % incomes and rents follow from the HUD 50 % limits."""
        for row in self.rows:
            want = tuple(
                round(2.4 * max(a, s))
                for a, s in zip(row.vlil_50, self.state_vlil_50, strict=True)
            )
            if row.income_120 != want:
                raise ValueError(
                    f"{row.county_fips}: income_120 is not 2.4 x the greater 50 % limit"
                )
            rents = tuple(rent_limit(row.income_120, b) for b in range(BEDROOMS))
            if row.rent_120 != rents:
                raise ValueError(
                    f"{row.county_fips}: rent_120 is not 30 % of income_120 / 12"
                )
        return self

    def by_county(self) -> dict[str, CapRow]:
        return {r.county_fips: r for r in self.rows}


def rent_limit(income_120: tuple[float, ...], bedrooms: int) -> float:
    """floor(0.30 x the 120 % income at 1.5 persons per bedroom (0 BR: 1 person; a half
    person the mean of the two whole sizes) / 12)."""
    persons = 1.5 * bedrooms if bedrooms else 1.0
    lo, hi = math.floor(persons), math.ceil(persons)
    income = (income_120[lo - 1] + income_120[hi - 1]) / 2.0
    return float(math.floor(0.30 * income / 12.0))


def load_rent_caps(path: Path = RENT_CAP_FILE) -> RentCapTable:
    """Read the rent cap table through rules.read_yaml; raise ValidationError."""
    data = read_yaml(path)
    data = {k: v for k, v in data.items() if k != "coverage"}
    return RentCapTable.model_validate(data)


def cap_rent(row: CapRow, bedrooms: int, utility_allowance: float = 0.0) -> float:
    """Return the monthly cap rent of one county row: the 120 % gross rent limit of
    the bedroom count less the utility allowance (never below 0)."""
    if not 0 <= bedrooms < BEDROOMS:
        raise ValueError(f"bedrooms must be 0 to {BEDROOMS - 1}: {bedrooms}")
    if not (math.isfinite(utility_allowance) and utility_allowance >= 0):
        raise ValueError("the utility allowance must be finite and not negative")
    return max(row.rent_120[bedrooms] - utility_allowance, 0.0)


@dataclass(frozen=True)
class SetAside:
    """Per parcel the cap rent of every bedroom count (NaN: NOT FOUND), [n, 6]."""

    cap: NDArray[np.float64]

    def for_bedrooms(self, rooms: int) -> Array:
        return self.cap[:, rooms]


def per_parcel(
    table: RentCapTable, county_fips: Any, utility_allowance: float = 0.0
) -> SetAside:
    """Return the cap rents of each parcel's county; NaN rows where none is listed."""
    fips = np.asarray(county_fips, dtype=object)
    cap = np.full((len(fips), BEDROOMS), np.nan)
    for code, row in table.by_county().items():
        on = fips == code
        if on.any():
            cap[on] = [cap_rent(row, b, utility_allowance) for b in range(BEDROOMS)]
    return SetAside(cap=cap)


def blended_rent(market: Array, cap: Array, share: Array) -> Array:
    """Return per unit the rent mix of a set-aside: (1 - s) x market + s x min(market,
    cap). A parcel without a share (NaN or 0) keeps the market rent bit for bit; with a
    share and a NaN cap (no row for its county) it keeps the market rent too (the
    set-aside is not modelled, team lead 2026-12-03)."""
    s = np.asarray(share, dtype=np.float64)
    on = np.isfinite(s) & (s > 0)
    if not on.any():
        return market
    capped = np.where(np.isnan(cap), market, np.minimum(market, cap))
    return np.where(on, (1.0 - s) * market + s * capped, market)
