# These tests check the four dated Live Local rules files of D-1.38 and D-4.11
# (baseline 2020-2022, SB 102 2023, SB 328 2024, SB 1730 2025): every rule pending and
# refused by the run, every quote verbatim in the statute edition it cites, every rule
# citing its session law, city and county twins, and what each file does in the
# engine once approved. Session V19 (WP2) made them; parcels are synthetic.
import hashlib
import re
import subprocess
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow as pa
import pytest
import yaml
from b2p.dated_rules import DATED_FILES, FILE_OF_VERSION, segments
from b2p.rules import RulesFile, is_runnable, load_rules, runnable_problems
from b2p.scenario import resolve
from class_baseline import class_baseline

ROOT = Path(__file__).resolve().parents[2]
RULES = ROOT / "rules"
STATUTES = ROOT / "engine" / "tests" / "fixtures" / "v19" / "statutes"
YEAR = {
    "livelocal-baseline-2020-2022": 2022,
    "livelocal-sb102-2023": 2023,
    "livelocal-sb328-2024": 2024,
    "livelocal-sb1730-2025": 2025,
}


def files() -> dict[str, RulesFile]:
    return {name: load_rules(RULES / f"{name}.yaml") for name in DATED_FILES}


def approved(rf: RulesFile) -> RulesFile:
    rules = [
        r.model_copy(
            update={
                "status": "approved",
                "reviewer": "test",
                "reviewed_at": "2026-11-15T08:00:00Z",
            }
        )
        for r in rf.rules
    ]
    return rf.model_copy(update={"rules": rules})


def test_every_dated_file_exists_under_its_id() -> None:
    assert set(DATED_FILES) <= set(FILE_OF_VERSION.values())
    for name, rf in files().items():
        assert rf.id == name


APPROVER = "project lead (delegated by team lead 2026-11-15)"


def test_every_rule_is_approved_as_the_d_4_11_row_says_and_the_files_run() -> None:
    # STATUS row "V19 dated rule files (D-4.11)", main 1922e60 (2026-11-15T09:04:10)
    import datetime as dt

    when = dt.datetime.fromisoformat("2026-11-15T09:04:10-05:00")
    for rf in files().values():
        assert {r.status for r in rf.rules} == {"approved"}
        assert {r.reviewer for r in rf.rules} == {APPROVER}
        assert {r.reviewed_at for r in rf.rules} == {when}
        assert runnable_problems(rf) == [] and is_runnable(rf)
        assert rf.version == "0.2.0" and "D-4.11" in rf.changelog[-1].note


def test_a_pending_copy_is_still_refused_by_the_run() -> None:
    for rf in files().values():
        pending = [r.model_copy(update={"status": "pending"}) for r in rf.rules]
        assert not is_runnable(rf.model_copy(update={"rules": pending}))


def test_the_as_of_2023_reading_is_labelled_proxy() -> None:
    for name, rf in files().items():
        for r in rf.rules:
            if r.reference_vintage == "as_of_2023_07_01":
                assert "PROXY" in (r.note or ""), (name, r.id)
    text = (ROOT / "tools" / "v19_dated_rules.py").read_text()
    assert "PROXY" in text


def test_the_baseline_10_percent_note_names_the_sail_condition() -> None:
    rf = files()["livelocal-baseline-2020-2022"]
    name = "discretionary_approval_min_affordable_share"
    notes = [r.note or "" for r in rf.rules if r.field == name]
    assert len(notes) == 2
    assert all("s. 420.5087" in n and "SAIL" in n for n in notes)


def test_every_quote_is_verbatim_on_its_cited_line_of_the_statute_edition() -> None:
    for name, rf in files().items():
        for r in rf.rules:
            section = r.citation.clause.split("(")[0]
            text = (STATUTES / f"{section}-{YEAR[name]}.txt").read_text().splitlines()
            line = text[(r.citation.line_start or 0) - 1]
            assert r.evidence_quote and r.evidence_quote in line, (name, r.id)
            assert f"Statutes/{YEAR[name]}/{section}" in (r.note or "")


def test_every_rule_cites_an_opened_session_law_provision() -> None:
    laws = yaml.safe_load((RULES / "livelocal-session-laws.yaml").read_text())
    ids = {p["id"] for law in laws["laws"] for p in law["provisions"]}
    for rf in files().values():
        for r in rf.rules:
            note = r.note or ""
            assert "Laws of Fla. ch. " in note and "https://laws.flrules.org/" in note
            found = re.search(r"provision ([\w.-]+)\)", note)
            assert found and found.group(1) in ids, r.id


