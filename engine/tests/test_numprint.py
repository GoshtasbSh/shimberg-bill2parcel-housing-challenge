# These tests check the ARCH-5 numeric fingerprint, the near_ties list and the
# cross-machine comparator under the committed rule (bench/cross_machine_rule.yaml).
# Session V04 made them; every store, run and number here is synthetic.
import json
import shutil
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from b2p import numprint
from b2p.cli import main
from b2p.histograms import Histograms, Stratum, bin_edges, from_points
from b2p.pipeline import run_deterministic
from b2p.runs import DETERMINISTIC, run_simulation
from b2p.simulate import feasible_units
from synth_store import build_sample, write_illustrative_assumptions

ROOT = Path(__file__).resolve().parents[2]
SCENARIO = "fees-benchmark"


@pytest.fixture(scope="module", autouse=True)
def _class_baseline(class_baseline_module: Path) -> Path:
    """V12: runs here read the per-class test baseline (conftest)."""
    return class_baseline_module


@pytest.fixture(scope="module")
def data(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = build_sample(tmp_path_factory.mktemp("numprint-sample") / "data")
    write_illustrative_assumptions(root / "illustrative.yaml")
    return root


@pytest.fixture(scope="module")
def det(data: Path, tmp_path_factory: pytest.TempPathFactory) -> Path:
    return run_deterministic(
        [11], [SCENARIO], tmp_path_factory.mktemp("numprint-det"), data
    )


@pytest.fixture(scope="module")
def sim(data: Path, tmp_path_factory: pytest.TempPathFactory) -> Path:
    return run_simulation(
        [11],
        [SCENARIO],
        tmp_path_factory.mktemp("numprint-sim"),
        draws=64,
        seed=7,
        data=data,
        assumptions=data / "illustrative.yaml",
    )


def copy(folder: Path, out: Path) -> Path:
    out.mkdir(parents=True, exist_ok=True)
    return Path(shutil.copytree(folder, out / folder.name))


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, value: Any) -> None:
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


# -- the committed rule --------------------------------------------------------


def test_rule_is_read_from_the_committed_file() -> None:
    rule = numprint.load_rule()
    assert rule.default_rel_tol == 1e-12
    assert rule.near_ties_window_rel == 1e-9
    assert rule.overrides == {}
    assert numprint.RULE_FILE == ROOT / "bench" / "cross_machine_rule.yaml"
    # The engine's window (used where bench/ is not shipped) equals the rule's.
    assert rule.near_ties_window_rel == numprint.NEAR_TIES_WINDOW_REL


def test_override_entries_are_checked(tmp_path: Path) -> None:
    text = (ROOT / "bench" / "cross_machine_rule.yaml").read_text(encoding="utf-8")
    bad = tmp_path / "rule.yaml"
    bad.write_text(
        text.replace("overrides: []", "overrides:\n  - output: state.json\n"),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="override"):
        numprint.load_rule(bad)
    good = tmp_path / "good.yaml"
    good.write_text(
        text.replace(
            "overrides: []",
            "overrides:\n  - output: state.json:median\n    solver: fit\n"
            "    measured_spread_rel: 2.0e-12\n    tolerance_rel: 2.0e-11\n"
            "    machines: [a, b]\n    measured: 2026-11-07 by V04\n"
            "    reason: planted test entry\n",
        ),
        encoding="utf-8",
    )
    rule = numprint.load_rule(good)
    assert rule.tol("state.json", "median") == 2e-11
    assert rule.tol("state.json", "p10") == 1e-12
    wide = tmp_path / "wide.yaml"
    wide.write_text(
        good.read_text(encoding="utf-8").replace("2.0e-11", "5.0e-11"),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="x 10"):
        numprint.load_rule(wide)


# -- fingerprint records -------------------------------------------------------


