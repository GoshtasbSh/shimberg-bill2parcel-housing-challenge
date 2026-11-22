"""Guard tests of the r_dev path speed-up (V30 perf follow-up, judged A/B 2026-11-22):
the identical-parcel merge groups parcels by a 64-bit row hash checked bit for bit
instead of sorting whole rows, so its result (kept parcels, row map, counts) and every
sum it feeds must stay byte-identical to the row-sort reference kept here, including
-0.0 against 0.0, NaN payloads and forced hash collisions. Session V30 made them; every
number is planted test data."""

from dataclasses import replace
from typing import Any

import numpy as np
import pytest
from b2p import rdev
from b2p.rdev import RDevPath, concat, sums
from test_rdev import K, _synthetic_path


def reference(p: RDevPath, row_of: Any) -> tuple[RDevPath, Any, Any] | None:
    # The merge as it was before the speed-up (bf48ae3): np.unique over whole rows.
    k, n_p = p.units.shape
    units = np.asarray(p.units)
    if units.dtype.kind == "f" and not np.array_equal(units, np.floor(units)):
        return None
    parts = [np.asarray(row_of, dtype=np.float64).reshape(k, n_p)]
    parts += [
        np.asarray(getattr(p, name), dtype=np.float64).reshape(k, n_p)
        for name in rdev._PER_OPTION
        if name != "stratum"
    ]
    parts += [p.sale_mask().astype(np.float64), p.millage[None, :].astype(np.float64)]
    keys = np.ascontiguousarray(np.concatenate(parts, axis=0).T)
    void = keys.view(np.dtype((np.void, keys.dtype.itemsize * keys.shape[1]))).ravel()
    _, first, inverse = np.unique(void, return_index=True, return_inverse=True)
    if first.size == n_p:
        return None
    order = np.argsort(first)
    keep = first[order]
    rank = np.empty_like(order)
    rank[order] = np.arange(order.size)
    mult = np.bincount(rank[inverse.reshape(-1)], minlength=keep.size).astype(
        np.float64
    )
    kw: dict[str, Any] = {name: getattr(p, name)[keep] for name in rdev._PER_PARCEL}
    kw |= {name: getattr(p, name)[:, keep] for name in rdev._PER_OPTION}
    if p.for_sale is not None:
        kw["for_sale"] = p.sale_mask()[:, keep]
    return replace(p, **kw), np.asarray(row_of)[:, keep], mult


def take(p: RDevPath, idx: Any) -> RDevPath:
    kw: dict[str, Any] = {name: getattr(p, name)[idx] for name in rdev._PER_PARCEL}
    kw |= {name: getattr(p, name)[:, idx] for name in rdev._PER_OPTION}
    if p.for_sale is not None:
        kw["for_sale"] = p.sale_mask()[:, idx]
    return replace(p, **kw)


def same(a: Any, b: Any) -> None:
    assert (a is None) == (b is None)
    if a is None:
        return
    (pa, ra, ma), (pb, rb, mb) = a, b
    assert ra.tobytes() == rb.tobytes() and ma.tobytes() == mb.tobytes()
    for name in (*rdev._PER_PARCEL, *rdev._PER_OPTION, "for_sale"):
        x, y = getattr(pa, name), getattr(pb, name)
        assert (x is None) == (y is None), name
        if x is not None:
            x, y = np.asarray(x), np.asarray(y)
            assert x.dtype == y.dtype and x.shape == y.shape, name
            assert x.tobytes() == y.tobytes(), name


def shuffled(seed: int, copies: int = 3, n: int = 300) -> RDevPath:
    base = _synthetic_path(n, 21)
    dup = concat([base] * copies)
    return take(dup, np.random.default_rng(seed).permutation(dup.parcels))


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_the_merge_equals_the_row_sort_reference(seed: int) -> None:
    p = shuffled(seed)
    same(rdev._merge_identical(p, p.stratum), reference(p, p.stratum))
    # A path with no two identical parcels is not merged, by either.
    one = _synthetic_path(200, 5)
    assert reference(one, one.stratum) is None
    assert rdev._merge_identical(one, one.stratum) is None


def test_bitwise_identity_keeps_minus_zero_apart_and_nan_payloads_together() -> None:
    base = _synthetic_path(50, 9)
    dup = concat([base, base, base])
    value = np.array(dup.value, dtype=np.float64)
    value[0, 0], value[0, 50], value[0, 100] = 0.0, -0.0, 0.0
    value[1, 1] = value[1, 51] = value[1, 101] = np.nan
    p = replace(dup, value=value)
    got = rdev._merge_identical(p, p.stratum)
    same(got, reference(p, p.stratum))
    assert got is not None and got[0].parcels == base.parcels + 1  # -0.0 kept apart


def test_hash_collisions_fall_back_to_the_exact_grouping(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    p = shuffled(7)
    want = reference(p, p.stratum)
    monkeypatch.setattr(rdev, "_HASH_MUL", np.uint64(0))  # every row hashes alike
    same(rdev._merge_identical(p, p.stratum), want)


@pytest.mark.parametrize("financed", [False, True])
def test_sums_stay_byte_identical_with_and_without_the_merge(financed: bool) -> None:
    p = shuffled(11)
    if not financed:
        p = replace(p, fin_alpha=None, fin_cap=None)
    n = 96
    rng = np.random.default_rng(13)
    u = rng.uniform(0.0, 1.0, n)
    c = np.exp(rng.normal(0.0, 0.2, (n, 3)))
    rent = np.exp(rng.normal(0.0, 0.2, n))
    on = sums(p, p.stratum, K, c, rent, u)
    off = sums(p, p.stratum, K, c, rent, u, dedupe=False)
    assert on[0].tobytes() == off[0].tobytes() and on[1].tobytes() == off[1].tobytes()
    assert on[1].sum() > 0
