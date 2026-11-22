# These tests check D-1.43 developer-provided parking (r_dev per class) on benchmark 4:
# the rules assumption block, max(local minimum, r_dev) in the pro forma, the one
# comonotone draw column, and the exact r_dev box path of the simulation against a
# brute force re-run of the pipeline per draw. Session V14a made them; all synthetic.
import json
import shutil
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow.parquet as pq
import pytest
import yaml
from b2p.assumptions import load_assumptions
from b2p.draws import draw_frame
from b2p.histograms import (
    TODAY,
    FinanceTerms,
    HistogramSettings,
    build,
    feasible_rule,
    financed_g,
    option_choice,
)
from b2p.options import BY_NAME, R_DEV_CLASSES, spec
from b2p.pipeline import RUN_OPTIONS, run_deterministic
from b2p.proforma import default_settings
from b2p.rdev import RDev, of_rules
from b2p.rules import RulesFile, load_rules, rules_hash
from b2p.simulate import feasible_by_cell, feasible_units
from b2p.store import build_store
from synth_parcels import write_new_layers
from synth_store import CITY_A, CITY_B, write_attributes, write_places, write_polygons
from test_proforma import default_params, fields, one

ROOT = Path(__file__).resolve().parents[2]
RULES = ROOT / "rules"
PARKING = RULES / "parking-benchmark.yaml"
DEFAULT = ROOT / "assumptions" / "fl-2026q3.yaml"
K = len(RUN_OPTIONS)
# rules_hash of the other benchmark files before V14a (main df80502): unchanged.
OLD_HASHES = {
    "adu-benchmark.yaml": (
        "e954414a87073e9d0f2f9b26eca1071478ab9bdf25669f2c19b6e2a3fe2b4ff1"
    ),
    "fees-benchmark.yaml": (
        "25565f986928e155a1ce1741be344cc9339082e67e70986c0900f153543377a7"
    ),
    "missing-middle-benchmark.yaml": (
        "d43f599f6887d6550df16038c0b88f00312a49cb8d1320ab99a37170211d0972"
    ),
    "transit-benchmark.yaml": (
        "5697bd8426dc57e9ec7d1d912de8e4e34b7e07aa18c5d9db6fe1655d13b5d816"
    ),
    # V19 WP3 and L0b changed livelocal.yaml on purpose (D-1.27, L0a, approval);
    # was 5eac4d0c..., then 40ae6f79..., then 539ad49b (V27a: source effective_date
    # 2026-07-01 and session_year 2026, D-1.30) until V27a-FIX added the
    # scope.options allow-list (2026-11-16); no rule changed in either
    "livelocal.yaml": (
        "2bb52501b66b7d6b248062249d1cef43a2bbf18665efe27f34af110343209b24"
    ),
}


# --- the rules assumption block ---------------------------------------------------


def test_parking_benchmark_carries_the_labelled_r_dev_block() -> None:
    rf = load_rules(PARKING)
    assert rf.version == "1.1.0"
    block = rf.assumptions.developer_parking  # type: ignore[union-attr]
    assert block.label == "estimate" and block.source == "NOT FOUND"
    assert "D-1.43" in block.citation and "handbook.txt:116-118" in block.citation
    assert set(block.classes) == set(R_DEV_CLASSES)
    for name, rng in block.classes.items():
        want = (0.0, 1.0) if name == "ADU" else (0.5, 1.0)
        assert (rng.low, rng.high) == want, name
    assert block.sides == "both" and block.draw == "comonotone_uniform"
    text = " | ".join(block.figure_text)
    assert "one range (`estimate`) for every building type; ADU 0-1.0" in text
    assert "0.5-1.0 spaces per unit (`estimate`)" in text


def test_other_rules_files_keep_their_hash_and_carry_no_block() -> None:
    for name, old in OLD_HASHES.items():
        rf = load_rules(RULES / name)
        assert rf.assumptions is None, name
        assert rules_hash(rf) == old, name


def test_only_benchmark_4_carries_a_developer_parking_block() -> None:
    files = sorted(RULES.glob("*.yaml"))
    carriers = {
        p.name
        for p in files
        if "assumptions" in (yaml.safe_load(p.read_text(encoding="utf-8")) or {})
    }
    assert carriers == {"parking-benchmark.yaml"}


def _block_doc(**over: Any) -> dict[str, Any]:
    doc = yaml.safe_load(PARKING.read_text(encoding="utf-8"))
    doc["assumptions"]["developer_parking"].update(over)
    return doc