def test_table_print_is_deterministic_and_sees_one_ulp() -> None:
    x = np.array([1.0, 2.5, np.nan, np.inf, -np.inf, -3.0])
    t = pa.table(
        {
            "x": pa.array(x),
            "n": pa.array([1, 2, 3, 4, 5, 6], pa.int64()),
            "b": pa.array([True, False, None, True, True, False]),
            "s": pa.array(["a", "b", None, "", "a", "c"]),
            "d": pa.array(["p", "q", "p", "p", "q", "p"]).dictionary_encode(),
        }
    )
    a = numprint.table_print(t)
    assert a == numprint.table_print(t)
    assert json.dumps(a) == json.dumps(numprint.table_print(t))
    (rec,) = [c for c in a["columns"] if c["name"] == "x"]
    assert (rec["rows"], rec["nan"], rec["posinf"], rec["neginf"]) == (6, 1, 1, 1)
    assert (rec["min"], rec["max"]) == (-3.0, 2.5)
    (b,) = [c for c in a["columns"] if c["name"] == "b"]
    assert b["nulls"] == 1
    y = x.copy()
    y[0] = np.nextafter(1.0, 2.0)
    other = numprint.table_print(t.set_column(0, "x", pa.array(y)))
    assert other["columns"][0]["crc"] != rec["crc"]
    assert other["columns"][1:] == a["columns"][1:]


def test_null_slots_do_not_change_the_print() -> None:
    # Bytes under a null slot are not values; two arrays that differ only there
    # print the same.
    base = pa.array([1.0, None, 3.0])
    buf = base.buffers()
    raw = np.frombuffer(buf[1], dtype=np.float64).copy()
    raw[1] = 99.0
    other = pa.Array.from_buffers(
        pa.float64(), 3, [buf[0], pa.py_buffer(raw.tobytes())], null_count=1
    )
    assert numprint.table_print(pa.table({"x": base})) == numprint.table_print(
        pa.table({"x": other})
    )


def test_json_print_counts_numbers() -> None:
    value = {"a": [1, 2.5, {"b": -4.0}], "c": "x", "d": True, "e": None}
    rec = numprint.json_print(value)
    assert (rec["numbers"], rec["min"], rec["max"]) == (3, -4.0, 2.5)
    assert rec == numprint.json_print(json.loads(json.dumps(value)))


# -- near-tie margins ----------------------------------------------------------


def test_feasible_margins_are_relative_to_the_terms() -> None:
    value = np.array([1e6, 1e6, 1e6, 0.0])
    residual = np.array([5.0, 1e-5, 2e-3 * 0, np.nan])
    threshold = np.array([0.0, 0.0, 1e-4, 0.0])
    m = numprint.feasible_margins(residual, threshold, value)
    assert m[0] == pytest.approx(5.0 / (1e6 + 5.0))
    assert m[1] < 1e-9  # 1e-5 off a 1e6 value: within the window
    assert m[2] < 1e-9
    assert np.isinf(m[3])  # not computed: never a tie


def test_option_margins_follow_the_choice_rule() -> None:
    # Three parcels, two options. Parcel 0: surpluses 10 and 10 + 1e-9 (a near tie);
    # parcel 1: far apart; parcel 2: option 1 not allowed (no rival).
    allowed = np.array([[True, True, True], [True, True, False]])
    units = np.array([[1, 1, 1], [2, 2, 2]])
    computed = np.ones((2, 3), dtype=bool)
    surplus = np.array([[10.0, 10.0, 10.0], [10.0 + 1e-9, 500.0, 11.0]])
    scale = np.full((2, 3), 1e3)
    best = np.array([1, 1, 0])
    m = numprint.option_margins(allowed, units, computed, surplus, (scale,), best, True)
    assert m[0] == pytest.approx(1e-12)
    assert m[1] == pytest.approx(490.0 / 1e3)
    assert np.isinf(m[2])
    # By most units, the surplus only breaks a tie in units: no rival here.
    m = numprint.option_margins(
        allowed, units, computed, surplus, (scale,), best, False
    )
    assert np.isinf(m).all()


