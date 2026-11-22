"""This module is the single registry of the building options the engine models.

Each option names its Census BPS structure class, the impact-fee housing type it is
charged as, its valuation path, its developer-parking class and its hard-cost draw
group; every other option list in the engine (eligibility, envelope, pro forma,
draws, simulate, outputs) derives from REGISTRY here. Session V13 made it (ARCH-9,
D-1.11, D-1.13, D-1.43, D-1.44).
"""

from dataclasses import dataclass
from types import MappingProxyType
from typing import Literal

# Census Building Permits Survey structure classes, as the construction-cost-bps layer
# spells them. Source: U.S. Census Bureau, Building Permits Survey definitions,
# https://www.census.gov/construction/bps/definitions.html (opened 2026-11-08):
# "The single-family statistics include fully detached, semidetached (semiattached,
# side-by-side), row houses, and townhouses." For attached units "each must be
# separated from the adjacent unit by a ground-to-roof wall"; attached units that
# fail that test are multifamily (2 units, 3 and 4 units, 5 units or more).
BPS_CLASSES: tuple[str, ...] = ("1-unit", "2-units", "3-4 units", "5+ units")

# The hard-cost draw groups (D-1.11): the 5+ class takes the statewide scale s, the
# classes 1 to 4 their own sweep, and an ADU (no BPS class) keeps the per-sq-ft key.
COST_GROUPS: tuple[str, ...] = ("adu", "classes_1_4", "class_5plus")
# The assumption key whose drawn value over its set value scales each group's hard
# cost in the draws (draws.py); the deterministic run sits at the set value.
COST_GROUP_KEYS: MappingProxyType[str, str] = MappingProxyType(
    {
        "adu": "hard_cost_per_sqft",
        "classes_1_4": "hard_cost_scale_1_to_4_units",
        "class_5plus": "hard_cost_scale_5_plus_units",
    }
)

# The developer-provided parking classes of D-1.43 (r_dev[class]), read by V14a.
R_DEV_CLASSES: tuple[str, ...] = ("1-unit and townhouse", "2", "3-4", "5+", "ADU")

Valuation = Literal["rent_cap", "for_sale"]
Track = Literal["adu", "multi", "transit"]


@dataclass(frozen=True)
class OptionSpec:
    """One building option.

    bps_class: the Census BPS structure class (None for an ADU: BPS counts no ADU).
    fee_housing_type: the impact-fees layer housing_type the option is charged as,
    or None where no source fixes the mapping (NOT FOUND; fee_type_note says why).
    valuation: "rent_cap" (value = net rent / (cap + effective tax rate)) or, V14a
    (D-1.44), "for_sale" for the 1-unit class options (the townhouse): value = unit
    sq ft x recent-build price per sq ft; valuation_note says how.
    r_dev_class: the D-1.43 class of r_dev. cost_group: the COST_GROUPS draw group.
    track: which zoning fields cap the option (adu, multi or transit, eligibility).
    lag_group: the completion lag and take-up group (adu, missing_middle,
    multifamily; draws.LAG_KEYS).
    """

    name: str
    bps_class: str | None
    fee_housing_type: str | None
    fee_type_note: str
    valuation: Valuation
    valuation_note: str
    r_dev_class: str
    cost_group: str
    track: Track
    lag_group: str

    def __post_init__(self) -> None:
        if self.bps_class is not None and self.bps_class not in BPS_CLASSES:
            raise ValueError(f"{self.name}: unknown BPS class {self.bps_class!r}")
        if self.r_dev_class not in R_DEV_CLASSES:
            raise ValueError(f"{self.name}: unknown r_dev class {self.r_dev_class!r}")
        if self.cost_group not in COST_GROUPS:
            raise ValueError(f"{self.name}: unknown cost group {self.cost_group!r}")
        want = (
            "adu"
            if self.bps_class is None
            else "class_5plus"
            if self.bps_class == "5+ units"
            else "classes_1_4"
        )
        if self.cost_group != want:
            raise ValueError(f"{self.name}: cost group must be {want} for its class")


