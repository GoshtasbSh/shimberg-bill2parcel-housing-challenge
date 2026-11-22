# These tests prove the affected-county amendment (D-3.1, B10b; lead WP3 Q3,
# 2026-11-22): on the two-county synthetic store, a clause amended in one county and
# re-run over the counties b2p.clauses.amendment_counties names, assembled with the
# base run's other counties, equals a full re-run of the amended bill at 1e-9, draw
# by draw. Session V25 wrote them before the code; every number is planted.
import json
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow.parquet as pq
import pytest
from b2p import clauses, runs
from b2p.compiler.assemble import serialize_draft
from b2p.outcome_draws import OUTCOME_DRAWS_FILE
from b2p.rules import RulesFile, load_rules
from b2p.runs import run_simulation
from test_v21_run_v2 import (  # noqa: F401 (pytest fixtures)
    DRAWS,
    _class_baseline,
    _fitted_paths,
    assumptions,
    data,
    planted,
    reg,
    write,
)

ROOT = Path(__file__).resolve().parents[2]
BILL = ROOT / "rules" / "adu-benchmark.yaml"
RULE = "adu-min-size"
NO = {"12001": 11, "12003": 12}


@pytest.fixture(scope="module")
def shas(reg: dict[str, Path]) -> dict[str, str]:  # noqa: F811
    return {f: write(reg, planted(f)) for f in NO}


def _bill(county: str, path: Path = BILL) -> RulesFile:
    rf = load_rules(path)
    scope = rf.scope.model_copy(
        update={"applies_to": "county", "jurisdictions": [county],
                "county_area": "whole_county"}
    )  # fmt: skip
    return rf.model_copy(update={"scope": scope})


def _go(
    out: Path, rf: RulesFile, counties: list[str], data: Path,  # noqa: F811
    assumptions: Path, shas: dict[str, str],  # noqa: F811
) -> Path:  # fmt: skip
    out.mkdir(parents=True, exist_ok=True)
    path = out / "bill.yaml"
    path.write_text(serialize_draft(rf), encoding="utf-8")
    return run_simulation(
        [NO[f] for f in counties], [str(path)], out / "run", draws=DRAWS, seed=7,
        metric="permits_authorized", data=data, assumptions=assumptions,
        fitted={f: shas[f] for f in counties}, allow_planted=True,
    )  # fmt: skip


def _draws(run: Path) -> dict[tuple[str, str], np.ndarray]:
    """(kind, county) -> values by draw of the run's one scenario."""
    t = pq.read_table(run / OUTCOME_DRAWS_FILE).to_pylist()
    out: dict[tuple[str, str], dict[int, float]] = {}
    for r in t:
        out.setdefault((r["kind"], r["county_fips"]), {})[r["draw"]] = r["value"]
    return {k: np.array([v[i] for i in sorted(v)]) for k, v in out.items()}


def _adu(run: Path) -> dict[str, dict[str, Any]]:
    rows = json.loads((run / runs.ADU_FILE).read_text(encoding="utf-8"))
    return {r["county_fips"]: {k: v for k, v in r.items() if k != "scenario"}
            for r in rows}  # fmt: skip


