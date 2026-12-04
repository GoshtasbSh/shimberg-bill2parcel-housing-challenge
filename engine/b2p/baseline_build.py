"""This module builds assumptions/baseline-zoning.yaml (today's zoning per jurisdiction
x zoning class, D-1.40) from the hand table layers/zoning-rules/rules.yaml.

Each value is read from the jurisdiction's own code by sourced arithmetic only (a
density in units per acre gives 43,560 / density sq ft of lot per unit, a number
missing from rules.yaml is read from the cited text, a per-bedroom parking schedule is
read at the model's bedrooms_multi), else NOT FOUND with the reason; cited text that
gives no number stays cited with no value and is never replaced by a PROXY. The class
PROXY is the median over Alachua jurisdictions of each one's median cited row of that
class (low and high their min and max, at least two jurisdictions), parking the D-1.22
sweep. Per jurisdiction and class the district holding the most verified
parcels is used (the Session 04 rule) and recorded. Session V12 made it; run
`uv run python -m b2p.baseline_build` (reads the data folder, downloads nothing).

The estimate block (team lead 2026-12-03, D1) gives a county with no zoning table of
its own labelled estimates from Alachua's rows of each class, only for keys the class
PROXY leaves NOT FOUND; `--estimate-only` adds it to the committed table and changes
nothing else in it.
"""

import argparse
import functools
import hashlib
import json
import logging
import math
import re
import statistics
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pyarrow.parquet as pq  # type: ignore[import-untyped]
import yaml

from b2p import fetch_scope, states
from b2p.io import atomic_write
from b2p.parcels import layer_rule, verified_code_counts
from b2p.rules import read_yaml
from b2p.scenario import (
    BASELINE_CACHE_SUFFIX,
    BASELINE_KEYS,
    BOOL_KEYS,
    ESTIMATE_KEYS,
    ESTIMATE_NOTE,
    PROXY_NOTE,
    SQFT_PER_ACRE,
    ZONING_CLASSES,
    BaselineTable,
)

log = logging.getLogger(__name__)
REPO = Path(__file__).resolve().parents[2]
OUT = REPO / "assumptions" / "baseline-zoning.yaml"
LAYERS = REPO / "layers"
RULES = LAYERS / "zoning-rules" / "rules.yaml"
CLASSES = LAYERS / "zoning-verified" / "classes.yaml"
PLACES_MANIFEST = LAYERS / "places-census" / "manifest.yaml"
ALACHUA = 11  # DOR CO_NO (layers/zoning-rules/fetch.py ALACHUA)
UNINCORPORATED = "0100"  # the county's own ZONECODE prefix (s.125.01055 F.S.)
_MULTI = frozenset({"multifamily", "mixed"})
# D-1.22 (06-DESIGN, approved 2026-10-18): parking NOT FOUND -> 0.5-1.0 spaces/unit.
PARKING_SWEEP = (0.5, 1.0)
PARKING_DEFAULT = 0.75
PARKING_NOTE = (
    "estimate: parking minimum NOT FOUND for this jurisdiction and class; D-1.22 sweep "
    "0.5-1.0 spaces/unit (06-DESIGN D-1.22, approved 2026-10-18), default 0.75 = the "
    "Terner brief May 2026 p.3 key, estimate (non-agency)"
)
HEADER = """\
# Baseline local zoning today per jurisdiction x zoning class (D-1.40, D-1.22, D-1.28,
# D-1.31). Session V12 generated it with `uv run python -m b2p.baseline_build` from
# layers/zoning-rules/rules.yaml (V11a hand table) and layers/zoning-
# verified/classes.yaml; do not edit by hand, edit rules.yaml and regenerate. It
# replaces the Session 04 table whose rows were all City of Gainesville districts
# (retired: Gainesville values apply to Gainesville only). Every value is cited or
# derived (the jurisdiction's own code section, no ordinance text shipped), NOT FOUND
# with the reason, or in proxy: the class PROXY, the median over at least two Alachua
# jurisdictions of each one's median cited row of that class, swept min to max (proxy
# precision measured in Alachua only); parking uses the D-1.22 sweep. A row's NOT
# FOUND value runs as its class PROXY, labelled "today's zoning NOT FOUND for
# <jurisdiction>: PROXY"; a cited value with no number (cited text not machine-
# readable) is never a PROXY. adu_status unknown runs as the two-arm switch {not
# allowed, allowed} outside the draws (D-1.40, FI-18). The estimate block (team lead
# 2026-12-03, D1) is read only by parcels of a county with no jurisdiction here (no
# zoning table): per class, labelled estimates from Alachua's rows for keys the class
# PROXY leaves NOT FOUND; Alachua parcels never read it.
"""


def _source(rule: Any, district: str, note: str | None = None) -> dict[str, Any]:
    out: dict[str, Any] = {
        "url": rule.url,
        "section": rule.section,
        "read_date": rule.access_date.isoformat(),
        "district": district,
    }
    if note:
        out["note"] = note
    return out


def _cited(value: Any, rule: Any, district: str, note: str | None = None) -> Any:
    return {
        "value": value,
        "source": {"kind": "citation"} | _source(rule, district, note),
    }


def _derived(value: Any, rule: Any, district: str, note: str) -> Any:
    return {
        "value": value,
        "source": {"kind": "derived"} | _source(rule, district, note),
    }


def _not_found(why: str, district: str | None = None) -> Any:
    source: dict[str, Any] = {"kind": "not_found", "note": f"NOT FOUND: {why}"}
    if district:
        source["district"] = district
    return {"value": None, "source": source}


def _why(rule: Any, field: str) -> str:
    if rule.status == "NOT FOUND":
        return f"rules.yaml {field} NOT FOUND ({rule.reason})"
    return f"rules.yaml {field} cited as {rule.value!r} ({rule.unit or 'no unit'})"


_NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")
_DENSITY_UNITS = ("units/acre", "units/gross acre")
_DENSITY_WORDS = re.compile(
    r"(?:du|dwelling units?|units?)\s*(?:/|per)\s*(?:gross\s+)?ac(?:re)?\b"
)
_PER_DU = re.compile(r"([\d,]+(?:\.\d+)?)\s*(?:sq ft\s*)?per (?:dwelling unit|du)\b")
_SINGLE = re.compile(r"\bsf\b|single")
UNREADABLE = "cited text not machine-readable"


_CONDITION = re.compile(
    r"\bif\b|\bwhen\b|homestead|cluster|with public|bonus|\bpud\b"
    r"|special exception|conditional"
)
_REFERENCE = re.compile(r"(?:\bsec\.|\bsection\b|§|\btable\b)\s*\d[\w.\-]*")
_PAREN = re.compile(r"\([^()]*\)")
_TRAILING = re.compile(r"(;|,\s)")


def _numbers(text: str) -> list[float]:
    return [float(m.replace(",", "")) for m in _NUM.findall(text)]


def _base_text(low: str) -> str:
    """Cited text without code references (Sec., Section, §, Table numbers) and
    without the parts that state a condition on the owner or a special option
    (homesteaded, clustered, bonus, PUD, ...): a parenthetical, or a part after a
    comma or semicolon other than the first. The unconditional base value stays."""
    low = _REFERENCE.sub(" ", low)
    low = _PAREN.sub(lambda m: " " if _CONDITION.search(m.group()) else m.group(), low)
    pieces = _TRAILING.split(low)
    kept = pieces[:1]
    for sep, part in zip(pieces[1::2], pieces[2::2], strict=True):
        if not _CONDITION.search(part):
            kept += [sep, part]
    return "".join(kept)


def _unreadable(rule: Any, field: str, label: str, why: str | None = None) -> Any:
    """A cited field whose text gives no number: it stays citation-kind with no
    value (NOT FOUND for the engine) and is never replaced by the class PROXY,
    since only a NOT FOUND field may take a PROXY."""
    note = why or f"{UNREADABLE}: {rule.value}"
    return {
        "value": None,
        "source": {"kind": "citation"}
        | _source(rule, label, f"NOT FOUND ({field}): {note}"),
    }


