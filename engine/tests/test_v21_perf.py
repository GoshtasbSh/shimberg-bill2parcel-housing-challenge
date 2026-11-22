# These tests check the V21 WP1 FIX speed paths (STATUS "V21 WP1 answers" (1)): the
# row-hash grouping of hazard.group_atoms gives the same atoms as the exact np.unique
# path (also after a forced hash collision), and the lexsort row keys of
# atoms.keyed_atoms equal np.unique(axis=0). Session V21 made them; numbers are random.
from typing import Any

import numpy as np
import pytest
from b2p import atoms, hazard
from test_hazard import _parcels


def _same(a: hazard.Atoms, b: hazard.Atoms) -> None:
    for name in ("row", "county", "parcels", "millage", "fin", "carry", "cap", "units",
                 "cls", "group", "for_sale", "valid"):  # fmt: skip
        x, y = np.asarray(getattr(a, name)), np.asarray(getattr(b, name))
        assert x.dtype == y.dtype and x.tobytes() == y.tobytes(), name
    assert a.n_rows == b.n_rows and a.tau == b.tau
    assert (a.adu is None) == (b.adu is None)
    if a.adu is not None and b.adu is not None:
        for x, y in zip(a.adu, b.adu, strict=True):
            assert np.asarray(x).tobytes() == np.asarray(y).tobytes()


def _with_negative_zero(a: hazard.Atoms) -> hazard.Atoms:
    import dataclasses

    fin = np.array(a.fin, copy=True)
    fin[::7, 0, 4] = -0.0  # -0.0 and 0.0 are one atom key
    return dataclasses.replace(a, fin=fin)


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_hash_grouping_equals_the_exact_unique_path(seed: int) -> None:
    a = _with_negative_zero(_parcels(seed, 3000, 4, 9, 3))
    _same(hazard.group_atoms(a), hazard._group_atoms_exact(a))


def test_grouping_merges_duplicates() -> None:
    a = _parcels(5, 2000, 3, 5, 2)
    assert hazard.group_atoms(a).size < a.size


def test_a_hash_collision_falls_back_to_the_exact_path(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    a = _parcels(4, 1500, 3, 6, 2)
    want = hazard._group_atoms_exact(a)
    calls: list[int] = []
    real = hazard._group_atoms_exact

    def exact(x: Any) -> Any:
        calls.append(1)
        return real(x)

    monkeypatch.setattr(
        hazard, "_row_hash", lambda key: np.zeros(key.shape[0], np.uint64)
    )
    monkeypatch.setattr(hazard, "_group_atoms_exact", exact)
    _same(hazard.group_atoms(a), want)
    assert calls == [1]


def test_an_empty_atom_set_groups_to_empty() -> None:
    a = _parcels(6, 40, 3, 2, 1)
    empty = hazard_take(a, np.zeros(0, np.int64))
    assert hazard.group_atoms(empty).size == 0


def hazard_take(a: hazard.Atoms, idx: Any) -> hazard.Atoms:
    from b2p.hazard_run import _take

    return _take(a, idx)


@pytest.mark.parametrize("seed", [0, 1])
def test_lexsort_row_keys_equal_np_unique_axis_0(seed: int) -> None:
    rng = np.random.default_rng(seed)
    key = rng.integers(-3, 4, (5000, 5)).astype(np.int64)
    rows, inv = atoms.distinct_rows(key)
    want_rows, want_inv = np.unique(key, axis=0, return_inverse=True)
    assert rows.tobytes() == want_rows.tobytes()
    assert inv.tobytes() == want_inv.reshape(-1).astype(inv.dtype).tobytes()
