"""Tests of the ARCH-10 atom key, count and byte measure b2p.atoms (V17 WP2).

They check that lots differing in one key part never share an atom, that a run's
atoms hold every lot of every side, that grouping changes no evaluated number and
the cap decision. Every store and run here is synthetic. Session V17 made them.
"""

import dataclasses
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from b2p import atoms as am
from b2p import hazard, methods
from b2p.hazard import Adu, Draws
from b2p.histograms import NFIN
from b2p.pipeline import RUN_OPTIONS, run_deterministic
from synth_store import build_sample

K = len(am.SLOTS)


def lots(n: int) -> dict[str, np.ndarray]:
    """n identical lots: one valid duplex-like slot, an ADU, one row key."""
    fin = np.zeros((n, K, NFIN))
    fin[:, 0] = [500_000.0, 200_000.0, 30_000.0, 150_000.0, 1_000.0, 2_000.0]
    valid = np.zeros((n, K), bool)
    valid[:, 0] = True
    units = np.zeros((n, K))
    units[:, 0] = 2.0
    afin = np.zeros((n, NFIN))
    afin[:, :3] = [180_000.0, 90_000.0, 5_000.0]
    return {
        "key": np.zeros((n, 5), np.int64),
        "millage": np.full(n, 18.5),
        "county": np.zeros(n, np.int64),
        "fin": fin,
        "units": units,
        "sale": np.zeros((n, K), bool),
        "valid": valid,
        "adu_fin": afin,
        "adu_valid": np.ones(n, bool),
    }


def keyed(x: dict[str, np.ndarray], group: bool = True) -> hazard.Atoms:
    n = x["key"].shape[0]
    adu = Adu(x["adu_fin"], np.zeros(n), np.ones(n), x["adu_valid"])
    got, _ = am.keyed_atoms(
        x["key"], x["millage"], x["county"], x["fin"], x["units"], x["sale"],
        x["valid"], adu, None, group,
    )  # fmt: skip
    return got


def test_identical_lots_share_one_atom() -> None:
    got = keyed(lots(3))
    assert got.size == 1 and got.parcels.tolist() == [3.0]


@pytest.mark.parametrize(
    "part",
    ["valuation", "fee_stack", "pattern", "geo_cell", "side", "county", "value"],
)
def test_two_lots_differing_in_one_key_part_never_share_an_atom(part: str) -> None:
    """ARCH-10 key test: valuation path, fee_stack_id, pattern code, geo cell (and
    side, county, any USD value) each split atoms."""
    x = lots(2)
    if part == "valuation":
        x["sale"][1, 0] = True
    elif part == "fee_stack":
        x["key"][1, 4] = 1
    elif part == "pattern":
        x["key"][1, 3] = 1
    elif part == "geo_cell":
        x["key"][1, 2] = 1
    elif part == "side":
        x["key"][1, 0] = 1
    elif part == "county":
        x["key"][1, 1] = 1
    else:
        x["fin"][1, 0, 2] += 0.01
    got = keyed(x)
    assert got.size == 2 and got.parcels.tolist() == [1.0, 1.0]


def test_an_invalid_slot_never_splits_atoms() -> None:
    """Numbers left in an invalid slot are not part of the key (they are zeroed)."""
    x = lots(2)
    x["fin"][1, 3] = 7.0
    x["sale"][1, 3] = True
    assert keyed(x).size == 1


def test_ungrouped_keeps_one_atom_per_lot() -> None:
    assert keyed(lots(4), group=False).size == 4


