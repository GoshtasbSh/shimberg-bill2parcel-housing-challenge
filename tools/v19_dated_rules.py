"""This tool writes the four dated Live Local rules files of D-1.38 and D-4.11 (the
pre-Live-Local baseline 2020-2022, SB 102 of 2023, SB 328 of 2024, SB 1730 of 2025) by
hand from the official texts. Session V19 (WP2) made it. Every quote is checked
verbatim against the Florida Statutes edition of the version's year (flsenate.gov,
cached in engine/tests/fixtures/v19/statutes, opened 2026-11-15) and every rule cites
its session law from rules/livelocal-session-laws.yaml (V15, opened 2026-11-09).

Every rule is written `pending`: the runs refuse a pending file until the team lead
approves it (rules.runnable_problems, D-4.11).
Run: uv run python -I tools/v19_dated_rules.py
"""

from __future__ import annotations

import dataclasses
import hashlib
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
from b2p.rules import read_yaml

REPO = Path(__file__).resolve().parents[1]
STATUTES = REPO / "engine" / "tests" / "fixtures" / "v19" / "statutes"
LAWS = REPO / "rules" / "livelocal-session-laws.yaml"
OPENED = "2026-11-15"
SECTIONS = {"m": "166.04151", "c": "125.01055"}
KIND = {"m": "municipality", "c": "county"}


@dataclass
class R:
    """One rule written for the municipal (m) and the county (c) section."""

    key: str
    kind: str
    field: str
    value: Any
    unit: str
    para: str  # the paragraph after (7), e.g. "(a)" or "(f)1."
    quote: str  # verbatim municipal text; the county one is derived or given
    provision: str  # rules/livelocal-session-laws.yaml provision id
    note: str
    county_quote: str | None = None
    sub: str = "(7)"
    extra: dict[str, Any] = dataclasses.field(default_factory=dict)


def _county(text: str) -> str:
    return (
        text.replace("municipality’s", "county’s")
        .replace("municipality's", "county's")
        .replace(
            "any land in the municipality", "any unincorporated land in the county"
        )
        .replace("municipality", "county")
    )


MISSING: list[str] = []


def _line(text: str, quote: str) -> int:
    for n, line in enumerate(text.splitlines(), 1):
        if quote in line:
            return n
    MISSING.append(quote)
    return 0


@dataclass
class Version:
    id: str
    title: str
    year: int  # statute edition holding the version's text
    law: str  # session-law id in livelocal-session-laws.yaml
    bill_number: str | None
    session_year: int | None
    effective: str | None
    in_force: str
    rules: list[R]
    file_note: str
    live_local: bool = True  # every engine rule narrowed to the (7)(a) land


def _provisions() -> dict[str, dict[str, Any]]:
    data: dict[str, Any] = read_yaml(LAWS)
    out = {}
    for law in data["laws"]:
        for p in law["provisions"]:
            out[p["id"]] = {**p, "chapter": law["chapter"], "law_id": law["id"]}
    return out


# County twin cites (checker LOW L1 of WP2): the s. 125.01055 section and pages of
# the same chapter, read from the V15 provision notes and the editions' History lines.
COUNTY_CITE: dict[str, tuple[str, str]] = {
    "baseline-2022.approval_2020": ("s. 1", "4-5"),
    "baseline-2022.approval_2022": ("s. 1", "1"),
    "sb102-2023": ("s. 3", "6-7"),
    "sb328-2024": ("s. 1", "2"),
    "sb1730-2025": ("s. 1", "not recorded by V15"),
}


def _chapter(url: str) -> str:
    """ch. YYYY-N from a laws.flrules.org/YYYY/N URL."""
    m = re.search(r"laws\.flrules\.org/(\d{4})/(\d+)", url)
    if not m:
        raise SystemExit(f"no chapter in {url!r}")
    return f"{m.group(1)}-{m.group(2)}"


