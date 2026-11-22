# These tests check the V19 WP3 edits to rules/livelocal.yaml: the D-1.27 fixes, the
# L0a TEAM NOTEs, the (7)(a) land scope of every rule, the X5 and Q9 additions and
# what an approved copy does in the engine (other land unchanged). Session V19 made
# them; the parcels are synthetic. livelocal.yaml itself stays pending (L0b).
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow as pa
from b2p.compiler.split import fetch_statute
from b2p.reftables import references_for
from b2p.rules import RulesFile, load_rules, unconsumed_fields
from b2p.scenario import resolve
from class_baseline import class_baseline

ROOT = Path(__file__).resolve().parents[2]
FILE = ROOT / "rules" / "livelocal.yaml"
STATUTES = ROOT / "engine" / "tests" / "fixtures" / "compiler" / "statutes"
LL = ["commercial", "industrial", "mixed"]
# L0b item 3: public and religious land is eligible "regardless of the underlying
# zoning", so these rules carry no zoning narrowing
UNZONED = {"r098", "r099", "r100", "r101", "r102", "r103"}
REJECTED = set(
    [
        "r007",
        "r013",
        "r017",
        "r021",
        "r022",
        "r024",
        "r027",
        "r048",
        "r050",
        "r051",
        "r082",
        "r083",
    ]  # fmt: skip
    + ["r047", "r081", "r049"]  # D-1.27 duplicates
)


def rf() -> RulesFile:
    return load_rules(FILE)


def by_id() -> dict[str, Any]:
    return {r.id: r for r in rf().rules}


def test_version_sunset_and_statuses() -> None:
    f = rf()
    # V27a 0.5.1 (D-1.30 dates) and V27a-FIX 0.5.2 (scope.options); no rule
    assert f.version == "0.5.2" and str(f.source.sunset_date) == "2033-10-01"
    statuses = {r.id: r.status for r in f.rules}
    assert {k for k, v in statuses.items() if v == "rejected"} == REJECTED
    # L0b (STATUS row "L0b (livelocal.yaml)", main c07c711): every rule not
    # rejected is approved by the lead
    assert {v for k, v in statuses.items() if k not in REJECTED} == {"approved"}
    assert len(f.rules) == 95 + 27 + 6


def test_d127_floors_are_floors_never_caps() -> None:
    r = by_id()
    for rid in ["r036", "r038", "r043", "r069", "r071", "r076"]:
        assert (r[rid].field, r[rid].value, r[rid].op) == (
            "height_max_stories",
            3,
            "at_least",
        )


def test_d127_military_buffer_moved_and_parking_fields_wired() -> None:
    r = by_id()
    assert not [x.id for x in rf().rules if x.field == "transit_distance_m"]
    assert (
        r["r004"].field
        == r["r078"].field
        == "exempt_admin_approval_military_distance_mi"
    )
    cases = [
        ("r005", "walk_dist_m", 402.336),
        ("r019", "walk_dist_m", 402.336),
        ("r006", "hub_dist_m", 804.672),
        ("r020", "hub_dist_m", 804.672),
    ]
    for rid, col, metres in cases:
        assert (r[rid].field, r[rid].distance_column, r[rid].value) == (
            "parking_cut_transit_m", col, metres)  # fmt: skip
    for rid in ("r008", "r095"):
        assert (r[rid].field, r[rid].value, r[rid].unit) == (
            "parking_reduction_available_parking_distance_ft", 600, "ft")  # fmt: skip
    for rid in ("r093", "r094"):
        assert (r[rid].field, r[rid].value) == ("parking_reduction_share", 0.15)
    assert r["r009"].field == r["r023"].field == "parking_eliminated_tod_mixed_use"
    assert r["r011"].field == r["r026"].field == "tod_requires_mixed_use"


def test_no_rule_is_left_flagged_not_consumed_by_engine() -> None:
    assert not [r.id for r in rf().rules if "not_consumed_by_engine" in (r.note or "")]


def test_every_rule_has_its_jurisdiction_and_the_live_local_land() -> None:
    for r in rf().rules:
        sec = r.citation.clause.split("(")[0]
        if sec == "166.04151":
            assert (r.jurisdiction_kind, r.unincorporated) == ("municipality", False)
        else:
            assert (r.jurisdiction_kind, r.unincorporated) == ("county", True)
        if r.status == "rejected" or r.kind == "date" or r.id in UNZONED:
            continue
        classes = r.narrowing.zoning_classes if r.narrowing else []
        want = (
            ["industrial"] if r.field == "exempt_working_waterfront_industrial" else LL
        )
        assert classes == want, r.id


def test_only_the_e1_rules_write_approval_by_right() -> None:
    live = [r for r in rf().rules if r.status != "rejected"]
    assert sorted(r.id for r in live if r.field == "approval_by_right") == [
        "r044",
        "r077",
    ]


def test_every_new_or_edited_quote_is_verbatim_on_its_cited_line() -> None:
    texts = {
        s: fetch_statute(s, 2026, cache_dir=STATUTES, offline=True).splitlines()
        for s in ("166.04151", "125.01055")
    }
    for r in rf().rules:
        line = texts[r.citation.clause.split("(")[0]][(r.citation.line_start or 0) - 1]
        assert r.evidence_quote and r.evidence_quote in line, r.id


