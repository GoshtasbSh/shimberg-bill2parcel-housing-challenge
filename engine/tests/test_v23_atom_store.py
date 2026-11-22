# These tests check the V23 atom table (B9, D-4.4 item 1, ARCH-15): the transit class
# bitmask from the V22 walking-network columns as a row-key part, the split cost terms
# (fees, parking, review) carried exactly as extra grouping keys, and the per-county
# store tables (decoded row key, no parcel identifier, parquet and Arrow IPC decode
# equal, the 256 MB cap). Session V23 made them; numbers are synthetic, never real.
import io
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from b2p import atoms as am
from b2p import atomstore, hazard
from b2p.pipeline import run_deterministic
from synth_store import build_sample
from test_atoms import keyed, lots

MI = 1609.344  # the international mile in metres (exact)


def _transit(**cols: list) -> pa.Table:
    n = len(next(iter(cols.values())))
    base = {
        "walk_dist_basis": ["network"] * n,
        "walk_dist_m": [None] * n,
        "hub_dist_m": [None] * n,
        "hub_listed_dist_m": [None] * n,
        "tod_major_dist_m": [None] * n,
    }
    base.update(cols)
    return pa.table(
        {k: pa.array(v, pa.string() if k == "walk_dist_basis" else pa.float64())
         for k, v in base.items()}
    )  # fmt: skip


def test_transit_bits_use_inclusive_quarter_half_and_one_mile_thresholds() -> None:
    t = _transit(
        walk_dist_m=[MI / 4, MI / 4 + 1e-6, MI, None],
        hub_dist_m=[MI / 2, MI / 2 + 1e-6, None, None],
        hub_listed_dist_m=[MI / 2, None, None, None],
        tod_major_dist_m=[None, MI / 2, None, None],
    )
    got = am.transit_bits(t).tolist()
    q, h, hl, tod, one = (am.TRANSIT_QUARTER_MI, am.TRANSIT_HUB_HALF_MI,
                          am.TRANSIT_HUB_LISTED_HALF_MI, am.TRANSIT_TOD_HALF_MI,
                          am.TRANSIT_WITHIN_1MI)  # fmt: skip
    assert got == [q | h | hl | one, h * 0 | tod | one, one, 0]


def test_a_lot_without_network_data_carries_the_no_data_bit() -> None:
    t = _transit(
        walk_dist_basis=["no transit-ntad data", None, "network"],
        walk_dist_m=[100.0, None, 100.0],
    )
    got = am.transit_bits(t)
    assert got[0] & am.TRANSIT_NO_DATA and got[1] & am.TRANSIT_NO_DATA
    assert not got[2] & am.TRANSIT_NO_DATA


def test_a_table_without_the_v22_columns_is_no_data_everywhere() -> None:
    got = am.transit_bits(pa.table({"co_no": [11, 11]}))
    assert got.tolist() == [am.TRANSIT_NO_DATA] * 2


def test_lots_differing_only_in_split_costs_never_share_an_atom() -> None:
    a = keyed(lots(6), group=False)
    k = np.asarray(a.valid).shape[1]
    same = np.zeros((a.size, k, 3))
    grouped, keep = hazard.group_atoms_keep(a, same.reshape(a.size, -1))
    plain = hazard.group_atoms(a)
    assert grouped.size == plain.size  # equal split terms: the same atoms
    other = same.copy()
    other[0, :, 0] = 7.0  # lot 0 alone pays another fee
    split, keep2 = hazard.group_atoms_keep(a, other.reshape(a.size, -1))
    assert split.size == plain.size + 1 or np.asarray(a.valid)[0].sum() == 0
    assert np.asarray(keep).shape == (grouped.size,)


def _split_case(x: dict, slot: np.ndarray, adu: np.ndarray) -> tuple:
    n = x["key"].shape[0]
    a = am.Adu(x["adu_fin"], np.zeros(n), np.ones(n), x["adu_valid"])
    args = (x["key"], x["millage"], x["county"], x["fin"], x["units"], x["sale"],
            x["valid"], a, None)  # fmt: skip
    return am.keyed_atoms_split(*args, split=(slot, adu)), am.keyed_atoms_split(
        *args, group=False, split=(slot, adu)
    )