def test_the_block_refuses_a_missing_class_an_inverted_range_or_no_label() -> None:
    doc = _block_doc()
    del doc["assumptions"]["developer_parking"]["classes"]["ADU"]
    with pytest.raises(ValueError, match="classes"):
        RulesFile.model_validate(doc)
    doc = _block_doc()
    doc["assumptions"]["developer_parking"]["classes"]["2"] = {"low": 1.0, "high": 0.5}
    with pytest.raises(ValueError, match="low"):
        RulesFile.model_validate(doc)
    with pytest.raises(ValueError):
        RulesFile.model_validate(_block_doc(label="source"))


# --- the ranges and the comonotone draw ---------------------------------------------


def test_one_uniform_moves_every_class_together() -> None:
    r = of_rules(load_rules(PARKING))
    assert r is not None
    u = np.array([0.0, 0.25, 0.5, 1.0])
    at = r.at(u)
    assert at.shape == (4, len(R_DEV_CLASSES))
    adu = R_DEV_CLASSES.index("ADU")
    for j, name in enumerate(R_DEV_CLASSES):
        lo, hi = (0.0, 1.0) if name == "ADU" else (0.5, 1.0)
        assert np.array_equal(at[:, j], lo + u * (hi - lo))
    # comonotone: every class's rank order over the draws is the draw's u order
    assert (np.diff(at, axis=0) >= 0).all()
    assert r.det()["ADU"] == at[2, adu] == 0.5
    assert r.det()["2"] == 0.75
    assert r.option_values() == {o: r.det()[spec(o).r_dev_class] for o in BY_NAME}


def test_an_all_zero_block_is_no_op_and_absent_block_is_none() -> None:
    doc = _block_doc()
    for name in R_DEV_CLASSES:
        doc["assumptions"]["developer_parking"]["classes"][name] = {
            "low": 0.0,
            "high": 0.0,
        }
    assert of_rules(RulesFile.model_validate(doc)) is None
    assert of_rules(load_rules(RULES / "adu-benchmark.yaml")) is None


def test_draw_frame_adds_one_r_dev_column_and_keeps_every_other_draw() -> None:
    s = load_assumptions(DEFAULT)
    old = draw_frame(s, 64, 7)
    new = draw_frame(s, 64, 7, r_dev=True)
    assert old.r_dev_u is None
    assert new.r_dev_u is not None and new.r_dev_u.shape == (64,)
    assert ((new.r_dev_u >= 0.0) & (new.r_dev_u < 1.0)).all()
    for name in ("cost_mult", "rent_mult", "cap_rate", "take_up", "veto"):
        assert np.array_equal(getattr(old, name), getattr(new, name)), name
    assert old.keys == new.keys


# --- the pro forma: max(local minimum, r_dev) ----------------------------------------


def test_r_dev_is_the_floor_over_the_local_minimum_per_option() -> None:
    params = default_params()
    space = params["parking_cost_surface_per_space"]
    f = fields(parking_min_per_unit=0.3)
    base = one("duplex", 2, f)
    assert base.cost_parking[0] == pytest.approx(2 * 0.3 * space)
    lifted = one("duplex", 2, f, r_dev=0.75)
    assert lifted.cost_parking[0] == 2 * 0.75 * space
    high = fields(parking_min_per_unit=2.0)  # the minimum exceeds r_dev: no effect
    a, b = one("duplex", 2, high), one("duplex", 2, high, r_dev=0.75)
    assert a.cost_parking[0] == b.cost_parking[0] and a.residual[0] == b.residual[0]


def test_adu_takes_the_local_cap_first_then_the_developer_floor() -> None:
    params = default_params()
    space = params["parking_cost_surface_per_space"]
    # local: min(adu 0, per unit 2) = 0, then max(0, r_dev 0.5) = 0.5
    f = fields(adu_parking_spaces=0.0, parking_min_per_unit=2.0)
    assert one("adu", 1, f, r_dev=0.5).cost_parking[0] == 0.5 * space
    # a local 1 space beats r_dev 0.5
    f = fields(adu_parking_spaces=1.0, parking_min_per_unit=2.0)
    assert one("adu", 1, f, r_dev=0.5).cost_parking[0] == 1.0 * space


