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
