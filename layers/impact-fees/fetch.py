"""This script turns the hand-collected impact fee table fees.yaml into Parquet files.

It checks every group (status, amounts, sources, place codes), expands each group to
one row per housing type and writes co_no=NN/part.parquet for the requested counties.
Session 03 made it; b2p data fetch impact-fees runs it, and it downloads nothing.
On the statewide server (B2P_STATEWIDE=1) it writes every county the table has, so
a county without rows can take the state median of the county totals (b2p.fees,
team lead 2026-12-03); the requested counties without rows are only noted.
"""

import datetime as dt
from pathlib import Path
from typing import Annotated, Literal

import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.compute as pc  # type: ignore[import-untyped]
import pyarrow.parquet as pq  # type: ignore[import-untyped]
from b2p.download import snapshot_of
from b2p.fetch_scope import statewide
from b2p.manifests import Snapshot
from b2p.rules import read_yaml
from b2p.store import COUNTY_FIPS
from pydantic import BaseModel, ConfigDict, StringConstraints, model_validator

TABLE = Path(__file__).with_name("fees.yaml")
CO_NO = {fips: n for n, fips in COUNTY_FIPS.items()}
Text = Annotated[str, StringConstraints(min_length=1)]
HousingType = Literal["sf", "mf_low", "mf_mid", "mf_high", "adu"]
# The building each housing type stands for (chosen 2026-10-05). A fee row keeps an
# amount for a type only when the source class covers that building; else NULL.
HOUSING_TYPES: dict[str, str] = {
    "sf": "a detached single family house holding one dwelling unit",
    "mf_low": "a rental apartment building of 2 floors above ground with 3 or more "
    "units, each unit on one floor (a garden or walk-up building)",
    "mf_mid": "a rental apartment building of 4 to 10 floors above ground, not "
    "counting parking levels, with 10 or more units",
    "mf_high": "a rental apartment building of 11 or more floors above ground, not "
    "counting parking levels, with 10 or more units",
    "adu": "an accessory dwelling unit on a single family lot (no row has one yet)",
}
_STRICT = ConfigDict(extra="forbid", allow_inf_nan=False, frozen=True)


class FeeGroup(BaseModel):
    """One jurisdiction and fee category, with one amount per housing type."""

    model_config = _STRICT

    jurisdiction: Text
    county_fips: Annotated[str, StringConstraints(pattern=r"^12\d{3}$")]
    place_geoid: Annotated[str, StringConstraints(pattern=r"^12\d{5}$")] | None
    place_name: Text | None
    applies_in: Literal[
        "unincorporated", "countywide", "city", "utility_service_area", "not_stated"
    ]
    category: Annotated[str, StringConstraints(pattern=r"^[a-z_]+$")]
    status: Literal["found", "not_found", "none_levied"]
    basis: Literal["per_unit", "per_sqft", "per_bedroom", "per_erc", "tiered"] | None
    amounts: dict[HousingType, float | None]
    null_reason: Text | None
    effective_date: dt.date | None
    date_note: Text | None
    tiers: Text | None
    source_url: Annotated[str, StringConstraints(pattern=r"^https://\S+$")]
    page: Text | None
    quote: Text | None
    note: Text | None
    verify_votes: Text

    @model_validator(mode="after")
    def _fits_status(self) -> "FeeGroup":
        values = list(self.amounts.values())
        if not values:
            raise ValueError("amounts needs at least one housing type")
        if self.status == "not_found" and any(v is not None for v in values):
            raise ValueError("a not_found group has no amount (null, never 0)")
        if self.status == "none_levied" and (any(v != 0 for v in values)):
            raise ValueError("a none_levied group has amount 0 for every type")
        if self.status == "none_levied" and self.quote is None:
            raise ValueError("a none_levied group needs the quote that says so")
        if any(v is not None and v < 0 for v in values):
            raise ValueError("an amount is never negative")
        if None in values and self.null_reason is None:
            raise ValueError("a null amount needs a null_reason")
        if self.status == "found" and all(v is None for v in values):
            raise ValueError("a found group needs at least one amount; else not_found")
        if self.status == "found" and any(v is not None and v == 0 for v in values):
            raise ValueError("a 0 amount must be none_levied with its quote, not found")
        if (
            self.status != "not_found"
            and self.effective_date is None
            and self.date_note is None
        ):
            raise ValueError("a NULL effective_date needs a date_note saying why")
        if self.county_fips not in CO_NO:
            raise ValueError(f"county_fips {self.county_fips} is not a Florida county")
        if (self.applies_in == "city") != (self.place_geoid is not None):
            raise ValueError("place_geoid is set for city groups and only for them")
        if (self.place_geoid is None) != (self.place_name is None):
            raise ValueError("place_geoid and place_name are set together")
        return self


