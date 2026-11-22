"""Guard tests of the r_dev path speed-up (V30 perf follow-up, judged A/B 2026-11-22):
the identical-parcel merge groups parcels by a 64-bit row hash checked bit for bit
instead of sorting whole rows, so its result (kept parcels, row map, counts) and every
sum it feeds must stay byte-identical to the row-sort reference kept here, including
-0.0 against 0.0, NaN payloads and forced hash collisions. The checker's gaps (lead
2026-11-22) are closed too: financed_cols against a kept copy of the old financed_g,
a financed path with and without the for-sale cost stack pinned to the bytes bf48ae3
gave, and the option every _add call receives. Session V30 made them; every number is
planted test data."""

from dataclasses import replace
from typing import Any

import numpy as np
import pytest
from b2p import rdev
from b2p.draws import FinanceDraws, RentSplit
from b2p.histograms import financed_cols, financed_g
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


def old_financed_g(
    fin: Any, alpha: Any, cap: Any, tau: float,
    c: Any, r: Any, k: Any, rate: Any, ltc: Any, q: Any = 1.0, w: Any = 1.0,
    other: Any = None,
) -> Any:  # fmt: skip
    # histograms.financed_g as it was at bf48ae3, kept verbatim as the reference.
    v, h, f = fin[..., 0], fin[..., 1], fin[..., 3]
    o = fin[..., 2] if other is None else other
    ins = fin.shape[-1] > 4
    shape = np.broadcast_shapes(
        *(np.shape(x) for x in (v, o, alpha, cap, c, r, k, rate, ltc)),
        *((np.shape(q), np.shape(w)) if ins else ()),
    )
    phi = np.multiply(alpha, rate, out=np.empty(shape))
    phi += tau
    total = np.multiply(c, h, out=np.empty(shape))
    total += o
    rv = np.multiply(r, v, out=np.empty(shape))
    a = np.empty(shape)
    if ins:
        cut = np.multiply(q, fin[..., 4], out=np.empty(shape))
        if fin.shape[-1] > 5:
            cut += np.multiply(np.multiply(q, w), fin[..., 5], out=a)
        rv -= cut
    np.multiply(phi, ltc, out=a)
    a += k
    a *= total
    np.subtract(rv, a, out=a)
    a -= f
    phi *= cap
    np.subtract(1.0, phi, out=phi)
    phi *= rv
    np.multiply(k, total, out=total)
    phi -= total
    phi -= f
    return np.asarray(np.maximum(a, phi, out=a))


def awkward(rng: Any, shape: tuple[int, ...], scale: float) -> Any:
    # Mixed magnitudes, float32-rounded values, and planted NaN, -0.0, inf and -inf.
    x = scale * np.exp(rng.normal(0.0, 1.5, shape)) * rng.choice([-1.0, 1.0], shape)
    x = np.where(rng.random(shape) < 0.3, x.astype(np.float32).astype(np.float64), x)
    special = rng.choice([np.nan, -0.0, 0.0, np.inf, -np.inf], shape)
    return np.where(rng.random(shape) < 0.05, special, x)


@pytest.mark.parametrize("cols", [4, 5, 6])
@pytest.mark.parametrize("seed", [1, 2, 3])
def test_financed_cols_has_the_old_financed_g_bytes(cols: int, seed: int) -> None:
    # V30 P1: financed_g now calls financed_cols on its columns; both must give the
    # bytes of the old expression (a reordered step, such as rv - f first, differs).
    rng = np.random.default_rng(seed)
    n, m = 64, 257
    scales = (4e5, 3e5, 5e4, 1e5, 2e4, 3e4)[:cols]
    fin = np.stack([awkward(rng, (n, m), s) for s in scales], axis=-1)
    args = dict(
        alpha=awkward(rng, (m,), 0.4), cap=awkward(rng, (m,), 0.85), tau=0.0055,
        c=awkward(rng, (n, m), 1.0), r=awkward(rng, (n, 1), 1.0),
        k=awkward(rng, (n, 1), 1.15), rate=awkward(rng, (n, 1), 0.08),
        ltc=awkward(rng, (n, 1), 0.7), q=awkward(rng, (n, m), 1.0),
        w=awkward(rng, (n, 1), 1.0),
    )  # fmt: skip
    with np.errstate(all="ignore"):
        want = old_financed_g(fin, **args)
        assert financed_g(fin, **args).tobytes() == want.tobytes()
        cols_ = [fin[..., i] for i in range(cols)] + [None] * (6 - cols)
        got = financed_cols(*cols_, **args)
        assert got.tobytes() == want.tobytes()
        other = awkward(rng, (n, m), 5e4)
        want_o = old_financed_g(fin, **args, other=other)
        assert financed_g(fin, **args, other=other).tobytes() == want_o.tobytes()
        cols_[2] = other
        assert financed_cols(*cols_, **args).tobytes() == want_o.tobytes()
    assert np.isnan(want).any() and np.isfinite(want).any()