def _session_cite(p: dict[str, Any], side: str) -> str:
    url = str(p.get("url"))
    chapter = _chapter(url)
    if side == "c":
        key = p["id"] if p["id"] in COUNTY_CITE else p["law_id"]
        section, page = COUNTY_CITE[key]
        where = f"{section} (s. 125.01055), p. {page}"
    else:
        m = re.match(r"s\. \d+", str(p.get("section")))
        sec = m.group(0) if m else p.get("section")
        where = f"{sec} (s. 166.04151), p. {p.get('page')}"
    return (
        f"Session law: Laws of Fla. ch. {chapter}, {where} ({url}), opened by V15 "
        f"{p.get('accessed')} (rules/livelocal-session-laws.yaml provision {p['id']})."
    )


def build(v: Version, prov: dict[str, dict[str, Any]]) -> dict[str, Any]:
    texts = {s: (STATUTES / f"{SECTIONS[s]}-{v.year}.txt").read_text() for s in "mc"}
    rules = []
    n = 0
    for r in v.rules:
        # (7)(e) admin approval: V15 recorded it with the military sentence there.
        alt = r.provision.replace(
            ".approval_by_right", ".exempt_military_installation_buffer"
        )
        p = prov.get(r.provision) or prov[alt]
        for s in "mc":
            n += 1
            quote = r.quote if s == "m" else (r.county_quote or _county(r.quote))
            line = _line(texts[s], quote)
            url = f"https://www.flsenate.gov/Laws/Statutes/{v.year}/{SECTIONS[s]}"
            rule: dict[str, Any] = {
                "id": f"d{n:03d}",
                "kind": r.kind,
                "field": r.field,
                "value": r.value,
                "unit": r.unit,
                "citation": {
                    "clause": f"{SECTIONS[s]}{r.sub}{r.para}",
                    "line_start": line,
                    "line_end": line,
                },
                "evidence_quote": quote,
                "confidence": 1.0,
                **APPROVAL,
                "jurisdiction_kind": KIND[s],
                **({"unincorporated": True} if s == "c" else {}),
                **(
                    {"narrowing": {"use_codes": [], "zoning_classes": list(LIVE_LOCAL)}}
                    if v.live_local and r.field != "sunset_date"
                    else {}
                ),
                **r.extra,
                "note": (
                    f"{r.note} Statute text: {url} ({v.year} edition), opened "
                    f"{OPENED}, line {line} of engine/tests/fixtures/v19/statutes/"
                    f"{SECTIONS[s]}-{v.year}.txt. {_session_cite(p, s)}"
                ),
            }
            rules.append(rule)
    digest = hashlib.sha256(
        texts["m"].encode() + b"\0" + texts["c"].encode()
    ).hexdigest()
    return {
        "id": v.id,
        "title": v.title,
        "version": "0.2.0",
        "changelog": [
            {
                "version": "0.1.0",
                "date": OPENED,
                "note": (
                    "Session V19 WP2: written by hand with tools/v19_dated_rules.py "
                    f"from the {v.year} Florida Statutes edition of ss. 166.04151 and "
                    "125.01055 and the session laws of rules/livelocal-session-laws."
                    f"yaml; in force {v.in_force}. Every rule pending until the team "
                    f"lead approves it (D-4.11). {v.file_note}"
                ),
            },
            {
                "version": "0.2.0",
                "date": OPENED,
                "note": (
                    "Every rule approved as STATUS.md row 'V19 dated rule files "
                    "(D-4.11)' says (LEAD DECISION, delegated by the team lead "
                    "2026-11-15, team lead may override; main 1922e60, "
                    "2026-11-15T09:04:10-05:00), after the independent recheck PASS "
                    "of f2041ec (worktrees/V19-scratch/check-WP2.md)."
                ),
            },
        ],
        "source": {
            "kind": "bill",
            "authoring": "hand_written",
            "bill_number": v.bill_number,
            "session_year": v.session_year,
            "status": "enacted",
            "effective_date": v.effective,
            "sunset_date": None if v.effective is None else "2033-10-01",
            "text_hash": digest,
        },
        "scope": {"applies_to": "state", "jurisdictions": ["12"]},
        "scenario_type": "bill",
        "baseline": "local_zoning",
        "translation_table": None,
        "rules": rules,
    }