# The impact-fees layer defines its housing types (layers/impact-fees/manifest.yaml,
# known_limits "Housing types", fetch.py HOUSING_TYPES): sf a detached single family
# house; mf_low a rental building of 2 floors with 3 or more units, each on one
# floor; mf_mid 4 to 10 floors, 10 or more units; mf_high 11 or more floors, 10 or
# more units; adu an accessory dwelling unit on a single family lot. A fee row keeps
# an amount for a type only when its source class covers that building.
_NO_FLOORS = (
    "NOT FOUND: the envelope does not fix the floor count or one-floor units that "
    "the layer's {cand} type needs, and no ordinance class read maps it"
)
REGISTRY: tuple[OptionSpec, ...] = (
    OptionSpec(
        name="adu",
        bps_class=None,
        fee_housing_type="adu",
        fee_type_note="impact-fees housing type adu (defined; no fee row has one yet)",
        valuation="rent_cap",
        valuation_note="rent capitalisation",
        r_dev_class="ADU",
        cost_group="adu",
        track="adu",
        lag_group="adu",
    ),
    OptionSpec(
        name="duplex",
        bps_class="2-units",
        fee_housing_type=None,
        fee_type_note=(
            "NOT FOUND: sf is one detached unit and mf_low needs 3 or more units, so "
            "no layer type covers a 2-unit building"
        ),
        valuation="rent_cap",
        valuation_note="rent capitalisation",
        r_dev_class="2",
        cost_group="classes_1_4",
        track="multi",
        lag_group="missing_middle",
    ),
    OptionSpec(
        name="triplex_fourplex",
        bps_class="3-4 units",
        fee_housing_type=None,
        fee_type_note=_NO_FLOORS.format(cand="mf_low"),
        valuation="rent_cap",
        valuation_note="rent capitalisation",
        r_dev_class="3-4",
        cost_group="classes_1_4",
        track="multi",
        lag_group="missing_middle",
    ),
    OptionSpec(
        name="small_apartments",
        bps_class="5+ units",
        fee_housing_type=None,
        fee_type_note=_NO_FLOORS.format(cand="mf_low"),
        valuation="rent_cap",
        valuation_note="rent capitalisation",
        r_dev_class="5+",
        cost_group="class_5plus",
        track="multi",
        lag_group="multifamily",
    ),
    OptionSpec(
        name="transit_multifamily",
        bps_class="5+ units",
        fee_housing_type=None,
        fee_type_note=_NO_FLOORS.format(cand="mf_low, mf_mid or mf_high"),
        valuation="rent_cap",
        valuation_note="rent capitalisation",
        r_dev_class="5+",
        cost_group="class_5plus",
        track="transit",
        lag_group="multifamily",
    ),
    OptionSpec(
        name="townhouse",
        bps_class="1-unit",
        fee_housing_type=None,
        fee_type_note=(
            "NOT FOUND: the layer's sf type is a detached house and a townhouse is "
            "attached; no ordinance class read maps townhouses"
        ),
        valuation="for_sale",
        valuation_note=(
            "for-sale (D-1.44, V14a): unit_sqft_sf x county median qualified-sale "
            "price per sq ft of recent 1-unit builds (DOR SDF); townhouse use-code "
            "mapping NOT VERIFIED, so the 1-unit cell is read (estimate); where the "
            "SDF cell is NOT FOUND the parcel keeps rent capitalisation (estimate)"
        ),
        r_dev_class="1-unit and townhouse",
        cost_group="classes_1_4",
        track="multi",
        lag_group="missing_middle",
    ),
    # V11e WP2b (D-1.13, lead decision "V11e WP2b answers" 2026-11-15): a new
    # detached house on vacant residential land, the 1-unit class beside the
    # townhouse (same r_dev class and lag group).
    OptionSpec(
        name="single_family_detached",
        bps_class="1-unit",
        fee_housing_type="sf",
        fee_type_note=(
            "the impact-fees layer's sf housing type is the single-family detached "
            "house this option builds"
        ),
        valuation="for_sale",
        valuation_note=(
            "for-sale (D-1.44): unit_sqft_sf x county median qualified-sale price per "
            "sq ft of recent 1-unit builds (DOR SDF, use code 001 Single Family, the "
            "detached house itself); where the SDF cell is NOT FOUND the parcel keeps "
            "rent capitalisation (estimate)"
        ),
        r_dev_class="1-unit and townhouse",
        cost_group="classes_1_4",
        track="multi",
        lag_group="missing_middle",
    ),
)

BY_NAME: MappingProxyType[str, OptionSpec] = MappingProxyType(
    {o.name: o for o in REGISTRY}
)
if len(BY_NAME) != len(REGISTRY):  # pragma: no cover - a registry typo
    raise ValueError("option registry: a name repeats")

# Every building option in registry order; "keep" (the existing use) leads ALL.
BUILD_OPTIONS: tuple[str, ...] = tuple(o.name for o in REGISTRY)
ALL_OPTIONS: tuple[str, ...] = ("keep", *BUILD_OPTIONS)
# The options that count units on a lot (all but the ADU), in registry order.
UNIT_OPTIONS: tuple[str, ...] = tuple(o.name for o in REGISTRY if o.track != "adu")


def spec(option: str) -> OptionSpec:
    """Return the registry entry of option; raise ValueError for an unknown name."""
    try:
        return BY_NAME[option]
    except KeyError:
        raise ValueError(f"no option {option!r} in the registry") from None


def cost_group_index(option: str) -> int:
    """Return the COST_GROUPS position of option's hard-cost draw group."""
    return COST_GROUPS.index(spec(option).cost_group)