def _hist(cost: list[float], rent: list[float]) -> Histograms:
    s = Stratum("12001", "fees-benchmark", "bill", "adu", "vacant")
    n = len(cost)
    return from_points(
        [s], np.zeros(n, np.int64), cost, rent, np.ones(n), bin_edges(0.1, 10.0, 8)
    )


def test_feasible_units_lists_verdict_and_settle_ties_and_counts_the_same() -> None:
    # Atom 0 (bc = 1.25, br = 0.8) lies exactly on the line at draw (1, 0.8): g = 0.
    # Atom 1 is feasible far from any draw; atom 2 is never feasible.
    h = _hist([1.25, 5.0, 3.0], [0.8, 0.2, 5.0])
    c = np.array([1.0, 0.9, 1.1, 0.95])
    r = np.array([0.8, 1.05, 0.97, 1.0])
    plain = feasible_units(h, c, r)
    ties = numprint.Ties()
    got = feasible_units(h, c, r, ties=ties)
    assert np.array_equal(plain[0], got[0]) and np.array_equal(plain[1], got[1])
    records = ties.records()
    verdict = [t for t in records if t["step"] == "verdict"]
    assert [t["atom"] for t in verdict] == ["12001/fees-benchmark/bill/adu/vacant#0"]
    assert verdict[0]["margin"] == 0.0
    assert verdict[0]["scenario"] == "fees-benchmark"
    assert verdict[0]["county"] == "12001"
    assert all(t["atom"].endswith("#0") for t in records)


def test_settled_atom_within_the_window_is_checked_draw_by_draw() -> None:
    # bc = 1.25, br = 0.8 * (1 + 1e-10): at draw (1, 0.8) g / M is about -1e-11, so
    # the atom settles (never) past the 1e-12 margin but lies within the 1e-9 window.
    h = _hist([1.25], [0.8 * (1 + 1e-10)])
    c = np.array([1.0, 1.0])
    r = np.array([0.8, 0.8])
    ties = numprint.Ties()
    feasible_units(h, c, r, ties=ties)
    steps = sorted({t["step"] for t in ties.records()})
    assert "verdict" in steps
    (v,) = [t for t in ties.records() if t["step"] == "verdict"]
    assert 1e-12 < v["margin"] <= 1e-9


def test_many_draws_tiles_find_the_same_verdict_ties() -> None:
    # Enough draws for tiles: the near atom must be found however the draws tile.
    rng = np.random.default_rng(3)
    c = np.concatenate([[1.0], rng.uniform(0.8, 1.2, 4095)])
    r = np.concatenate([[0.8], rng.uniform(0.8, 1.2, 4095)])
    h = _hist([1.25, 3.0, 2.0], [0.8, 0.4, 2.0])
    ties = numprint.Ties()
    plain = feasible_units(h, c, r)
    got = feasible_units(h, c, r, ties=ties)
    assert np.array_equal(plain[0], got[0])
    near = {t["atom"] for t in ties.records() if t["step"] == "verdict"}
    assert "12001/fees-benchmark/bill/adu/vacant#0" in near


def test_ties_keep_the_smallest_margin_and_sort() -> None:
    ties = numprint.Ties()
    ties.add("verdict", ["b", "a"], [5e-10, 1e-10], ["s", "s"], ["12001", "12001"])
    ties.add("verdict", ["b"], [2e-10], ["s"], ["12001"])
    ties.add("verdict", ["c"], [2e-9], ["s"], ["12001"])  # outside the window
    assert [(t["atom"], t["margin"]) for t in ties.records()] == [
        ("a", 1e-10),
        ("b", 2e-10),
    ]


# -- what a run writes ---------------------------------------------------------


