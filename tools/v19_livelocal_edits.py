"""This tool applies the V19 WP3 edits to rules/livelocal.yaml: the D-1.27 fixes, the
L0a TEAM NOTEs (panel/run-2026-10-29-v3/L0a-LEAD-REVIEW-20261115.md, a LEAD DECISION
in STATUS.md) and the (7)(a) land scope of every rule. Session V19 (WP3) made it; it
runs once on livelocal.yaml 0.3.0 and refuses any other version.

Every rule stays `pending` (L0b, the approval, is the lead's); an L0a reject becomes
`rejected` with the reason in its note. Each new or changed quote is checked verbatim
against the 2026 statute text (engine/tests/fixtures/compiler/statutes, fetch_statute
offline), the text the rules file already cites by line.
Run: uv run python -I tools/v19_livelocal_edits.py
"""

from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Any

import yaml
from b2p.compiler.split import fetch_statute
from b2p.fields import REGISTRY
from b2p.rules import read_yaml

REPO = Path(__file__).resolve().parents[1]
FILE = REPO / "rules" / "livelocal.yaml"
STATUTES = REPO / "engine" / "tests" / "fixtures" / "compiler" / "statutes"
LIVE_LOCAL = ["commercial", "industrial", "mixed"]
L0A = "L0a (panel/run-2026-10-29-v3/L0a-LEAD-REVIEW-20261115.md, LEAD DECISION)"
D127 = "D-1.27 (06-DESIGN)"
MISSING: list[str] = []


def _texts() -> dict[str, list[str]]:
    return {
        s: fetch_statute(s, 2026, cache_dir=STATUTES, offline=True).splitlines()
        for s in ("166.04151", "125.01055")
    }


TEXTS = _texts()


def _line_of(clause: str, quote: str, hint: int | None = None) -> int:
    lines = TEXTS[clause.split("(")[0]]
    if hint and quote in lines[hint - 1]:
        return hint
    for n, line in enumerate(lines, 1):
        if quote in line and n >= 90:
            return n
    MISSING.append(f"{clause}: {quote!r}")
    return 0