def _density(rule: Any, cls: str) -> tuple[float, str] | None:
    """The cited maximum density in units per acre: the number, else read from the
    text. Parts naming single-family (single-family class) or multi-family (the
    multifamily, mixed and commercial classes) are read first; among the numbers the
    stated maximum is taken, the most units the code allows by its own words."""
    if rule.status != "cited":
        return None
    if rule.number is not None and rule.unit in _DENSITY_UNITS:
        return (rule.number, "") if rule.number > 0 else None
    low = str(rule.value).lower()
    if rule.unit not in _DENSITY_UNITS and not _DENSITY_WORDS.search(low):
        return None
    parts = [p for p in _base_text(low).split(";") if _numbers(p)]
    if cls == "single_family":
        chosen = [p for p in parts if "single" in p]
    elif cls in ("multifamily", "mixed", "commercial"):
        chosen = [p for p in parts if "multi" in p or "townhouse" in p]
    else:
        chosen = []
    nums = [n for p in chosen or parts for n in _numbers(p)]
    if not nums or max(nums) <= 0:
        return None
    how = f"read from the cited text {rule.value!r}"
    if len(nums) > 1:
        how += f", the stated maximum density {max(nums):g} (most units allowed)"
    return max(nums), how


def _lot_area(rule: Any) -> tuple[float, str] | None:
    """The cited minimum lot area of one dwelling in sq ft: the number, else read
    from the text. Parts naming detached, then single-family, are read first; the
    stated minimum (the smallest lot allowed for one dwelling) is taken."""
    if rule.status != "cited":
        return None
    if rule.number is not None and rule.unit in ("sq ft", "acres"):
        factor = SQFT_PER_ACRE if rule.unit == "acres" else 1.0
        return round(rule.number * factor, 4), ""
    low = str(rule.value).lower()
    if "width" in low or "width" in (rule.unit or ""):
        return None
    if "acre" in low and "sq ft" not in low:
        default = "acres"
    elif "sq ft" in low:
        default = "sq ft"
    else:
        default = rule.unit
    parts = [p for p in re.split(r";| / ", _base_text(low)) if _numbers(p)]
    chosen = [p for p in parts if "detached" in p] or [
        p for p in parts if _SINGLE.search(p)
    ]
    areas = []
    for part in chosen or parts:
        unit = "acres" if "acre" in part else "sq ft" if "sq ft" in part else default
        if unit not in ("acres", "sq ft"):
            return None
        factor = SQFT_PER_ACRE if unit == "acres" else 1.0
        areas += [n * factor for n in _numbers(part)]
    if not areas or min(areas) <= 0:
        return None
    how = f"read from the cited text {rule.value!r}"
    if len(areas) > 1:
        how += f", the stated minimum lot {min(areas):g} sq ft (smallest allowed)"
    return round(min(areas), 4), how


_UTILITY = re.compile(
    r"public utilit|public (?:water|sewer)|central (?:sewer|water)"
    r"|city (?:water|sewer)|sewer and water|water and sewer"
)
_UNSERVED = re.compile(
    r"\bwithout\b|\botherwise\b|septic|\bwells?\b|no (?:central|public)"
)


def _utility_parts(rule: Any) -> tuple[str, list[str]] | None:
    """Split cited text that states a value with public water/sewer and another
    without (team lead 2026-11-07, decision 2) into the served text and the unserved
    tiers (each part after ';' naming septic, without, otherwise; ' / ' splits a part
    into tiers). The caller takes the strictest unserved tier."""
    if rule.status != "cited":
        return None
    low = str(rule.value).lower()
    if not _UTILITY.search(low):
        return None
    pieces = [p.strip() for p in low.split(";") if p.strip()]
    unserved = [p for p in pieces if _UNSERVED.search(p) and _numbers(p)]
    served = [p for p in pieces if p not in unserved]
    if not unserved or not served:
        return None
    tiers = [t.strip() for p in unserved for t in p.split(" / ") if _numbers(t)]
    return "; ".join(served), tiers


def _with_text(rule: Any, text: str, unit: str | None) -> Any:
    update = {"value": text, "number": None, "unit": unit}
    if hasattr(rule, "model_copy"):
        return rule.model_copy(update=update)
    return SimpleNamespace(**{**vars(rule), **update})


def _text_unit(rule: Any, served_text: str) -> str | None:
    """The unit of a tier that states none: the field's unit, else the served
    part's (e.g. "10,000 sq ft with city water; 22,000 septic")."""
    if rule.unit:
        return str(rule.unit)
    if "sq ft" in served_text:
        return "sq ft"
    return "acres" if "acre" in served_text else None


def lot_per_unit(fields: Mapping[str, Any], cls: str, label: str) -> Any:
    """min_lot_per_unit_sqft (see _lot_per_unit). A value the cited text states with
    and without public water/sewer gets both: value is the served one (the headline
    arm) and `unserved` the strictest unserved tier (most sq ft per unit), labelled
    utility-conditional (team lead 2026-11-07: two arms, served default, until a
    cited water/sewer service layer exists)."""
    out = _lot_per_unit(fields, cls, label)
    if out.get("value") is None or out["source"]["kind"] not in ("citation", "derived"):
        return out
    for key in ("max_density", "min_lot_size"):
        rule = fields[key]
        parts = _utility_parts(rule)
        if parts is None:
            continue
        served_text, tiers = parts
        unit = _text_unit(rule, served_text)
        srv = _lot_per_unit(
            {**fields, key: _with_text(rule, served_text, unit)}, cls, label
        )
        if srv.get("value") is None:
            continue
        found = [
            v
            for t in tiers
            if (
                v := _lot_per_unit(
                    {**fields, key: _with_text(rule, t, unit)}, cls, label
                ).get("value")
            )
            is not None
        ]
        if not found or max(found) == srv["value"]:
            continue
        srv["unserved"] = max(found)
        srv["source"]["note"] = (
            f"{srv['source'].get('note') or ''}; utility-conditional: served value "
            f"(with public water/sewer); unserved {max(found):g} sq ft per unit, the "
            f"strictest tier of {'; '.join(tiers)!r}"
        ).lstrip("; ")
        return srv
    return out


def _lot_per_unit(fields: Mapping[str, Any], cls: str, label: str) -> Any:
    """min_lot_per_unit_sqft: 43,560 / max density (units per acre), else for
    single-family (one dwelling per lot) the minimum lot size, else for other classes
    a lot area stated per dwelling unit. A number missing from rules.yaml is read from
    the cited text; cited text that gives no number stays cited with no value (never a
    PROXY); only NOT FOUND fields leave it NOT FOUND (the class PROXY fills it)."""
    density = fields["max_density"]
    lot = fields["min_lot_size"]
    found = _density(density, cls)
    if found is not None:
        number, how = found
        # Full precision (V11d fix): a 4 dp round up (14 du/acre: 3111.4286) made an
        # exact whole-unit product (14 on 1 acre) floor to 13 in the envelope.
        value = SQFT_PER_ACRE / number
        note = f"43,560 sq ft per acre / {number:g} units/acre"
        return _derived(value, density, label, f"{note}; {how}" if how else note)
    if cls == "single_family":
        area = _lot_area(lot)
        if area is not None:
            note = "single-family: one dwelling per lot, so the minimum lot area"
            return _derived(area[0], lot, label, f"{note}; {area[1]}".rstrip("; "))
    elif lot.status == "cited" and (m := _PER_DU.search(str(lot.value).lower())):
        value = float(m.group(1).replace(",", ""))
        note = f"lot area per dwelling unit stated in the cited text {lot.value!r}"
        return _derived(value, lot, label, note)
    if density.status == "cited":
        return _unreadable(density, "max_density", label)
    if cls == "single_family" and lot.status == "cited":
        return _unreadable(lot, "min_lot_size", label)
    why = _why(density, "max_density")
    if lot.status == "cited":
        why += f"; min_lot_size states no lot area per unit for a {cls} row"
    else:
        why += f"; {_why(lot, 'min_lot_size')}"
    return _not_found(f"no density in units per acre to divide; {why}", label)