def test_city_and_county_twins_carry_their_jurisdiction_kind() -> None:
    for rf in files().values():
        city = [r for r in rf.rules if r.citation.clause.startswith("166.04151")]
        county = [r for r in rf.rules if r.citation.clause.startswith("125.01055")]
        assert len(city) == len(county) == len(rf.rules) // 2
        assert {r.jurisdiction_kind for r in city} == {"municipality"}
        assert {(r.jurisdiction_kind, r.unincorporated) for r in county} == {
            ("county", True)
        }
        assert [r.field for r in city] == [r.field for r in county]


def test_text_hash_is_of_the_two_statute_texts() -> None:
    for name, rf in files().items():
        y = YEAR[name]
        m = (STATUTES / f"166.04151-{y}.txt").read_bytes()
        c = (STATUTES / f"125.01055-{y}.txt").read_bytes()
        assert rf.source.text_hash == hashlib.sha256(m + b"\0" + c).hexdigest()


def test_effective_dates_match_the_session_law_segments() -> None:
    starts = {FILE_OF_VERSION[v]: a for a, _, v in reversed(segments())}
    for name, rf in files().items():
        if rf.source.effective_date is not None:
            assert rf.source.effective_date == starts[name], name
    assert files()["livelocal-baseline-2020-2022"].source.effective_date is None


def spawn_python(*args: str) -> "subprocess.CompletedProcess[str]":
    """Run the test interpreter on args through posix_spawn, never fork (V27a WP1b).

    subprocess forks by default (close_fds=True). On macOS a fork of a pytest process
    in which an engine run has started the native thread pools can crash the child
    before exec (returncode -11), so this test failed after test_livelocal_run,
    test_rdev or test_v27a, by test order. close_fds=False with the absolute
    sys.executable and no cwd makes subprocess use posix_spawn, as b2p.retention and
    b2p.compiler.pdf already do. V21: through b2p.io.spawn (call_lint spawn rules)."""
    import sys

    from b2p.io import spawn

    done = spawn([sys.executable, *args], timeout=600)
    return subprocess.CompletedProcess(
        done.args, done.returncode, done.stdout.decode(), done.stderr.decode()
    )


def test_the_generator_reproduces_the_committed_files(tmp_path: Path) -> None:
    before = {n: (RULES / f"{n}.yaml").read_bytes() for n in DATED_FILES}
    out = spawn_python("-I", str(ROOT / "tools" / "v19_dated_rules.py"))
    after = {n: (RULES / f"{n}.yaml").read_bytes() for n in DATED_FILES}
    for n in DATED_FILES:  # never leave the tree changed
        (RULES / f"{n}.yaml").write_bytes(before[n])
    assert out.returncode == 0, out.stdout + out.stderr
    assert after == before


def parcels(**cols: list[Any]) -> pa.Table:
    n = 4
    data: dict[str, Any] = {
        "parcel_id": [f"P{i}" for i in range(n)],
        "use_code": ["011"] * n,
        "zoning_class": ["commercial", "commercial", "mixed", "commercial"],
        "co_no": [11] * n,
        "place_geoid": pa.array(["", "1225175", "", "1225175"], pa.string()),
        "walk_dist_m": [100.0, 100.0, 900.0, 900.0],
        "hub_dist_m": [700.0, 900.0, 700.0, 900.0],
    }
    data.update(cols)
    return pa.table(data)


def _resolve(name: str, p: pa.Table) -> Any:
    from b2p.reftables import references_for

    rf = approved(files()[name])
    return resolve(rf, class_baseline(), p, references=references_for(rf))


def test_the_baseline_file_changes_nothing_in_the_engine() -> None:
    r = _resolve("livelocal-baseline-2020-2022", parcels())
    for k, v in r.today.items():
        assert r.bill[k] is v, k
    assert set(r.unknown_fields) == {
        "discretionary_affordable_approval",
        "discretionary_approval_min_affordable_share",
    }