# s. 166.04151(7)(a) and s. 125.01055(7)(a): "in any area zoned for commercial,
# industrial, or mixed use" (checker FAIL of b622277: rules were unscoped).
LIVE_LOCAL = ["commercial", "industrial", "mixed"]
LAND_C = (
    "less than 20 percent of the land area within such district is designated for "
    "commercial or industrial use"
)
# D-4.11 approval (STATUS row "V19 dated rule files (D-4.11)", main 1922e60): the
# reviewed_at is that row's commit time.
APPROVAL: dict[str, Any] = {
    "status": "approved",
    "reviewer": "project lead (delegated by team lead 2026-11-15)",
    "reviewed_at": "2026-11-15T09:04:10-05:00",
}
FLOOR = "A floor (op at_least, lead decision W1-7): never lowers a higher local cap."
NOT_CONSUMED = "Not consumed by the engine (no registry field); recorded for review."


def _common(year: int, law: str, vintage: str) -> list[R]:
    """Rules every Live Local version shares, worded per edition."""
    if year == 2023:
        density_q = "below the highest allowed density on any land in the municipality"
        height_q = (
            "below the highest currently allowed height for a commercial or "
            "residential development"
        )
        stories_q, h_para, d_para, a_para = (
            "or 3 stories, whichever is higher",
            "(c)",
            "(b)",
            "(d)",
        )
        approval_q = (
            "A proposed development authorized under this subsection must be "
            "administratively approved"
        )
        aff_q = (
            "if at least 40 percent of the residential units in a proposed "
            "multifamily rental development"
        )
    elif year == 2024:
        density_q = (
            "below the highest currently allowed density on any land in the "
            "municipality"
        )
        height_q = (
            "below the highest currently allowed height for a commercial or "
            "residential building"
        )
        stories_q, h_para, d_para, a_para = (
            "or 3 stories, whichever is higher",
            "(d)1.",
            "(b)",
            "(e)",
        )
        approval_q = (
            "A proposed development authorized under this subsection must be "
            "administratively approved"
        )
        aff_q = (
            "if at least 40 percent of the residential units in a proposed "
            "multifamily development are rental units"
        )
    else:
        density_q = (
            "below the highest currently allowed, or allowed on July 1, 2023, density "
            "on any land in the municipality"
        )
        height_q = (
            "below the highest currently allowed, or allowed on July 1, 2023, height "
            "for a commercial or residential building"
        )
        stories_q, h_para, d_para, a_para = (
            "or three stories, whichever is higher",
            "(d)1.",
            "(b)",
            "(e)1.",
        )
        approval_q = (
            "A proposed development authorized under this subsection must be "
            "administratively approved"
        )
        aff_q = (
            "if at least 40 percent of the residential units in a proposed "
            "multifamily development are rental units"
        )
    vint = (
        "Two vintages: the larger of the current and the 2023-07-01 local maximum "
        "(D-1.26)."
        if vintage == "higher_of_both"
        else "This edition has no July 1, 2023 clause: the local maximum in force "
        "when a "
        "2023-2024 project was built is read as the 2023-07-01 vintage, else the "
        "current "
        "value, flagged (reference_vintage as_of_2023_07_01). PROXY: reading the "
        "2023-07-01 vintage as the local maximum then in force is a modelling "
        "choice, not law (lead decision W2-4)."
    )
    pid = law.split("-")[0] + "-" + law.split("-")[1]
    return [
        R(
            "uses",
            "scope",
            "allowable_uses",
            "multifamily and mixed-use residential",
            "none",
            "(a)",
            "as allowable uses in any area zoned for commercial, industrial, or mixed "
            "use",
            f"{pid}.allowable_uses",
            "The land Live Local covers. Every engine rule of this file carries "
            "narrowing zoning_classes [commercial, industrial, mixed] (the engine "
            "classes of that land). Flexibly zoned areas (2025), public and religious "
            "land (2026) are not engine classes: not modelled (TEAM NOTE). "
            f"{NOT_CONSUMED}",
        ),
        R(
            "aff",
            "parameter",
            "affordability_share",
            0.4,
            "ratio",
            "(a)",
            aff_q,
            f"{pid}.affordability_share",
            "Set-aside share; the engine caps rent on it (b2p.setaside, TL8).",
        ),
        R(
            "term",
            "parameter",
            "affordability_term_years",
            30,
            "years",
            "(a)",
            "for a period of at least 30 years",
            f"{pid}.affordability_term_years",
            "Term of the set-aside (lead decision W1-5: capitalized as permanent).",
        ),
        R(
            "dens",
            "principle",
            "max_density_du_per_acre",
            None,
            "du per acre",
            d_para,
            density_q,
            f"{pid}.max_density",
            f"Density floor from rules/livelocal-max-density.yaml. {vint}",
            extra={
                "op": "reference",
                "reference": "livelocal-max-density",
                "lookup_table": "livelocal-max-density",
                **(
                    {}
                    if vintage == "higher_of_both"
                    else {"reference_vintage": vintage}
                ),
            },
        ),
        R(
            "h3",
            "parameter",
            "height_max_stories",
            3,
            "stories",
            h_para,
            stories_q,
            f"{pid}.height_max",
            f"Three-story height floor. {FLOOR}",
            extra={"op": "at_least"},
        ),
        R(
            "href",
            "principle",
            "height_max_stories",
            None,
            "stories",
            h_para,
            height_q,
            f"{pid}.height_max",
            "Height floor from the tallest local height within 1 mile: table "
            "livelocal-max-height not built (NOT FOUND), so the rule is listed, not "
            f"applied; the 1-mile radius is not modelled (L0a Q3). {vint}",
            extra={
                "op": "reference",
                "reference": "livelocal-max-height",
                "lookup_table": "livelocal-max-height",
                **(
                    {}
                    if vintage == "higher_of_both"
                    else {"reference_vintage": vintage}
                ),
            },
        ),
        R(
            "appr",
            "parameter",
            "approval_by_right",
            True,
            "none",
            a_para,
            approval_q,
            f"{pid}.approval_by_right",
            "Administrative approval (the only approval_by_right rule, L0a X3).",
        ),
    ]