_STORIES = re.compile(r"^(\d+(?:\.\d+)?)(?:\s|$)")
_IN_FEET = re.compile(r"\((\d+)(?:/\d+)? stories\)")


# V11e WP3 rest: (feet per story, sensitivity feet per story) of the labelled estimate,
# read from layers/zoning-rules/rules.yaml story_height_ft; None: not converted.
StoryHeight = tuple[float, float] | None


def stories(rule: Any, label: str, story: StoryHeight = None) -> Any:
    """height_max_stories: a height cited in stories (the by-right number first), a
    height in feet whose cited text states its stories, or (V11e WP3 rest) a height in
    feet converted by the story estimate story (rules.yaml story_height_ft). Without
    it, a height cited in feet alone stays cited with no value (never a PROXY)."""
    if rule.status != "cited":
        return _not_found(_why(rule, "max_height"), label)
    if rule.unit == "stories":
        found = _STORIES.match(str(rule.value))
        if found:
            note = None if rule.number is not None else "by-right number of the text"
            return _cited(float(found.group(1)), rule, label, note)
    elif rule.unit == "ft":
        found = _IN_FEET.search(str(rule.value))
        if found:
            note = "stories stated in the cited text (by-right number first)"
            return _cited(float(found.group(1)), rule, label, note)
        feet = _numbers(_PAREN.sub(" ", str(rule.value)))
        if feet and story is not None:  # the by-right feet, by the labelled estimate
            return _feet_to_stories(feet[0], rule, label, story)
        why = f"cited in feet ({rule.value}) and no feet-per-story estimate given"
        return _unreadable(rule, "max_height", label, why)
    return _unreadable(rule, "max_height", label)


def _feet_to_stories(
    feet: float, rule: Any, label: str, story: tuple[float, float]
) -> Any:
    """Return stories = floor(feet / per story), at least 1, as an estimate whose
    sweep runs from the sensitivity result to the value result."""
    per, sensitivity = story

    def floor_at(height: float) -> float:
        return max(1.0, float(math.floor(feet / height)))

    value = floor_at(per)
    note = (
        f"estimate: {per:g} ft per residential story (assumed), sensitivity "
        f"{sensitivity:g} ft (layers/zoning-rules/rules.yaml story_height_ft): cited "
        f"{feet:g} ft by right ({rule.value}) -> floor({feet:g} / {per:g}) = "
        f"{value:g} stories"
    )
    low = floor_at(sensitivity)
    return {
        "value": value,
        "source": {"kind": "estimate"}
        | _source(rule, label, note)
        | {"low": min(low, value), "high": max(low, value)},
    }


_PER_UNIT = re.compile(r"^(\d+(?:\.\d+)?) per unit(?: space)?$")
_PLUS = re.compile(r"^(\d+(?:\.\d+)?) per unit plus 1 per (\d+) units$")
_TIER = re.compile(
    r"(\d+(?:\.\d+)?) per "
    r"(?:(efficiency)|(\d+)(?:\s*or\s*(\d+))?(\+)?[- ]bedroom units?)"
)
_ADDON = re.compile(r",?\s*plus (\d+(?:\.\d+)?) per (\d+) bedrooms?")
_PER_ROOMS = re.compile(r"^(\d+(?:\.\d+)?) per (\d+) bedrooms?(?: \(.*\))?$")
_PER_ROOM = re.compile(r"^(\d+(?:\.\d+)?) per bedroom(?: \(.*\))?$")


@functools.cache
def model_bedrooms() -> float:
    """The model's own bedrooms per multifamily unit (assumptions/fl-2026q3.yaml
    pro forma key bedrooms_multi), the count a per-bedroom parking minimum is read
    at."""
    from b2p.scenario import default_assumptions

    for item in default_assumptions().assumptions:
        if item.key == "bedrooms_multi" and isinstance(item.value, (int, float)):
            return float(item.value)
    raise ValueError("assumption bedrooms_multi is missing")


def parking_rate(rule: Any, bedrooms: float) -> tuple[float, str, str] | None:
    """Spaces per unit from one cited parking text: (value, note, source kind), or
    None when the text gives no number. A per-bedroom schedule is read at the given
    bedrooms per unit."""
    if rule.status != "cited":
        return None
    text = str(rule.value).strip().lower()
    if text.startswith("0 minimum") or text.startswith("none"):
        return 0.0, f"no minimum ({rule.value})", "citation"
    if rule.number is not None and rule.unit == "spaces per unit":
        return rule.number, "", "citation"
    if found := _PER_UNIT.match(text):
        return float(found.group(1)), "", "citation"
    if found := _PLUS.match(text):
        value = round(float(found.group(1)) + 1.0 / float(found.group(2)), 6)
        return value, f"{rule.value} = {found.group(1)} + 1/{found.group(2)}", "derived"
    add = 0.0
    if found := _ADDON.search(text):
        add = float(found.group(1)) * bedrooms / float(found.group(2))
        text = text[: found.start()]
    rate = None
    tiers = list(_TIER.finditer(text))
    for t in tiers:
        lo = 0.0 if t.group(2) else float(t.group(3))
        hi = lo if t.group(2) else float(t.group(4) or t.group(3))
        if t.group(5):
            hi = float("inf")
        if lo <= bedrooms <= hi:
            rate = float(t.group(1)) + add
            break
    if not tiers:
        if found := _PER_ROOMS.match(text.strip()):
            rate = float(found.group(1)) * bedrooms / float(found.group(2))
        elif found := _PER_ROOM.match(text.strip()):
            rate = float(found.group(1)) * bedrooms
    if rate is None:
        return None
    note = f"derived at {bedrooms:g} bedrooms from {rule.section} ({rule.value})"
    return round(rate, 6), note, "citation"


def parking_floors(districts: Iterable[Any]) -> dict[str, float]:
    """The lowest cited per-unit parking rate in each jurisdiction's code (both
    fields, every district): the floor of an estimate sweep there."""
    out: dict[str, float] = {}
    for d in districts:
        for name in ("parking_mf", "parking_sf"):
            got = parking_rate(d.fields[name], model_bedrooms())
            if got is not None:
                out[d.jurisdiction] = min(out.get(d.jurisdiction, got[0]), got[0])
    return out


def parking(
    fields: Mapping[str, Any], cls: str, label: str, floor: float | None = None
) -> Any:
    """parking_min_per_unit from parking_mf (multifamily, mixed, and commercial, whose
    residential units take the multifamily rate) or parking_sf (other classes): a
    number in spaces per unit, a stated zero minimum, a text stating spaces per unit,
    or a per-bedroom schedule read at the model's bedrooms (bedrooms_multi). Cited
    text that gives no number runs as the D-1.22 estimate sweep floored at the lowest
    cited per-unit rate in that jurisdiction's code (never the class estimate)."""
    name = "parking_mf" if cls in _MULTI or cls == "commercial" else "parking_sf"
    rule = fields[name]
    if rule.status != "cited":
        return _not_found(_why(rule, name), label)
    used = name
    if cls == "commercial":
        used += " (commercial: residential units take the multifamily rate)"
    got = parking_rate(rule, model_bedrooms())
    if got is not None:
        value, how, kind = got
        note = f"{used}: {how}" if how else used
        if kind == "derived":
            return _derived(value, rule, label, note)
        return _cited(value, rule, label, note)
    lo = max(PARKING_SWEEP[0], floor if floor is not None else PARKING_SWEEP[0])
    hi = max(PARKING_SWEEP[1], lo)
    told = (
        f"estimate: {used} {UNREADABLE}: {rule.value}; D-1.22 sweep "
        f"{PARKING_SWEEP[0]:g}-{PARKING_SWEEP[1]:g} spaces/unit floored at "
        + (
            f"{floor:g}, the lowest cited per-unit rate in this jurisdiction's code"
            if floor is not None
            else "nothing (no per-unit rate cited in this jurisdiction's code)"
        )
        + f" (06-DESIGN D-1.22); cited at {rule.section}, {rule.url}"
    )
    return {
        "value": max(PARKING_DEFAULT, lo),
        "source": {
            "kind": "estimate",
            "note": told,
            "low": lo,
            "high": hi,
            "district": label,
        },
    }