def financed_path(seed: int, sale: bool) -> tuple[RDevPath, dict[str, Any]]:
    # V30 P2 and P3: a financed, insured path (as test_insurance builds one), with
    # for-sale options and the for-sale cost stack when sale is True.
    base = shuffled(seed)
    k = base.cls.size
    rng = np.random.default_rng(seed + 100)
    i_f = rng.uniform(0.0, 3e4, base.value.shape)
    i_w = rng.uniform(0.0, 6e4, base.value.shape)
    p = replace(
        base, value=base.value - (i_f + 1.0 * i_w), ins_flood=i_f, ins_wind=i_w,
        millage=rng.choice([0.0, 14.0, 21.4], base.parcels),
        fin_alpha=np.full(k, 0.5 * 9.8 / 12), fin_cap=np.full(k, 0.85),
        fin_tau=0.0055, fin_rate0=0.08, fin_ltc0=0.7, fin_w0=1.0,
        for_sale=(rng.random(base.value.shape) < 0.4) if sale else None,
    )  # fmt: skip
    n = 64
    u = rng.uniform(0.0, 1.0, n)
    kw: dict[str, Any] = {
        "c": np.exp(rng.normal(0.0, 0.15, (n, 3))),
        "rent": RentSplit(np.exp(rng.normal(0.0, 0.15, n)),
                          0.06 * np.exp(rng.normal(0.0, 0.15, n)), 0.06),
        "u": u,
        "fd": FinanceDraws(1.15 * np.exp(rng.normal(0.0, 0.15, n)),
                           0.08 * np.exp(rng.normal(0.0, 0.15, n)),
                           np.clip(0.7 * np.exp(rng.normal(0.0, 0.15, n)), 0, 1),
                           rng.uniform(0.5, 1.5, n)),
    }  # fmt: skip
    if sale:
        kw["for_sale"] = (np.exp(rng.normal(0.0, 0.15, (n, 3))), 1.1569)
    return p, kw


def financed_sums(seed: int, sale: bool, dedupe: bool = True) -> tuple[Any, Any]:
    p, kw = financed_path(seed, sale)
    return sums(p, p.stratum, K, kw.pop("c"), kw.pop("rent"), kw.pop("u"),
                kw.pop("fd"), dedupe=dedupe, **kw)  # fmt: skip


def digest(out: tuple[Any, Any]) -> str:
    import hashlib

    return hashlib.sha256(out[0].tobytes() + out[1].tobytes()).hexdigest()


# sha256 of (units, parcels) of financed_sums at bf48ae3 (the code before the speed-up),
# computed once with that commit's engine; keyed by (seed, sale).
OLD_BYTES = {
    (5, False): "346675048f699737dfdc8cc064b2a92cfb7f453aa682c5fec955e6c402ab049d",
    (5, True): "8b387dc30af788c1c41ffd625d0f3433fcf8f46768744e7cf0066644f8fdaba7",
    (9, False): "04ba696d00e3c82d3f9865a539b15475738e254a90d917105c84de4b0d14fe93",
    (9, True): "4e52b2a3f91baa59f3c60892a3827c24a1808e3fe33e4b05f816c7fe4aacd92a",
}


@pytest.mark.parametrize("seed, sale", sorted(OLD_BYTES))
def test_a_financed_path_keeps_the_bytes_of_bf48ae3(seed: int, sale: bool) -> None:
    # V30 P2 (the financed fixed loop's _Total and financed_cols) and P3 (the
    # for-sale cost stack: cost and margin taken only where the sale mask is set).
    on = financed_sums(seed, sale)
    assert digest(on) == OLD_BYTES[(seed, sale)]
    assert digest(financed_sums(seed, sale, dedupe=False)) == digest(on)
    assert on[1].sum() > 0  # some parcels count
    p, _ = financed_path(seed, sale)
    assert p.financed and (p.for_sale is not None) == sale


def test_the_sale_stack_changes_the_sums_where_the_mask_is_set() -> None:
    # V30 P3: the stack is read through the sale mask; the same path without for-sale
    # options (an all-False mask) gives the sums of no stack at all.
    p, kw = financed_path(5, True)
    args = (p.stratum, K, kw["c"], kw["rent"], kw["u"], kw["fd"])
    with_stack = sums(p, *args, for_sale=kw["for_sale"])
    no_stack = sums(p, *args)
    assert digest(with_stack) != digest(no_stack)
    none_sold = replace(p, for_sale=np.zeros(p.value.shape, dtype=bool))
    assert digest(sums(none_sold, *args, for_sale=kw["for_sale"])) == digest(
        sums(none_sold, *args)
    )


@pytest.mark.parametrize("seed, sale", sorted(OLD_BYTES))
def test_every_option_add_receives_is_a_real_option(
    seed: int, sale: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    # V30 P4: box_status drops a parcel with no option that has units (its never is
    # True), so every option _add sums is >= 0 and comp's "& has" never removes a
    # point; this pins that, also with parcels that have no option at all.
    p, kw = financed_path(seed, sale)
    no_option = np.zeros(p.parcels, dtype=bool)
    no_option[::7] = True
    p = replace(p, allowed=np.where(no_option[None, :], False, p.allowed))
    seen: list[Any] = []
    real = rdev._add

    def spy(*a: Any, **k: Any) -> None:
        seen.append(np.asarray(a[5]).copy())
        real(*a, **k)

    monkeypatch.setattr(rdev, "_add", spy)
    out = sums(p, p.stratum, K, kw.pop("c"), kw.pop("rent"), kw.pop("u"),
               kw.pop("fd"), **kw)  # fmt: skip
    assert seen and all((o >= 0).all() for o in seen)
    assert out[1].sum() > 0