def _close(a: Any, b: Any) -> bool:
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_close(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(_close(x, y) for x, y in zip(a, b, strict=True))
    if isinstance(a, float | int) and isinstance(b, float | int):
        return bool(np.isclose(a, b, rtol=0, atol=1e-9))
    return bool(a == b)


@pytest.mark.parametrize("county", ["12001", "12003"])
def test_the_assembled_amendment_equals_a_full_rerun(
    county: str, tmp_path: Path, data: Path, assumptions: Path,  # noqa: F811
    shas: dict[str, str],
) -> None:  # fmt: skip
    every = sorted(NO)
    """The planted store pencils no permit and its ADU numbers do not move with this
    clause, so this proves the counties do not couple (Alachua re-run alone gives
    its rows of the two-county run, draw by draw); the arithmetic of a moving
    clause is test_the_assembly_adds_each_reran_countys_change below."""
    rf = _bill(county)
    lever = next(lv for lv in clauses.clause_levers(rf) if lv.rule_id == RULE)
    level = lever.levels[-1]
    edited = clauses.edited_rules(rf, RULE, level)
    base = _go(tmp_path / "base", rf, every, data, assumptions, shas)
    full = _go(tmp_path / "full", edited, every, data, assumptions, shas)
    pooled = clauses.pooled_adu_counties(base)
    assert pooled is not None
    affected = clauses.affected_counties(rf, every)
    assert affected == [county]
    reran = clauses.amendment_counties(affected, every, pooled)
    amend = _go(tmp_path / "amend", edited, reran, data, assumptions, shas)
    got = clauses.assemble_draws(_draws(base), _draws(amend), reran)
    want = _draws(full)
    assert got.keys() == want.keys()
    for key in want:
        assert np.allclose(got[key], want[key], rtol=0, atol=1e-9), key
    adu = {**_adu(base), **_adu(amend)}
    assert _close(adu, _adu(full))
    assert ("diff", "") in want, "the state row by draw is checked too"


def test_a_zero_history_county_pools_its_alpha_and_widens_the_amendment(
    tmp_path: Path,
    data: Path,  # noqa: F811
    assumptions: Path,  # noqa: F811
    shas: dict[str, str],
) -> None:
    """The planted Baker (12003) has no ADU-eligible lot today, so its alpha is
    pooled from Alachua's lots (D-1.3); an amendment reaching it re-runs every run
    county. Re-run alone, Baker has no pool (its alpha is -inf, not the pooled one);
    the planted store makes no Baker lot ADU-eligible under the bill either, so the
    numbers here cannot show the change, only its source."""
    every = sorted(NO)
    rf = _bill("12003")
    base = _go(tmp_path / "base", rf, every, data, assumptions, shas)
    pooled = clauses.pooled_adu_counties(base)
    assert pooled == frozenset({"12003"})
    manifest = json.loads((base / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["adu_pooled"] == {"12003": "state"}, "checker A4: structured"
    assert clauses.amendment_counties(["12003"], every, pooled) == every
    assert clauses.amendment_counties(["12001"], every, pooled) == ["12001"]
    alone = _go(tmp_path / "alone", rf, ["12003"], data, assumptions, shas)
    assert clauses.pooled_adu_counties(alone) == frozenset(), "alone: no pool"
    log = (alone / "run.log").read_text(encoding="utf-8")
    assert "12003: no ADU-eligible lot today; ADU alpha -inf" in log
    assert clauses.amendment_counties(["12001"], every, None) == every, (
        "a run without run.log is unknown: widen"
    )


def test_the_assembly_adds_each_reran_countys_change() -> None:
    a, b, s = np.array([1.0, 2.0]), np.array([3.0, 5.0]), np.array([4.0, 7.0])
    base = {("diff", "12001"): a, ("diff", "12003"): b, ("diff", ""): s}
    amended = {("diff", "12001"): a + 0.5, ("diff", ""): np.array([9.0, 9.0])}
    got = clauses.assemble_draws(base, amended, ["12001"])
    assert np.array_equal(got[("diff", "12001")], a + 0.5)
    assert np.array_equal(got[("diff", "12003")], b), "an unaffected county is kept"
    assert np.array_equal(got[("diff", "")], s + 0.5), "state = base + the change"
    with pytest.raises(ValueError, match="estimated"):
        clauses.assemble_draws(base, amended, ["12001", "12003"])
    with pytest.raises(ValueError, match="did not re-run"):
        clauses.assemble_draws(base, {**amended, ("diff", "12003"): b}, ["12001"])
    with pytest.raises(ValueError, match="draws"):
        clauses.assemble_draws(base, {("diff", "12001"): a[:1]}, ["12001"])


def _od(frame: str, diff: dict[str, list[float]], today: dict[str, list[float]]) -> Any:
    from b2p.outcome_draws import OutcomeDraws

    return OutcomeDraws(
        frame_hash=frame,
        diff={("bill", c): np.array(v) for c, v in diff.items()},
        today={("bill", c): np.array(v) for c, v in today.items()},
    )


def test_the_amended_figure_has_today_bill_and_amended_columns() -> None:
    """D-3.1 (lead WP3, 2026-11-22): per row (the state, each affected county) the
    today and bill columns of the base run and the amended column, the amended one
    tagged edited, never approved; bill and amended changes pair draw by draw."""
    today = {
        "12001": [10.0, 20.0, 30.0],
        "12003": [1.0, 1.0, 1.0],
        "": [11.0, 21.0, 31.0],
    }
    base = _od("f" * 64, {"12001": [1.0, 2.0, 3.0], "12003": [0.0, 0.0, 0.0],
                          "": [1.0, 2.0, 3.0]}, today)  # fmt: skip
    amended = _od("f" * 64, {"12001": [2.0, 4.0, 6.0], "": [2.0, 4.0, 6.0]},
                  {"12001": today["12001"], "": today["12001"]})  # fmt: skip
    fig = clauses.amended_figure(
        base, amended, scenario="bill", rule_id="r1", field="fee_per_unit_usd",
        level=2.0, default=1.0, rules_hash="a" * 64, affected=["12001"],
        reran=["12001"], base_run_id="run-1", base_run_hash="b" * 64,
        horizon_years=5,
        lock_sha="c" * 64,
        synthetic=True,
    )  # fmt: skip
    assert fig.status == "edited" and fig.reviewer == clauses.REVIEWER
    assert [r.county_fips for r in fig.rows] == ["", "12001"]
    state = fig.rows[0]
    assert state.today.median == 21.0
    assert state.bill.median == 23.0 and state.bill_change.median == 2.0
    assert state.amended.median == 25.0 and state.amended_change.median == 4.0
    assert state.amended_vs_bill.median == 2.0, "paired per draw"
    assert state.amended_change.p_gt0 == 1.0
    assert any("edited" in x for x in fig.labels)
    assert "the bill minus today" in fig.change_basis
    assert (fig.lock_sha, fig.synthetic) == ("c" * 64, True), "stamped (RUNBOOK V25)"
    other = _od("e" * 64, {"12001": [0.0] * 3, "": [0.0] * 3},
                {"12001": today["12001"], "": today["12001"]})  # fmt: skip
    with pytest.raises(ValueError, match="common random numbers"):
        clauses.amended_figure(
            base, other, scenario="bill", rule_id="r1", field="f", level=2.0,
            default=1.0, rules_hash="a" * 64, affected=["12001"], reran=["12001"],
            base_run_id="run-1", base_run_hash="b" * 64, horizon_years=5,
        lock_sha="c" * 64, synthetic=True,
        )  # fmt: skip


def test_the_amended_figure_folds_minus_zero() -> None:
    """Re-check 915b61d (low): amended_figure folds -0.0 itself (level, default and
    the edited label never say -0.0)."""
    import math

    today = {"12001": [1.0, 2.0], "": [1.0, 2.0]}
    base = _od("f" * 64, {"12001": [0.0, 1.0], "": [0.0, 1.0]}, today)
    fig = clauses.amended_figure(
        base, base, scenario="bill", rule_id="r1", field="f", level=-0.0,
        default=-0.0, rules_hash="a" * 64, affected=["12001"], reran=["12001"],
        base_run_id="run-1", base_run_hash="b" * 64, horizon_years=5,
        lock_sha=None, synthetic=True,
    )  # fmt: skip
    assert math.copysign(1.0, fig.level) == 1.0
    assert math.copysign(1.0, fig.default) == 1.0
    assert not any("-0.0" in x for x in fig.labels), fig.labels


def test_a_reran_county_missing_a_row_is_refused() -> None:
    """Checker A5 (2026-11-22): a re-run county the amendment holds no today (or
    diff) row of is refused, never dropped."""
    a, s = np.array([1.0, 2.0]), np.array([3.0, 4.0])
    base = {("diff", "12001"): a, ("today", "12001"): a, ("diff", ""): s,
            ("today", ""): s}  # fmt: skip
    amended = {("diff", "12001"): a + 1, ("diff", ""): s + 1}
    with pytest.raises(ValueError, match="today"):
        clauses.assemble_draws(base, amended, ["12001"])


def test_an_amendment_that_changes_the_estimated_counties_is_refused() -> None:
    """Checker A6 (2026-11-22): the state row sums the estimated counties, so an
    amendment that estimates a county the base run left out, or leaves out one the
    base run estimated, is refused."""
    a, s = np.array([1.0, 2.0]), np.array([3.0, 4.0])
    base = {("diff", "12001"): a, ("diff", ""): s}
    more = {("diff", "12001"): a, ("diff", "12003"): a, ("diff", ""): s}
    with pytest.raises(ValueError, match="estimated"):
        clauses.assemble_draws(base, more, ["12001", "12003"])
    with pytest.raises(ValueError, match="estimated"):
        clauses.assemble_draws(more, {("diff", ""): s}, ["12001"])


def test_an_amendment_that_changed_today_is_refused() -> None:
    """Checker M9 (2026-11-22): the edit reaches the bill side only; a re-run county
    whose today differs from the base run's is refused."""
    today = {"12001": [10.0, 20.0, 30.0], "": [10.0, 20.0, 30.0]}
    base = _od("f" * 64, {"12001": [1.0, 2.0, 3.0], "": [1.0, 2.0, 3.0]}, today)
    moved = _od("f" * 64, {"12001": [1.0, 2.0, 3.0], "": [1.0, 2.0, 3.0]},
                {"12001": [11.0, 20.0, 30.0], "": [11.0, 20.0, 30.0]})  # fmt: skip
    with pytest.raises(ValueError, match="changed today"):
        clauses.amended_figure(
            base, moved, scenario="bill", rule_id="r1", field="f", level=2.0,
            default=1.0, rules_hash="a" * 64, affected=["12001"], reran=["12001"],
            base_run_id="run-1", base_run_hash="b" * 64, horizon_years=5,
        lock_sha="c" * 64, synthetic=True,
        )  # fmt: skip


def test_the_pooled_counties_are_read_from_the_manifest_and_a_bad_log_widens(
    tmp_path: Path,
) -> None:
    """Checker A4 (2026-11-22): a 2.x manifest's adu_pooled field is read first;
    only a run written before it falls back to run.log, and an unreadable log gives
    None (widen), never an error."""
    run = tmp_path / "run"
    run.mkdir()
    (run / "manifest.json").write_text(json.dumps({"adu_pooled": {"12003": "region"}}))
    (run / "run.log").write_text("label: 12001: " + clauses.ADU_FROM_STATE + "\n")
    assert clauses.pooled_adu_counties(run) == frozenset({"12003"}), "manifest wins"
    (run / "manifest.json").write_text(json.dumps({"adu_pooled": {}}))
    assert clauses.pooled_adu_counties(run) == frozenset()
    (run / "manifest.json").write_text(json.dumps({"run_id": "old"}))
    assert clauses.pooled_adu_counties(run) == frozenset({"12001"}), "old run: log"
    (run / "run.log").write_bytes(b"\xff\xfe not text")
    assert clauses.pooled_adu_counties(run) is None
    (run / "manifest.json").write_text("{broken")
    assert clauses.pooled_adu_counties(run) is None


SB1730 = ROOT / "rules" / "livelocal-sb1730-2025.yaml"


@pytest.fixture(scope="module")
def moving_shas(reg: dict[str, Path]) -> dict[str, str]:  # noqa: F811
    """Planted fitted files at alpha +2.0, so the synthetic store pencils permits
    (checker A setup, 2026-11-22); never real."""
    return {f: write(reg, planted(f, alpha=2.0)) for f in NO}


def _moving_bill(county: str | None) -> RulesFile:
    """sb1730 with its density rules d007 and d008 as parameter rules at a planted
    140 du per acre (the checker's setup); scoped to one county, or the state."""
    rf = load_rules(SB1730)
    rules = [
        r.model_copy(update={"kind": "parameter", "value": 140.0})
        if r.id in ("d007", "d008") else r
        for r in rf.rules
    ]  # fmt: skip
    rf = rf.model_copy(update={"rules": rules})
    if county is None:
        return rf
    scope = rf.scope.model_copy(
        update={"applies_to": "county", "jurisdictions": [county],
                "county_area": "whole_county"}
    )  # fmt: skip
    return rf.model_copy(update={"scope": scope})


@pytest.mark.parametrize(("county", "level"), [("12001", 70.0), (None, 105.0)])
def test_a_moving_clause_assembles_to_the_full_rerun_draw_by_draw(
    county: str | None, level: float, tmp_path: Path,
    data: Path, assumptions: Path,  # noqa: F811
    moving_shas: dict[str, str],
) -> None:  # fmt: skip
    """Checker M3 (2026-11-22): a clause that moves the permits (d007 from 140 to
    the level) assembled from the re-run counties equals a full re-run at 1e-9, draw
    by draw, for every county row and the state row; the delta is not zero."""
    every = sorted(NO)
    rf = _moving_bill(county)
    edited = clauses.edited_rules(rf, "d007", level)
    base = _go(tmp_path / "base", rf, every, data, assumptions, moving_shas)
    full = _go(tmp_path / "full", edited, every, data, assumptions, moving_shas)
    affected = clauses.affected_counties(rf, every)
    reran = clauses.amendment_counties(
        affected, every, clauses.pooled_adu_counties(base)
    )
    if county == "12001":
        assert reran == ["12001"], "Alachua has its own ADU lots: no widening"
    amend = _go(tmp_path / "amend", edited, reran, data, assumptions, moving_shas)
    got = clauses.assemble_draws(_draws(base), _draws(amend), reran)
    want = _draws(full)
    assert got.keys() == want.keys()
    for key in want:
        assert np.allclose(got[key], want[key], rtol=0, atol=1e-9), key
    moved = want[("diff", "")] - _draws(base)[("diff", "")]
    assert np.abs(moved).max() > 1.0, "the clause moves the state permits"


def test_no_log_and_no_field_widens_never_raises(tmp_path: Path) -> None:
    """Checker re-check M (2026-11-22): a manifest without adu_pooled and no run.log
    gives None (widen), never an error."""
    run = tmp_path / "run"
    run.mkdir()
    (run / "manifest.json").write_text(json.dumps({"run_id": "old"}))
    assert clauses.pooled_adu_counties(run) is None
    assert clauses.amendment_counties(["12001"], ["12001", "12003"], None) == [
        "12001", "12003",
    ]  # fmt: skip