_LESSER = re.compile(r"lesser of (\d+) percent of [^;]*? or ([\d,]+) sq ft")
_GREATER = re.compile(
    r"(\d+) percent of [^;]*? or ([\d,]+) sq ft,? whichever is greater"
)
_CAP = re.compile(r"size cap ([\d,]+) sq ft")
_RANGE = re.compile(r"size ([\d,]+) to ([\d,]+) sq ft")
_LOT = re.compile(r"lot (?:at least|min(?:imum)?) ([\d,]+) sq ft")
_KEEP = ("owner occupancy", "flu", "water and sewer", "sewer services")


def _sqft(text: str) -> float:
    return float(text.replace(",", ""))


def adu_limits(status: Any, limits: Any, label: str) -> dict[str, Any] | None:
    """The ADU limits the engine applies (FI-23), parsed from the cited adu_limits text
    of an allowed or allowed-with-limits ordinance; None when nothing applies."""
    if limits.status != "cited" or status.value not in (
        "allowed",
        "allowed with limits",
    ):
        return None
    text = str(limits.value)
    low = text.lower()
    out: dict[str, Any] = {}
    if m := _LESSER.search(low):
        out |= {
            "max_size_share": int(m.group(1)) / 100,
            "max_size_sqft": _sqft(m.group(2)),
        }
        out["combine"] = "lesser"
    elif m := _GREATER.search(low):
        out |= {
            "max_size_share": int(m.group(1)) / 100,
            "max_size_sqft": _sqft(m.group(2)),
        }
        out["combine"] = "greater"
    elif m := _CAP.search(low):
        out["max_size_sqft"] = _sqft(m.group(1))
    elif m := _RANGE.search(low):
        out["max_size_sqft"] = _sqft(m.group(2))
    for part in low.split(";"):
        if (m := _LOT.search(part)) and "flu" not in part:
            out["min_lot_sqft"] = _sqft(m.group(1))
    kept = [p.strip() for p in text.split(";") if any(k in p.lower() for k in _KEEP)]
    if kept:
        out["not_applied"] = "; ".join(kept)
    if not out:
        # Cited limits the parser cannot read are recorded, never dropped silently.
        out["not_applied"] = f"{UNREADABLE}: {text}"
    note = "parsed from the cited adu_limits text"
    out["source"] = {"kind": "citation"} | _source(limits, label, note)
    return out


def _v11c(fields: Mapping[str, Any], key: str, what: str, label: str) -> Any:
    """Return one of the three V11c keys (max_units_by_right, lot_coverage_max,
    approval_by_right) from its rules.yaml field: cited or derived (a note starting
    "derived:"), a cited text with no number (no per-lot cap stated: citation-kind with
    no value, NOT FOUND for the engine, never a PROXY), or NOT FOUND with the reason."""
    rule = fields.get(key)
    if rule is None:
        return _not_found(f"{what}: rules.yaml has no {key} field", label)
    building = getattr(rule, "per_building_max", None)
    extra = {} if building is None else {"per_building_max": building}
    if rule.status == "NOT FOUND":
        return _not_found(f"{what}: {rule.reason}", label) | extra
    if getattr(rule, "per_lot_cap", None) == "none":
        # V11d: the quote shows the district sets no dwelling count per lot.
        quote = f"no per-lot cap; quote: {rule.value}"
        text = f"{quote}; {rule.note}" if rule.note else quote
        return (
            {"value": None, "per_lot_cap": "none"}
            | extra
            | {"source": {"kind": "citation"} | _source(rule, label, text)}
        )
    if getattr(rule, "coverage", None) == "none":
        # V11e WP3a: the quote shows the district sets no lot coverage maximum.
        quote = f"no lot coverage maximum; quote: {rule.value}"
        text = f"{quote}; {rule.note}" if rule.note else quote
        return {"value": None, "coverage": "none"} | {
            "source": {"kind": "citation"} | _source(rule, label, text)
        }
    note = rule.note or None
    if key == "approval_by_right":
        return _cited(rule.value == "true", rule, label, note)
    if rule.number is None:
        return _unreadable(rule, key, label, f"{rule.value}; {rule.note}")
    if note and note.startswith("derived:"):
        out = _derived(rule.number, rule, label, note.removeprefix("derived:").strip())
    else:
        out = _cited(rule.number, rule, label, note)
    return out | extra


SETBACK_SIDES: tuple[str, ...] = ("front", "side", "rear")
SMALLEST = (
    "smallest value stated (most permissive; the stated condition, such as lot size, "
    "alley, arterial or building type, is not read per parcel)"
)


def setback_value(rule: Any, which: str, label: str) -> Any:
    """Return one setback in ft (V11e): the cited number; else, for a cited text, the
    smallest number it states outside parentheses, with 0 for a stated "none"
    (derived, so the bound never takes more area than the code); a text measured from
    the curb, not the lot line, or with no number is citation-kind with no value; NOT
    FOUND stays."""
    if rule.status == "NOT FOUND":
        return _not_found(f"{which} setback: {rule.reason}", label)
    note = rule.note or None
    if rule.number is not None:
        return _cited(rule.number, rule, label, note)
    text = str(rule.value).lower()
    if "curb" in text:
        why = f"measured from the curb, not the lot line: {rule.value}"
        return _unreadable(rule, f"{which}_setback", label, why)
    # Numbers inside a parenthesis state the condition ("lot 1 acre or more"), not a
    # setback; a stated "none" anywhere is a setback of 0.
    nums = _numbers(_PAREN.sub(" ", text))
    nums += [0.0] if re.search(r"\bnone\b", text) else []
    if not nums:
        return _unreadable(rule, f"{which}_setback", label)
    told = f"{SMALLEST}; cited text: {rule.value}"
    return _derived(min(nums), rule, label, f"{told}; {note}" if note else told)


def setbacks(fields: Mapping[str, Any], label: str) -> dict[str, Any]:
    """Return the front, side and rear setbacks of a district (V11e)."""
    out = {}
    for which in SETBACK_SIDES:
        rule = fields.get(f"{which}_setback")
        if rule is None:
            out[which] = _not_found(f"rules.yaml has no {which}_setback field", label)
        else:
            out[which] = setback_value(rule, which, label)
    return out


def sf_detached_by_right(fields: Mapping[str, Any], label: str) -> Any:
    """Return whether the district permits a single-family dwelling by right (V11e
    WP2b): the quoted use table (optional rules field sf_detached_by_right); else
    derived true where the per-lot cap is a cited 1 read from the code's
    single-family definition (the V11d one-dwelling quotes); else NOT FOUND."""
    rule = fields.get("sf_detached_by_right")
    if rule is not None:
        if rule.status != "cited":
            return _not_found(f"sf_detached_by_right: {rule.reason}", label)
        return _cited(rule.value == "true", rule, label, rule.note or None)
    cap = fields.get("max_units_by_right")
    note = str(getattr(cap, "note", "") or "")
    if (
        cap is not None
        and cap.status == "cited"
        and cap.number == 1
        and '"' in note
        and "single-family" in note.lower()
    ):
        why = (
            "the per-lot cap of 1 is read from the code's single-family dwelling "
            "definition (V11d one-dwelling quote), so a single-family dwelling is the "
            "by-right use"
        )
        return _derived(True, cap, label, why)
    return _not_found(
        "sf_detached_by_right: no quoted use table or single-family definition read",
        label,
    )