def test_deterministic_run_json_holds_fingerprint_and_near_ties(
    det: Path, data: Path, tmp_path: Path
) -> None:
    run = read_json(det / "run.json")
    fp = run["fingerprint"]
    assert sorted(fp["outputs"]) == sorted(
        ["today.parquet", f"{SCENARIO}/options.parquet", f"{SCENARIO}/funnel.json",
         f"{SCENARIO}/today.parquet"]  # V13: benchmark 5's own today (fee basis)
    )  # fmt: skip
    assert fp["sha256"] == numprint.digest(fp["outputs"])
    assert isinstance(run["near_ties"], list)
    assert run["near_ties_window_rel"] == 1e-9
    assert isinstance(run["store_fingerprint"], str)
    again = run_deterministic([11], [SCENARIO], tmp_path / "again", data)
    assert json.dumps(read_json(again / "run.json")["fingerprint"]) == json.dumps(fp)


def test_simulation_manifest_holds_fingerprint_and_near_ties(sim: Path) -> None:
    m = read_json(sim / "manifest.json")
    assert sorted(m["fingerprint"]["outputs"]) == [
        "counties.json",
        "funnel.json",
        "outcome_draws.parquet",  # V30 WP1: the per-draw outcomes
        "parcel_universe.json",  # V21: the parcel universe behind the coverage tier
        "state.json",
    ]
    assert isinstance(m["near_ties"], list)
    assert m["near_ties_window_rel"] == 1e-9
    assert isinstance(m["store_fingerprint"], str)


# -- the comparator ------------------------------------------------------------


def _perturb(folder: Path, rel: str, column: str, row: int, value: Any) -> None:
    path = folder / rel
    t = pq.read_table(path)
    i = t.column_names.index(column)
    values = t.column(column).to_pylist()
    values[row] = value(values[row]) if callable(value) else value
    pq.write_table(
        t.set_column(i, column, pa.array(values, t.schema.field(i).type)), path
    )


def _row_atom(folder: Path, rel: str, row: int, side: str, scenario: str) -> str:
    t = pq.read_table(folder / rel, columns=["co_no", "parcel_id", "option"])
    return numprint.row_atom(
        scenario,
        side,
        int(t.column("co_no")[row].as_py()),
        str(t.column("parcel_id")[row].as_py()),
        str(t.column("option")[row].as_py()),
    )


def _first_nonzero(folder: Path, rel: str, column: str) -> int:
    values = pq.read_table(folder / rel, columns=[column]).column(column).to_pylist()
    return next(i for i, v in enumerate(values) if v not in (0.0, None) and v == v)


def test_identical_runs_compare_equal(det: Path, tmp_path: Path) -> None:
    b = copy(det, tmp_path / "b")
    got = numprint.compare_runs(det, b)
    assert got.ok, got.lines()
    assert got.values_compared > 0
    assert got.tie_diffs == []


def test_one_e_minus_13_relative_passes(det: Path, tmp_path: Path) -> None:
    b = copy(det, tmp_path / "b")
    rel = f"{SCENARIO}/options.parquet"
    row = _first_nonzero(det, rel, "value")
    _perturb(b, rel, "value", row, lambda v: v * (1 + 1e-13))
    got = numprint.compare_runs(det, b)
    assert got.ok, got.lines()


def test_one_e_minus_11_relative_on_an_unlisted_value_fails(
    det: Path, tmp_path: Path
) -> None:
    b = copy(det, tmp_path / "b")
    rel = f"{SCENARIO}/options.parquet"
    row = _first_nonzero(det, rel, "value")
    _perturb(b, rel, "value", row, lambda v: v * (1 + 1e-11))
    got = numprint.compare_runs(det, b)
    assert not got.ok
    assert any("value" in line and "options.parquet" in line for line in got.failures)


