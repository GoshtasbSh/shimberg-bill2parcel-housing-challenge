# These tests check the two audit fixes on run c120eab3 (lead, 2026-11-23): a 2.x
# run keeps the uncapped five-year units of both sides per draw in outcome_draws.parquet
# (kinds uncapped_bill and uncapped_today), so the uncapped headline is recomputed from
# the file, and places_unit.json snaps rounding noise to 0 as state and county results
# do. Session V26-sobol made them (tests first); every number is planted, never real.
# ruff: noqa: F811 (pytest fixtures imported from test_v21_run_v2 are parameters)
import json
import math
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from b2p import outcome_draws, places, rqmc
from b2p.outcome_draws import OutcomeDraws, outcome_draws_of, outcome_table
from test_v21_run_v2 import (  # noqa: F401 (pytest fixtures)
    SCENARIOS,
    _class_baseline,
    _fitted_paths,
    assumptions,
    data,
    reg,
    run,
    sha,
)
from test_v30_place_unit import DRAWS, NAMES, table


def _band(x: np.ndarray, today: np.ndarray) -> dict[str, float]:
    """The published band (D-3.1): running-max percentiles, noise within
    sign_tol(max |today|) set to 0."""
    q = np.maximum.accumulate(np.percentile(x, [10.0, 50.0, 90.0])) + 0.0
    tol = 1e-9 * max(1.0, float(np.abs(today).max()))
    q = np.where(np.abs(q) <= tol, 0.0, q)
    return {"median": float(q[1]), "p10": float(q[0]), "p90": float(q[2])}


def _plain(x: np.ndarray) -> dict[str, float]:
    q = np.maximum.accumulate(np.percentile(x, [10.0, 50.0, 90.0])) + 0.0
    return {"median": float(q[1]), "p10": float(q[0]), "p90": float(q[2])}


def _groups(path: Path) -> dict[tuple[str, str, str], np.ndarray]:
    t = pq.read_table(path).to_pydict()
    out: dict[tuple[str, str, str], dict[int, float]] = {}
    for k, s, c, d, v in zip(
        t["kind"], t["scenario"], t["county_fips"], t["draw"], t["value"], strict=True
    ):
        out.setdefault((k, s, c), {})[d] = v
    return {k: np.array([v[i] for i in sorted(v)]) for k, v in out.items()}


def test_a_2x_run_keeps_the_uncapped_units_of_both_sides_per_draw(run: Path) -> None:
    g = _groups(run / outcome_draws.OUTCOME_DRAWS_FILE)
    s = SCENARIOS[0]
    (state,) = json.loads((run / "state.json").read_text(encoding="utf-8"))
    bill, today = g[("uncapped_bill", s, "")], g[("uncapped_today", s, "")]
    assert _band(bill - today, today) == state["uncapped_delta"]
    assert _plain(bill) == state["uncapped_bill"]
    assert _plain(today) == state["uncapped_today"]
    counties = sorted({c for (k, s2, c) in g if k == "diff" and s2 == s and c})
    assert counties and all(("uncapped_bill", s, c) in g for c in counties)
    total = sum(g[("uncapped_bill", s, c)] for c in counties)
    assert np.array_equal(total, bill)
    # the capped outcome never exceeds the uncapped one on the bill side
    capped = g[("today", s, "")] + g[("diff", s, "")]
    assert (capped <= bill + 1e-9 * np.maximum(1.0, np.abs(bill))).all()


def test_the_reader_keeps_diff_and_today_and_reads_the_uncapped_apart(
    run: Path,
) -> None:
    d = outcome_draws.read_outcome_draws(run)
    assert d is not None
    g = _groups(run / outcome_draws.OUTCOME_DRAWS_FILE)
    assert set(d.diff) == {(s, c) for (k, s, c) in g if k == "diff"}
    assert set(d.today) == {(s, c) for (k, s, c) in g if k == "today"}
    for (s, c), v in d.today.items():
        assert np.array_equal(v, g[("today", s, c)])
    for (s, c), v in d.uncapped_bill.items():
        assert np.array_equal(v, g[("uncapped_bill", s, c)])
    assert set(d.uncapped_today) == set(d.uncapped_bill) != set()