def permitted_options(fields: Mapping[str, Any], label: str) -> Any:
    """Return the options a district's quoted use table permits (V11e b1, lead
    decision 2026-11-16): {"options": sorted names, "source": cited}, or None where
    rules.yaml holds no cited permitted_options (no list: nothing is refused)."""
    rule = fields.get("permitted_options")
    if rule is None or rule.status != "cited":
        return None
    names = sorted({s.strip() for s in str(rule.value).split(",")})
    return {
        "options": names,
        "source": {"kind": "citation"} | _source(rule, label, rule.note or None),
    }


def min_lot_area(fields: Mapping[str, Any], label: str) -> Any:
    """Return the cited minimum lot area in sq ft (V11e WP2b): a number in sq ft or
    acres; any other text has no value (cited, NOT FOUND for the engine)."""
    rule = fields.get("min_lot_size")
    if rule is None or rule.status != "cited":
        why = "rules.yaml has no min_lot_size" if rule is None else rule.reason
        return _not_found(f"min lot area: {why}", label)
    unit = str(rule.unit or "").lower()
    if rule.number is not None and unit in ("sq ft", "sqft", "square feet"):
        return _cited(rule.number, rule, label, rule.note or None)
    if rule.number is not None and unit in ("acre", "acres"):
        note = f"derived: {rule.number:g} acres x 43,560 sq ft per acre"
        return _derived(rule.number * SQFT_PER_ACRE, rule, label, note)
    return _unreadable(rule, "min_lot_size", label)


def approval_from_use_table(fields: Mapping[str, Any], label: str) -> Any:
    """Step 2 E: by-right approval derived from the collector's use-table fields
    (its form has no approval_by_right): true where the cited permitted_options
    names an option or the cited sf_detached_by_right is true, the same use-table
    "P" Alachua's cited approval_by_right rows quote; else NOT FOUND. Never false."""
    listed = fields.get("permitted_options")
    if listed is not None and listed.status == "cited" and str(listed.value).strip():
        why = (
            f"the cited use table permits {listed.value} by right "
            "(permitted_options), so residential approval is by right"
        )
        return _derived(True, listed, label, why)
    sf = fields.get("sf_detached_by_right")
    if sf is not None and sf.status == "cited" and sf.value == "true":
        why = (
            "the cited use table permits a single-family dwelling by right "
            "(sf_detached_by_right true), so residential approval is by right"
        )
        return _derived(True, sf, label, why)
    return _v11c(fields, "approval_by_right", "by-right approval", label)


def sf_from_use_table(fields: Mapping[str, Any], label: str) -> Any:
    """Step 2 E, collector tables: the cited sf_detached_by_right; else derived from
    the cited permitted_options, the full list of types the use table permits by
    right (the collector's form): true when it names single_family_detached, false
    when it does not; else as sf_detached_by_right."""
    rule = fields.get("sf_detached_by_right")
    listed = fields.get("permitted_options")
    if (rule is None or rule.status != "cited") and (
        listed is not None and listed.status == "cited"
    ):
        names = {n.strip() for n in str(listed.value).split(",")}
        has = "single_family_detached" in names
        why = (
            f"the cited use table permits {listed.value} by right (permitted_options, "
            f"the full by-right list), which {'names' if has else 'does not name'} "
            "single_family_detached"
        )
        return _derived(has, listed, label, why)
    return sf_detached_by_right(fields, label)


def district_values(
    district: Any,
    cls: str,
    floor: float | None = None,
    story: StoryHeight = None,
    derive_approval: bool = False,
) -> dict[str, Any]:
    """Return the eight baseline keys and the ADU fields of one district and class;
    floor is the lowest cited per-unit parking rate of its jurisdiction's code, story
    the feet-per-story estimate (rules.yaml story_height_ft; V11e WP3 rest);
    derive_approval (another county's collector table, Step 2 E) reads by-right
    approval and the single-family permission from the use-table fields
    (approval_from_use_table, sf_from_use_table)."""
    label = f"{district.jurisdiction} {district.district}"
    f = district.fields
    status = f["adu_status"]
    word = status.value if status.status == "cited" else "unknown"
    if status.status == "cited":
        status_source = {"kind": "citation"} | _source(status, label)
    else:
        status_source = _not_found(f"adu_status ({status.reason}); unknown", label)[
            "source"
        ]
    values: dict[str, Any] = {
        "max_units_by_right": _v11c(f, "max_units_by_right", "per-lot unit cap", label),
        "min_lot_per_unit_sqft": lot_per_unit(f, cls, label),
        "lot_coverage_max": _v11c(f, "lot_coverage_max", "lot coverage", label),
        "height_max_stories": stories(f["max_height"], label, story),
        "parking_min_per_unit": parking(f, cls, label, floor),
        "approval_by_right": (
            approval_from_use_table(f, label)
            if derive_approval and f["approval_by_right"].status != "cited"
            else _v11c(f, "approval_by_right", "by-right approval", label)
        ),
        "setbacks": setbacks(f, label),
        "sf_detached_by_right": (
            sf_from_use_table(f, label)
            if derive_approval
            else sf_detached_by_right(f, label)
        ),
        "min_lot_area": min_lot_area(f, label),
    }
    listed = permitted_options(f, label)  # V11e b1: only where a list was quoted
    if listed is not None:
        values["permitted_options"] = listed
    if word in ("allowed", "allowed with limits"):
        note = f"adu_status {word!r}: the ordinance allows the ADU"
        values["adu_allowed"] = _derived(True, status, label, note)
        note = (
            f"adu_status {word!r} read as by right (permitted or accessory use in the "
            "cited section); provisional, checker to confirm"
        )
        values["adu_by_right"] = _derived(True, status, label, note)
    elif word == "not allowed":
        values["adu_allowed"] = _cited(False, status, label, "adu_status 'not allowed'")
        values["adu_by_right"] = _cited(
            False, status, label, "adu_status 'not allowed'"
        )
    else:
        why = "ADU ordinance status unknown; runs as the two-arm switch (D-1.40)"
        values["adu_allowed"] = _not_found(why, label)
        values["adu_by_right"] = _not_found(why, label)
    values["adu_status"] = word
    values["adu_status_source"] = status_source
    limits = adu_limits(status, f["adu_limits"], label)
    if limits is not None:
        values["adu_limits"] = limits
    return values


def classes_of(district: Any, classes: Mapping[str, str]) -> list[str]:
    """Return the zoning classes of a district's zone codes (classes.yaml), in order."""
    found = [classes[district.jurisdiction + c] for c in district.zone_codes]
    return list(dict.fromkeys(c for c in found if c in ZONING_CLASSES))


def _cited_count(values: Mapping[str, Any]) -> int:
    return sum(
        values[k]["source"]["kind"] in ("citation", "derived")
        and (
            values[k]["value"] is not None
            or "per_lot_cap" in values[k]
            or "coverage" in values[k]
        )
        for k in BASELINE_KEYS
    )


def pick_rows(
    districts: Iterable[Any],
    classes: Mapping[str, str],
    counts: Mapping[str, int] | None,
    story: StoryHeight = None,
    co_no: int = ALACHUA,
) -> list[dict[str, Any]]:
    """Return one row per jurisdiction and class: the district holding the most
    verified parcels of that class (Session 04 rule); ties, or no counts, go to the
    district with more cited keys, then the district name. co_no is the county of
    the districts (another county's collector table derives by-right approval)."""
    derive = co_no != ALACHUA
    cells: dict[tuple[str, str], list[tuple[int, int, str, Any, dict[str, Any]]]] = (
        defaultdict(list)
    )
    districts = list(districts)
    floors = parking_floors(districts)
    for d in districts:
        for cls in classes_of(d, classes):
            n = sum(
                (counts or {}).get(d.jurisdiction + c, 0)
                for c in d.zone_codes
                if classes[d.jurisdiction + c] == cls
            )
            values = district_values(d, cls, floors.get(d.jurisdiction), story, derive)
            cells[(d.jurisdiction, cls)].append(
                (n, _cited_count(values), d.district, d, values)
            )
    rows = []
    for (jur, cls), found in cells.items():
        found.sort(key=lambda x: (-x[0], -x[1], x[2]))
        n, _, _, d, values = found[0]
        rule = "most verified parcels" if counts else "most cited keys (no counts)"
        if counts and len(found) > 1 and found[1][0] == n:
            rule += ", tie broken by most cited keys then name"
        rows.append(
            {
                "jurisdiction": f"{co_no:02d}-{jur}",
                "zoning_class": cls,
                "district": d.district,
                "district_name": d.name,
                "zone_codes": [jur + c for c in d.zone_codes],
                "parcels": n,
                "pick": f"{rule}; {len(found)} district(s) of this class here",
                **values,
            }
        )
    order = {c: i for i, c in enumerate(ZONING_CLASSES)}
    rows.sort(key=lambda r: (r["jurisdiction"], order[r["zoning_class"]]))
    return rows


