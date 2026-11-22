"""Tests of the chunk contract (D-4.1) and the rule-pattern key (D-1.32, B7a-3).

Atoms are cut into fixed blocks of 4,096 by global index; settled atoms stay in
their block; a chunk is whole blocks; block sums are added in block order. So the
units are byte-identical at any chunk size and in any chunk order. Patterns beyond
the cap per scenario fold into "other" and county totals do not change. Every input
is synthetic, plus real Alachua atoms when B2P_SETTLE_RUN is set. Session V18 (WP3)
made this file.
"""

import os
from pathlib import Path

import numpy as np
import pytest
from b2p import hazard
from b2p.atoms import PATTERN_CAP, PATTERN_OTHER, AtomSet, RowKey, fold_patterns
from b2p.hazard import Atoms, Draws
from b2p.histograms import GeoCell
from test_hazard import pin_max_g  # noqa: F401 (the fixture)
from test_settle import NO_CAP, draws, synthetic

pytestmark = pytest.mark.usefixtures("pin_max_g")

BLOCK = hazard.ATOM_CHUNK


def many(blocks: int = 8, extra: int = 100, seed: int = 71) -> Atoms:
    """More than 7 blocks of atoms (8 x 4,096 + extra), two slots each."""
    return synthetic(atoms=blocks * BLOCK + extra, slots=2, seed=seed)


def p1_only(n: int = 8) -> Draws:
    """Draws where county 0 settles at P = 1 only and county 1 never settles."""
    u = draws(n=n, seed=72)
    alpha = np.asarray(u.alpha).copy()
    alpha[:, 0, :] = 80.0
    alpha[:, 1, :] = -1.0
    return Draws(**{**u.__dict__, "alpha": alpha})


def same(a: hazard.Evaluated, b: hazard.Evaluated) -> None:
    assert a.units.tobytes() == b.units.tobytes()
    assert a.uncapped.tobytes() == b.uncapped.tobytes()
    assert a.adu.tobytes() == b.adu.tobytes()