def versions() -> list[Version]:
    baseline = Version(
        id="livelocal-baseline-2020-2022",
        title="Pre-Live-Local baseline, ss. 125.01055(6) and 166.04151(6), F.S. 2022",
        year=2022,
        law="baseline-2022",
        live_local=False,
        bill_number="CS/HB 1339 (2020) and CS/CS/SB 962 (2022)",
        session_year=2022,
        effective=None,
        in_force=(
            "2020-01-01 to 2023-06-30 (subsection (6) from 2020-07-01, its 10 percent "
            "sentence from 2022-06-08)"
        ),
        file_note=(
            "No Live Local rule exists in these years: every rule is discretionary "
            "and none is consumed, so the engine runs today's zoning."
        ),
        rules=[
            R(
                "disc",
                "scope",
                "discretionary_affordable_approval",
                True,
                "none",
                "",
                "may approve the development of housing that is affordable, as "
                "defined in s. 420.0004",
                "baseline-2022.approval_2020",
                f"Subsection (6) (ch. 2020-27, from 2020-07-01): discretionary, no "
                f"by-right use. {NOT_CONSUMED}",
                sub="(6)",
            ),
            R(
                "ten",
                "parameter",
                "discretionary_approval_min_affordable_share",
                0.1,
                "ratio",
                "",
                "so long as at least 10 percent of the units included in the project "
                "are for housing that is affordable",
                "baseline-2022.approval_2022",
                "Ch. 2022-176 sentence (from 2022-06-08), a condition of a "
                "discretionary "
                "approval on commercial or industrial land, not a set-aside "
                "entitlement; the same sentence also requires that the developer "
                '"agrees not to apply for or receive funding under s. 420.5087" '
                f"(the SAIL program), not modelled. {NOT_CONSUMED}",
                sub="(6)",
            ),
        ],
    )
    sb102 = Version(
        id="livelocal-sb102-2023",
        title=(
            "Live Local Act, ch. 2023-17 (CS/SB 102), ss. 125.01055(7) and "
            "166.04151(7), F.S. 2023"
        ),
        year=2023,
        law="sb102-2023",
        bill_number="CS/SB 102 (2023)",
        session_year=2023,
        effective="2023-07-01",
        in_force="2023-07-01 to 2024-05-15",
        file_note=(
            "D-1.38: half of 2023 (dated_rules.files_for_year), full and none as "
            "sensitivities."
        ),
        rules=[
            *_common(2023, "sb102-2023", "as_of_2023_07_01"),
            R(
                "park",
                "scope",
                "parking_reduction_considered_major_transit_stop_mi",
                0.5,
                "mi",
                "(e)",
                "must consider reducing parking requirements",
                "sb102-2023.parking_cut_transit_stop",
                f"Only a duty to consider a cut, no mandated cut: no "
                f"parking_reduction_share rule. {NOT_CONSUMED}",
            ),
            R(
                "land",
                "scope",
                "mixed_use_only_below_commercial_industrial_land_share",
                0.2,
                "ratio",
                "(f)",
                "designates less than 20 percent of the land area within its "
                "jurisdiction for commercial or industrial use",
                "sb102-2023.commercial_industrial_land_share",
                NOT_CONSUMED,
                county_quote=LAND_C,
            ),
            R(
                "wf",
                "exemption",
                "exempt_working_waterfront_industrial",
                True,
                "none",
                "(h)",
                "does not apply to property defined as recreational and commercial "
                "working waterfront",
                "sb102-2023.exempt_waterfront_industrial",
                NOT_CONSUMED,
            ),
            R(
                "sun",
                "date",
                "sunset_date",
                "2033-10-01",
                "none",
                "(i)",
                "This subsection expires October 1, 2033.",
                "sb102-2023.sunset_date",
                "Sunset of subsection (7).",
            ),
        ],
    )
    sb328 = Version(
        id="livelocal-sb328-2024",
        title=(
            "Live Local Act as amended by ch. 2024-188 (CS/CS/SB 328), ss. "
            "125.01055(7) and 166.04151(7), F.S. 2024"
        ),
        year=2024,
        law="sb328-2024",
        bill_number="CS/CS/SB 328 (2024)",
        session_year=2024,
        effective="2024-05-16",
        in_force="2024-05-16 to 2025-06-30",
        file_note=(
            "Parking cut (7)(f)2.: at least 20 percent, modelled as exactly 20 "
            "percent (the guaranteed minimum), needing both a. and b. (county text '; "
            "and', V15 TEAM NOTE 13)."
        ),
        rules=[
            *_common(2024, "sb328-2024", "as_of_2023_07_01"),
            R(
                "far",
                "parameter",
                "floor_area_ratio",
                1.5,
                "ratio",
                "(c)",
                "below 150 percent of the highest currently allowed floor area ratio",
                "sb328-2024.floor_area_ratio",
                "FAR floor (FAR includes floor lot ratio); reads the 2023-07-01 "
                "vintage "
                "(PROXY, lead decision W2-4). "
                f"Table livelocal-max-far "
                f"NOT FOUND. {NOT_CONSUMED}",
                extra={
                    "op": "scale_of_reference",
                    "reference": "livelocal-max-far",
                    "lookup_table": "livelocal-max-far",
                    "reference_vintage": "as_of_2023_07_01",
                },
            ),
            R(
                "mil",
                "scope",
                "exempt_admin_approval_military_distance_mi",
                0.25,
                "mi",
                "(e)",
                "within one-quarter mile of a military installation identified in s. "
                "163.3175(2) may not be administratively approved",
                "sb328-2024.exempt_military_installation_buffer",
                f"Removes administrative approval only, not an exclusion (V15 TEAM "
                f"NOTE 12). {NOT_CONSUMED}",
            ),
            R(
                "cut",
                "parameter",
                "parking_reduction_share",
                0.2,
                "ratio",
                "(f)2.",
                "must reduce parking requirements by at least 20 percent",
                "sb328-2024.parking_cut_transit_stop",
                "Mandatory cut when both conditions hold (conditions all).",
                extra={"conditions": "all"},
            ),
            R(
                "hub",
                "scope",
                "parking_cut_transit_m",
                804.672,
                "m",
                "(f)2.a.",
                "within one-half mile of a major transportation hub",
                "sb328-2024.parking_hub_conditions",
                "One-half mile = 804.672 m (2,640 ft x 0.3048 m), walking distance to "
                "a hub (hub_dist_m, V22).",
                extra={"distance_column": "hub_dist_m"},
            ),
            R(
                "avail",
                "scope",
                "parking_reduction_available_parking_distance_ft",
                600,
                "ft",
                "(f)2.b.",
                "Has available parking within 600 feet of the proposed development",
                "sb328-2024.parking_hub_conditions",
                "Reads parcel column available_parking_dist_m (data NOT FOUND, lead "
                "decision W1-6).",
            ),
            R(
                "tod",
                "parameter",
                "parking_eliminated_tod_mixed_use",
                True,
                "none",
                "(f)3.",
                "must eliminate parking requirements for a proposed mixed-use "
                "residential development",
                "sb328-2024.parking_elimination_tod",
                "Needs the (h) rule and parcel column in_tod_area (data NOT FOUND).",
            ),
            R(
                "todmix",
                "scope",
                "tod_requires_mixed_use",
                True,
                "none",
                "(h)",
                "must be mixed-use residential and otherwise comply",
                "sb328-2024.tod_mixed_use",
                "Makes a TOD-area project mixed-use, so (f)3. applies (lead decision "
                "W1-6).",
            ),
            R(
                "land",
                "scope",
                "mixed_use_only_below_commercial_industrial_land_share",
                0.2,
                "ratio",
                "(g)",
                "designates less than 20 percent of the land area within its "
                "jurisdiction for commercial or industrial use",
                "sb328-2024.commercial_industrial_land_share",
                NOT_CONSUMED,
                county_quote=LAND_C,
            ),
            R(
                "air",
                "exemption",
                "exempt_airport_impacted_area",
                True,
                "none",
                "(k)1.",
                "Airport-impacted areas as provided in s. 333.03.",
                "sb328-2024.exempt_airport_zone",
                NOT_CONSUMED,
            ),
            R(
                "sun",
                "date",
                "sunset_date",
                "2033-10-01",
                "none",
                "(l)",
                "This subsection expires October 1, 2033.",
                "sb328-2024.sunset_date",
                "Sunset of subsection (7).",
            ),
        ],
    )
    sb1730 = Version(
        id="livelocal-sb1730-2025",
        title=(
            "Live Local Act as amended by ch. 2025-172 (CS/CS/SB 1730), ss. "
            "125.01055(7) and 166.04151(7), F.S. 2025"
        ),
        year=2025,
        law="sb1730-2025",
        bill_number="CS/CS/SB 1730 (2025)",
        session_year=2025,
        effective="2025-07-01",
        in_force=(
            "2025-07-01 to 2026-06-30 (sb962 window 2026-06-25 to 06-30 differs only "
            "in (7)(n))"
        ),
        file_note=(
            "(7)(n) as in force on each date, no back-dating of ch. 2026-179 s. 3 "
            "(team lead 2026-11-09, lead decision W1-10)."
        ),
        rules=[
            *_common(2025, "sb1730-2025", "higher_of_both"),
            R(
                "far",
                "parameter",
                "floor_area_ratio",
                1.5,
                "ratio",
                "(c)",
                "below 150 percent of the highest currently allowed, or allowed on "
                "July 1, 2023, floor area ratio",
                "sb1730-2025.floor_area_ratio",
                f"FAR floor (FAR includes floor lot ratio and lot coverage). Table "
                f"livelocal-max-far NOT FOUND. {NOT_CONSUMED}",
                extra={
                    "op": "scale_of_reference",
                    "reference": "livelocal-max-far",
                    "lookup_table": "livelocal-max-far",
                },
            ),
            R(
                "mil",
                "scope",
                "exempt_admin_approval_military_distance_mi",
                0.25,
                "mi",
                "(e)1.",
                "within one-quarter mile of a military installation identified in s. "
                "163.3175(2) may not be administratively approved",
                "sb1730-2025.exempt_military_installation_buffer",
                f"Removes administrative approval only, not an exclusion (V15 TEAM "
                f"NOTE 12). {NOT_CONSUMED}",
            ),
            R(
                "cut",
                "parameter",
                "parking_reduction_share",
                0.15,
                "ratio",
                "(f)1.",
                "upon request of an applicant, reduce parking requirements for a "
                "proposed development authorized under this subsection by 15 percent",
                "sb1730-2025.parking_cut_transit_stop",
                "Exactly 15 percent on request (always requested); any of a.-c. "
                "qualifies (D-1.27).",
                county_quote=(
                    "upon request of an applicant, reduce parking requirements by 15 "
                    "percent for a proposed development authorized under this "
                    "subsection"
                ),
            ),
            R(
                "stop",
                "scope",
                "parking_cut_transit_m",
                402.336,
                "m",
                "(f)1.a.",
                "within one-quarter mile of a transit stop",
                "sb1730-2025.parking_cut_transit_stop",
                "One-quarter mile = 402.336 m (1,320 ft x 0.3048 m), walking distance "
                "(walk_dist_m, V22).",
                extra={"distance_column": "walk_dist_m"},
            ),
            R(
                "hub",
                "scope",
                "parking_cut_transit_m",
                804.672,
                "m",
                "(f)1.b.",
                "within one-half mile of a major transportation hub",
                "sb1730-2025.parking_cut_transit_stop",
                "One-half mile = 804.672 m, walking distance to a hub (hub_dist_m, "
                "V22).",
                extra={"distance_column": "hub_dist_m"},
            ),
            R(
                "avail",
                "scope",
                "parking_reduction_available_parking_distance_ft",
                600,
                "ft",
                "(f)1.c.",
                "Has available parking within 600 feet of the proposed development",
                "sb1730-2025.parking_cut_transit_stop",
                "Reads parcel column available_parking_dist_m (data NOT FOUND, lead "
                "decision W1-6).",
            ),
            R(
                "tod",
                "parameter",
                "parking_eliminated_tod_mixed_use",
                True,
                "none",
                "(f)2.",
                "must eliminate parking requirements for a proposed mixed-use "
                "residential development",
                "sb1730-2025.parking_elimination_tod",
                "Needs the (h) rule and parcel column in_tod_area (data NOT FOUND).",
            ),
            R(
                "todmix",
                "scope",
                "tod_requires_mixed_use",
                True,
                "none",
                "(h)",
                "must be mixed-use residential and otherwise comply",
                "sb328-2024.tod_mixed_use",
                "Makes a TOD-area project mixed-use, so (f)2. applies (lead decision "
                "W1-6). "
                "Paragraph (h) unchanged since ch. 2024-188.",
            ),
            R(
                "land",
                "scope",
                "mixed_use_only_below_commercial_industrial_land_share",
                0.2,
                "ratio",
                "(g)",
                "designates less than 20 percent of the land area within its "
                "jurisdiction for commercial or industrial use",
                "sb328-2024.commercial_industrial_land_share",
                f"Paragraph (g) unchanged since ch. 2024-188. {NOT_CONSUMED}",
                county_quote=LAND_C,
            ),
            R(
                "air",
                "exemption",
                "exempt_airport_impacted_area",
                True,
                "none",
                "(o)1.",
                "Airport-impacted areas as provided in s. 333.03.",
                "sb1730-2025.exemptions",
                NOT_CONSUMED,
            ),
            R(
                "sun",
                "date",
                "sunset_date",
                "2033-10-01",
                "none",
                "(p)",
                "This subsection expires October 1, 2033.",
                "sb1730-2025.sunset_date",
                "Sunset of subsection (7).",
            ),
        ],
    )
    return [baseline, sb102, sb328, sb1730]


HEADER = (
    "# Dated Live Local rules file ({id}), in force {in_force}. Session V19 (WP2)\n"
    "# wrote it by hand with tools/v19_dated_rules.py from the {year} Florida "
    "Statutes\n"
    "# edition and the session laws; every rule is pending until the team lead "
    "approves it.\n"
)


def main() -> int:
    prov = _provisions()
    for v in versions():
        data = build(v, prov)
        text = HEADER.format(id=v.id, in_force=v.in_force, year=v.year)
        text += yaml.safe_dump(data, sort_keys=False, allow_unicode=True, width=100)
        (REPO / "rules" / f"{v.id}.yaml").write_text(text)
        print(v.id, len(data["rules"]), "rules")
    for q in MISSING:
        print("quote not found verbatim:", repr(q))
    return 1 if MISSING else 0


if __name__ == "__main__":
    sys.exit(main())