@pytest.mark.parametrize("name", list(DATED_FILES[1:]))
def test_each_live_local_version_sets_aside_40_percent_and_floors_height(
    name: str,
) -> None:
    r = _resolve(name, parcels())
    assert r.bill["affordability_share"].tolist() == [0.4] * 4
    assert (r.bill["height_max_stories"] >= 3).all()
    assert r.bill["approval_by_right"].all()
    assert "livelocal-max-height" not in {t for t in r.lookup_rules}  # ids, not tables
    flags = r.reference_flags
    # density: the Alachua table rows exist, their 2023 vintage is NOT FOUND
    assert flags and all(
        "2023 local maximum NOT FOUND" in t for v in flags.values() for t in v
    )


def test_sb102_2023_cuts_no_parking() -> None:
    r = _resolve("livelocal-sb102-2023", parcels(available_parking_dist_m=[0.0] * 4))
    assert r.bill["parking_min_per_unit"] is r.today["parking_min_per_unit"]


def test_sb328_2024_cuts_20_percent_only_with_a_hub_and_available_parking() -> None:
    p = parcels(available_parking_dist_m=[0.0, 0.0, 500.0, 0.0])
    r = _resolve("livelocal-sb328-2024", p)
    # commercial parking 1.5 today; hub_dist [700, 900, 700, 900]; mixed parcel 2 is 0
    np.testing.assert_allclose(r.bill["parking_min_per_unit"], [1.2, 1.5, 0.0, 1.5])
    r = _resolve("livelocal-sb328-2024", parcels())
    assert set(r.missing_columns.values()) == {
        "available_parking_dist_m",
        "in_tod_area",
    }


def test_sb1730_2025_cuts_15_percent_on_any_condition() -> None:
    r = _resolve("livelocal-sb1730-2025", parcels())
    # stop 100 m on parcels 0-1, hub 700 m on parcel 2 (mixed, 0 today), none on 3
    np.testing.assert_allclose(r.bill["parking_min_per_unit"], [1.275, 1.275, 0.0, 1.5])


def test_tod_elimination_in_the_dated_files_needs_the_tod_area_column() -> None:
    p = parcels(in_tod_area=[False, False, False, True])
    for name in ("livelocal-sb328-2024", "livelocal-sb1730-2025"):
        r = _resolve(name, p)
        assert r.bill["parking_min_per_unit"][3] == 0.0


LIVE_LOCAL_CLASSES = {"commercial", "industrial", "mixed"}


@pytest.mark.parametrize("name", list(DATED_FILES))
def test_live_local_land_only_other_land_is_unchanged(name: str) -> None:
    # s. 166.04151(7)(a) and s. 125.01055(7)(a): "in any area zoned for commercial,
    # industrial, or mixed use" (checker FAIL of b622277: unscoped rules)
    classes = ["single_family", "agricultural", "two_family", "multifamily",
               "other", "commercial", "industrial", "mixed"]  # fmt: skip
    n = len(classes)
    p = pa.table(
        {
            "parcel_id": [f"P{i}" for i in range(n)],
            "use_code": ["011"] * n,
            "zoning_class": classes,
            "co_no": [11] * n,
            "place_geoid": pa.array(["", "1225175"] * (n // 2), pa.string()),
            "walk_dist_m": [10.0] * n,
            "hub_dist_m": [10.0] * n,
            "available_parking_dist_m": [0.0] * n,
            "in_tod_area": [True] * n,
        }
    )
    r = _resolve(name, p)
    other = np.array([c not in LIVE_LOCAL_CLASSES for c in classes])
    for k, today in r.today.items():
        a, b = np.asarray(today)[other], np.asarray(r.bill[k])[other]
        assert np.array_equal(a, b, equal_nan=a.dtype.kind == "f"), (name, k)
    if name != "livelocal-baseline-2020-2022":
        assert (r.bill["affordability_share"][~other] == 0.4).all()
        assert r.bill["approval_by_right"][~other].all()


@pytest.mark.parametrize("name", list(DATED_FILES[1:]))
def test_every_engine_rule_names_the_live_local_land(name: str) -> None:
    rf = files()[name]
    scope = [r for r in rf.rules if r.field == "allowable_uses"]
    assert len(scope) == 2  # the (7)(a) clause quoted once per section
    for r in rf.rules:
        if r.field != "sunset_date":
            assert r.narrowing is not None
            assert set(r.narrowing.zoning_classes) == LIVE_LOCAL_CLASSES, r.id
