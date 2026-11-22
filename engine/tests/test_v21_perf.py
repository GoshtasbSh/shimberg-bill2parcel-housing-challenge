# These tests check the V21 WP1 FIX speed path (STATUS "V21 WP1 answers" (1)): the
# lexsort row keys of atoms.keyed_atoms equal np.unique(axis=0), rows and indices.
# Session V21 made them; the numbers are random.
import numpy as np
import pytest
from b2p import atoms


@pytest.mark.parametrize("seed", [0, 1])
def test_lexsort_row_keys_equal_np_unique_axis_0(seed: int) -> None:
    rng = np.random.default_rng(seed)
    key = rng.integers(-3, 4, (5000, 5)).astype(np.int64)
    rows, inv = atoms.distinct_rows(key)
    want_rows, want_inv = np.unique(key, axis=0, return_inverse=True)
    assert rows.tobytes() == want_rows.tobytes()
    assert inv.tobytes() == want_inv.reshape(-1).astype(inv.dtype).tobytes()


def test_one_lot_gives_one_row() -> None:
    rows, inv = atoms.distinct_rows(np.array([[3, -1, 2]], dtype=np.int64))
    assert rows.tolist() == [[3, -1, 2]] and inv.tolist() == [0]


# --- round 2: grouping by lexsort, vectorized pattern codes and longest rule text ---

from b2p import hazard  # noqa: E402
from b2p.hazard import NFIN  # noqa: E402
from test_hazard import _parcels  # noqa: E402


def _reference_group(atoms_in: hazard.Atoms) -> tuple[np.ndarray, np.ndarray]:
    """The pre-V21 grouping: np.unique over the void view of the key rows."""
    a = atoms_in.size
    ok = np.asarray(atoms_in.valid, dtype=bool)

    def slot(x: np.ndarray) -> np.ndarray:
        return np.where(ok, np.asarray(x, dtype=np.float64), 0.0)

    fin = np.where(ok[:, :, None], np.asarray(atoms_in.fin, np.float64), 0.0)
    cols = [
        np.asarray(atoms_in.row, np.float64)[:, None],
        np.asarray(atoms_in.county, np.float64)[:, None],
        np.asarray(atoms_in.millage, np.float64)[:, None],
        fin.reshape(a, fin.shape[1] * NFIN), slot(atoms_in.carry),
        slot(atoms_in.cap), slot(atoms_in.units), slot(atoms_in.cls),
        slot(atoms_in.group), slot(atoms_in.for_sale), ok.astype(np.float64),
    ]  # fmt: skip
    d = atoms_in.adu
    assert d is not None
    v = np.asarray(d.valid, dtype=bool)
    cols += [
        np.where(v[:, None], np.asarray(d.fin, np.float64), 0.0),
        np.where(v, np.asarray(d.carry, np.float64), 0.0)[:, None],
        np.where(v, np.asarray(d.cap, np.float64), 0.0)[:, None],
        v.astype(np.float64)[:, None],
    ]
    key = np.ascontiguousarray(np.concatenate(cols, axis=1) + 0.0)
    void = key.view(np.dtype((np.void, key.dtype.itemsize * key.shape[1]))).ravel()
    _, index, inverse = np.unique(void, return_index=True, return_inverse=True)
    order = np.argsort(index, kind="stable")
    keep = index[order]
    rank = np.empty_like(order)
    rank[order] = np.arange(order.size)
    return keep, rank[inverse.reshape(-1)]


@pytest.mark.parametrize("seed", [1, 2, 3, 4])
def test_lexsort_grouping_keeps_the_reference_atoms_and_order(seed: int) -> None:
    import dataclasses

    a = _parcels(seed, 4000, 4, 9, 3)
    fin = np.array(a.fin, copy=True)
    fin[::5, 0, 4] = -0.0  # -0.0 and 0.0 are one key
    a = dataclasses.replace(a, fin=fin)
    keep, rank = _reference_group(a)
    got = hazard.group_atoms(a)
    want_parcels = np.bincount(rank, weights=a.parcels, minlength=keep.size)
    assert got.size == keep.size
    assert np.asarray(got.parcels).tobytes() == want_parcels.tobytes()
    for name in ("row", "county", "millage", "fin", "units", "valid"):
        assert (
            np.asarray(getattr(got, name)).tobytes()
            == np.asarray(getattr(a, name))[keep].tobytes()
        ), name


def test_pattern_codes_follow_first_appearance_across_sides() -> None:
    patterns: dict[str, int] = {"": 0}
    first = np.array(["b", "", "a", "b", "c"], dtype=object)
    second = np.array(["c", "d", "", "a"], dtype=object)
    want: dict[str, int] = {"": 0}
    want_codes = [
        [want.setdefault(t, len(want)) for t in side] for side in (first, second)
    ]
    got = [atoms.pattern_codes(side, patterns).tolist() for side in (first, second)]
    assert got == want_codes and patterns == want


def test_longest_rule_text_takes_the_first_longest_slot() -> None:
    rules = np.array(
        [["r1", "", "r22", "x"], ["r333", "", "r44", "y"], ["r5", "z", "r66", "w"]],
        dtype=object,
    )
    want = [max(rules[:, i], key=len) for i in range(rules.shape[1])]
    assert atoms.longest_text(rules).tolist() == want


# --- round 2: evaluate's draw tiles on threads, bit-identical -----------------------

from test_hazard import _draws  # noqa: E402


@pytest.mark.parametrize("seed", [7, 8])
def test_threaded_tiles_give_bit_identical_units(
    seed: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    from b2p import methods

    a = _parcels(seed, 9000, 4, 6, 2)  # more than one block of 4,096 atoms
    u = _draws(seed, 80, 2)  # 5 tiles of 16 draws
    run = methods.resolve(methods.default_methods())
    limit = np.full(a.n_rows, 50.0)
    out = {}
    for threads in (1, 4):
        monkeypatch.setattr(hazard, "EVAL_THREADS", threads)
        ev = hazard.evaluate(a, u, ceiling=limit, methods=run)
        out[threads] = ev
    for name in ("units", "uncapped", "adu"):
        x, y = getattr(out[1], name), getattr(out[4], name)
        assert x.tobytes() == y.tobytes(), name


# --- WP2 (checker on WP1 FIX): non-unit parcels on the regrouping path ------------


@pytest.mark.parametrize("seed", [11, 12])
def test_grouping_sums_non_unit_parcels_into_the_right_atom(seed: int) -> None:
    """Every fixture had parcels 1, so a wrong group index (unsorted cumsum) gave the
    same counts; random parcels catch it (fold_patterns regroups through here)."""
    import dataclasses

    a = _parcels(seed, 3000, 3, 6, 2)
    rng = np.random.default_rng(seed)
    a = dataclasses.replace(a, parcels=rng.integers(1, 50, a.size).astype(np.float64))
    keep, rank = _reference_group(a)
    got = hazard.group_atoms(a)
    want = np.bincount(rank, weights=a.parcels, minlength=keep.size)
    assert got.size == keep.size < a.size
    assert np.asarray(got.parcels).tobytes() == want.tobytes()