def test_a_nan_minimum_takes_the_not_found_spaces_then_the_floor() -> None:
    params = default_params()
    space = params["parking_cost_surface_per_space"]
    nf = default_settings().parking_not_found
    pf = one("duplex", 2, fields(), r_dev=0.75)
    assert pf.cost_parking[0] == 2 * max(nf, 0.75) * space


def test_r_dev_zero_gives_bit_identical_pro_forma_lines() -> None:
    for f in (
        fields(),
        fields(parking_min_per_unit=0.0),
        fields(adu_parking_spaces=0.0),
    ):
        for option in ("adu", "duplex", "small_apartments"):
            a = one(option, 3 if option != "adu" else 1, f)
            b = one(option, 3 if option != "adu" else 1, f, r_dev=0.0)
            for name in (
                "parking_spaces",
                "cost_parking",
                "cost_total",
                "residual",
                "feasible",
                "breakeven_cost_multiplier",
                "breakeven_rent_multiplier",
                "clip_flag_cost",
                "clip_flag_rent",
            ):
                x, y = getattr(a, name), getattr(b, name)
                assert x.tobytes() == y.tobytes(), (option, name)


# --- the run: deterministic, histograms and draws on the synthetic sample ------------


@pytest.fixture(scope="module", autouse=True)
def _class_baseline(class_baseline_module: Path) -> Path:
    return class_baseline_module


@pytest.fixture(scope="module")
def data(tmp_path_factory: pytest.TempPathFactory) -> Path:
    folder = tmp_path_factory.mktemp("sample") / "data"
    write_polygons(folder)
    write_attributes(folder)
    write_places(folder, [CITY_A, CITY_B])
    write_new_layers(folder)
    build_store(folder)
    return folder


@pytest.fixture(scope="module")
def settings() -> HistogramSettings:
    return HistogramSettings.from_assumptions(load_assumptions(DEFAULT))


def _rules_copy(folder: Path, q: float | None = None, zero: bool = False) -> Path:
    """A copy of benchmark 4 (id kept) at deterministic quantile q, or ranges 0."""
    doc = yaml.safe_load(PARKING.read_text(encoding="utf-8"))
    block = doc["assumptions"]["developer_parking"]
    if q is not None:
        block["deterministic_quantile"] = q
    if zero:
        for name in R_DEV_CLASSES:
            block["classes"][name] = {"low": 0.0, "high": 0.0}
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "parking-benchmark.yaml"
    path.write_text(yaml.safe_dump(doc, sort_keys=False), encoding="utf-8")
    return path


def _without_block(folder: Path) -> Path:
    doc = yaml.safe_load(PARKING.read_text(encoding="utf-8"))
    del doc["assumptions"]
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "parking-benchmark.yaml"
    path.write_text(yaml.safe_dump(doc, sort_keys=False), encoding="utf-8")
    return path