def test_block_size_is_the_fixed_contract() -> None:
    assert BLOCK == 4096
    # V21 WP2 (A2 gate): blocks are row-aligned, each row chunked from its own
    # first atom (block_bounds); many() has 4 rows, so 9 global blocks become 11
    a = many()
    rows = np.bincount(np.asarray(a.row))
    assert hazard.block_count(a) == int((-(-rows // BLOCK)).sum()) == 11
    one = synthetic(atoms=BLOCK)
    single = Atoms(**{**one.__dict__, "row": np.zeros(BLOCK, np.int64), "n_rows": 1})
    assert hazard.block_count(single) == 1
    two = synthetic(atoms=BLOCK + 1)
    single = Atoms(
        **{**two.__dict__, "row": np.zeros(BLOCK + 1, np.int64), "n_rows": 1}
    )
    assert hazard.block_count(single) == 2


def test_chunk_sizes_one_seven_and_whole_give_identical_bytes() -> None:
    a, u = many(), draws(n=8, seed=73)
    ceiling = np.full(a.n_rows, 1e5)
    whole = hazard.evaluate(a, u, ceiling=ceiling)
    for k in (1, 7, hazard.block_count(a)):
        same(hazard.evaluate(a, u, ceiling=ceiling, chunk_blocks=k), whole)


def test_chunks_computed_in_any_order_merge_to_the_same_bytes() -> None:
    a, u = many(), draws(n=8, seed=74)
    s = hazard.settle(a, u)
    nb = hazard.block_count(a)
    parts = []
    for lo in reversed(range(0, nb, 3)):  # chunks of 3 blocks, last chunk first
        parts += hazard.block_sums(a, u, settled=s, blocks=range(lo, min(lo + 3, nb)))
    units, adu = hazard.merge_blocks(parts, a.n_rows, u.n)
    whole = hazard.evaluate(a, u, methods=NO_CAP)
    assert units.tobytes() == whole.units.tobytes()
    assert adu.tobytes() == whole.adu.tobytes()


def test_merge_adds_in_block_order_whatever_the_arrival_order() -> None:
    # Float addition is not associative: in block order (1e16 + 1) - 1e16 = 0,
    # in the arrival order below (-1e16 + 1e16) + 1 = 1. merge_blocks must give
    # the block-order bytes for every arrival order.
    def part(b: int, x: float) -> hazard.BlockSum:
        return hazard.BlockSum(
            b,
            np.array([0]),
            np.full((1, len(hazard.CLASSES), 1), x),
            np.full((1, 1), x),
        )

    parts = [part(0, 1e16), part(1, 1.0), part(2, -1e16)]
    want = (np.float64(1e16) + 1.0) + -1e16
    assert want == 0.0
    for arrival in ([2, 0, 1], [1, 2, 0], [2, 1, 0], [0, 1, 2]):
        units, adu = hazard.merge_blocks([parts[i] for i in arrival], 1, 1)
        assert (units == want).all() and (adu == want).all(), arrival
        assert units.tobytes() == np.full_like(units, want).tobytes()


def test_merge_refuses_a_missing_or_repeated_block() -> None:
    a, u = synthetic(atoms=3 * BLOCK, slots=1, seed=75), draws(n=2, seed=76)
    parts = hazard.block_sums(a, u, blocks=range(3))
    with pytest.raises(ValueError, match="block"):
        hazard.merge_blocks(parts[:1] + parts[2:], a.n_rows, u.n)
    with pytest.raises(ValueError, match="block"):
        hazard.merge_blocks(parts + parts[:1], a.n_rows, u.n)


def test_settled_atoms_stay_in_their_block() -> None:
    # Only P = 1 settles here, and a P = 1 atom adds the same bytes settled or
    # evaluated, so with the block layout fixed by global index the settled and
    # the dense evaluate agree byte for byte (D-4.1 item 3).
    a, u = many(blocks=2, extra=7, seed=77), p1_only()
    s = hazard.settle(a, u)
    assert s.p1.any() and not s.p0.any()
    same(
        hazard.evaluate(a, u, methods=NO_CAP),
        hazard.evaluate(a, u, methods=NO_CAP, settle=False),
    )


def test_a_block_sum_does_not_depend_on_the_other_blocks() -> None:
    a, u = many(blocks=3, extra=11, seed=78), draws(n=4, seed=79)
    s = hazard.settle(a, u)
    all_parts = hazard.block_sums(a, u, settled=s)
    one = hazard.block_sums(a, u, settled=s, blocks=range(2, 3))
    assert [p.block for p in one] == [2]
    assert one[0].rows.tobytes() == all_parts[2].rows.tobytes()
    assert one[0].units.tobytes() == all_parts[2].units.tobytes()
    assert one[0].adu.tobytes() == all_parts[2].adu.tobytes()


def test_chunked_evaluate_stays_within_1e_12_of_the_dense_one() -> None:
    a, u = many(blocks=2, extra=3, seed=80), draws(n=8, seed=81)
    dense = hazard.evaluate(a, u, methods=NO_CAP, settle=False)
    for k in (1, 2, 3):
        got = hazard.evaluate(a, u, methods=NO_CAP, chunk_blocks=k)
        bound = 1e-13 * 2 + 1e-12 * np.abs(dense.units).max()  # 2 counties
        assert np.abs(got.units - dense.units).max() <= bound


def test_chunk_blocks_must_be_a_positive_whole_number() -> None:
    a, u = synthetic(atoms=10), draws(n=2)
    for bad in (0, -1):
        with pytest.raises(ValueError, match="chunk"):
            hazard.evaluate(a, u, methods=NO_CAP, chunk_blocks=bad)


@pytest.mark.skipif(
    not os.environ.get("B2P_SETTLE_RUN"),
    reason="B2P_SETTLE_RUN unset: real Alachua atoms need a local run folder",
)
def test_alachua_atoms_give_identical_bytes_at_every_chunk_size() -> None:
    from b2p.atoms import run_atoms

    a = run_atoms(Path(os.environ["B2P_SETTLE_RUN"])).atoms
    u = draws(n=8, counties=int(np.asarray(a.county).max()) + 1)
    whole = hazard.evaluate(a, u, methods=NO_CAP)
    for k in range(1, hazard.block_count(a) + 1):
        same(hazard.evaluate(a, u, methods=NO_CAP, chunk_blocks=k), whole)
    print(f"alachua atoms {a.size} blocks {hazard.block_count(a)}")


# The rule-pattern key (D-1.32): at most PATTERN_CAP rule patterns per scenario
# keep their own rows; the rest fold into "other".


def pattern_set(seed: int = 82) -> AtomSet:
    """Atoms over rows keyed by (scenario, side, county, pattern): two scenarios,
    two counties, five rule patterns plus no pattern ''."""
    rng = np.random.default_rng(seed)
    cell = GeoCell("", "", "")
    keys = [
        RowKey(sc, side, fips, cell, pat, ("11", None))
        for sc in ("adu-benchmark", "fees-benchmark")
        for side in ("bill", "today")
        for fips in ("12001", "12003")
        for pat in ("", "r1", "r1;r2", "r3", "r4", "r5")
    ]
    keys.sort(key=lambda k: (k.scenario, k.side, k.county_fips, k.pattern))
    base = synthetic(atoms=2000, slots=2, seed=seed)
    row = np.sort(rng.integers(0, len(keys), base.size))
    county = np.array([0 if keys[r].county_fips == "12001" else 1 for r in row])
    weight = {"": 1.0, "r1": 9.0, "r1;r2": 5.0, "r3": 7.0, "r4": 1.0, "r5": 2.0}
    parcels = np.array([weight[keys[r].pattern] for r in row]) * rng.integers(
        1, 4, base.size
    )
    atoms = Atoms(
        **{
            **base.__dict__,
            "row": row,
            "n_rows": len(keys),
            "county": county,
            "parcels": parcels.astype(np.float64),
        }
    )
    return AtomSet(atoms, keys, {}, {})


def totals(found: AtomSet, units: np.ndarray) -> dict[tuple[str, str, str], np.ndarray]:
    out: dict[tuple[str, str, str], np.ndarray] = {}
    for k, r in zip(found.rows, units, strict=True):
        key = (k.scenario, k.side, k.county_fips)
        out[key] = out.get(key, 0.0) + r
    return out


def test_patterns_beyond_the_cap_fold_into_other_and_totals_do_not_change() -> None:
    assert PATTERN_CAP == 2 and PATTERN_OTHER == "other"
    found = pattern_set()
    folded = fold_patterns(found)
    for sc in ("adu-benchmark", "fees-benchmark"):
        pats = {k.pattern for k in folded.rows if k.scenario == sc}
        named = pats - {"", PATTERN_OTHER}
        assert len(named) <= PATTERN_CAP and PATTERN_OTHER in pats
        assert named == {"r1", "r3"}  # the two with the most lots in the scenario
    assert len(set(folded.rows)) == len(folded.rows)  # one row per key
    assert folded.atoms.n_rows == len(folded.rows)
    assert (
        np.asarray(folded.atoms.parcels).sum() == np.asarray(found.atoms.parcels).sum()
    )
    u = draws(n=4, seed=83, alpha=-2.0)
    before = hazard.evaluate(found.atoms, u, methods=NO_CAP)
    after = hazard.evaluate(folded.atoms, u, methods=NO_CAP)
    t0, t1 = (
        totals(found, before.units.sum(axis=1)),
        totals(folded, after.units.sum(axis=1)),
    )
    assert t0.keys() == t1.keys()
    for key in t0:
        assert np.abs(t1[key] - t0[key]).max() <= 1e-12 * (1.0 + np.abs(t0[key]).max())
    # each kept pattern's row is unchanged; "other" is the sum of the folded rows
    old = {k: i for i, k in enumerate(found.rows)}
    for i, k in enumerate(folded.rows):
        if k.pattern != PATTERN_OTHER:
            want = before.units[old[k]]
        else:
            want = sum(
                before.units[j]
                for kk, j in old.items()
                if (kk.scenario, kk.side, kk.county_fips, kk.fee_area, kk.cell)
                == (k.scenario, k.side, k.county_fips, k.fee_area, k.cell)
                and kk.pattern in {"r1;r2", "r4", "r5"}
            )
        assert np.abs(after.units[i] - want).max() <= 1e-12 * (1.0 + np.abs(want).max())


def test_fold_is_the_identity_within_the_cap_and_refuses_a_pattern_named_other() -> (
    None
):
    found = pattern_set()
    assert fold_patterns(found, cap=5) is found
    bad = AtomSet(
        found.atoms,
        [
            RowKey(
                k.scenario,
                k.side,
                k.county_fips,
                k.cell,
                PATTERN_OTHER if k.pattern == "r5" else k.pattern,
                k.fee_area,
            )
            for k in found.rows
        ],  # fmt: skip
        {},
        {},
    )
    with pytest.raises(ValueError, match="other"):
        fold_patterns(bad)


def test_a_block_with_few_settled_atoms_is_evaluated_whole() -> None:
    # Fewer than SETTLE_BLOCK_SHARE of the block settles (P = 0 here): the block is
    # evaluated whole, so its bytes are the dense ones even for the P = 0 atoms;
    # a block above the share drops their tiny P = 0 values. The P = 0 atoms have
    # their own row (county 1), so the drop shows in that row's bytes.
    assert hazard.SETTLE_BLOCK_SHARE == 0.05
    a = synthetic(atoms=BLOCK, slots=2, seed=84)
    one = np.zeros((a.size, 2), bool)
    one[:, 0] = True  # one valid option: the same-option rule always holds
    a = Atoms(**{**a.__dict__, "valid": one})
    u = draws(n=4, seed=85)
    alpha = np.asarray(u.alpha).copy()
    alpha[:, 0, :] = -1.0
    alpha[:, 1, :] = -400.0
    u = Draws(**{**u.__dict__, "alpha": alpha})

    def split(cut: int) -> Atoms:
        # V21 WP2: one row, so both counties share the one block (blocks are
        # row-aligned since V21); the drop shows in the row's total
        county = (np.arange(a.size) >= cut).astype(np.int64)
        row = np.zeros(a.size, dtype=np.int64)
        return Atoms(**{**a.__dict__, "county": county, "row": row, "n_rows": 1})

    few = split(BLOCK - BLOCK // 50)  # 2% in county 1
    s = hazard.settle(few, u)
    assert 0 < s.p0.sum() < hazard.SETTLE_BLOCK_SHARE * BLOCK
    same(
        hazard.evaluate(few, u, methods=NO_CAP),
        hazard.evaluate(few, u, methods=NO_CAP, settle=False),
    )
    half = split(BLOCK // 2)
    s = hazard.settle(half, u)
    assert s.p0.sum() >= hazard.SETTLE_BLOCK_SHARE * BLOCK
    fast = hazard.evaluate(half, u, methods=NO_CAP)
    dense = hazard.evaluate(half, u, methods=NO_CAP, settle=False)
    # the dropped P = 0 values (z near -400) are below the float resolution of the
    # row total, so only the bound is visible here
    assert np.abs(fast.units - dense.units).max() <= 1e-13