def test_difference_on_a_listed_near_tie_atom_passes_and_is_reported(
    det: Path, tmp_path: Path
) -> None:
    b = copy(det, tmp_path / "b")
    rel = f"{SCENARIO}/options.parquet"
    row = _first_nonzero(det, rel, "value")
    _perturb(b, rel, "feasible_under_bill", row, lambda v: not v)
    _perturb(b, rel, "value", row, lambda v: v * (1 + 1e-6))
    run = read_json(b / "run.json")
    atom = _row_atom(det, rel, row, "bill", SCENARIO)
    run["near_ties"] = [
        {
            "atom": atom,
            "step": "feasible",
            "margin": 0.0,
            "scenario": SCENARIO,
            "county": "12001",
        }
    ]
    write_json(b / "run.json", run)
    got = numprint.compare_runs(det, b)
    assert got.ok, got.lines()
    assert len(got.tie_diffs) == 2
    assert {d.atoms[0] for d in got.tie_diffs} == {atom}
    assert max(d.rel for d in got.tie_diffs) == pytest.approx(1.0)
    assert any("near_ties" in line for line in got.lines())


def test_changed_row_count_fails(det: Path, tmp_path: Path) -> None:
    b = copy(det, tmp_path / "b")
    path = b / "today.parquet"
    t = pq.read_table(path)
    pq.write_table(t.slice(0, t.num_rows - 1), path)
    got = numprint.compare_runs(det, b)
    assert not got.ok
    assert any("rows" in line for line in got.failures)


def test_changed_column_set_fails(det: Path, tmp_path: Path) -> None:
    b = copy(det, tmp_path / "b")
    path = b / "today.parquet"
    t = pq.read_table(path)
    pq.write_table(t.drop_columns(["value_today"]), path)
    got = numprint.compare_runs(det, b)
    assert not got.ok
    assert any("columns" in line for line in got.failures)


def test_nan_and_inf_are_compared_exactly(det: Path, tmp_path: Path) -> None:
    rel = "today.parquet"
    row = _first_nonzero(det, rel, "value_today")
    both = copy(det, tmp_path / "both")
    one = copy(det, tmp_path / "one")
    _perturb(both, rel, "value_today", row, float("nan"))
    _perturb(one, rel, "value_today", row, float("nan"))
    assert numprint.compare_runs(both, one).ok  # NaN equals NaN
    got = numprint.compare_runs(det, one)  # finite against NaN
    assert not got.ok
    pos = copy(det, tmp_path / "pos")
    neg = copy(det, tmp_path / "neg")
    _perturb(pos, rel, "value_today", row, float("inf"))
    _perturb(neg, rel, "value_today", row, float("-inf"))
    assert not numprint.compare_runs(pos, neg).ok
    assert numprint.compare_runs(pos, copy(pos, tmp_path / "pos2")).ok


def test_simulation_json_difference_fails_and_listed_scenario_tie_passes(
    sim: Path, tmp_path: Path
) -> None:
    b = copy(sim, tmp_path / "b")
    state = read_json(b / "state.json")
    state[0]["median"] = float(state[0]["median"]) + 1.0
    (b / "state.json").write_text(json.dumps(state), encoding="utf-8")
    got = numprint.compare_runs(sim, b)
    assert not got.ok
    assert any("state.json" in line for line in got.failures)
    m = read_json(b / "manifest.json")
    m["near_ties"] = [
        {
            "atom": "12001/fees-benchmark/bill/adu/vacant#0",
            "step": "verdict",
            "margin": 0.0,
            "scenario": "fees-benchmark",
            "county": "12001",
        }
    ]
    (b / "manifest.json").write_text(json.dumps(m), encoding="utf-8")
    got = numprint.compare_runs(sim, b)
    assert got.ok, got.lines()
    assert got.tie_diffs and got.tie_diffs[0].output == "state.json"