def _planted() -> OutcomeDraws:
    d = OutcomeDraws(frame_hash="f" * 64)
    d.diff[("bill1", "")] = np.array([1.0, -0.0, 2.0])
    d.today[("bill1", "")] = np.array([5.0, 6.0, 7.0])
    d.today[("today", "")] = np.array([5.0, 6.0, 7.0])
    return d


def test_a_table_without_uncapped_draws_is_byte_identical_to_the_old_layout() -> None:
    """A 1.x run (no uncapped units) writes the very rows it wrote before."""
    t = outcome_table(_planted())
    assert t.column("kind").to_pylist() == ["diff"] * 3 + ["today"] * 6
    back = outcome_draws_of(t)
    assert back.uncapped_bill == {} and back.uncapped_today == {}


def test_uncapped_rows_come_after_the_old_rows_and_round_trip() -> None:
    d = _planted()
    d.uncapped_bill[("bill1", "")] = np.array([9.0, 8.0, 7.5])
    d.uncapped_today[("bill1", "")] = np.array([5.0, 6.0, 7.0])
    t = outcome_table(d)
    kinds = t.column("kind").to_pylist()
    assert (
        kinds
        == ["diff"] * 3 + ["today"] * 6 + ["uncapped_bill"] * 3 + ["uncapped_today"] * 3
    )
    old = outcome_table(_planted())
    assert t.slice(0, old.num_rows).equals(old)
    back = outcome_draws_of(t)
    assert set(back.today) == {("bill1", ""), ("today", "")}
    assert back.uncapped_bill[("bill1", "")].tolist() == [9.0, 8.0, 7.5]
    assert back.uncapped_today[("bill1", "")].tolist() == [5.0, 6.0, 7.0]


def test_an_unknown_kind_is_refused() -> None:
    t = outcome_table(_planted())
    kinds = pa.array(["capped"] * t.num_rows, pa.string())
    bad = t.set_column(0, "kind", kinds)
    try:
        outcome_draws_of(bad)
    except ValueError as exc:
        assert "capped" in str(exc)
    else:
        raise AssertionError("an unknown kind was read")


# --- places_unit.json: the same sign snap as state and county results -------------

NOISE = 3e-13


def _noisy() -> list[tuple[str, str, str, str, list[float], float]]:
    """Today 4,000 homes per draw (planted); the bill moves place A by rounding noise
    only and place B by a real 2 homes."""
    big = 4000.0
    return [
        ("12001", "today", "today", "A", [big] * DRAWS, 0.0),
        ("12001", "today", "today", "B", [5.0] * DRAWS, 0.0),
        ("12001", "bill1", "bill", "A", [big - NOISE, big + NOISE, big - NOISE, big],
         0.0),
        ("12001", "bill1", "bill", "B", [7.0] * DRAWS, 0.0),
    ]  # fmt: skip


def test_rounding_noise_in_a_place_band_is_exactly_zero() -> None:
    (c,) = places.place_unit(table(_noisy()), NAMES, "h" * 64)["counties"]
    a = next(p for p in c["places"] if p["place"] == "A")
    for k in ("median", "p10", "p90"):
        assert a[k] == 0.0 and math.copysign(1.0, a[k]) == 1.0, (k, a[k])
    b = next(p for p in c["places"] if p["place"] == "B")
    assert (b["median"], b["p10"], b["p90"]) == (2.0, 2.0, 2.0)
    rows = _noisy()
    total = (np.array(rows[2][4]) - rows[0][4]) + (np.array(rows[3][4]) - rows[1][4])
    assert c["county"] == _plain(total)  # a real 2 homes is kept as it is
    tol = float(rqmc.sign_tol(4005.0))
    assert NOISE < tol < 2.0


def test_a_county_total_of_noise_is_exactly_zero_and_matches_the_run() -> None:
    rows = [r for r in _noisy() if r[3] == "A"]
    run = {("bill1", "12001"): np.array([-NOISE, NOISE, -NOISE, 0.0])}
    (c,) = places.place_unit(table(rows), NAMES, "h" * 64, run)["counties"]
    for k in ("median", "p10", "p90"):
        assert c["county"][k] == 0.0 and math.copysign(1.0, c["county"][k]) == 1.0
        assert c["unincorporated"][k] == 0.0
    assert c["matches_county"] is True