class FeeTable(BaseModel):
    model_config = _STRICT

    researched_on: dt.date
    groups: list[FeeGroup]


def read_table(path: Path = TABLE) -> tuple[dt.date, list[FeeGroup]]:
    """Return the research date and the checked groups; raise ValueError if bad."""
    table = FeeTable.model_validate(read_yaml(path))
    seen: set[tuple[str, str, str]] = set()
    for g in table.groups:
        for kind in g.amounts:
            key = (g.jurisdiction, g.category, kind)
            if key in seen:
                raise ValueError(f"{' / '.join(key)} appears twice in {path.name}")
            seen.add(key)
    return table.researched_on, table.groups


SCHEMA = pa.schema(
    [
        ("co_no", pa.int16()),
        ("county_fips", pa.string()),
        ("jurisdiction", pa.string()),
        ("place_geoid", pa.string()),
        ("place_name", pa.string()),
        ("applies_in", pa.string()),
        ("category", pa.string()),
        ("housing_type", pa.string()),
        ("status", pa.string()),
        ("amount", pa.float64()),
        ("null_reason", pa.string()),
        ("basis", pa.string()),
        ("tiers", pa.string()),
        ("effective_date", pa.date32()),
        ("date_note", pa.string()),
        ("source_url", pa.string()),
        ("page", pa.string()),
        ("quote", pa.string()),
        ("note", pa.string()),
        ("verify_votes", pa.string()),
    ]
)


def _rows(groups: list[FeeGroup]) -> pa.Table:
    """Return one row per group and housing type; a NULL amount stays NULL."""
    records = []
    for g in groups:
        base = g.model_dump(exclude={"amounts"}) | {"co_no": CO_NO[g.county_fips]}
        for kind, amount in g.amounts.items():
            records.append(base | {"housing_type": kind, "amount": amount})
    return pa.Table.from_pylist(records, schema=SCHEMA)


def fee_rows(path: Path = TABLE) -> pa.Table:
    """Return the checked table at path as one row per group and housing type."""
    return _rows(read_table(path)[1])


def fetch(out_dir: Path, counties: list[int] | None = None) -> Snapshot:
    """Write out_dir/co_no=NN/part.parquet for each requested county with rows."""
    researched_on, groups = read_table(TABLE)
    table = _rows(groups)
    present = sorted(set(table["co_no"].to_pylist()))
    wanted = present if counties is None else sorted(set(counties))
    missing = [n for n in wanted if n not in present]
    if counties is not None and statewide():
        # 2026-12-03: every county of the table, so the state median exists
        if missing:
            print(
                f"impact-fees: no rows for county {', '.join(map(str, missing))}; "
                "its fee takes the state median of the county totals (estimate)"
            )
        wanted, missing = present, []
    if missing:
        have = ", ".join(map(str, present))
        raise ValueError(
            f"no impact fee rows for county {', '.join(map(str, missing))} in "
            f"{TABLE.name} (rows exist for {have}); the old data is kept"
        )
    for co_no in wanted:
        part = out_dir / f"co_no={co_no:02d}" / "part.parquet"
        try:
            part.parent.mkdir(parents=True)
        except FileExistsError as err:
            raise ValueError(f"{out_dir} already has co_no={co_no:02d}") from err
        pq.write_table(table.filter(pc.equal(table["co_no"], co_no)), part)
    return snapshot_of(out_dir, researched_on)