# id -> (source, change text, patch); "reject" in patch rejects the rule.
def edits() -> dict[str, tuple[str, str, dict[str, Any]]]:
    e: dict[str, tuple[str, str, dict[str, Any]]] = {}

    def add(ids: str, src: str, what: str, **patch: Any) -> None:
        for rid in ids.split():
            e[rid] = (src, what, patch)

    # --- D-1.27 ---------------------------------------------------------------
    add(
        "r036 r038 r043 r069 r071 r076",
        D127,
        "floors-as-caps fixed: the 3 stories are a floor (op at_least), never a cap "
        "that lowers a taller district",
        op="at_least",
    )
    add(
        "r004",
        D127,
        "military buffer moved off transit_distance_m: removes "
        "administrative approval only (not modelled; no s. 163.3175(2) installation "
        "in Alachua per L0a r078)",
        kind="scope",
        field="exempt_admin_approval_military_distance_mi",
        value=0.25,
        unit="mi",
    )
    add(
        "r005 r019",
        D127,
        "(f)1.a. one-quarter mile of a transit stop writes "
        "parking_cut_transit_m (walking distance, V22 walk_dist_m)",
        kind="scope",
        field="parking_cut_transit_m",
        value=402.336,
        unit="m",
        distance_column="walk_dist_m",
    )
    add(
        "r006 r020",
        D127,
        "(f)1.b. one-half mile of a major transportation hub "
        "writes parking_cut_transit_m (804.672 m exact; V22 hub_dist_m)",
        kind="scope",
        field="parking_cut_transit_m",
        value=804.672,
        unit="m",
        distance_column="hub_dist_m",
    )
    add(
        "r008",
        D127,
        "(f)1.c. 600 ft available parking wired (reads parcel column "
        "available_parking_dist_m; data NOT FOUND, lead decision W1-6)",
        kind="scope",
        field="parking_reduction_available_parking_distance_ft",
        value=600,
        unit="ft",
    )
    add(
        "r095",
        D127 + " and L0a r095",
        "county twin of r008, revived from the "
        "verifier's wrong_unit rejection with the right field and unit",
        kind="scope",
        field="parking_reduction_available_parking_distance_ft",
        value=600,
        unit="ft",
        status="pending",
    )
    add(
        "r093 r094",
        D127,
        "(f)1. is exactly a 15 percent cut on request (always "
        "requested); revived from the verifier's wrong_unit rejection",
        kind="parameter",
        field="parking_reduction_share",
        value=0.15,
        unit="ratio",
        status="pending",
    )
    add(
        "r009",
        D127,
        "(f)2. TOD eliminates parking minimums, wired with (h) r011 "
        "(reads parcel column in_tod_area; data NOT FOUND)",
        kind="parameter",
        field="parking_eliminated_tod_mixed_use",
        value=True,
        unit="none",
    )
    add(
        "r023",
        D127 + " and L0a r023",
        "county twin of r009",
        kind="parameter",
        field="parking_eliminated_tod_mixed_use",
        value=True,
        unit="none",
    )
    add(
        "r011",
        D127,
        "(h) a TOD-area project must be mixed-use residential, so "
        "(f)2. applies to it (lead decision W1-6)",
        kind="scope",
        field="tod_requires_mixed_use",
        value=True,
        unit="none",
    )
    add(
        "r026",
        L0A,
        "county (h), twin of r011",
        kind="scope",
        field="tod_requires_mixed_use",
        value=True,
        unit="none",
    )
    add(
        "r047 r081",
        D127,
        "reject: duplicates r009/r023; parking_min_per_unit 0 "
        "would eliminate parking on every Live Local parcel, not only in a TOD area",
        reject=True,
    )
    add("r049", L0A + " r049", "reject: duplicates r011 (same (h) clause)", reject=True)
    add(
        "r035 r068",
        D127 + " and L0a Q3",
        "height floor reference: op reference on "
        "livelocal-max-height (the tallest local height within 1 mile; table NOT "
        "FOUND, so listed, not applied; radius not modelled, lead decision W2-3)",
        op="reference",
        reference="livelocal-max-height",
        lookup_table="livelocal-max-height",
    )
    # --- L0a edits ---------------------------------------------------------------
    add(
        "r003 r018",
        L0A,
        "the adjacency condition as a count",
        kind="parameter",
        field="adjacent_sf_min_contiguous_homes",
        value=25,
        unit="homes",
    )
    add(
        "r010",
        L0A,
        "(g) condition, not an exemption; per-municipality land share NOT FOUND",
        kind="scope",
        field="mixed_use_only_below_commercial_industrial_land_share",
        value=0.2,
        unit="ratio",
    )
    add(
        "r025",
        L0A,
        "(g) condition inside a multicounty independent special district "
        "without ad valorem power (the share is of the district)",
        kind="scope",
        field="mixed_use_only_below_commercial_industrial_land_share",
        value=0.2,
        unit="ratio",
    )
    add(
        "r012",
        L0A + " X3",
        "bonus approval, kept apart from approval_by_right",
        kind="parameter",
        field="bonus_approval_by_right",
        value=True,
        unit="none",
    )
    add("r016", L0A, "", field="assemblage_max_separation_ft", value=15, unit="ft")
    add("r029 r062", L0A + " X3", "", field="zoning_change_not_required")
    add("r030 r063", L0A + " Q7", "", field="mixed_use_min_residential_share")
    add(
        "r031 r064",
        L0A + " Q7",
        "it caps what the government may require",
        field="mixed_use_max_required_nonresidential_share",
    )
    add(
        "r032 r065",
        L0A + " Q4",
        "a subparagraph expiry, not the file sunset",
        kind="date",
        field="assemblage_rule_expiration_date",
    )
    add(
        "r033 r066",
        L0A + " and D-1.26",
        "two-vintage density floor (op reference)",
        op="reference",
        reference="livelocal-max-density",
    )
    add(
        "r034 r067",
        L0A + " and D-1.26",
        "150 percent FAR floor (table NOT FOUND)",
        kind="principle",
        field="far_floor_multiplier",
        op="scale_of_reference",
        reference="livelocal-max-far",
    )
    add(
        "r037 r070",
        L0A + " Q3",
        "one term of the optional local cap next to single-"
        "family homes (applies only when r003/r018 hold)",
        kind="principle",
        field="height_adjacent_sf_property_max_stories",
        lookup_table="livelocal-max-height",
    )
    add(
        "r039 r072",
        L0A + " Q8",
        "optional local cap next to single-family homes, never a general cap",
        field="height_adjacent_sf_cap_stories",
    )
    add(
        "r040",
        L0A + " Q2",
        "applies only inside an area of critical state concern "
        "(design choice; counsel O2)",
        field="story_max_height_ft",
        unit="ft",
    )
    add(
        "r041 r074",
        L0A,
        "not an exemption: the historic condition of the optional (d)3. height cap",
        kind="scope",
        field="historic_nrhp_parcel",
    )
    add(
        "r042 r075",
        L0A + " Q3",
        "optional local historic height cap (radius 0.75 mi "
        "not modelled; includes conditional heights)",
        kind="principle",
        field="historic_height_cap_stories",
        lookup_table="livelocal-max-height",
    )
    add(
        "r044 r077",
        L0A + " X3",
        "the only approval_by_right rule; the military "
        "quarter mile (r004/r078) is not modelled",
    )
    add("r045 r079", L0A + " X3", "", field="demolition_approval_by_right")
    add(
        "r046 r080",
        L0A,
        "not an exemption: design rules only, no envelope effect",
        kind="parameter",
        field="historic_architectural_design_rules_allowed",
    )
    add(
        "r052 r084",
        L0A,
        "airport-impacted area layer NOT FOUND (O6)",
        field="exempt_airport_impacted_area",
    )
    add("r053 r085", L0A, "", field="exempt_working_waterfront_industrial")
    add("r054 r086", L0A + " X4", "", field="exempt_wekiva_study_area")
    add("r055 r087", L0A + " X4", "", field="exempt_everglades_protection_area")
    add(
        "r056 r088",
        L0A + " X4",
        "open-space districts (O4 counsel)",
        field="exempt_open_space_districts",
    )
    add(
        "r057",
        L0A + " Q4",
        "a date condition of (o)5., not an effective date",
        field="open_space_ldr_in_existence_before_date",
    )
    add(
        "r073 r092",
        L0A,
        "150 percent of the tallest adjacent building (heights NOT "
        "FOUND); r092 revived from the verifier's wrong_type/wrong_unit rejection",
        kind="parameter",
        field="height_adjacent_sf_tallest_multiplier",
        value=1.5,
        unit="ratio",
        lookup_table="livelocal-tallest-adjacent-building",
        status="pending",
    )
    add(
        "r078",
        L0A,
        "removes administrative approval only, not an exclusion",
        kind="scope",
        field="exempt_admin_approval_military_distance_mi",
        value=0.25,
        unit="mi",
    )
    for rid, why in {
        "r007": "duplicates r006 (same clause, no value); the hub definition is D-1.29",
        "r013": "no rule content ('a municipality may allow'); (k) is permissive",
        "r017": "'A county' is not a rule (short_quote)",
        "r021": "'A county' is not a rule (short_quote)",
        "r022": "duplicates the mixed-use condition of r026 and r081",
        "r024": "only the narrowing of r025",
        "r027": "as r013",
        "r048": "approval_by_right False contradicts (e)1.; r010 carries (g)",
        "r050": "(k) is permissive, local discretion, no parcel rule",
        "r051": "a litigation fee cap has no parcel effect",
        "r082": "as r048",
        "r083": "as r051",
    }.items():
        add(rid, L0A, f"reject: {why}", reject=True)
    return e