@pytest.mark.parametrize("case", ["equal", "slot", "empty_slot", "adu", "interleaved"])
def test_the_split_check_in_lot_order_equals_the_wide_key(case: str) -> None:
    """V23 WP2 perf: keyed_atoms_split checks the split terms against each group's
    first lot instead of copying them into atom order; atoms and per-atom terms
    are byte-equal to grouping on the wide key, and a term in an empty slot or a
    missing ADU never splits an atom."""
    x = lots(6)
    k = x["valid"].shape[1]
    slot, adu = np.zeros((6, k, 3)), np.zeros((6, 3))
    if case == "slot":
        slot[2, 0, 1] = 7.0  # lot 2 pays another parking cost in its valid slot
    if case == "empty_slot":
        slot[4, k - 1, 0] = 9.0  # an empty slot: no split
    if case == "adu":
        x["adu_valid"][:] = True
        adu[5, 2] = 3.0
    if case == "interleaved":  # three row keys, lots out of atom order: each lot
        # is checked against its own group's first lot, never a position's
        x["key"][:, 0] = [2, 0, 1, 0, 1, 1]
        slot[:, 0, 0] = [1.0, 1.0, 0.0, 0.0, 0.0, 1.0]
    (got, _, per), (lot_atoms, _, (s_slot, s_adu)) = _split_case(x, slot, adu)
    want, keep = hazard.group_atoms_keep(
        lot_atoms, np.concatenate([s_slot.reshape(6, -1), s_adu], axis=1)
    )
    n_want = {"equal": 1, "empty_slot": 1, "interleaved": 5}.get(case, 2)
    assert got.size == want.size == n_want
    for name in ("row", "parcels", "fin", "units", "valid"):
        assert (
            np.asarray(getattr(got, name)).tobytes()
            == np.asarray(getattr(want, name)).tobytes()
        )
    assert per[0].tobytes() == s_slot[keep].tobytes()
    assert per[1].tobytes() == s_adu[keep].tobytes()


def test_group_atoms_keep_without_extra_is_group_atoms() -> None:
    a = keyed(lots(6), group=False)
    g1 = hazard.group_atoms(a)
    g2, _ = hazard.group_atoms_keep(a, None)
    for name in ("row", "parcels", "fin", "units", "valid"):
        assert (
            np.asarray(getattr(g1, name)).tobytes()
            == np.asarray(getattr(g2, name)).tobytes()
        )


@pytest.fixture(scope="module")
def run(tmp_path_factory: pytest.TempPathFactory, class_baseline_module: Path):
    data = build_sample(tmp_path_factory.mktemp("store-sample") / "data")
    out = tmp_path_factory.mktemp("runs")
    folder = run_deterministic([11], ["fees-benchmark", "adu-benchmark"], out, data)
    return folder, data


def test_run_atoms_carry_transit_and_split_costs(run) -> None:
    folder, data = run
    found = am.run_atoms(folder, data, place_key=True)
    assert {r.transit for r in found.rows} == {am.TRANSIT_NO_DATA}  # no V22 data
    # planted walking distances (never real) put the lots in three classes
    from b2p.pipeline import read_parcels

    t = read_parcels(data, [11])
    n = t.num_rows
    walk = [[100.0, 1000.0, None][i % 3] for i in range(n)]
    t = t.append_column("walk_dist_basis", pa.array(["network"] * n))
    t = t.append_column("walk_dist_m", pa.array(walk, pa.float64()))
    for name in ("hub_dist_m", "hub_listed_dist_m", "tod_major_dist_m"):
        t = t.append_column(name, pa.array([None] * n, pa.float64()))
    planted = am.run_atoms(folder, data, place_key=True, table=t)
    want = set(am.transit_bits(t).tolist())
    assert len(want) == 3
    assert {r.transit for r in planted.rows} == want
    k = np.asarray(found.atoms.valid).shape[1]
    assert found.split is not None and found.split.shape == (found.atoms.size, k, 3)
    assert found.adu_split is not None
    assert found.adu_split.shape == (found.atoms.size, 3)
    valid = np.asarray(found.atoms.valid)
    assert (found.split[~valid] == 0.0).all()  # empty slots hold no cost