def test_cap_decision() -> None:
    cap = am.CAP_BYTES
    assert am.over_cap({"12001": cap}) == (False, "one file")
    assert am.over_cap({"12001": cap // 2, "12003": cap // 2 + 1})[1] == (
        "per-county shards"
    )
    over, layout = am.over_cap({"12001": cap + 1})
    assert over and "job lane" in layout


def test_ipc_bytes_reads_back_the_same_table() -> None:
    table = am.atom_table(keyed(lots(5), group=False))
    size = am.ipc_bytes(table)
    sink = pa.BufferOutputStream()
    with pa.ipc.new_file(sink, table.schema) as w:
        w.write_table(table)
    assert size == sink.getvalue().size
    back = pa.ipc.open_file(pa.BufferReader(sink.getvalue())).read_all()
    assert back.equals(table)


@pytest.fixture(scope="module")
def run(tmp_path_factory: pytest.TempPathFactory, class_baseline_module: Path) -> Path:
    """A deterministic run of the synthetic sample with feasible options (the
    per-class test baseline, conftest) and two scenarios, one with its own today."""
    data = build_sample(tmp_path_factory.mktemp("atoms-sample") / "data")
    out = tmp_path_factory.mktemp("runs")
    scenarios = ["adu-benchmark", "fees-benchmark", "missing-middle-benchmark"]
    return run_deterministic([11], scenarios, out, data)


def planted(run: Path, tmp: Path) -> Path:
    """A copy of run whose missing-middle bill side has computed duplex rows (the
    synthetic lots fit no redevelopment unit, so these numbers are planted)."""
    import shutil

    copy = tmp / "planted"
    shutil.copytree(run, copy)
    path = copy / "missing-middle-benchmark" / "options.parquet"
    t = pq.read_table(path)
    duplex = np.asarray(t["option"].to_numpy(zero_copy_only=False)) == "duplex"
    on = duplex & np.asarray(t["allowed_under_bill"].to_numpy(zero_copy_only=False))
    for name, value in (
        ("units_bill", 2),
        ("computed", True),
        ("value", 400_000.0),
        ("cost_hard_soft", 200_000.0),
        ("cost_total", 250_000.0),
        ("threshold", 120_000.0),
    ):
        old = t[name].to_numpy(zero_copy_only=False)
        new = np.where(on, value, old).astype(old.dtype)
        t = t.set_column(t.schema.get_field_index(name), name, pa.array(new))
    pq.write_table(t, path)
    return copy


def test_run_atoms_hold_every_lot_of_every_side_and_its_valid_slots(
    run: Path, tmp_path: Path
) -> None:
    run = planted(run, tmp_path)
    found = am.run_atoms(run)
    n = next(iter(found.lots.values()))
    assert found.atoms.parcels.sum() == n * len(found.lots)
    assert set(found.lots) >= {("today", "today"), ("adu-benchmark", "bill")}
    k = len(RUN_OPTIONS)
    slots = [i for i, o in enumerate(RUN_OPTIONS) if o != am.ADU]
    j = RUN_OPTIONS.index(am.ADU)
    adu = found.atoms.adu
    assert adu is not None
    total = 0
    for scenario, side in found.lots:
        if side == "bill":
            path = run / scenario / "options.parquet"
            names = ["allowed_under_bill", "units_bill", "computed", "threshold"]
        else:
            path = run / ("" if scenario == "today" else scenario) / "today.parquet"
            names = [
                "allowed_today",
                "units_today",
                "computed_today",
                "threshold_today",
            ]
        t = pq.read_table(path, columns=names)
        al, un, co, th = (
            np.asarray(t[c].to_numpy(zero_copy_only=False)).reshape(k, n) for c in names
        )
        want = al & (un > 0) & co
        rows = [
            i
            for i, r in enumerate(found.rows)
            if (r.scenario, r.side) == (scenario, side)
        ]
        on = np.isin(found.atoms.row, rows)
        w = found.atoms.parcels[on]
        got = (found.atoms.valid[on] * w[:, None]).sum()
        assert got == (want[slots] & (th[slots] > 0)).sum(), (scenario, side)
        assert (adu.valid[on] * w).sum() == want[j].sum(), (scenario, side)
        total += got
    assert total > 0  # the planted duplex rows
    assert (adu.valid * found.atoms.parcels).sum() > 0  # the sample's ADUs


def test_grouping_changes_no_evaluated_number(run: Path, tmp_path: Path) -> None:
    run = planted(run, tmp_path)
    grouped = am.run_atoms(run)
    flat = am.run_atoms(run, group=False)
    assert grouped.atoms.size <= flat.atoms.size
    assert [r for r in grouped.rows] == [r for r in flat.rows]
    rng = np.random.default_rng(5)
    n = 9
    u = Draws(
        cost=rng.uniform(0.8, 1.3, (n, 3)), premium=rng.uniform(0.9, 1.2, n),
        cap_rate=rng.uniform(0.045, 0.065, n), cap0=0.055,
        k=rng.uniform(1.1, 1.2, n), rate=rng.uniform(0.06, 0.1, n),
        ltc=rng.uniform(0.6, 0.8, n), wind=rng.uniform(0.5, 1.5, n),
        alpha=rng.normal(-3, 1, (n, 1, len(hazard.CLASSES))),
        shock=rng.normal(0, 0.3, (n, 1)), beta=np.abs(rng.normal(1, 0.5, n)),
        alpha_adu=rng.normal(-4, 1, (n, 1)),
    )  # fmt: skip
    none = methods.resolve(
        {**methods.default_methods(),
         "demand_ceiling": methods.ref("demand_ceiling", "none")}
    )  # fmt: skip
    a = hazard.evaluate(grouped.atoms, u, methods=none)
    b = hazard.evaluate(flat.atoms, u, methods=none)
    np.testing.assert_allclose(a.units, b.units, rtol=1e-12, atol=1e-12)
    np.testing.assert_allclose(a.adu, b.adu, rtol=1e-12, atol=1e-12)
    assert a.units.sum() > 0 and a.adu.sum() > 0


def test_rows_name_their_key_parts(run: Path) -> None:
    found = am.run_atoms(run)
    assert all(r.county_fips == "12001" for r in found.rows)
    assert {r.pattern for r in found.rows if r.side == "today"} == {""}
    assert all(isinstance(r.fee_area, tuple) for r in found.rows)
    assert len(set(found.rows)) == len(found.rows)


def two_counties() -> tuple[hazard.Atoms, list[str]]:
    """Four lots, two in each of two counties (row key part 1 and county differ)."""
    x = lots(4)
    x["key"][2:, 1] = 1
    x["county"][2:] = 1
    x["fin"][1, 0, 2] += 1.0  # two atoms per county
    x["fin"][3, 0, 2] += 1.0
    return keyed(x), ["12001", "12003"]


def test_county_bytes_keeps_every_county_of_a_multi_county_set() -> None:
    atoms, fips = two_counties()
    got, _, _ = am.cap_decision(atoms, fips)
    assert set(got) == {"12001", "12003"}
    county = np.asarray(atoms.county)
    for i, c in enumerate(fips):
        on = np.flatnonzero(county == i)
        want = am.ipc_bytes(am.atom_table(atoms).take(pa.array(on)))
        assert got[c] == want


def test_a_one_county_set_is_judged_on_its_whole_file() -> None:
    atoms = keyed(lots(3))
    got, over, layout = am.cap_decision(atoms, ["12001"])
    assert got == {"12001": am.ipc_bytes(am.atom_table(atoms))}
    assert (over, layout) == (False, "one file")


def test_a_multi_county_set_over_the_cap_is_judged_as_shards(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """L1 (WP2 check): a run with more than one county was judged on an empty
    county map, so it always read "one file". Cap between one shard and the whole
    file: per-county shards, none over the cap."""
    atoms, fips = two_counties()
    whole = am.ipc_bytes(am.atom_table(atoms))
    got, _, _ = am.cap_decision(atoms, fips)
    monkeypatch.setattr(am, "CAP_BYTES", max(got.values()))
    assert whole > am.CAP_BYTES
    assert am.cap_decision(atoms, fips)[1:] == (True, "per-county shards")
    monkeypatch.setattr(am, "CAP_BYTES", max(got.values()) - 1)
    over, layout = am.cap_decision(atoms, fips)[1:]
    assert over and "job lane" in layout


def test_the_atom_count_tool_judges_a_multi_county_run(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The tool prints the decision of cap_decision, never of an empty map."""
    import importlib.util

    path = Path(__file__).resolve().parents[2] / "tools" / "atom_count.py"
    spec = importlib.util.spec_from_file_location("atom_count_tool", path)
    assert spec is not None and spec.loader is not None
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    atoms, fips = two_counties()
    got, _, _ = am.cap_decision(atoms, fips)
    monkeypatch.setattr(am, "CAP_BYTES", max(got.values()))
    rows = [am.RowKey("s", "bill", f, None, "", (f, None)) for f in fips]  # type: ignore[arg-type]
    found = am.AtomSet(atoms, rows, {("s", "bill"): 4}, {})
    monkeypatch.setattr(am, "run_atoms", lambda *a, **k: found)
    lines: list[str] = []
    monkeypatch.setattr(
        "builtins.print", lambda *a, **k: lines.append(" ".join(map(str, a)))
    )
    assert tool.main(["run"]) == 0
    assert "over_cap True layout per-county shards" in lines


# 2026-12-19 (statewide readiness): run_atoms groups one side at a time, so a bill
# with the five benchmarks fits the statewide server's memory. The atoms must be the
# one pass's atoms, value for value.


def same_arrays(a: object, b: object, name: str) -> None:
    """a and b are the same value: None, a number, or arrays with the same type,
    shape and bytes; a NamedTuple field by field."""
    if a is None or b is None:
        assert a is None and b is None, name
    elif isinstance(a, tuple) and hasattr(a, "_fields"):
        for f in a._fields:
            same_arrays(getattr(a, f), getattr(b, f), f"{name}.{f}")
    elif isinstance(a, int | float):
        assert a == b, name
    else:
        x, y = np.asarray(a), np.asarray(b)
        assert (x.dtype, x.shape) == (y.dtype, y.shape), name
        assert x.tobytes() == y.tobytes(), name


def same_atom_set(a: am.AtomSet, b: am.AtomSet) -> None:
    for f in dataclasses.fields(a.atoms):
        same_arrays(getattr(a.atoms, f.name), getattr(b.atoms, f.name), f.name)
    assert a.rows == b.rows and a.lots == b.lots and a.missing == b.missing
    same_arrays(a.split, b.split, "split")
    same_arrays(a.adu_split, b.adu_split, "adu_split")
    same_arrays(a.lot, b.lot, "lot")


def one_pass_only(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(am, "_atoms_side_by_side", lambda ctx: None)


def side_by_side_only(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(ctx: object, group: bool) -> None:
        raise AssertionError("the one pass over every side ran")

    monkeypatch.setattr(am, "_atoms_all_sides", refuse)


def test_atoms_made_side_by_side_are_the_one_pass_atoms(
    run: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = planted(run, tmp_path)
    with monkeypatch.context() as m:
        one_pass_only(m)
        old = am.run_atoms(run)
    with monkeypatch.context() as m:
        side_by_side_only(m)
        new = am.run_atoms(run)
    assert len(new.lots) >= 4 and new.atoms.size > len(new.lots)
    assert new.split is not None
    same_atom_set(old, new)


def test_one_atom_per_lot_still_takes_the_one_pass(
    run: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(ctx: object) -> None:
        raise AssertionError("group False went side by side")

    monkeypatch.setattr(am, "_atoms_side_by_side", refuse)
    flat = am.run_atoms(run, group=False)
    assert flat.lot is not None and flat.atoms.size == sum(flat.lots.values())


def test_a_side_without_split_terms_sends_the_run_to_the_one_pass(
    run: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import shutil

    copy = tmp_path / "mixed"
    shutil.copytree(run, copy)
    path = copy / "fees-benchmark" / "options.parquet"
    t = pq.read_table(path)
    pq.write_table(t.drop_columns(["cost_parking"]), path)
    mixed = am.run_atoms(copy)
    assert mixed.split is None and mixed.adu_split is None
    with monkeypatch.context() as m:
        one_pass_only(m)
        same_atom_set(am.run_atoms(copy), mixed)


def random_side(rng: np.random.Generator, n: int, side: int) -> dict[str, object]:
    """n lots of one side drawn from 12 kinds of lot, so many lots share an atom;
    "kind" is each lot's kind."""
    m = 12
    kind = rng.integers(0, m, n)
    key = np.stack(
        [np.full(m, side), *(rng.integers(0, 3, m) for _ in range(4))], axis=1
    ).astype(np.int64)
    return {
        "kind": kind,
        "key": key[kind],
        "millage": rng.choice([17.0, 18.5], m)[kind],
        "county": key[kind, 1].copy(),
        "fin": rng.choice([1e5, 2e5], (m, K, NFIN))[kind],  # acquisition above 0
        "units": rng.choice([1.0, 2.0, 4.0], (m, K))[kind],
        "sale": (rng.random((m, K)) < 0.3)[kind],
        "valid": (rng.random((m, K)) < 0.5)[kind],
        "adu": Adu(
            rng.choice([8e4, 9e4], (m, NFIN))[kind], np.zeros(n), np.ones(n),
            (rng.random(m) < 0.6)[kind],
        ),
        # the split terms differ inside some kinds, so they divide groups
        "split": (
            rng.choice([0.0, 10.0], (m * 2, K, 3))[kind * 2 + rng.integers(0, 2, n)],
            rng.choice([0.0, 5.0], (m, 3))[kind],
        ),
    }  # fmt: skip


def random_rdev(rng: np.random.Generator, kind: np.ndarray) -> hazard.RDevTerms:
    m, n = 12, kind.size
    return hazard.RDevTerms(
        base=rng.choice([0.0, 1.0, 2.0], (m, K))[kind],
        fees=rng.choice([0.0, 3e3], (m, K))[kind],
        review=rng.choice([0.0, 500.0], (m, K))[kind],
        dep=(rng.random((m, K)) < 0.4)[kind],
        cps=np.full(K, 28_000.0), rcls=np.zeros(K, np.int64),
        adu_base=rng.choice([0.0, 1.0], m)[kind],
        adu_fees=rng.choice([0.0, 1e3], m)[kind],
        adu_review=rng.choice([0.0, 250.0], m)[kind],
        adu_dep=(rng.random(m) < 0.4)[kind],
        adu_cps=28_000.0, adu_rcls=0, adu_units=np.ones(n),
    )  # fmt: skip


@pytest.mark.parametrize("seed", [1, 2, 3])
@pytest.mark.parametrize("with_rdev", [(False, False, False), (False, True, False),
                                       (True, True, True)])  # fmt: skip
def test_sides_grouped_one_by_one_join_into_the_one_pass_atoms(
    seed: int, with_rdev: tuple[bool, ...]
) -> None:
    rng = np.random.default_rng(seed)
    sides = [random_side(rng, n, i) for i, n in enumerate((400, 1, 250))]
    rdevs = [random_rdev(rng, s["kind"]) if on else None  # type: ignore[arg-type]
             for s, on in zip(sides, with_rdev, strict=True)]  # fmt: skip

    def cat(name: str) -> np.ndarray:
        return np.concatenate([s[name] for s in sides])  # type: ignore[arg-type]

    adu = Adu(*(np.concatenate([s["adu"][i] for s in sides]) for i in range(4)))  # type: ignore[index]
    split = (
        np.concatenate([s["split"][0] for s in sides]),  # type: ignore[index]
        np.concatenate([s["split"][1] for s in sides]),  # type: ignore[index]
    )
    whole, rows, per = am.keyed_atoms_split(
        cat("key"), cat("millage"), cat("county"), cat("fin"), cat("units"),
        cat("sale"), cat("valid"), adu, None, True,
        am._cat_rdev(rdevs, [s["valid"] for s in sides]), split,  # type: ignore[misc]
    )  # fmt: skip
    made = [
        am.keyed_atoms_split(
            s["key"], s["millage"], s["county"], s["fin"], s["units"], s["sale"],  # type: ignore[arg-type]
            s["valid"], s["adu"], None, True, r, s["split"],  # type: ignore[arg-type]
        )
        for s, r in zip(sides, rdevs, strict=True)
    ]  # fmt: skip
    joined, joined_rows = am._join_sides([(a, r) for a, r, _ in made])
    assert 36 < whole.size < 400  # lots merged, and the split terms divided groups
    for f in dataclasses.fields(whole):
        same_arrays(getattr(whole, f.name), getattr(joined, f.name), f.name)
    same_arrays(rows, joined_rows, "rows")
    assert per is not None
    for i in (0, 1):
        got = np.concatenate([p[i] for _, _, p in made if p is not None])
        same_arrays(per[i], got, f"split {i}")
