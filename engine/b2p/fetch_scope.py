"""This module holds the county gate every layer fetch shares (Step 2 session A, team
lead 2026-11-28): Alachua (DOR 11) only on this machine (rule A3, 2026-11-06), any
Florida county of the state pack on the statewide server where B2P_STATEWIDE is 1.

A fetch calls fetch_counties(layer, counties) first and loops over what it returns.
"""

from __future__ import annotations

import os
import re

ALACHUA = 11


def statewide() -> bool:
    """True only on the statewide server, where B2P_STATEWIDE is exactly 1 (A3)."""
    return os.environ.get("B2P_STATEWIDE") == "1"


# Team lead 2026-12-06 (after a Broward test hit TL10's 100 MB stop on every DOR Map
# Data zip, about 665 MB each): on the statewide server a per-county file of any size
# is approved. Off it, every file cap stays as written. 20 GB stands for "any size":
# far above any listed file (Broward's Map Data zip ~665 MB, the statewide prior-roll
# zip ~900 MB) and small enough for download.default_seconds' deadline (bytes over
# 100 kB/s) to stay a real time.
NO_CAP = 20_000_000_000


def file_cap(cap: int) -> int:
    """The byte cap of one per-county file: cap, or no cap on the statewide server."""
    return NO_CAP if statewide() else cap


def county_fips(co_no: int) -> str:
    """The 5-digit FIPS of a DOR county number, from the active state pack."""
    from b2p import states

    fips = states.active().county_fips.get(co_no)
    if fips is None:
        raise ValueError(f"county {co_no!r} is not in the state pack")
    return fips


def county_no(fips: str) -> int:
    """The DOR county number of a 5-digit FIPS, from the active state pack."""
    from b2p import states

    for co, f in states.active().county_fips.items():
        if f == fips:
            return co
    raise ValueError(f"county {fips!r} is not in the state pack")


def county_name(co_no: int, full: bool = False) -> str:
    """The county's name as the state pack holds it (the Census NAME, such as
    "Miami-Dade"), or with " County" after it when full (every Florida county is a
    county, Census LSAD 06)."""
    from b2p import states

    for c in states.active().counties:
        if c.co_no == co_no:
            return f"{c.name} County" if full else c.name
    raise ValueError(f"county {co_no!r} is not in the state pack")


def name_key(text: str) -> str:
    """A county name as source files spell it, made comparable: lower case, "saint"
    as "st", no periods, spaces, hyphens or underscores ("St. Johns", "Saint Johns",
    "ST_JOHNS" and "stjohns" match; "De Soto" and "DeSoto" match)."""
    t = re.sub(r"[.\s\-_]", "", text.lower())
    return "st" + t[5:] if t.startswith("saint") else t


# Older files write Miami-Dade as Dade (renamed 1997); both are matched.
ALIASES = {"miamidade": ("miamidade", "dade")}


def county_keys(co_no: int) -> tuple[str, ...]:
    """The name keys a county's rows or files may carry (name_key, plus aliases)."""
    k = name_key(county_name(co_no))
    return ALIASES.get(k, (k,))


def fetch_counties(layer: str, counties: list[int] | None) -> list[int]:
    """Return the sorted DOR county numbers a fetch of layer may write: the given
    list, or every county of the state pack when None on the statewide server.
    Off the server only [11] is accepted (A3); None there is refused, as before."""
    from b2p import states

    pack = states.active().county_fips
    on_server = statewide()
    if counties is None:
        if not on_server:
            raise ValueError(f"{layer} keeps Alachua only (--counties 11)")
        return sorted(pack)
    numbers = sorted(set(counties))
    if not numbers:
        raise ValueError(f"{layer}: no county given")
    for n in numbers:
        if type(n) is not int or n not in pack:
            lo, hi = min(pack), max(pack)
            raise ValueError(f"{layer}: DOR county numbers run from {lo} to {hi}, "
                             f"not {n!r}")  # fmt: skip
    if numbers != [ALACHUA] and not on_server:
        raise ValueError(
            f"{layer} keeps Alachua only (--counties 11) on this machine (rule A3); "
            "other counties need B2P_STATEWIDE=1 on the statewide server"
        )
    return numbers