def code_rows(
    districts: Iterable[Any],
    classes: Mapping[str, str],
    counts: Mapping[str, int] | None,
    picked: Iterable[Mapping[str, Any]],
    story: StoryHeight = None,
    co_no: int = ALACHUA,
) -> list[dict[str, Any]]:
    """Return one row per zone code of every district that is not its class pick but
    was read for its own unit answer: a cited per-lot unit cap (a number, or
    per_lot_cap none with a quote) or a cited by-right answer (V11d WP4; Gainesville
    U2 cites by-right use and a per-building, not per-lot, count). Its parcels then
    take their own district's values, not the pick's; a NOT FOUND value in it still
    falls to the class PROXY (D-1.40 order), never to the pick.

    Another county (co_no not Alachua, Step 2 E): the data collector read every
    district, so every district that is not its class pick gets its own rows."""
    other = co_no != ALACHUA
    taken = {(r["jurisdiction"], r["zoning_class"], r["district"]) for r in picked}
    districts = list(districts)
    floors = parking_floors(districts)
    out = []
    for d in districts:
        cap = d.fields["max_units_by_right"]
        researched = (
            cap.status == "cited" or d.fields["approval_by_right"].status == "cited"
        )
        if not (other or researched):
            continue
        for cls in classes_of(d, classes):
            jur = f"{co_no:02d}-{d.jurisdiction}"
            if (jur, cls, d.district) in taken:
                continue
            values = district_values(d, cls, floors.get(d.jurisdiction), story, other)
            for c in d.zone_codes:
                code = d.jurisdiction + c
                if classes.get(code) != cls:
                    continue
                out.append(
                    {
                        "jurisdiction": jur,
                        "zoning_class": cls,
                        "district": d.district,
                        "district_name": d.name,
                        "zone_codes": [code],
                        "parcels": (counts or {}).get(code, 0),
                        "pick": OWN_COUNTY if other else OWN_CAP,
                        "zone_code": code,
                        **values,
                    }
                )
    out.sort(key=lambda r: r["zone_code"])
    return out


OWN_CAP = (
    "own zone code row (V11d WP4): this district cites its own per-lot unit cap, so "
    "its parcels do not take the class pick"
)
OWN_COUNTY = (
    "own zone code row (Step 2 E): the data collector read this district, so its "
    "parcels take its own values, not the class pick"
)


def proxies(
    districts: Iterable[Any], classes: Mapping[str, str]
) -> dict[str, dict[str, Any]]:
    """Return the class PROXY of every key: one value per jurisdiction (the median of
    its cited rows of the class, all districts, not only the picked ones), then the
    median of those when at least two jurisdictions have one, swept over their min to
    max, so no city with many districts outweighs the others; parking takes the D-1.22
    sweep; else NOT FOUND."""
    found: dict[tuple[str, str], dict[str, list[float]]] = defaultdict(
        lambda: defaultdict(list)
    )
    for d in districts:
        for cls in classes_of(d, classes):
            values = district_values(d, cls)
            for key in BASELINE_KEYS:
                item = values[key]
                kind = item["source"]["kind"]
                if key in BOOL_KEYS or kind not in ("citation", "derived"):
                    continue
                if item["value"] is not None:
                    found[(cls, key)][d.jurisdiction].append(float(item["value"]))
    out: dict[str, dict[str, Any]] = {}
    for cls in ZONING_CLASSES:
        out[cls] = {}
        for key in BASELINE_KEYS:
            got = found.get((cls, key), {})
            jurs = sorted(got)
            rows = sum(len(v) for v in got.values())
            if key == "parking_min_per_unit":
                lo, hi = PARKING_SWEEP
                out[cls][key] = {
                    "value": PARKING_DEFAULT,
                    "source": {
                        "kind": "estimate",
                        "note": PARKING_NOTE,
                        "low": lo,
                        "high": hi,
                    },
                }
            elif len(jurs) >= 2:
                nums = [statistics.median(got[j]) for j in jurs]
                note = (
                    f"PROXY: median of {len(jurs)} Alachua jurisdiction values (each "
                    f"the median of its cited {cls} rows; {rows} rows in all), swept "
                    f"min to max over jurisdictions; {PROXY_NOTE}"
                )
                out[cls][key] = {
                    "value": round(statistics.median(nums), 6),
                    "source": {
                        "kind": "proxy",
                        "note": note,
                        "low": min(nums),
                        "high": max(nums),
                        "rows": rows,
                        "jurisdictions": [f"{ALACHUA:02d}-{j}" for j in jurs],
                    },
                }
            else:
                why = (
                    f"no cited {cls} {key} rows in two or more jurisdictions "
                    f"({rows} rows in {len(jurs)}), so no PROXY"
                )
                if key in ("adu_allowed", "adu_by_right"):
                    why = "ADU status unknown without a row; two-arm switch (D-1.40)"
                out[cls][key] = _not_found(why)
    return out


def place_geoids(places: Path, names: Mapping[str, str]) -> dict[str, tuple[str, str]]:
    """Return jurisdiction key -> (place GEOID, Census name) for the municipalities,
    matched by name in the places-census layer of the active state."""
    fips = states.active().state_fips
    table = pq.read_table(places, columns=["place_geoid", "name"])
    by_name: dict[str, list[str]] = defaultdict(list)
    for geoid, name in zip(
        table["place_geoid"].to_pylist(), table["name"].to_pylist(), strict=True
    ):
        if geoid.startswith(fips):
            by_name[name].append(geoid)
    out = {}
    for key, name in names.items():
        if key == UNINCORPORATED:
            continue
        census = name.removeprefix("City of ").removeprefix("Town of ")
        hits = by_name.get(census, [])
        if len(hits) != 1:
            raise ValueError(f"place {census!r} matches {len(hits)} places-census rows")
        out[key] = (hits[0], census)
    return out


COUNTY_TABLES = LAYERS / "zoning-rules" / "counties"
UNINCORPORATED_NAME = re.compile(r"\(unincorporated\)\s*$", re.I)
MUNICIPAL_PREFIX = re.compile(r"^(?:city|town|village) of\s+", re.I)


@dataclass(frozen=True)
class CountyPart:
    """One other county's share of the baseline (Step 2 E): its jurisdictions, rows,
    code rows and the jurisdictions left out with the reason (their parcels keep the
    class PROXY)."""

    co_no: int
    jurisdictions: list[dict[str, Any]]
    rows: list[dict[str, Any]]
    code_rows: list[dict[str, Any]]
    skipped: dict[str, str]


def county_tables(folder: Path = COUNTY_TABLES) -> list[Any]:
    """The other counties' zoning-rules tables (counties/<fips>.yaml), FIPS order;
    none off the statewide server (A3 keeps them there)."""
    if not folder.is_dir():
        return []
    rules = layer_rule("zoning-rules")
    return [rules.read_table(p) for p in sorted(folder.glob("12*.yaml"))]


def census_places(places: Path) -> dict[str, str]:
    """Census place NAME -> GEOID of the active state (names are unique in it)."""
    fips = states.active().state_fips
    table = pq.read_table(places, columns=["place_geoid", "name"])
    out: dict[str, str] = {}
    for geoid, name in zip(
        table["place_geoid"].to_pylist(), table["name"].to_pylist(), strict=True
    ):
        if geoid.startswith(fips):
            if name in out:
                raise ValueError(f"place name {name!r} names two places-census rows")
            out[name] = geoid
    return out


