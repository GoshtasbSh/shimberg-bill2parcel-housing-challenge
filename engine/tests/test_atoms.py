"""Tests of the ARCH-10 atom key, count and byte measure b2p.atoms (V17 WP2).

They check that lots differing in one key part never share an atom, that a run's
atoms hold every lot of every side, that grouping changes no evaluated number and
the cap decision. Every store and run here is synthetic. Session V17 made them.
"""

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