def new_rules() -> list[dict[str, Any]]:
    """X5 and Q9 additions (L0a), city and county twins."""
    out: list[dict[str, Any]] = []
    spec = [
        (
            "scope",
            "far_includes_lot_coverage",
            True,
            "none",
            "(7)(c)",
            "includes floor lot ratio and lot coverage",
            97,
            L0A + " X5",
        ),
        (
            "scope",
            "eligible_public_owned_land",
            True,
            "none",
            "(7)(a)1.",
            "on property owned by a county, municipality, or school district",
            94,
            L0A + " Q9 (not an engine zoning class: not modelled)",
        ),
        (
            "scope",
            "religious_site_min_acres",
            3,
            "acres",
            "(7)(a)1.",
            "more than 3 acres in size and owned by a religious institution",
            94,
            L0A + " Q9 (strict: more than 3 acres; not modelled)",
        ),
        (
            "scope",
            "religious_worship_min_years",
            10,
            "years",
            "(7)(a)1.",
            "which has contained a house of public worship for at least 10 years",
            94,
            L0A + " Q9 (10 years of worship NOT FOUND; not modelled)",
        ),
        (
            "scope",
            "commercial_use_by_right_zoning_counts",
            True,
            "none",
            "(7)(n)1.",
            "is considered commercial use for the purposes of this section",
            119,
            L0A + " X5",
        ),
        (
            "scope",
            "industrial_use_by_right_zoning_counts",
            True,
            "none",
            "(7)(n)2.",
            "is considered industrial use for the purposes of this section",
            120,
            L0A + " X5",
        ),
        (
            "scope",
            "farms_not_commercial_use",
            True,
            "none",
            "(7)(n)1.",
            "raised on the premises, are not commercial use",
            119,
            L0A + " X5",
        ),
        (
            "scope",
            "farms_not_industrial_use",
            True,
            "none",
            "(7)(n)2.",
            "raised on the premises, are not industrial use",
            120,
            L0A + " X5",
        ),
        (
            "scope",
            "farms_not_mixed_use",
            True,
            "none",
            "(7)(n)3.",
            "The term does not include farms or farm operations as defined in s. "
            "823.14(3)",
            121,
            L0A + " X5",
        ),
        (
            "scope",
            "residential_recreational_not_commercial_use",
            True,
            "none",
            "(7)(n)1.",
            "within an area designated for residential use are not commercial use",
            119,
            L0A + " X5",
        ),
        (
            "scope",
            "residential_recreational_not_industrial_use",
            True,
            "none",
            "(7)(n)2.",
            "within an area designated for residential use are not industrial use",
            120,
            L0A + " X5",
        ),
        (
            "scope",
            "residential_recreational_not_mixed_use",
            True,
            "none",
            "(7)(n)3.",
            "within an area designated for residential use are not mixed use",
            121,
            L0A + " X5",
        ),
    ]
    for kind, field, value, unit, para, quote, hint, src in spec:
        for sec in ("166.04151", "125.01055"):
            out.append(_new(kind, field, value, unit, sec + para, quote, hint, src))
    out.append(
        _new(
            "parameter",
            "assemblage_max_separation_ft",
            15,
            "ft",
            "166.04151(7)(a)2.",
            "separated by no more than 15 feet of land",
            95,
            L0A + " X5 (city twin of r016)",
        )
    )
    out.append(
        _new(
            "scope",
            "bonus_approval_by_right",
            True,
            "none",
            "125.01055(7)(j)2.",
            "the bonus must be administratively approved by the county",
            114,
            L0A + " X5 (county twin of r012)",
        )
    )
    out.append(
        _new(
            "date",
            "open_space_ldr_in_existence_before_date",
            "2026-07-01",
            "none",
            "125.01055(7)(o)5.",
            "which are in existence before July 1, 2026",
            128,
            L0A + " r088 (county twin of r057)",
        )
    )
    return out