def county_part(
    table: Any,
    counts: Mapping[str, int] | None,
    places: Mapping[str, str],
    places_read: str,
) -> CountyPart:
    """Jurisdictions and rows of one other county's collector table: a name ending
    "(unincorporated)" is the county's unincorporated area; any other jurisdiction is
    a municipality matched by its name (City, Town or Village of removed) to one
    Census place, else left out with the reason. Rows as Alachua's (pick_rows), and
    every other district gets its own code rows (code_rows)."""
    from b2p.fetch_scope import county_no

    co = county_no(table.county_fips)
    classes = {
        c: v[0] for c, v in layer_rule("zoning-verified").county_classes(table).items()
    }
    skipped: dict[str, str] = {}
    jurisdictions = []
    uninc_seen = False
    for j in table.jurisdictions:
        item: dict[str, Any] = {
            "id": f"{co:02d}-{j.key}",
            "co_no": co,
            "key": j.key,
            "name": j.name,
        }
        if UNINCORPORATED_NAME.search(j.name):
            if uninc_seen:
                skipped[j.key] = "a second unincorporated jurisdiction"
                continue
            uninc_seen = True
            item["kind"] = "unincorporated"
        else:
            census = MUNICIPAL_PREFIX.sub("", j.name).strip()
            geoid = places.get(census)
            if geoid is None:
                skipped[j.key] = f"no places-census place named {census!r}"
                continue
            item |= {
                "kind": "municipality",
                "place_geoid": geoid,
                "place_source": (
                    f"layers/places-census (Census TIGER/Line 2025 "
                    f"tl_2025_{states.active().state_fips}_place.zip, NAME {census!r}, "
                    f"snapshot {places_read})"
                ),
            }
        item["zone_codes"] = sorted(c for c in classes if c.startswith(j.key))
        jurisdictions.append(item)
    kept = {j["key"] for j in jurisdictions}
    districts = [d for d in table.districts if d.jurisdiction in kept]
    rows = pick_rows(districts, classes, counts, None, co)
    own = code_rows(districts, classes, counts, rows, None, co)
    add_parking_stalls([*rows, *own], table.parking_stalls, co)
    for key, why in sorted(skipped.items()):
        log.warning("county %s %s left out of the baseline: %s",
                    table.county_fips, key, why)  # fmt: skip
    return CountyPart(co, jurisdictions, rows, own, skipped)


def build(
    counts: Mapping[str, int] | None,
    places: Mapping[str, tuple[str, str]],
    places_read: str,
    rules: Path = RULES,
    others: Iterable[CountyPart] = (),
) -> dict[str, Any]:
    """Return the baseline table as data (validated by BaselineTable); others adds
    the other counties' parts (Step 2 E; none off the statewide server)."""
    table = layer_rule("zoning-rules").read_table(rules)
    est = table.story_height_ft  # V11e WP3 rest: the labelled feet-per-story estimate
    story: StoryHeight = None if est is None else (est.value, est.sensitivity)
    codes: Any = read_yaml(CLASSES)["codes"]
    classes = {str(k): str(v[0]) for k, v in codes.items()}
    jurisdictions = []
    for j in table.jurisdictions:
        item: dict[str, Any] = {
            "id": f"{ALACHUA:02d}-{j.key}",
            "co_no": ALACHUA,
            "key": j.key,
            "name": j.name,
        }
        own = sorted(c for c in classes if c.startswith(j.key))
        if j.key == UNINCORPORATED:
            item["kind"] = "unincorporated"
        else:
            geoid, census = places[j.key]
            item |= {
                "kind": "municipality",
                "place_geoid": geoid,
                "place_source": (
                    f"layers/places-census (Census TIGER/Line 2025 "
                    f"tl_2025_{states.active().state_fips}_place.zip, NAME {census!r}, "
                    f"snapshot {places_read})"
                ),
            }
        item["zone_codes"] = own
        jurisdictions.append(item)
    data: dict[str, Any] = {
        "id": "baseline-zoning",
        "version": "2.0.0",
        "title": "Baseline local zoning per jurisdiction and class, Alachua County",
        "read_date": table.checked_on.isoformat(),
        "source": "layers/zoning-rules/rules.yaml (V11a, checked "
        f"{table.checked_on.isoformat()}) and layers/zoning-verified/classes.yaml",
        "jurisdictions": jurisdictions,
        "rows": pick_rows(table.districts, classes, counts, story),
        "proxy": proxies(table.districts, classes),
    }
    by_code = code_rows(table.districts, classes, counts, data["rows"], story)
    add_parking_stalls([*data["rows"], *by_code], table.parking_stalls)
    parts = list(others)
    if parts:
        data["title"] = (
            "Baseline local zoning per jurisdiction and class, Alachua County and "
            f"{len(parts)} other counties"
        )
        data["source"] += (
            " and layers/zoning-rules/counties/<fips>.yaml (data collector tables) for "
            f"counties {', '.join(f'{p.co_no:02d}' for p in parts)}"
        )
        for p in parts:
            data["jurisdictions"] += p.jurisdictions
            data["rows"] += p.rows
            by_code += p.code_rows
        by_code.sort(key=lambda r: r["zone_code"])
    if by_code:
        data["code_rows"] = by_code
    if table.compatibility:  # V11e WP3 rest: cited rules, values as in rules.yaml
        data["compatibility"] = [compatibility(c) for c in table.compatibility]
    data["estimate"] = estimates(data)  # D1 (team lead 2026-12-03)
    BaselineTable.model_validate(data)
    return data


# D1 (team lead 2026-12-03): keys the estimate never sets (the ADU two-arm switch
# stays, D-1.40; parking already has the D-1.22 estimate sweep).
_NO_ESTIMATE = frozenset({"adu_allowed", "adu_by_right", "parking_min_per_unit"})
# 2026-12-03 (found by a Leon test): residential use is not by right on most Florida
# commercial and industrial land (the premise of s. 166.04151(7), F.S., the Live
# Local Act), and four of Alachua's six commercial and three of its four industrial
# districts leave it NOT FOUND; so the estimate never gives these classes by-right
# approval (NOT FOUND stays, a bill rule may still set it). Their other values stay.
_NOT_BY_RIGHT_CLASSES = frozenset({"commercial", "industrial"})
_TWO_FAMILY_UNITS = 2.0
_TWO_FAMILY_NOTE = (
    "estimate: a two_family district allows at most two units per building "
    "(layers/zoning-verified/classes.yaml rule 2), read as two units per lot; no "
    "Alachua two_family row gives a number; no zoning table for this county"
)


