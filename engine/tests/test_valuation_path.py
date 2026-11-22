"""Tests of the V14a valuation path in the atoms (ARCH-10, B4d, D-1.44, FI-31): the
key, the draws reading for-sale atoms at value multiplier 1 (brute pro forma vs atom
<= 1e-12), the pipeline writing the valuation column and the histograms consuming it.
Session V14a made them; every number is a synthetic fixture."""

import json
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
import pytest
from b2p.assumptions import load_assumptions
from b2p.draws import cap_factor, draw_frame, frame_at, percentile_value
from b2p.histograms import (
    HistogramSettings,
    Stratum,
    build,
    feasible_rule,
    from_points,
)
from b2p.pipeline import run_deterministic
from b2p.proforma import ForSale, proforma
from b2p.simulate import feasible_units, p_profit
from b2p.store import build_store
from synth_parcels import write_new_layers
from synth_store import (
    CITY_A,
    CITY_B,
    parcels,
    write_attributes,
    write_part,
    write_places,
    write_polygons,
)
from test_proforma import default_params, fields, table
from test_simulate import edges

ROOT = Path(__file__).resolve().parents[2]
DEFAULT = ROOT / "assumptions" / "fl-2026q3.yaml"
ALACHUA = "12001"


def aset() -> Any:
    return load_assumptions(DEFAULT)


def test_valuation_is_an_atom_key() -> None:
    strata = [Stratum(ALACHUA, "s1", "bill", "townhouse", "vacant")]
    args = (
        strata, np.zeros(2, np.int64), np.array([1.2, 1.2]), np.array([0.9, 0.9]),
        np.array([2.0, 2.0]), edges(),
    )  # fmt: skip
    split = from_points(*args, valuation=np.array([0, 1]))
    assert split.atom_stratum.size == 2
    assert split.atom_valuation.tolist() == [0, 1]
    same = from_points(*args, valuation=np.array([1, 1]))
    assert same.atom_stratum.size == 1
    with pytest.raises(ValueError, match="valuation"):
        from_points(*args, valuation=np.array([0, 2]))


def planted(seed: int, n: int = 3000) -> Any:
    """Atoms over two options, millage 0 / 20 / 200 mills, half valued for sale."""
    rng = np.random.default_rng(seed)
    strata = [
        Stratum(ALACHUA, "s1", "bill", o, "vacant") for o in ("duplex", "townhouse")
    ]
    st = np.sort(rng.integers(0, 2, n))
    bc = np.exp(rng.normal(0.0, 0.25, n))
    br = np.exp(rng.normal(0.0, 0.05, n)) / bc
    m = np.array([0.0, 20.0, 200.0])[rng.integers(0, 3, n)]
    v = (st == 1).astype(np.int8)
    m = np.where(v == 1, 0.0, m)
    return from_points(
        strata, st, bc, br, rng.integers(1, 6, n).astype(float), edges(),
        millage=m, valuation=v,
    )  # fmt: skip


def brute_units(h: Any, frame: Any) -> np.ndarray:
    from b2p.simulate import _atom_groups

    c = np.asarray(frame.cost_mult)
    group = _atom_groups(h, h.atom_stratum)
    rent = frame.rent_at(h.atom_millage)
    rent = np.where(h.atom_valuation[None, :] == 1, 1.0, rent)
    out = np.zeros((len(h.strata), c.shape[0]))
    for d in range(c.shape[0]):
        ok = feasible_rule(h.atom_cost, h.atom_rent, c[d, group], rent[d])
        out[:, d] = np.bincount(
            h.atom_stratum[ok], h.atom_units[ok], minlength=len(h.strata)
        )
    return out


def test_for_sale_atoms_read_value_multiplier_one_draw_by_draw() -> None:
    h = planted(4)
    frame = draw_frame(aset(), 512, 9)
    units, _ = feasible_units(h, frame.cost_mult, frame.rent_split())
    assert np.array_equal(units, brute_units(h, frame))
    plain, _ = feasible_units(h, frame.cost_mult, frame.rent_mult)
    flat = from_points(
        h.strata, h.atom_stratum, h.atom_cost, h.atom_rent, h.atom_units, edges(),
        millage=h.atom_millage,
    )  # fmt: skip
    old, _ = feasible_units(flat, frame.cost_mult, frame.rent_split())
    assert not np.array_equal(old, units)  # the valuation column changes the count
    assert np.array_equal(old[0], units[0])  # the rent-cap stratum is unchanged
    assert plain.shape == units.shape