def _new(
    kind: str,
    field: str,
    value: Any,
    unit: str,
    clause: str,
    quote: str,
    hint: int,
    src: str,
) -> dict[str, Any]:
    line = _line_of(clause, quote, hint)
    return {
        "id": "",
        "kind": kind,
        "field": field,
        "value": value,
        "unit": unit,
        "narrowing": None,
        "citation": {"clause": clause, "line_start": line},
        "evidence_quote": quote,
        "confidence": 1.0,
        "status": "pending",
        "reviewer": None,
        "reviewed_at": None,
        "lookup_table": None,
        "basis": "source",
        "note": f"Added in V19 WP3 by hand: {src}. Quote verbatim from "
        f"https://www.flsenate.gov/Laws/Statutes/2026/{clause.split('(')[0]}, "
        f"line {line} of the 2026 text (opened 2026-11-15).",
    }


_FLAGS = re.compile(r"not_consumed_by_engine(, )?|, not_consumed_by_engine")


def _engine_note(r: dict[str, Any]) -> str:
    if r["status"] == "rejected":
        return ""
    if r["field"] in REGISTRY:
        return f" Engine: registry field {r['field']} (read when approved)."
    return " Engine: not consumed (no registry field); recorded for review."


def apply(data: dict[str, Any]) -> dict[str, Any]:
    if data.get("version") != "0.3.0":
        raise SystemExit(f"expected livelocal.yaml 0.3.0, found {data.get('version')}")
    table = edits()
    for r in data["rules"]:
        r["note"] = _FLAGS.sub("", r.get("note") or "").replace("flags: ;", "flags:")
        r["note"] = r["note"].replace("flags: ; ", "").replace("; flags: ", "; ")
        sec = r["citation"]["clause"].split("(")[0]
        src, what, patch = table.get(r["id"], ("", "", {}))
        patch = dict(patch)
        # X1 (D-1.26): city or county land.
        if sec == "166.04151":
            r["jurisdiction_kind"] = "municipality"
        else:
            r["jurisdiction_kind"] = "county"
            r["unincorporated"] = True
        if patch.pop("reject", False):
            r["status"] = "rejected"
            r["note"] = f"{src}: {what}. {r['note']}".strip()
            continue
        for k, v in patch.items():
            r[k] = v
        if r["kind"] != "date":
            words = (r.get("narrowing") or {}).get("zoning_classes") or []
            classes = (
                ["industrial"]
                if r["field"] == "exempt_working_waterfront_industrial"
                else list(LIVE_LOCAL)
            )
            if words and words != classes:
                r["note"] += f" Draft narrowing words: {', '.join(words)}."
            uses = (r.get("narrowing") or {}).get("use_codes") or []
            if uses:  # draft words, not DOR use codes: kept in the note only
                r["note"] += f" Draft narrowing use words: {', '.join(uses)}."
            r["narrowing"] = {"use_codes": [], "zoning_classes": classes}
        if src:
            r["note"] = f"{r['note']} V19 WP3 edit, {src}: {what or 'field renamed'}."
        r["note"] = (r["note"] + _engine_note(r)).strip()
    start = 96
    for i, r in enumerate(new_rules()):
        r["id"] = f"r{start + i:03d}"
        sec = r["citation"]["clause"].split("(")[0]
        r["jurisdiction_kind"] = "municipality" if sec == "166.04151" else "county"
        if sec == "125.01055":
            r["unincorporated"] = True
        if r["kind"] != "date":
            r["narrowing"] = {"use_codes": [], "zoning_classes": list(LIVE_LOCAL)}
        r["note"] += _engine_note(r)
        data["rules"].append(r)
    data["version"] = "0.4.0"
    data["source"]["sunset_date"] = "2033-10-01"
    data["changelog"].append(
        {
            "version": "0.4.0",
            "date": "2026-11-15",
            "note": (
                "V19 WP3 (tools/v19_livelocal_edits.py): D-1.27 edits (3-story floors "
                "as "
                "op at_least; r004 military buffer off transit_distance_m; "
                "r005/r006/r019/"
                "r020 write parking_cut_transit_m; r008/r095 600 ft and r009/r023 with "
                "r011/r026 TOD wired; (f)1. exactly 15 percent; (f)2. TOD eliminates "
                "minimums), the L0a TEAM NOTEs (LEAD DECISION 2026-11-15; X5 "
                "back-dating "
                "dropped per lead decision W1-10), every rule scoped to zoning classes "
                "commercial, industrial and mixed ((7)(a)), jurisdiction_kind on every "
                "rule (D-1.26), source.sunset_date 2033-10-01 (Q4). Every rule stays "
                "pending until L0b; L0a rejects are rejected with the reason in the "
                "note."
            ),
        }
    )
    return data