def estimates(data: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """Return the statewide estimate block (team lead 2026-12-03, D1) from a baseline
    table's Alachua rows and code rows, for each class key the class PROXY leaves NOT
    FOUND (and the by-right single-family permission, which has no PROXY):

    - true or false: the value every cited or derived row of the class gives, when
      at least one does and none disagrees;
    - a number: the median over jurisdictions of each one's median row value
      (cited, derived or a labelled estimate), swept min to max over jurisdictions;
    - max_units_by_right with no number: no per-lot cap when every row with a
      source says the code sets none (density governs); two_family: two units.

    Every value is kind estimate with a note naming its rows; a key with no row stays
    NOT FOUND (the class PROXY)."""
    alachua = {j["id"] for j in data["jurisdictions"] if int(j["co_no"]) == ALACHUA}
    rows = [
        r
        for r in [*data["rows"], *data.get("code_rows", [])]
        if r["jurisdiction"] in alachua
    ]
    out: dict[str, dict[str, Any]] = {}
    for cls in ZONING_CLASSES:
        mine = [r for r in rows if r["zoning_class"] == cls]
        got: dict[str, Any] = {}
        for key in ESTIMATE_KEYS:
            proxy = data["proxy"][cls].get(key)
            if key in _NO_ESTIMATE or (
                proxy is not None and proxy["source"]["kind"] != "not_found"
            ):
                continue
            if key == "approval_by_right" and cls in _NOT_BY_RIGHT_CLASSES:
                continue
            item = _estimate_of(cls, key, mine)
            if item is not None:
                got[key] = item
        if got:
            out[cls] = got
    return out


def _estimate_of(cls: str, key: str, rows: list[Any]) -> dict[str, Any] | None:
    boolean = key in BOOL_KEYS or key == "sf_detached_by_right"
    by_jur: dict[str, list[Any]] = defaultdict(list)
    no_cap: set[str] = set()
    other = 0
    for r in rows:
        item = r.get(key)
        if not isinstance(item, dict):
            continue
        kind, value = item["source"]["kind"], item["value"]
        if boolean:
            if kind in ("citation", "derived") and value is not None:
                by_jur[r["jurisdiction"]].append(bool(value))
        elif value is not None and kind in ("citation", "derived", "estimate"):
            by_jur[r["jurisdiction"]].append(float(value))
        elif item.get("per_lot_cap") == "none":
            no_cap.add(r["jurisdiction"])
        elif kind != "not_found":
            other += 1
    jurs = sorted(by_jur)
    n = sum(len(v) for v in by_jur.values())
    where = f"{_count(n, 'row')} in {_count(len(jurs), 'jurisdiction')}: " + ", ".join(
        jurs
    )
    tail = f"; no zoning table for this county ({ESTIMATE_NOTE})"
    if boolean:
        values = {v for vs in by_jur.values() for v in vs}
        if len(values) != 1:
            return None  # none, or the rows disagree: NOT FOUND stays
        (value,) = values
        note = f"estimate: every cited Alachua {cls} row says {value} ({where}){tail}"
        return {"value": value, "source": {"kind": "estimate", "note": note}}
    if jurs:
        meds = [statistics.median(by_jur[j]) for j in jurs]
        note = (
            f"estimate: median of the Alachua {cls} jurisdiction values (each the "
            f"median of its rows; {where}), swept min to max{tail}"
        )
        return {
            "value": round(statistics.median(meds), 6),
            "source": {
                "kind": "estimate",
                "note": note,
                "low": round(min(meds), 6),
                "high": round(max(meds), 6),
            },
        }
    if key == "max_units_by_right" and no_cap and not other:
        note = (
            f"estimate: no per-lot dwelling cap (density governs), as every cited "
            f"Alachua {cls} row says ({_count(len(no_cap), 'jurisdiction')}: "
            f"{', '.join(sorted(no_cap))}){tail}"
        )
        return {"value": None, "source": {"kind": "estimate", "note": note}}
    if key == "max_units_by_right" and cls == "two_family":
        note = _TWO_FAMILY_NOTE + f" ({ESTIMATE_NOTE})"
        return {
            "value": _TWO_FAMILY_UNITS,
            "source": {"kind": "estimate", "note": note},
        }
    return None


def _count(n: int, word: str) -> str:
    return f"{n} {word}" + ("" if n == 1 else "s")


def compatibility(rule: Any) -> dict[str, Any]:
    """Return one rules.yaml compatibility rule as a baseline block (V11e WP3 rest),
    its numbers unchanged and its quote kept as the source note."""
    label = f"{ALACHUA:02d}-{rule.jurisdiction}"
    return {
        "jurisdiction": label,
        "neighbour_codes": list(rule.neighbour_codes),
        "distance_ft": float(rule.distance_ft),
        "units_per_building_max": float(rule.units_per_building_max),
        "stories_max": float(rule.stories_max),
        "height_ft_max": None
        if rule.height_ft_max is None
        else float(rule.height_ft_max),
        "source": {
            "kind": "citation",
            "url": rule.url,
            "section": rule.section,
            "read_date": rule.access_date.isoformat(),
            "district": label,
            "note": f"quote: {rule.quote}",
        },
    }


def add_parking_stalls(
    rows: list[dict[str, Any]], stalls: Iterable[Any], co_no: int = ALACHUA
) -> None:
    """Give every row of a jurisdiction with a cited stall size its stall area in sq
    ft (V11e WP2): width x depth, derived from the cited section; rows of other
    jurisdictions get none (NOT FOUND for the engine, no surface-parking bound)."""
    by_jur = {f"{co_no:02d}-{s.jurisdiction}": s for s in stalls}
    for row in rows:
        stall = by_jur.get(row["jurisdiction"])
        if stall is None:
            continue
        note = (
            f"derived: {stall.width_ft:g} ft x {stall.depth_ft:g} ft minimum stall "
            f"(stall only, no aisle: 1 to 4 unit driveway parking; estimate); quote: "
            f"{stall.quote}"
        )
        if stall.aisle_ft is not None:
            row["parking_aisle"] = {
                "value": stall.width_ft * stall.aisle_ft / 2.0,
                "source": {
                    "kind": "derived",
                    "url": stall.url,
                    "section": stall.section,
                    "read_date": stall.access_date.isoformat(),
                    "district": f"{row['jurisdiction']} {row['district']}",
                    "note": (
                        f"derived: {stall.width_ft:g} ft stall x {stall.aisle_ft:g} ft "
                        "two-way aisle / 2 (a double-loaded aisle serves two rows; "
                        "estimate), for spaces above 4 units (V11e WP2c)"
                    ),
                },
            }
        row["parking_stall"] = {
            "value": stall.width_ft * stall.depth_ft,
            "source": {
                "kind": "derived",
                "url": stall.url,
                "section": stall.section,
                "read_date": stall.access_date.isoformat(),
                "district": f"{row['jurisdiction']} {row['district']}",
                "note": note,
            },
        }


class _Dumper(yaml.SafeDumper):
    def ignore_aliases(self, data: Any) -> bool:
        return True


def write(data: dict[str, Any], out: Path = OUT) -> None:
    body = yaml.dump(
        data, Dumper=_Dumper, sort_keys=False, allow_unicode=True, width=100
    )
    text = HEADER + body
    atomic_write(out, text)
    # JSON copy pinned to the YAML bytes; scenario.load_baseline reads it when the pin
    # matches (24 ms YAML parse per run saved, V12 bench).
    pin = hashlib.sha256(text.encode("utf-8")).hexdigest()
    table = BaselineTable.model_validate(data).model_dump(mode="json")
    atomic_write(
        out.with_suffix(BASELINE_CACHE_SUFFIX),
        json.dumps({"source_sha256": pin, "table": table}, separators=(",", ":"))
        + "\n",
    )


def main(argv: list[str] | None = None) -> None:
    from b2p.download import data_dir

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data", type=Path, default=None)
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument(
        "--estimate-only",
        action="store_true",
        help="add the statewide estimate block (D1) to the table at --out and "
        "change nothing else (reads no data)",
    )
    args = parser.parse_args(argv)
    if args.estimate_only:
        table = dict(read_yaml(args.out))
        table["estimate"] = estimates(table)
        write(table, args.out)
        return
    data = args.data or data_dir()
    manifest = read_yaml(PLACES_MANIFEST)
    snap = manifest.get("snapshot") or {}
    read = str(snap.get("date")) if isinstance(snap, dict) else "unknown"
    names = {
        j.key: j.name
        for j in layer_rule("zoning-rules").read_table(RULES).jurisdictions
    }
    place_file = data / "places-census" / "places-census.parquet"
    places = place_geoids(place_file, names)
    others = []
    tables = county_tables()
    if tables:
        named = census_places(place_file)
        for t in tables:
            co = fetch_scope.county_no(t.county_fips)
            part = data / "zoning-verified" / f"co_no={co:02d}" / "part.parquet"
            # no fetched map: no counts, the most cited district is the pick
            counts = verified_code_counts(data, co) if part.is_file() else None
            others.append(county_part(t, counts, named, read))
    write(
        build(verified_code_counts(data, ALACHUA), places, read, others=others),
        args.out,
    )


if __name__ == "__main__":
    main()
