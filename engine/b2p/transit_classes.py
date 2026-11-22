"""This module holds the transit stop classes and distance thresholds of D-1.29 and
D-1.37: the Live Local statutory hub classes, the benchmark 3 (TOD) major-stop class,
and the quarter, half and one mile limits. Session V22 (WP2) made it.

Stop modes come from the NTAD 959b4adc field stop_type_text, whose values carry
literal double quotes and join several modes with ";" (for example
'"Tram, Streetcar, Light rail";"Bus"'). The statute's "major transportation hub" is
encoded as a rail, tram or light rail, or subway stop ("none" bus-hub sensitivity),
plus the bus transfer stations of layers/transit-ntad/hubs.yaml ("listed"). The TOD
major stop is (a) every rail station; (b), the bus headway rule, runs only on a GTFS
feed whose licence allows derived use and is not built yet (CARRYOVER to Phase S).
"""

from __future__ import annotations

import datetime as dt
import logging
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pyarrow as pa  # type: ignore[import-untyped]
from pydantic import BaseModel, ConfigDict, Field

from b2p import gtfs_licences
from b2p.manifests import CountyFips
from b2p.rules import HttpsUrl, read_yaml

log = logging.getLogger("b2p.transit_classes")

# NIST and NGS, "Deprecation of the United States (U.S.) Survey Foot", Federal Register
# 85 FR 62698 (2020-10-05), summary at p. 62699, https://www.federalregister.gov/
# documents/2020/10/05/2020-21902/deprecation-of-the-united-states-us-survey-foot,
# accessed 2026-11-08: from 2023 the U.S. survey foot "will be superseded by the
# 'international foot' definition (i.e., 1 foot = 0.3048 meter exactly)", the name the
# 1959 notice (24 FR 5348) gave it. A mile is 5,280 feet.
FOOT_M = 0.3048
# s.166.04151(7)(f)1.a. (municipal) and s.125.01055(7)(f)1.a. (county), Florida
# Statutes 2026, https://www.leg.state.fl.us/statutes/index.cfm?App_mode=
# Display_Statute&URL=0100-0199/0166/Sections/0166.04151.html and .../0125/Sections/
# 0125.01055.html, accessed 2026-11-08: "Is located within one-quarter mile of a
# transit stop, as defined in the municipality's [county's] land development code".
QUARTER_MILE_M = 402.336  # 1,320 ft x 0.3048 m, exact
# s.166.04151(7)(f)1.b. and s.125.01055(7)(f)1.b. (same pages and date): "Is located
# within one-half mile of a major transportation hub that is accessible from the
# proposed development by safe, pedestrian-friendly means". The same 804.672 m is the
# benchmark 3 (TOD) catchment, which is not Florida law: see TOD_HALF_MILE_SOURCES.
HALF_MILE_M = 804.672  # 2,640 ft x 0.3048 m, exact
ONE_MILE_M = 1609.344  # 5,280 ft x 0.3048 m, exact; the one mile sensitivity
# D-1.37 justification sources for the TOD half mile, both opened 2026-11-08 (PRC
# 21155(b) re-opened by the V22 session lead in the browser pane, text confirmed).
# The threshold stays a labelled benchmark, never a Florida rule. FTA measures its
# half mile as a radial distance; the engine measures walk network distance, which is
# never shorter. The major-stop definition follows Cal. Pub. Res. Code s.21064.3(a)
# ("An existing rail or bus rapid transit station.", leginfo, opened 2026-11-08) as
# out-of-state precedent only; its bus rule (c) now reads 20 minutes, not the
# 15 minutes of D-1.37 (b), so (b) is a team benchmark, not the California rule.
TOD_HALF_MILE_SOURCES = (
    "FTA, Final Policy Statement on the Eligibility of Pedestrian and Bicycle "
    "Improvements Under Federal Transit Law, 76 FR 52046 (2011-08-19), p. 52049, "
    "https://www.federalregister.gov/documents/2011/08/19/2011-21273: 'FTA hereby "
    "establishes a one-half mile de facto pedestrian catchment area.'",
    "Cal. Pub. Res. Code s.21155(b), https://leginfo.legislature.ca.gov/faces/"
    "codes_displaySection.xhtml?lawCode=PRC&sectionNum=21155.: a transit priority "
    "project shall '(3) be within one-half mile of a major transit stop or "
    "high-quality transit corridor included in a regional transportation plan.'",
)

# NTAD stop_type_text modes (GTFS route_type names), read from the FeatureServer
# layer 0 groupBy statistics on 2026-11-08. HUB_MODES are the statute's "train, or
# light rail" stations as D-1.29 encodes them; TOD_RAIL_MODES add the monorail
# (route_type 12), the people mover of D-1.37 (none in the Florida box on that date).
HUB_MODES = frozenset({"rail", "tram, streetcar, light rail", "subway, metro"})
TOD_RAIL_MODES = HUB_MODES | {"monorail"}
HUBS = Path("transit-ntad") / "hubs.yaml"  # under b2p.registry.layers_dir()
# tod_major_basis values: the register's rail_only_label when no feed of the county
# is licensed for bus headway; CARRYOVER when one is (the headway rule is not built).
CARRYOVER = "bus headway not built: CARRYOVER"
NO_STOPS = "no transit-ntad data"
CLASSES = ("any", "hub", "hub_listed", "tod_major")
# V22 fix round (project lead, D-1.29): the parcel columns the Live Local transit
# parking rules must read, by rules/livelocal.yaml rule id: (distance, within flag).
# Every one is a walking-network column; transit_dist_m and transit_within_1mi keep the
# pre-V22 straight-line rule for the benchmark scenarios and are never read for Live
# Local. No engine path consumes these rules yet (all pending); V27a wires them here.
# r005 and r019 are the quarter mile of "a transit stop" (municipal (7)(f)1.a., county
# s.125.01055(7)(f)1.a.); r006 and r020 the half mile of "a major transportation hub"
# ((7)(f)1.b.), hub_listed_* the listed bus-hub sensitivity of the same rule.
LIVE_LOCAL_DISTANCE_COLUMNS: dict[str, tuple[str, str]] = {
    "r005": ("walk_dist_m", "transit_stop_quarter_mi"),
    "r019": ("walk_dist_m", "transit_stop_quarter_mi"),
    "r006": ("hub_dist_m", "hub_half_mi"),
    "r020": ("hub_dist_m", "hub_half_mi"),
}
LIVE_LOCAL_HUB_SENSITIVITY = ("hub_listed_dist_m", "hub_listed_half_mi")
_STRICT = ConfigDict(extra="forbid", allow_inf_nan=False, frozen=True)