def test_the_store_table_holds_codes_and_numbers_and_no_parcel_identifier(run) -> None:
    folder, data = run
    found = am.run_atoms(folder, data, place_key=True)
    tables = atomstore.county_tables(found)
    assert list(tables) == ["12001"]
    t = tables["12001"]
    assert t.num_rows == found.atoms.size
    for name in atomstore.KEY_COLUMNS:
        assert name in t.column_names
    for banned in ("parcel_id", "address", "owner", "lon", "lat", "geometry", "pin"):
        assert not any(banned in c for c in t.column_names)
    assert np.allclose(t.column("parcels").to_numpy(), found.atoms.parcels)
    assert t.schema.field("transit").type == pa.uint8()


def test_parquet_and_ipc_decode_to_the_same_table(run) -> None:
    folder, data = run
    t = atomstore.county_tables(am.run_atoms(folder, data, place_key=True))["12001"]
    back_pq = pq.read_table(io.BytesIO(atomstore.parquet_bytes(t)))
    ipc = atomstore.ipc_file(t)
    back_ipc = pa.ipc.open_file(pa.BufferReader(ipc)).read_all()
    assert back_pq.equals(t) and back_ipc.equals(t)
    assert atomstore.decoded_sha(back_pq) == atomstore.decoded_sha(back_ipc)
    assert atomstore.parquet_bytes(t) == atomstore.parquet_bytes(back_pq)


def test_the_layout_follows_the_cap_per_shard() -> None:
    cap = am.CAP_BYTES
    assert atomstore.layout({"12001": 10}, 5) == (False, "one file")
    over, text = atomstore.layout({"12001": cap // 2, "12003": cap // 2}, 10)
    assert over and text == "per-county shards"
    over, text = atomstore.layout({"12001": cap + 1}, 0)
    assert over and "job lane" in text


def test_the_atoms_module_exports_each_name_once() -> None:
    names = list(am.__all__)
    assert len(names) == len(set(names))
    assert all(hasattr(am, n) for n in names)


def test_transit_bits_follow_the_v22_column_contract_per_basis() -> None:
    """V22 COLUMN CONTRACT: walk_dist_basis is "network / straight-line: no
    roads-tiger data / no transit-ntad data / no parcel point", and
    transit_stop_quarter_mi is walk_dist_m <= 402.336 on any basis (NULL only with
    no point or no data, where walk_dist_m is NULL too). So a straight-line row keeps
    its distance bits and adds TRANSIT_NO_DATA; a no-data or no-point row has only
    TRANSIT_NO_DATA. Planted distances, never real."""
    basis = [
        "network",
        "straight-line: no roads-tiger data",
        "straight-line: no transit-ntad data",
        "straight-line: no parcel point",
        None,
    ]
    walk = [300.0, 300.0, None, None, None]
    t = pa.table(
        {
            "walk_dist_basis": pa.array(basis, pa.string()),
            "walk_dist_m": pa.array(walk, pa.float64()),
            "hub_dist_m": pa.array([800.0, 805.0, None, None, None], pa.float64()),
            "hub_listed_dist_m": pa.array([None] * 5, pa.float64()),
            "tod_major_dist_m": pa.array([None] * 5, pa.float64()),
        }
    )
    near = am.TRANSIT_QUARTER_MI | am.TRANSIT_WITHIN_1MI
    want = [
        near | am.TRANSIT_HUB_HALF_MI,
        near | am.TRANSIT_NO_DATA,  # 805 m > 804.672 m: no hub bit
        am.TRANSIT_NO_DATA,
        am.TRANSIT_NO_DATA,
        am.TRANSIT_NO_DATA,
    ]
    assert am.transit_bits(t).tolist() == want
    # the quarter-mile bit is V22's own transit_stop_quarter_mi rule on every basis
    quarter = [w is not None and w <= 402.336 for w in walk]
    got = [bool(b & am.TRANSIT_QUARTER_MI) for b in am.transit_bits(t).tolist()]
    assert got == quarter