@pytest.fixture(scope="module")
def run_r(data: Path, tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("run_r")
    return run_deterministic([11], [str(PARKING)], out, data)


def test_benchmark_4_writes_its_own_today_and_the_r_dev_terms(
    run_r: Path, data: Path
) -> None:
    sc = run_r / "parking-benchmark"
    assert (sc / "today.parquet").is_file()
    assert (sc / "rdev.parquet").is_file()
    meta = json.loads((sc / "rdev.json").read_text(encoding="utf-8"))
    assert meta["label"] == "estimate" and meta["source"] == "NOT FOUND"
    assert meta["deterministic_quantile"] == 0.5
    from b2p.reuse import verify_run_folder

    verify_run_folder(run_r, run_r.name, data)  # a rerun can reuse the folder


def test_basis_today_bytes_and_hash(run_r: Path, tmp_path: Path) -> None:
    """Perf round 4 of V14b: a scenario's own today.parquet is copied from today's when
    its table equals today's, else encoded; either way it is the bytes a fresh write
    of its table gives, and run.json records that file's SHA-256."""
    import hashlib

    from b2p.pipeline import PARQUET_OPTIONS

    own = run_r / "parking-benchmark" / "today.parquet"
    fresh = tmp_path / "today.parquet"
    pq.write_table(pq.read_table(own), fresh, **PARQUET_OPTIONS)
    assert own.read_bytes() == fresh.read_bytes()
    run = json.loads((run_r / "run.json").read_text(encoding="utf-8"))
    got = run["outputs"]["parking-benchmark"]["today.parquet"]
    assert got == hashlib.sha256(own.read_bytes()).hexdigest()


def test_r_dev_zero_reproduces_the_old_run_exactly(data: Path, tmp_path: Path) -> None:
    old = run_deterministic(
        [11], [str(_without_block(tmp_path / "a"))], tmp_path / "ra", data
    )
    new = run_deterministic(
        [11], [str(_rules_copy(tmp_path / "b", zero=True))], tmp_path / "rb", data
    )
    a, b = old / "parking-benchmark", new / "parking-benchmark"
    assert (a / "options.parquet").read_bytes() == (b / "options.parquet").read_bytes()
    assert (old / "today.parquet").read_bytes() == (new / "today.parquet").read_bytes()
    assert sorted(p.name for p in a.iterdir()) == sorted(p.name for p in b.iterdir())
    s = HistogramSettings.from_assumptions(load_assumptions(DEFAULT))
    ha, hb = build(old, ["parking-benchmark"], s), build(new, ["parking-benchmark"], s)
    assert hb.rdev is None and ha.strata == hb.strata
    for name in ("atom_cost", "atom_rent", "atom_units", "atom_parcels", "units"):
        assert np.array_equal(getattr(ha, name), getattr(hb, name)), name
    frame = draw_frame(load_assumptions(DEFAULT), 32, 3)
    ua, pa_ = feasible_units(ha, frame.cost_mult, frame.rent_split())
    ub, pb = feasible_units(hb, frame.cost_mult, frame.rent_split(), r_dev_u=None)
    assert np.array_equal(ua, ub) and np.array_equal(pa_, pb)


def test_other_benchmarks_run_unchanged_without_the_block(
    data: Path, tmp_path: Path
) -> None:
    run = run_deterministic([11], ["missing-middle-benchmark"], tmp_path, data)
    assert not (run / "missing-middle-benchmark" / "rdev.json").exists()
    assert not (run / "missing-middle-benchmark" / "today.parquet").exists()
    s = HistogramSettings.from_assumptions(load_assumptions(DEFAULT))
    assert build(run, ["missing-middle-benchmark"], s).rdev is None


def _brute(
    runs: list[Path], frame_c: np.ndarray, rent: np.ndarray, max_surplus: bool
) -> dict[tuple[str, str, str], np.ndarray]:
    """Per draw d: the pipeline re-run at r(u_d) (runs[d]), each parcel's option
    chosen as histograms does, then feasible_rule at (c_d, rent_d) on its file
    multipliers (V14b: financed_g on its file value, hard, other and floor at the
    run's finance terms); summed units per (scenario label, side, option)."""
    out: dict[tuple[str, str, str], np.ndarray] = {}
    n = len(runs)
    for d, run in enumerate(runs):
        files = (
            (
                "parking-benchmark",
                "bill",
                run / "parking-benchmark" / "options.parquet",
            ),
            ("parking-benchmark", "today", run / "parking-benchmark" / "today.parquet"),
        )
        for label, side, path in files:
            t = pq.read_table(path)
            sfx = "" if side == "bill" else "_today"
            allowed = t.column(
                "allowed_under_bill" if side == "bill" else "allowed_today"
            ).to_numpy(zero_copy_only=False)
            units = t.column(f"units_{side}").to_numpy()
            computed = t.column("computed" + sfx).to_numpy(zero_copy_only=False)
            residual = t.column("residual" + sfx).to_numpy()
            threshold = t.column("threshold" + sfx).to_numpy()
            bc = t.column("breakeven_cost_multiplier" + sfx).to_numpy()
            br = t.column("breakeven_rent_multiplier" + sfx).to_numpy()
            block = json.loads((run / "run.json").read_text()).get("financing")
            fin = fin_t = None
            if block is not None:  # V14b: value, hard, total - hard, floor
                fin_t = FinanceTerms.from_report(block)
                hard = t.column("cost_hard_soft" + sfx).to_numpy()
                total = t.column("cost_total" + sfx).to_numpy()
                fin = np.stack(
                    [t.column("value" + sfx).to_numpy(), hard,
                     np.maximum(total - hard, 0.0), threshold], axis=1,
                )  # fmt: skip
            p = units.size // K
            best = option_choice(
                allowed.reshape(K, p),
                units.reshape(K, p),
                computed.reshape(K, p),
                (residual - threshold).reshape(K, p),
                max_surplus,
            )
            for i in np.flatnonzero(best >= 0):
                o = int(best[i])
                row = o * p + i
                if not computed[row]:
                    continue
                g = BY_NAME[RUN_OPTIONS[o]].cost_group
                col = ("adu", "classes_1_4", "class_5plus").index(g)
                if fin is None:
                    ok = feasible_rule(
                        bc[row : row + 1], br[row : row + 1], frame_c[d, col], rent[d]
                    )[0]
                else:  # V14b: the financed residual at the run's terms
                    opt = RUN_OPTIONS[o]
                    ok = bool(
                        financed_g(fin[row], fin_t.alpha[opt], fin_t.cap[opt],
                                   fin_t.tau, frame_c[d, col], rent[d], fin_t.k0,
                                   fin_t.rate0, fin_t.ltc0) >= 0.0
                    )  # fmt: skip
                key = (label, side, RUN_OPTIONS[o])
                out.setdefault(key, np.zeros(n))[d] += float(units[row]) * ok
    return out


U_DRAWS = np.array([0.0, 0.3, 0.5, 0.8, 1.0])


@pytest.fixture(scope="module")
def brute_runs(
    data: Path, tmp_path_factory: pytest.TempPathFactory
) -> tuple[list[Path], Path]:
    """The pipeline re-run at r(u_d) per draw, and the deterministic run (u = q0)."""
    tmp = tmp_path_factory.mktemp("brute")
    runs = [
        run_deterministic(
            [11], [str(_rules_copy(tmp / f"q{d}", q=float(q)))], tmp / f"r{d}", data
        )
        for d, q in enumerate(U_DRAWS)
    ]
    det = run_deterministic([11], [str(_rules_copy(tmp / "det"))], tmp / "rdet", data)
    return runs, det


# Three boxes of five draws over the synthetic sample (its break-even cost
# multipliers sit near 0.7): near the line (evaluated per draw), far below it (settled
# feasible) and far above it (dropped, never feasible).
BOXES = {
    "near": (np.array([0.69, 0.70, 0.71, 0.72, 0.70]), np.ones(5)),
    "settled": (np.array([0.40, 0.45, 0.50, 0.42, 0.48]), np.full(5, 1.2)),
    "dropped": (np.array([1.10, 1.20, 1.30, 1.15, 1.25]), np.full(5, 0.9)),
}


@pytest.mark.parametrize("box", sorted(BOXES))
def test_r_dev_draws_match_a_brute_force_rerun_per_draw_exactly(
    brute_runs: tuple[list[Path], Path], settings: HistogramSettings, box: str
) -> None:
    from b2p.rdev import box_status

    runs, det = brute_runs
    cost, rent = BOXES[box]
    c = np.repeat(cost[:, None], 3, axis=1)
    h = build(det, ["parking-benchmark"], settings)
    assert h.rdev is not None and h.rdev.parcels > 0
    st = box_status(h.rdev, c, rent, U_DRAWS)
    part = {"near": st.evaluated, "settled": st.settled, "dropped": st.dropped}[box]
    assert part.size > 0
    units, _ = feasible_units(h, c, rent, r_dev_u=U_DRAWS)
    brute = _brute(runs, c, rent, settings.max_surplus)
    seen = set()
    for row, t in enumerate(h.strata):
        if t.scenario == TODAY:
            continue
        key = (t.scenario, t.side, t.option)
        want = brute.get(key, np.zeros(U_DRAWS.size))
        assert np.abs(units[row] - want).max() <= 1e-12 * max(1.0, want.max()), t
        seen.add(key)
    assert set(brute) <= seen
    if box == "near":  # r_dev moves the futures: totals differ across the draws
        total = sum(v for v in brute.values())
        assert np.unique(np.asarray(total)).size > 1
    keys, by_cell, _ = feasible_by_cell(h, c, rent, r_dev_u=U_DRAWS)
    summed = np.zeros_like(units)
    np.add.at(summed, keys[:, 0], by_cell)
    assert np.array_equal(summed, units)


def _synthetic_path(n: int, seed: int) -> Any:
    """A hand-made r_dev path (fixture numbers, never real): two unit options whose
    surpluses cross inside the r_dev range, so the chosen option varies by draw."""
    from b2p.rdev import RDevPath, class_of_options, group_of_options

    rng = np.random.default_rng(seed)
    k = K
    hard = rng.uniform(2e5, 6e5, (k, n))
    value = hard * rng.uniform(1.0, 1.6, (k, n))
    units = rng.integers(1, 6, (k, n))
    return RDevPath(
        side=np.ones(n, dtype=bool),
        parcel=np.arange(n),
        in_bins=np.ones(n, dtype=bool),
        stratum=np.tile(np.arange(k)[:, None], (1, n)),
        cell=np.zeros(n, dtype=np.int64),
        millage=np.full(n, 20.0),
        allowed=np.ones((k, n), dtype=bool),
        units=units,
        computed=np.ones((k, n), dtype=bool),
        value=value,
        hard=hard,
        fees=rng.uniform(0, 3e4, (k, n)),
        review=np.zeros((k, n)),
        ins_flood=np.zeros((k, n)),
        ins_wind=np.zeros((k, n)),
        floor=rng.uniform(0, 1e5, (k, n)),
        base=rng.choice([0.0, 0.3, 0.6, 0.8, 2.0], (k, n)),
        cls=class_of_options(RUN_OPTIONS),
        cps=rng.uniform(5e3, 4e4, k),
        group=group_of_options(RUN_OPTIONS),
        k=1.15,
        lo=0.1,
        hi=10.0,
        low=np.array([0.5, 0.5, 0.5, 0.5, 0.0]),
        high=np.array([1.0, 1.0, 1.0, 1.0, 1.0]),
        q0=0.5,
        max_surplus=True,
    )


@pytest.mark.parametrize("spread", [0.15, 0.01])
def test_an_option_switch_across_the_r_dev_range_is_evaluated_exactly(
    spread: float,
) -> None:
    from b2p.rdev import box_status, price, sums

    p = _synthetic_path(400, 11)
    n = 64
    rng = np.random.default_rng(3)
    # a wide box (every parcel evaluated, options switch) and a narrow one around
    # u = 0.5 (most settle or drop, the rest are evaluated)
    u = 0.5 + (rng.uniform(0.0, 1.0, n) - 0.5) * (1.0 if spread > 0.1 else 0.1)
    c = np.exp(rng.normal(0.0, spread, (n, 3)))
    rent = np.exp(rng.normal(0.0, spread, n))
    st = box_status(p, c, rent, u)
    if spread > 0.1:
        assert st.choice_varies.sum() > 0
    else:
        assert st.settled.size > 0 and st.dropped.size > 0
    got_u, got_p = sums(p, p.stratum, K, c, rent, u)
    want_u = np.zeros((K, n))
    want_p = np.zeros((K, n))
    rows = np.arange(p.parcels)
    r = RDev(tuple(p.low), tuple(p.high), p.q0)
    for d in range(n):
        res, bc, br = price(p, rows, r.at(u[d : d + 1])[0])
        best = option_choice(p.allowed, p.units, p.computed, res - p.floor, True)
        for i in range(p.parcels):
            o = int(best[i])
            ok = feasible_rule(
                bc[o, i : i + 1], br[o, i : i + 1], c[d, p.group[o]], rent[d]
            )
            if ok[0]:
                want_u[o, d] += p.units[o, i]
                want_p[o, d] += 1
    assert np.array_equal(got_u, want_u) and np.array_equal(got_p, want_p)
    assert np.unique(want_u.sum(axis=0)).size > 1  # the draws move the futures


def test_rdev_path_rows_are_not_atoms(
    data: Path, tmp_path: Path, settings: HistogramSettings
) -> None:
    det = run_deterministic(
        [11], [str(_rules_copy(tmp_path / "det"))], tmp_path / "rdet", data
    )
    h = build(det, ["parking-benchmark"], settings)
    assert h.rdev is not None
    in_atoms = int(h.atom_parcels.sum())
    in_bins = int(h.parcels.sum())
    assert in_atoms + h.rdev.computed_parcels == in_bins


def test_rdev_terms_reprice_the_pipeline_bit_for_bit(
    data: Path, tmp_path: Path, settings: HistogramSettings
) -> None:
    from dataclasses import replace

    from b2p.rdev import price

    params = default_params()
    a = run_deterministic(
        [11], [str(_rules_copy(tmp_path / "a", q=0.5))], tmp_path / "ra", data
    )
    b = run_deterministic(
        [11], [str(_rules_copy(tmp_path / "b", q=0.9))], tmp_path / "rb", data
    )
    h = build(a, ["parking-benchmark"], settings)
    path = h.rdev
    assert path is not None
    r = RDev.from_block(
        load_rules(PARKING).assumptions.developer_parking  # type: ignore[union-attr]
    )
    for side, file, sfx in (
        ("bill", "options.parquet", ""),
        ("today", "today.parquet", "_today"),
    ):
        t = pq.read_table(b / "parking-benchmark" / file)
        rows = np.flatnonzero(path.side == (side == "bill"))
        at = r.at(np.array([0.9]))[0]
        res, bc, br = price(path, rows, at)
        # V11e WP2d: the r_dev path keeps one k (1 + builder_margin), so the two
        # for-sale options (k = 1 + builder_margin_for_sale) re-price apart: for-sale
        # stack not in draws yet (V21 WP2). Their gap is k alone: at their k the
        # path re-prices them bit for bit too.
        sale_k = replace(path, k=1.0 + params["builder_margin_for_sale"])
        res_s, bc_s, br_s = price(sale_k, rows, at)
        p = t.num_rows // K
        for name, got, got_s in (
            ("residual", res, res_s),
            ("breakeven_cost_multiplier", bc, bc_s),
            ("breakeven_rent_multiplier", br, br_s),
        ):
            want = t.column(name + sfx).to_numpy().reshape(K, p)[:, path.parcel[rows]]
            for o, opt in enumerate(RUN_OPTIONS):
                pick = got_s if opt in FOR_SALE_K_EXCEPTION else got
                assert pick[o].tobytes() == want[o].tobytes(), (side, name, opt)
    shutil.rmtree(a)


# V11e WP2d (lead decision): the only options whose r_dev re-pricing reads another k.
FOR_SALE_K_EXCEPTION = ("single_family_detached", "townhouse")


def test_the_r_dev_k_exception_is_exactly_the_two_for_sale_options() -> None:
    sale = tuple(o for o in RUN_OPTIONS if spec(o).valuation == "for_sale")
    assert sorted(sale) == sorted(FOR_SALE_K_EXCEPTION)
    params = default_params()
    assert params["builder_margin_for_sale"] != params["builder_margin"]


@pytest.mark.parametrize("spread", [0.15, 0.01])
def test_for_sale_options_on_the_r_dev_path_read_value_multiplier_one(
    spread: float,
) -> None:
    """V14a (D-1.44): an option valued for sale ignores the rent draw on the r_dev
    path too; brute force re-run per draw with rent 1 for the townhouse."""
    from dataclasses import replace

    from b2p.rdev import price, sums

    base = _synthetic_path(400, 12)
    sale = np.zeros(base.units.shape, dtype=bool)
    sale[RUN_OPTIONS.index("townhouse")] = True
    p = replace(base, for_sale=sale)
    n = 64
    rng = np.random.default_rng(5)
    u = 0.5 + (rng.uniform(0.0, 1.0, n) - 0.5) * (1.0 if spread > 0.1 else 0.1)
    c = np.exp(rng.normal(0.0, spread, (n, 3)))
    rent = np.exp(rng.normal(0.0, spread, n))
    got_u, got_p = sums(p, p.stratum, K, c, rent, u)
    want_u = np.zeros((K, n))
    want_p = np.zeros((K, n))
    rows = np.arange(p.parcels)
    r = RDev(tuple(p.low), tuple(p.high), p.q0)
    for d in range(n):
        res, bc, br = price(p, rows, r.at(u[d : d + 1])[0])
        best = option_choice(p.allowed, p.units, p.computed, res - p.floor, True)
        for i in range(p.parcels):
            o = int(best[i])
            rr = 1.0 if sale[o, i] else rent[d]
            ok = feasible_rule(bc[o, i : i + 1], br[o, i : i + 1], c[d, p.group[o]], rr)
            if ok[0]:
                want_u[o, d] += p.units[o, i]
                want_p[o, d] += 1
    assert np.array_equal(got_u, want_u) and np.array_equal(got_p, want_p)
    plain_u, _ = sums(base, base.stratum, K, c, rent, u)
    town = RUN_OPTIONS.index("townhouse")
    if spread > 0.1:
        assert not np.array_equal(plain_u[town], got_u[town])


def test_for_sale_rows_on_the_r_dev_path_differ_by_k_alone(tmp_path: Path) -> None:
    # V11e WP2d: on the sales sample (the townhouse is computed on the for-sale
    # path), the r_dev path at its one k re-prices the townhouse apart from the
    # pipeline, and at k = 1 + builder_margin_for_sale bit for bit.
    from dataclasses import replace

    from b2p.rdev import price
    from synth_store import (
        ILLUSTRATIVE_CHANGES,
        build_sample,
        write_illustrative_assumptions,
    )

    data = build_sample(tmp_path / "data", sales=True)
    a = write_illustrative_assumptions(
        data / "illustrative.yaml", {**ILLUSTRATIVE_CHANGES, "min_units_townhouse": 1}
    )
    det = run_deterministic(
        [11], [str(_rules_copy(tmp_path / "rules"))], tmp_path / "run", data,
        assumptions=a,
    )  # fmt: skip
    path = build(
        det, ["parking-benchmark"], HistogramSettings.from_assumptions(
            load_assumptions(a)), data=data,
    ).rdev  # fmt: skip
    assert path is not None
    r = RDev.from_block(
        load_rules(PARKING).assumptions.developer_parking  # type: ignore[union-attr]
    )
    at = r.at(np.array([r.q0]))[0]
    rows = np.flatnonzero(path.side)
    t = pq.read_table(det / "parking-benchmark" / "options.parquet")
    want = t.column("residual").to_numpy().reshape(K, t.num_rows // K)
    want = want[:, path.parcel[rows]]
    town = RUN_OPTIONS.index("townhouse")
    on = np.isfinite(want[town])
    assert on.any()  # the townhouse is computed on the path
    keys = {x.key: x.value for x in load_assumptions(a).assumptions}
    margin = keys["builder_margin_for_sale"]
    res, _, _ = price(path, rows, at)
    res_s, _, _ = price(replace(path, k=1.0 + float(margin)), rows, at)
    assert not np.array_equal(res[town][on], want[town][on])
    assert res_s[town].tobytes() == want[town].tobytes()
    for o, opt in enumerate(RUN_OPTIONS):
        if opt not in FOR_SALE_K_EXCEPTION:
            assert res[o].tobytes() == want[o].tobytes(), opt


@pytest.mark.parametrize("financed", [False, True])
def test_identical_parcels_are_priced_once_with_byte_identical_sums(
    financed: bool,
) -> None:
    # V11e (lead A/B 2026-11-16): the r_dev path grew 6x with honest eligibility
    # (ADU lots), and most of its parcels repeat the same terms; sums prices each
    # distinct parcel once and weights it by its count, with the output unchanged.
    from dataclasses import replace

    from b2p.rdev import concat, sums

    base = _synthetic_path(300, 21)
    if not financed:
        base = replace(base, fin_alpha=None, fin_cap=None)
    dup = concat([base, base, base])
    n = 96
    rng = np.random.default_rng(13)
    u = rng.uniform(0.0, 1.0, n)
    c = np.exp(rng.normal(0.0, 0.2, (n, 3)))
    rent = np.exp(rng.normal(0.0, 0.2, n))
    on = sums(dup, dup.stratum, K, c, rent, u)
    off = sums(dup, dup.stratum, K, c, rent, u, dedupe=False)
    assert on[0].tobytes() == off[0].tobytes() and on[1].tobytes() == off[1].tobytes()
    one = sums(base, base.stratum, K, c, rent, u, dedupe=False)
    assert np.array_equal(on[0], 3 * one[0]) and np.array_equal(on[1], 3 * one[1])
    assert on[1].sum() > 0  # the draws count some parcels


def test_fractional_units_take_the_unmerged_path() -> None:
    # Checker guard on cdc67de6: the merged sums are exact only for whole-number
    # units, so a path with a fractional unit count is priced parcel by parcel.
    from dataclasses import replace

    from b2p.rdev import _merge_identical, concat, sums

    base = _synthetic_path(200, 5)
    units = base.units.astype(np.float64)
    units[0, 0] = 1.5
    frac = replace(base, units=units)
    dup = concat([frac, frac])
    assert _merge_identical(dup, dup.stratum) is None
    n = 64
    rng = np.random.default_rng(3)
    u = rng.uniform(0.0, 1.0, n)
    c = np.exp(rng.normal(0.0, 0.2, (n, 3)))
    rent = np.exp(rng.normal(0.0, 0.2, n))
    on = sums(dup, dup.stratum, K, c, rent, u)
    off = sums(dup, dup.stratum, K, c, rent, u, dedupe=False)
    assert on[0].tobytes() == off[0].tobytes() and on[1].tobytes() == off[1].tobytes()
    whole = concat([base, base])
    assert _merge_identical(whole, whole.stratum) is not None