def _caps() -> list[float]:
    by_key = {a.key: a for a in aset().assumptions}
    return [percentile_value(by_key["cap_rate"], q) for q in (0.1, 0.5, 0.9)]


def test_brute_for_sale_pro_forma_equals_the_atom_value_at_drawn_caps() -> None:
    params = default_params()
    n = 400
    rng = np.random.default_rng(8)
    parcels_t = table(
        n,
        total_millage=list(np.array([0.0, 20.0, 25.5])[rng.integers(0, 3, n)]),
        just_value=list(rng.uniform(5_000, 300_000, n)),
    )
    sale = ForSale(rng.uniform(120, 260, n), np.full(n, 1_900.0), np.full(n, 1_900.0))
    units = np.full(n, 2.0)
    hard = np.full(n, 280_000.0)

    def pf(p: Any) -> Any:
        return proforma(
            "townhouse", units, fields(n), parcels_t, p, "bill",
            hard_unit=hard, for_sale=sale,
        )  # fmt: skip

    base = pf(params)
    ok = base.computed & (base.clip_flag_cost == 0) & (base.clip_flag_rent == 0)
    rows = np.flatnonzero(ok)
    assert rows.size > 100 and (base.valuation[rows] == 1).all()
    bc = base.breakeven_cost_multiplier[rows]
    br = base.breakeven_rent_multiplier[rows]
    strata = [Stratum(ALACHUA, "s1", "bill", "townhouse", "vacant")]
    h = from_points(
        strata, np.zeros(rows.size, np.int64), bc, br, units[rows], edges(),
        valuation=np.ones(rows.size, np.int8),
    )  # fmt: skip
    for cap in _caps():
        by_key = {a.key: a for a in aset().assumptions}
        frame = frame_at(
            aset(),
            {
                "cap_rate": cap,
                "rent_premium_new_build": float(by_key["rent_premium_new_build"].value),
            },
        )
        brute = pf(params | {"cap_rate": cap})
        rel = np.abs(base.value[rows] * 1.0 - brute.value[rows]) / brute.value[rows]
        assert rel.max() <= 1e-12
        gap = brute.residual[rows] - brute.threshold[rows]
        rule = feasible_rule(bc, br, 1.0, 1.0)
        clear = np.abs(gap) > 1e-6 * (1.0 + np.abs(brute.value[rows]))
        assert np.array_equal(rule[clear], gap[clear] >= 0.0)
        got, _ = feasible_units(h, np.ones(1), frame.rent_split())
        assert got[0, 0] == float(units[rows][rule].sum())
        # The rent-cap path would move with the cap (cap_factor != 1 at 25.5 mills).
        assert cap == 0.055 or cap_factor(0.055, cap, 25.5) != 1.0


def test_p_profit_reads_for_sale_rows_at_one() -> None:
    frame = draw_frame(aset(), 64, 3)
    bc, br = np.array([1.05, 1.05]), np.array([0.99, 0.99])
    got = p_profit(
        bc, br, frame, ["townhouse", "townhouse"], np.zeros(2), [True, False]
    )
    # V21 WP2 (lead decision "For-sale stack in simulation"): with the for-sale
    # keys registered (V11e, 1.12.1) the for-sale row reads the fixed for-sale cost
    # stack at value multiplier 1.
    assert frame.cost_mult_for_sale is not None
    c = np.asarray(frame.cost_mult_for_sale)
    from b2p.options import cost_group_index

    g = cost_group_index("townhouse")
    cost = c[:, g] if c.ndim == 2 else c
    want = feasible_rule(np.full(64, 1.05), np.full(64, 0.99), cost, 1.0).mean()
    assert got[0] == pytest.approx(want)


# --- the pipeline writes the column and the histograms read it ---