class HubStop(BaseModel):
    """One NTAD stop of a listed hub, by its NTAD feed and stop ids."""

    model_config = _STRICT

    feed_id: str = Field(min_length=1)
    stop_id: str = Field(min_length=1)
    ntad_stop_name: str = Field(min_length=1)


class Hub(BaseModel):
    """One bus transfer station named by an official agency source."""

    model_config = _STRICT

    county_fips: CountyFips
    name: str = Field(min_length=1)
    agency: str = Field(min_length=1)
    stops: tuple[HubStop, ...] = Field(min_length=1)
    source_url: HttpsUrl
    access_date: dt.date
    quote: str = Field(min_length=1)
    match_note: str = Field(min_length=1)


class HubList(BaseModel):
    """layers/transit-ntad/hubs.yaml."""

    model_config = _STRICT

    schema_version: int = Field(ge=1, le=1)
    statewide_list: str = Field(min_length=1)
    hubs: tuple[Hub, ...] = ()


def load_hubs(path: Path | None = None) -> HubList:
    """Read the listed bus hubs through rules.read_yaml (no file: an empty list)."""
    if path is None:
        from b2p.registry import layers_dir

        path = layers_dir() / HUBS
    if not path.is_file():
        return HubList(schema_version=1, statewide_list="NOT FOUND")
    return HubList.model_validate(read_yaml(path))


def modes(text: object) -> frozenset[str]:
    """Return the lower-case modes of one stop_type_text value, quotes or not."""
    if not isinstance(text, str):
        return frozenset()
    parts = (p.strip().strip('"').strip().lower() for p in text.split(";"))
    return frozenset(p for p in parts if p)


@dataclass(frozen=True)
class StopClasses:
    """Stop indices per class and the TOD basis label of one county."""

    picks: dict[str, np.ndarray]
    tod_basis: str


def classify(
    co_no: int,
    stop_type_text: Sequence[object],
    feed_ids: Sequence[object],
    stop_ids: Sequence[object],
    hubs: HubList | None = None,
    register: gtfs_licences.Register | None = None,
) -> StopClasses:
    """Return the stop indices of every class for county co_no and its TOD label."""
    n = len(stop_type_text)
    hub = np.zeros(n, bool)
    tod = np.zeros(n, bool)
    for i, text in enumerate(stop_type_text):
        m = modes(text)
        hub[i] = bool(m & HUB_MODES)
        tod[i] = bool(m & TOD_RAIL_MODES)
    fips = gtfs_licences.county_fips(co_no)
    listed_ids = {
        (s.feed_id, s.stop_id)
        for h in (hubs or load_hubs()).hubs
        if h.county_fips == fips
        for s in h.stops
    }
    listed = hub.copy()
    if listed_ids:
        pairs = zip(feed_ids, stop_ids, strict=True)
        listed |= np.fromiter(
            ((str(f), str(s)) in listed_ids for f, s in pairs), bool, n
        )
    reg = register or gtfs_licences.load_register()
    feeds = gtfs_licences.licensed_feeds(co_no, reg)
    if feeds:
        # D-1.37 (b) needs the GTFS headway calculator, CARRYOVER to Phase S: the
        # county is never silently run on rail alone without saying so.
        basis = CARRYOVER
        log.warning(
            "county %02d: licensed GTFS feed(s) %s, but the bus headway rule is not "
            "built; TOD major stops are rail only, labelled %r",
            co_no,
            ", ".join(feeds),
            CARRYOVER,
        )
    else:
        basis = reg.rail_only_label
    picks = {
        "any": np.arange(n),
        "hub": np.flatnonzero(hub),
        "hub_listed": np.flatnonzero(listed),
        "tod_major": np.flatnonzero(tod),
    }
    return StopClasses(picks, basis)


def distinct(
    picks: dict[str, np.ndarray],
) -> tuple[dict[str, np.ndarray], dict[str, str]]:
    """Return the non-empty classes with distinct stop sets (one graph pass each)
    and, per class, the class whose pass it reuses ("" for an empty class)."""
    runs: dict[str, np.ndarray] = {}
    alias: dict[str, str] = {}
    seen: dict[bytes, str] = {}
    for name, got in picks.items():
        if got.size == 0:
            alias[name] = ""
            continue
        key = np.ascontiguousarray(got, np.int64).tobytes()
        if key not in seen:
            seen[key] = name
            runs[name] = got
        alias[name] = seen[key]
    return runs, alias


def within(dist: np.ndarray, has: np.ndarray, limit: float) -> pa.Array:
    """dist <= limit (inclusive) per point, NULL where the point has no basis."""
    return pa.array(np.asarray(dist) <= limit, pa.bool_(), mask=~np.asarray(has))