def test_simulation_chunk_outputs_are_compared(sim: Path, tmp_path: Path) -> None:
    b = copy(sim, tmp_path / "b")
    (chunk,) = list((b / DETERMINISTIC).iterdir())
    rel = f"{SCENARIO}/options.parquet"
    row = _first_nonzero(chunk, rel, "value")
    _perturb(chunk, rel, "value", row, lambda v: v * (1 + 1e-9))
    got = numprint.compare_runs(sim, b)
    assert not got.ok
    assert any(DETERMINISTIC in line for line in got.failures)


def test_different_run_hashes_fail(det: Path, sim: Path) -> None:
    got = numprint.compare_runs(det, sim)
    assert not got.ok


# -- the command ---------------------------------------------------------------


def test_cli_compare_exit_codes(
    det: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    b = copy(det, tmp_path / "b")
    assert main(["fingerprint", "compare", str(det), str(b)]) == 0
    assert "pass" in capsys.readouterr().out
    rel = f"{SCENARIO}/options.parquet"
    row = _first_nonzero(det, rel, "value")
    _perturb(b, rel, "value", row, lambda v: v * (1 + 1e-11))
    assert main(["fingerprint", "compare", str(det), str(b)]) == 1
    assert "options.parquet" in capsys.readouterr().err
    assert main(["fingerprint", "compare", str(det), str(tmp_path / "nope")]) == 2


def test_screened_margins_find_exactly_the_unscreened_ties() -> None:
    # The window screen (largest terms first) is a speed path only: the ties it
    # keeps and their margins equal the full computation's, on planted near ties.
    rng = np.random.default_rng(1)
    w = 1e-9
    for _ in range(200):
        v = rng.normal(0, 1e6, 50)
        r = rng.normal(0, 10, 50)
        t = r + rng.choice([0, 1e-9, 1e-3, np.nan], 50) * rng.normal(0, 1, 50)
        a, b = numprint.feasible_margins(r, t, v), numprint.feasible_margins(r, t, v, w)
        assert np.array_equal(a <= w, b <= w)
        assert np.array_equal(np.where(a <= w, a, 0), np.where(b <= w, b, 0))
        k, n = 3, 40
        al = rng.random((k, n)) < 0.8
        un = rng.integers(0, 3, (k, n))
        co = rng.random((k, n)) < 0.9
        su = rng.normal(0, 1, (k, n))
        bump = rng.choice([0, 1e-12, 1e-3], n)
        su[1] = np.where(rng.random(n) < 0.3, su[0] * (1 + bump), su[1])
        terms = (rng.normal(0, 1e3, (k, n)), su)
        best = rng.integers(-1, k, n)
        for ms in (True, False):
            a = numprint.option_margins(al, un, co, su, terms, best, ms)
            b = numprint.option_margins(al, un, co, su, terms, best, ms, w)
            assert np.array_equal(a <= w, b <= w)
            assert np.array_equal(np.where(a <= w, a, 0), np.where(b <= w, b, 0))


def test_a_changed_store_file_gives_a_new_recorded_fingerprint(
    data: Path, tmp_path: Path
) -> None:
    # The run's digest cache is keyed by the files' stamp: a view file rewritten
    # under the same store (same lock sha) must be hashed anew, not taken from it.
    from b2p.store import build_store

    other = tmp_path / "data"
    shutil.copytree(data, other, symlinks=True)
    (other / "b2p.duckdb").unlink()
    build_store(other)
    first = run_deterministic([11], [SCENARIO], tmp_path / "a", other)
    (part,) = list((other / "nal-dor" / "co_no=11").glob("*.parquet"))
    t = pq.read_table(part)
    jv = t.column("jv").to_pylist()
    jv[0] = jv[0] + 1
    i = t.column_names.index("jv")
    pq.write_table(t.set_column(i, "jv", pa.array(jv, t.schema.field(i).type)), part)
    second = run_deterministic([11], [SCENARIO], tmp_path / "b", other)
    a = read_json(first / "run.json")["store_fingerprint"]
    b = read_json(second / "run.json")["store_fingerprint"]
    assert isinstance(a, str) and isinstance(b, str) and a != b


# -- review round 1: a near tie covers only numbers it can move ------------------

OTHER = "adu-benchmark"


@pytest.fixture(scope="module")
def sim2(data: Path, tmp_path_factory: pytest.TempPathFactory) -> Path:
    return run_simulation(
        [11],
        [SCENARIO, OTHER],
        tmp_path_factory.mktemp("numprint-sim2"),
        draws=64,
        seed=7,
        data=data,
        assumptions=data / "illustrative.yaml",
    )


def _tie_in(folder: Path, scenario: str, county: str | None = "12001") -> None:
    """List one option near tie of this scenario and county in the run's manifest."""
    m = read_json(folder / "manifest.json")
    m["near_ties"] = [
        {
            "atom": f"{scenario}/bill/12001/P1/adu",
            "step": "option",
            "margin": 0.0,
            "scenario": scenario,
            "county": county,
        }
    ]
    write_json(folder / "manifest.json", m)


def _bump_funnel(folder: Path, scenario: str) -> None:
    funnel = read_json(folder / "funnel.json")
    funnel[scenario][3]["count"] += 1000
    write_json(folder / "funnel.json", funnel)


def test_difference_in_a_scenario_without_ties_fails(
    sim2: Path, tmp_path: Path
) -> None:
    a, b = copy(sim2, tmp_path / "a"), copy(sim2, tmp_path / "b")
    _tie_in(a, SCENARIO)
    _tie_in(b, SCENARIO)
    _bump_funnel(b, OTHER)
    got = numprint.compare_runs(a, b)
    assert not got.ok, got.lines()
    assert got.tie_diffs == []
    assert any(f"funnel.json $.{OTHER}[3].count" in line for line in got.failures)


def test_difference_in_the_tied_scenario_passes_and_is_reported(
    sim2: Path, tmp_path: Path
) -> None:
    a, b = copy(sim2, tmp_path / "a"), copy(sim2, tmp_path / "b")
    _tie_in(a, SCENARIO)
    _tie_in(b, SCENARIO)
    _bump_funnel(b, SCENARIO)
    got = numprint.compare_runs(a, b)
    assert got.ok, got.lines()
    assert [d.column for d in got.tie_diffs] == [f"$.{SCENARIO}[3].count"]


def test_tie_in_another_county_does_not_cover_a_county_number(
    sim2: Path, tmp_path: Path
) -> None:
    a, b = copy(sim2, tmp_path / "a"), copy(sim2, tmp_path / "b")
    _tie_in(a, SCENARIO, "12003")
    _tie_in(b, SCENARIO, "12003")
    counties = read_json(b / "counties.json")
    row = next(r for r in counties if r["scenario"] == SCENARIO)
    row["newly_feasible"] += 1000
    write_json(b / "counties.json", counties)
    got = numprint.compare_runs(a, b)
    assert not got.ok, got.lines()


def test_unattributable_json_difference_fails(sim2: Path, tmp_path: Path) -> None:
    a, b = copy(sim2, tmp_path / "a"), copy(sim2, tmp_path / "b")
    for folder in (a, b):
        _tie_in(folder, SCENARIO)
        state = read_json(folder / "state.json")
        for row in state:
            row.pop("scenario")  # no scenario left to attribute a number to
        if folder == b:
            state[0]["funnel"][3]["count"] += 1000
        write_json(folder / "state.json", state)
    got = numprint.compare_runs(a, b)
    assert not got.ok, got.lines()
    assert got.tie_diffs == []


def test_an_unattributable_place_has_no_ties() -> None:
    index = numprint._Index([numprint._Tie("x/bill/12001/P1/adu", SCENARIO, "12001")])
    assert index.place(None, None) == ()
    assert index.place(None, "12001") == ()
    assert index.place(SCENARIO, None) == ("x/bill/12001/P1/adu",)
    assert index.place(SCENARIO, "12001") == ("x/bill/12001/P1/adu",)
    assert index.place(SCENARIO, "12003") == ()
    assert index.place(OTHER, "12001") == ()


def _option_margins_loop(allowed, units, computed, surplus, terms, best, ms, window):  # type: ignore[no-untyped-def]
    """The round-0 option loop, kept as the reference the one-pass form must equal."""
    k, n = units.shape
    out = np.full(n, np.inf)
    has = best >= 0
    if not has.any():
        return out
    cols = np.arange(n)
    w = np.where(has, best, 0)
    s_w, u_w, c_w = surplus[w, cols], units[w, cols], computed[w, cols]
    s_w = np.where(has, s_w, np.inf)
    limit = None if window is None else window * sum(numprint._absmax(t) for t in terms)
    for o in range(k):
        gap = np.abs(s_w - surplus[o])
        gap[best == o] = np.inf
        rows = np.flatnonzero(gap <= limit if limit is not None else np.isfinite(gap))
        keep = (
            has[rows]
            & (best[rows] != o)
            & allowed[o, rows]
            & (units[o, rows] > 0)
            & (computed[o, rows] == c_w[rows])
        )
        if not ms:
            keep &= units[o, rows] == u_w[rows]
        rows = rows[keep]
        if not rows.size:
            continue
        size = np.maximum(
            sum(np.abs(t[w[rows], rows]) for t in terms),
            sum(np.abs(t[o, rows]) for t in terms),
        )
        rel = np.full(rows.size, np.inf)
        ok = np.isfinite(size)
        np.divide(gap[rows], size, out=rel, where=ok & (size > 0))
        rel[ok & (size == 0)] = 0.0
        out[rows] = np.minimum(out[rows], rel)
    return out


def test_one_pass_option_margins_equal_the_option_loop_bit_for_bit() -> None:
    rng = np.random.default_rng(3)
    for _ in range(300):
        k, n = int(rng.integers(1, 6)), int(rng.integers(1, 60))
        al = rng.random((k, n)) < 0.8
        un = rng.integers(0, 3, (k, n))
        co = rng.random((k, n)) < 0.9
        su = rng.normal(0, 1, (k, n))
        su[rng.random((k, n)) < 0.05] = np.nan
        su[rng.random((k, n)) < 0.02] = np.inf
        if k > 1:
            bump = rng.choice([0, 1e-12, 1e-3], n)
            su[1] = np.where(rng.random(n) < 0.4, su[0] * (1 + bump), su[1])
        terms = (rng.normal(0, 1e3, (k, n)), su, np.zeros((k, n)))
        best = rng.integers(-1, k, n)
        for ms in (True, False):
            for win in (None, 1e-9, 1e-2):
                got = numprint.option_margins(al, un, co, su, terms, best, ms, win)
                ref = _option_margins_loop(al, un, co, su, terms, best, ms, win)
                assert got.tobytes() == ref.tobytes()


def test_masked_feasible_margins_equal_the_unmasked_with_masked_rows_inf() -> None:
    # Rows the mask leaves out (not computed) never cost the screen any work and are
    # inf, exactly as the unmasked margins with those rows set to inf afterwards.
    rng = np.random.default_rng(5)
    for _ in range(200):
        n = int(rng.integers(1, 80))
        v = rng.normal(0, 1e6, n)
        r = rng.normal(0, 10, n)
        t = r + rng.choice([0, 1e-9, 1e-3, np.nan], n) * rng.normal(0, 1, n)
        zero = rng.random(n) < 0.5
        r[zero], t[zero], v[zero] = 0.0, 0.0, 0.0
        computed = ~zero & (rng.random(n) < 0.9)
        for win in (None, 1e-9):
            ref = numprint.feasible_margins(r, t, v, win)
            ref[~computed] = np.inf
            got = numprint.feasible_margins(r, t, v, win, mask=computed)
            assert got.tobytes() == ref.tobytes()