def _sdf(data: Path) -> None:
    """Synthetic SDF rows: qualified sales of county 11 parcels, built a year
    before the sale (the synthetic NAL act_yr_blt is 1990), so they are recent."""
    ids = [p for co, _, p in parcels() if co == 11][:12]
    n = len(ids)
    write_part(
        data,
        "sdf-dor",
        11,
        {
            "co_no": pa.array([11] * n, pa.int16()),
            "parcel_id": pa.array(ids, pa.string()),
            "asmnt_yr": pa.array([2026] * n, pa.int64()),
            "dor_uc": pa.array(["001"] * n, pa.string()),
            "vi_cd": pa.array(["I"] * n, pa.string()),
            "sale_id_cd": pa.array([f"{i:04d}" for i in range(n)], pa.string()),
            "qual_cd": pa.array(["01"] * n, pa.string()),
            "sale_yr": pa.array([1991] * n, pa.int64()),
            "sale_mo": pa.array([6] * n, pa.int64()),
            "sale_prc": pa.array([300_000 + 1_000 * i for i in range(n)], pa.int64()),
            "multi_par_sal": pa.array([None] * n, pa.string()),
            "roll": pa.array(["final"] * n, pa.string()),
        },
    )


@pytest.fixture(scope="module")
def sold(tmp_path_factory: pytest.TempPathFactory) -> Path:
    folder = tmp_path_factory.mktemp("sales") / "data"
    write_polygons(folder)
    write_attributes(folder)
    write_places(folder, [CITY_A, CITY_B])
    write_new_layers(folder)
    _sdf(folder)
    build_store(folder)
    return folder


def test_pipeline_writes_valuation_and_sales_blocks(
    sold: Path, tmp_path: Path, class_baseline_module: Path
) -> None:
    run = run_deterministic([11], ["missing-middle-benchmark"], tmp_path, sold)
    meta = json.loads((run / "run.json").read_text("utf-8"))
    assert meta["sales"]["status"] == "sdf-dor"
    assert meta["sales"]["qualified_codes"] == ["01", "02"]
    window = meta["sales"]["ratio_window"]  # review r1: sales before the roll date
    assert window["rule"].startswith("sale_yr < ASMNT_YR")
    assert window["kept"] == window["joined"] > 0  # 1991 sales, 2026 roll
    assert window["assessment_years"] == [2026]
    assert "estimate" in meta["sales"]["for_sale_price_draw"]
    assert isinstance(meta["acquisition"]["sale_just_ratio"], list)
    assert set(meta["option_switch"]) == {"today", "missing-middle-benchmark"}
    t = pq.read_table(run / "missing-middle-benchmark" / "options.parquet")
    assert "valuation" in t.column_names and "effective_millage" in t.column_names
    town = pc.equal(pc.cast(t.column("option"), pa.string()), "townhouse")
    vals = set(pc.cast(t.filter(town).column("valuation"), pa.string()).to_pylist())
    assert vals <= {"rent_cap", "for_sale"}
    other = pc.invert(town)
    assert set(
        pc.cast(t.filter(other).column("valuation"), pa.string()).to_pylist()
    ) == {"rent_cap"}
    # The histograms consume the column: flip it and the atoms change.
    settings = HistogramSettings.from_assumptions(aset())
    h0 = build(run, ["missing-middle-benchmark"], settings, data=sold)
    for name in ("missing-middle-benchmark/options.parquet", "today.parquet"):
        path = run / name
        tab = pq.read_table(path)
        col = "valuation" if "valuation" in tab.column_names else "valuation_today"
        codes = np.ones(tab.num_rows, np.int32)
        flipped = pa.DictionaryArray.from_arrays(
            pa.array(codes), pa.array(["rent_cap", "for_sale"])
        )
        tab = tab.set_column(tab.column_names.index(col), col, flipped)
        pq.write_table(tab, path)
    h1 = build(run, ["missing-middle-benchmark"], settings, data=sold)
    assert h0.atom_stratum.size > 0
    assert (h0.atom_valuation == 0).any() and (h1.atom_valuation == 1).all()
    assert (h1.atom_millage == 0).all()