L0B = "L0b (LEAD DECISION 2026-11-15, EDIT then APPROVE)"
# Set once the lead's L0b STATUS.md row is committed: (reviewed_at, row commit).
L0B_APPROVAL: tuple[str, str] | None = ("2026-11-15T09:49:08-05:00", "c07c711")
REVIEWER = "project lead (delegated by team lead 2026-11-15)"


def apply_l0b(data: dict[str, Any]) -> dict[str, Any]:
    """The lead's L0b edits on 0.4.0 (1-4), then, when L0B_APPROVAL is set, the
    approval of every rule not rejected (5)."""
    rules = {r["id"]: r for r in data["rules"]}
    # 3. public and religious land: "regardless of the underlying zoning".
    for rid in ("r098", "r099", "r100", "r101", "r102", "r103"):
        r = rules[rid]
        r["narrowing"] = None
        r["note"] += (
            f' {L0B}: no zoning narrowing; the clause reads "regardless of the '
            'underlying zoning" ((7)(a)1.); not modelled (no engine land class).'
        )
    # 4. stale draft notes (the compile's model notes and verifier text).
    for rid in ("r004", "r092", "r093", "r094", "r095"):
        r = rules[rid]
        note = r["note"]
        keep = note[note.index("V19 WP3 edit") :] if "V19 WP3 edit" in note else note
        r["note"] = f"{L0B}: the draft note was stale and is replaced. {keep}"
    # 1. and 2. the historic listing date and the lookup radii, city and county.
    table = (
        " The lookup table livelocal-max-height is NOT FOUND (lead decision W2-3): "
        "the radius is recorded, not applied."
    )
    spec = [
        (
            "date",
            "historic_district_listed_before_date",
            "2000-01-01",
            "none",
            "(7)(d)3.",
            "listed in the National Register of Historic Places before January 1, 2000",
            100,
            f"{L0B} item 1 (L0a r041/r074 date)",
            "",
        ),
        (
            "parameter",
            "height_lookup_radius_mi",
            1,
            "mi",
            "(7)(d)1.",
            "within 1 mile of the proposed development",
            98,
            f"{L0B} item 2 (radius of r035/r068)",
            table,
        ),
        (
            "parameter",
            "historic_height_lookup_radius_mi",
            0.75,
            "mi",
            "(7)(d)3.",
            "within three-fourths of a mile of the proposed development",
            100,
            f"{L0B} item 2 (radius of r042/r075)",
            table,
        ),
    ]
    n = len(data["rules"]) + 1
    for kind, field, value, unit, para, quote, hint, src, extra in spec:
        for sec in ("166.04151", "125.01055"):
            r = _new(kind, field, value, unit, sec + para, quote, hint, src)
            r["id"] = f"r{n:03d}"
            n += 1
            r["jurisdiction_kind"] = "municipality" if sec == "166.04151" else "county"
            if sec == "125.01055":
                r["unincorporated"] = True
            if kind != "date":
                r["narrowing"] = {"use_codes": [], "zoning_classes": list(LIVE_LOCAL)}
            r["note"] += extra + _engine_note(r)
            data["rules"].append(r)
    data["version"] = "0.5.0"
    note = (
        "L0b (lead, 2026-11-15, LEAD DECISION delegated by the team lead): edits 1-4 "
        "(r041/r074 historic listing date, the (d)1. and (d)3. lookup radii, no "
        "zoning narrowing on public and religious land, stale draft notes refreshed)"
    )
    if L0B_APPROVAL is not None:
        when, row = L0B_APPROVAL
        for r in data["rules"]:
            if r["status"] != "rejected":
                r["status"] = "approved"
                r["reviewer"] = REVIEWER
                r["reviewed_at"] = when
        note += (
            f", then every rule not rejected approved (STATUS.md L0b row, main {row}, "
            f"{when})"
        )
    data["changelog"].append(
        {"version": "0.5.0", "date": "2026-11-15", "note": note + "."}
    )
    return data


def main() -> int:
    raw = FILE.read_text()
    header = "".join(ln + "\n" for ln in raw.splitlines() if ln.startswith("#"))
    header = header.split("\nid:")[0] if "\nid:" in header else header
    data: dict[str, Any] = read_yaml(FILE)
    out = apply_l0b(apply(data))
    if MISSING:
        for m in MISSING:
            print("quote not found verbatim:", m)
        return 1
    text = header + yaml.safe_dump(out, sort_keys=False, allow_unicode=True, width=100)
    FILE.write_text(text)
    print("livelocal.yaml", out["version"], len(out["rules"]), "rules")
    return 0


if __name__ == "__main__":
    sys.exit(main())