def test_rejected_rules_do_not_count_as_not_consumed_fields() -> None:
    # PA-19: the draft list counted fields of rejected rules
    fields = unconsumed_fields(rf())
    rejected_only = {r.field for r in rf().rules if r.status == "rejected"} - {
        r.field for r in rf().rules if r.status != "rejected"
    }
    assert rejected_only and not (rejected_only & set(fields))


def approved() -> RulesFile:
    f = rf()
    rules = [
        r
        if r.status == "rejected"
        else r.model_copy(
            update={
                "status": "approved",
                "reviewer": "test",
                "reviewed_at": "2026-11-15T10:00:00Z",
            }
        )  # fmt: skip
        for r in f.rules
    ]
    return f.model_copy(update={"rules": rules})


CLASSES = ["single_family", "agricultural", "two_family", "multifamily", "other",
           "commercial", "industrial", "mixed"]  # fmt: skip


def parcels(**cols: list[Any]) -> pa.Table:
    n = len(CLASSES)
    data: dict[str, Any] = {
        "parcel_id": [f"P{i}" for i in range(n)],
        "use_code": ["011"] * n,
        "zoning_class": CLASSES,
        "co_no": [11] * n,
        "place_geoid": pa.array(["", "1225175"] * (n // 2), pa.string()),
        "walk_dist_m": [10.0] * n,
        "hub_dist_m": [5000.0] * n,
    }
    data.update(cols)
    return pa.table(data)


def _resolve(p: pa.Table) -> Any:
    f = approved()
    return resolve(f, class_baseline(), p, references=references_for(f))


def test_an_approved_copy_leaves_every_other_class_unchanged() -> None:
    p = parcels(available_parking_dist_m=[0.0] * len(CLASSES), in_tod_area=[True] * 8)
    r = _resolve(p)
    other = np.array([c not in LL for c in CLASSES])
    for k, today in r.today.items():
        a, b = np.asarray(today)[other], np.asarray(r.bill[k])[other]
        assert np.array_equal(a, b, equal_nan=a.dtype.kind == "f"), k
    assert (r.bill["affordability_share"][~other] == 0.4).all()
    assert r.bill["approval_by_right"][~other].all()


def test_an_approved_copy_floors_height_and_cuts_parking_by_exactly_15_percent() -> (
    None
):
    r = _resolve(parcels())
    i = {c: CLASSES.index(c) for c in CLASSES}
    h = r.bill["height_max_stories"]
    assert h[i["mixed"]] == 6.0  # a 6-story district is never lowered to 3
    assert h[i["commercial"]] >= 3 and h[i["industrial"]] == 5.0
    # commercial needs 1.5 spaces today; the stop is 10 m away: exactly 15 percent
    assert r.bill["parking_min_per_unit"][i["commercial"]] == 1.5 * 0.85
    assert r.rule_conflicts == {}


def test_tod_eliminates_minimums_only_in_a_tod_area() -> None:
    p = parcels(
        walk_dist_m=[5000.0] * 8, in_tod_area=[False] * 5 + [True, False, False]
    )
    r = _resolve(p)
    c = CLASSES.index("commercial")
    assert r.bill["parking_min_per_unit"][c] == 0.0
    assert r.bill["parking_min_per_unit"][CLASSES.index("industrial")] is not None


# --- L0b edits (lead decision "EDIT then APPROVE", 2026-11-15) ------------------


def test_l0b_historic_listing_date_and_radius_rules_are_added() -> None:
    added = {(r.field, r.citation.clause): r for r in rf().rules if r.id > "r122"}
    for sec in ("166.04151", "125.01055"):
        d = added[("historic_district_listed_before_date", f"{sec}(7)(d)3.")]
        assert (d.kind, d.value) == ("date", "2000-01-01")
        one = added[("height_lookup_radius_mi", f"{sec}(7)(d)1.")]
        assert (one.value, one.unit) == (1, "mi")
        three = added[("historic_height_lookup_radius_mi", f"{sec}(7)(d)3.")]
        assert (three.value, three.unit) == (0.75, "mi")
        for r in (one, three):
            assert "livelocal-max-height" in (r.note or "")
            assert "NOT FOUND" in (r.note or "")
    assert len(added) == 6


def test_l0b_public_and_religious_land_rules_are_not_narrowed_by_zoning() -> None:
    r = by_id()
    for rid in ("r098", "r099", "r100", "r101", "r102", "r103"):
        assert r[rid].narrowing is None, rid
        assert "regardless of the underlying zoning" in (r[rid].note or "")
        assert "not modelled" in (r[rid].note or "")


def test_l0b_stale_draft_notes_are_refreshed() -> None:
    r = by_id()
    for rid in ("r004", "r092", "r093", "r094", "r095"):
        note = r[rid].note or ""
        assert not note.startswith("rejected: "), rid
        assert "model note" not in note and "converted to meters" not in note, rid


def test_l0b_approval_names_the_lead_and_the_row_time_and_the_file_runs() -> None:
    import datetime as dt

    from b2p.rules import is_runnable, runnable_problems

    when = dt.datetime.fromisoformat("2026-11-15T09:49:08-05:00")
    live = [r for r in rf().rules if r.status != "rejected"]
    assert {r.reviewer for r in live} == {
        "project lead (delegated by team lead 2026-11-15)"
    }
    assert {r.reviewed_at for r in live} == {when}
    assert runnable_problems(rf()) == [] and is_runnable(rf())
    # V27a added 0.5.1 (metadata only) after the L0b entry
    l0b = next(c for c in rf().changelog if c.version == "0.5.0")
    assert "c07c711" in l0b.note
