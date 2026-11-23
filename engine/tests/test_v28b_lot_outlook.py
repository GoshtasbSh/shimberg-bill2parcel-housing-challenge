"""Tests of one lot's chance on its run's own draws (A1-7 parcel card, V28b WP3, lead
decision Q1 2026-11-22): b2p.lot evaluates the lot's own option slots per side with
the run's option rule from its manifest, uncapped by the county demand ceiling. Summed
over every lot of a synthetic run whose ceiling does not bind, the five-year units
equal the run's county total per draw. Session V28b made them; the store is the
synthetic sample and the fitted file planted, never real."""

from pathlib import Path

import numpy as np
import pyarrow.parquet as pq
import pytest
from b2p import lot
from b2p.outcome_draws import read_outcome_draws
from test_v21_run_v2 import (  # noqa: F401 (pytest fixtures)
    SCENARIOS,
    _fitted_paths,
    assumptions,
    data,
    reg,
    run,
    sha,
)

FIPS = "12001"


def lots_of(run: Path) -> list[str]:  # noqa: F811
    det = next(p for p in (run / "deterministic").iterdir() if p.is_dir())
    t = pq.read_table(det / "today.parquet", columns=["co_no", "parcel_id", "option"])
    first = t.column("option")[0].as_py()
    rows = t.filter(t.column("option").to_numpy(zero_copy_only=False) == first)
    return [str(x) for x in rows.column("parcel_id").to_pylist()]


@pytest.fixture(scope="module")
def ctx(run: Path, data: Path, reg: dict[str, Path]) -> lot.LotRun:  # noqa: F811
    mp = pytest.MonkeyPatch()
    from b2p import runs

    mp.setattr(runs, "FITTED_DIR", reg["dir"])
    mp.setattr(runs, "FITTED_PROTOCOL", (reg["protocol"], reg["sha"]))
    try:
        return lot.lot_run(run, data)
    finally:
        mp.undo()


def test_summed_lots_equal_the_county_total_per_draw(
    ctx: lot.LotRun,
    run: Path,  # noqa: F811
) -> None:
    ids = lots_of(run)
    assert len(ids) > 10
    sc = SCENARIOS[0]
    total = {("today", "today"): 0.0, (sc, "bill"): 0.0}
    for pid in ids:
        got = lot.lot_outlook(ctx, 11, pid)
        assert got is not None, pid
        for key in total:
            total[key] = total[key] + got.sides[key].units
    od = read_outcome_draws(run)
    assert od is not None
    today = od.today[("today", FIPS)]
    bill = od.today[(sc, FIPS)] + od.diff[(sc, FIPS)]
    np.testing.assert_allclose(total[("today", "today")], today, rtol=1e-9, atol=1e-9)
    np.testing.assert_allclose(total[(sc, "bill")], bill, rtol=1e-9, atol=1e-9)


def test_the_chance_and_the_summary_of_one_lot(
    ctx: lot.LotRun,
    run: Path,  # noqa: F811
) -> None:
    sides = lot.lot_outlook(ctx, 11, lots_of(run)[0])
    assert sides is not None
    for s in sides.sides.values():
        assert s.p.shape == s.units.shape == (ctx.draws,)
        assert ((s.p >= 0) & (s.p <= 1)).all()
        assert (s.units >= 0).all()
        assert s.p_band.p10 <= s.p_band.median <= s.p_band.p90
        assert s.units_band.p10 <= s.units_band.median <= s.units_band.p90
        for o in s.options:
            assert 0.0 <= o.g_positive_share <= 1.0
    assert sides.label == lot.UNCAPPED_LABEL


def test_the_option_rule_is_the_runs_own(ctx: lot.LotRun, run: Path) -> None:  # noqa: F811
    import json

    m = json.loads((run / "manifest.json").read_text(encoding="utf-8"))
    assert ctx.option_rule == m["methods"]["option_rule"]


def test_a_lot_outside_the_run_has_no_outlook(
    ctx: lot.LotRun,
    run: Path,  # noqa: F811
) -> None:
    assert lot.lot_outlook(ctx, 11, "no-such-parcel") is None
    assert lot.lot_outlook(ctx, 12, lots_of(run)[0]) is None  # county 12 not run


# A2-8 "What changed here and why" (lead decision Q3: read time, measured first).
def test_every_changed_field_has_a_clause_or_a_source_label(
    ctx: lot.LotRun,
    run: Path,  # noqa: F811
    data: Path,  # noqa: F811
) -> None:
    from b2p.atoms import RUN_OPTIONS, lot_rows

    det = ctx.dets[0]
    seen = 0
    for pid in lots_of(run)[:40]:
        got = lot.lot_changes(ctx, 11, pid, data)
        assert got is not None and [c.scenario for c in got] == list(SCENARIOS)
        (ch,) = got
        assert len(ch.fit_limits) == len(RUN_OPTIONS)
        rows = lot_rows(det, 11, pid)
        assert rows is not None
        causing = pq.read_table(
            det / SCENARIOS[0] / "options.parquet", columns=["causing_rules"]
        ).take(rows)
        det_rules = {
            r for x in causing.column(0).to_pylist() if x for r in x.split(", ") if r
        }
        rule_ids = {rc.rule_id for c in ch.changes for rc in c.rules}
        assert det_rules <= rule_ids, pid
        for c in ch.changes:
            seen += 1
            assert c.today != c.bill or c.today_kind is not None, c
            assert all(rc.clause.strip() for rc in c.rules), c
            assert c.rules or c.today_kind in ("PROXY", "NOT FOUND"), c
            assert c.direction is None  # A1-1: rules carry no direction yet
    assert seen > 0
    assert lot.lot_changes(ctx, 11, "no-such-parcel", data) is None


def test_the_priced_options_of_one_lot(
    ctx: lot.LotRun,
    run: Path,  # noqa: F811
) -> None:
    from b2p.pipeline import RUN_OPTIONS

    facts = lot.lot_facts(ctx, 11, lots_of(run)[0])
    assert facts is not None
    keys = {(f.scenario, f.side) for f in facts}
    outlook = lot.lot_outlook(ctx, 11, lots_of(run)[0])
    assert outlook is not None and keys == set(outlook.sides)
    assert {("today", "today"), (SCENARIOS[0], "bill")} <= keys
    for key in keys:
        assert [f.option for f in facts if (f.scenario, f.side) == key] == list(
            RUN_OPTIONS
        )
    priced = [f for f in facts if f.value is not None and f.cost_total is not None]
    assert priced and all(f.cost_total >= 0 for f in priced)  # type: ignore[operator]
    assert lot.lot_facts(ctx, 11, "no-such-parcel") is None


def test_the_store_facts_of_one_lot(
    ctx: lot.LotRun,
    run: Path,  # noqa: F811
    data: Path,  # noqa: F811
) -> None:
    place = lot.lot_place(ctx, 11, lots_of(run)[0], data)
    assert place is not None and place.county_fips == FIPS
    assert place.acres is None or place.acres >= 0
    assert not any("own" in f for f in place.__dataclass_fields__)
    assert lot.lot_place(ctx, 11, "no-such-parcel", data) is None


def test_a_rules_file_edited_after_the_first_card_refuses_the_next(
    ctx: lot.LotRun,
    run: Path,  # noqa: F811
    data: Path,  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The resolver cache checks the rules and baseline inputs on every hit, not only
    on a miss (lead checker 2026-11-22): a copy of the run whose rules input is a
    file in tmp serves one card, the file is edited in place, the next card refuses
    and the refused entry leaves the cache."""
    import dataclasses

    from b2p.runs import resolve_input

    monkeypatch.setattr(lot, "_RESOLVERS", {})
    inputs = []
    copied: Path | None = None
    for i in ctx.manifest.inputs:
        if i.role == "rules" and copied is None:
            copied = tmp_path / "rules.yaml"
            copied.write_bytes(resolve_input(i.path, data).read_bytes())
            i = i.model_copy(update={"path": str(copied)})
        inputs.append(i)
    assert copied is not None
    mine = dataclasses.replace(
        ctx, manifest=ctx.manifest.model_copy(update={"inputs": inputs})
    )
    pid = lots_of(run)[0]
    assert lot.lot_changes(mine, 11, pid, data) is not None
    assert lot.lot_changes(mine, 11, pid, data) is not None  # a hit, files unchanged
    copied.write_bytes(copied.read_bytes() + b"\n# edited after the first card\n")
    with pytest.raises(ValueError, match="rules or baseline changed"):
        lot.lot_changes(mine, 11, pid, data)
    assert not lot._RESOLVERS
    with pytest.raises(ValueError, match="rules or baseline changed"):
        lot.lot_changes(mine, 11, pid, data)  # a miss refuses too


def test_the_yearly_chance_is_the_five_year_chance_of_the_units_annualised(
    ctx: lot.LotRun,
    run: Path,  # noqa: F811
) -> None:
    """p = 1 - keep^(1/5) (lead checker 2026-11-22): the run's option rule gives the
    chance of no permit in five years (keep) beside the five-year units; undoing the
    annualisation, 1 - (1 - p)^5 must give back 1 - keep. The synthetic lots here
    have no valid option (keep = 1, p = 0), so the rule is wrapped to hand back a
    known keep in (0, 1) per draw and slot, and the units it gives pass through."""
    import dataclasses

    rng = np.random.default_rng(5)
    seen: list[tuple[np.ndarray, np.ndarray]] = []
    rule = ctx.methods.option_rule

    def known(*a: object) -> tuple[np.ndarray, np.ndarray]:
        by_class, keep = rule(*a)
        fake = rng.uniform(0.05, 0.999, size=np.shape(keep))
        seen.append((by_class, fake))
        return by_class, fake

    mine = dataclasses.replace(ctx, methods=ctx.methods._replace(option_rule=known))
    for pid in lots_of(run)[:10]:
        seen.clear()
        got = lot.lot_outlook(mine, 11, pid)
        assert got is not None and seen
        by_class, keep = seen[-1]
        for a, s in enumerate(got.sides.values()):
            np.testing.assert_allclose(s.p, 1.0 - keep[:, a] ** 0.2, rtol=1e-12)
            five = 1.0 - np.power(1.0 - s.p, 5)
            np.testing.assert_allclose(five, 1.0 - keep[:, a], rtol=1e-12, atol=1e-15)
            np.testing.assert_allclose(
                s.units, by_class[:, a, :].sum(axis=1), rtol=1e-9, atol=1e-12
            )
            assert s.p_band.p10 <= s.p_band.median <= s.p_band.p90


def test_a_same_size_edit_with_the_old_mtime_put_back_still_refuses(
    ctx: lot.LotRun,
    run: Path,  # noqa: F811
    data: Path,  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The stamp holds st_ctime_ns (lead checker 2026-11-22): a one-byte in-place
    edit of the same size, with os.utime putting the old mtime back, still moves the
    change time, so the next card re-hashes and refuses."""
    import dataclasses
    import os

    from b2p.runs import resolve_input

    monkeypatch.setattr(lot, "_RESOLVERS", {})
    inputs, copied = [], None
    for i in ctx.manifest.inputs:
        if i.role == "rules" and copied is None:
            copied = tmp_path / "rules.yaml"
            copied.write_bytes(resolve_input(i.path, data).read_bytes())
            i = i.model_copy(update={"path": str(copied)})
        inputs.append(i)
    assert copied is not None
    mine = dataclasses.replace(
        ctx, manifest=ctx.manifest.model_copy(update={"inputs": inputs})
    )
    pid = lots_of(run)[0]
    assert lot.lot_changes(mine, 11, pid, data) is not None
    before = copied.stat()
    body = bytearray(copied.read_bytes())
    at = body.rindex(b"#") if b"#" in body else len(body) - 2
    body[at + 1] = ord("X") if body[at + 1] != ord("X") else ord("Y")
    with copied.open("r+b") as f:  # in place: same inode, same size
        f.write(bytes(body))
    os.utime(copied, ns=(before.st_atime_ns, before.st_mtime_ns))
    after = copied.stat()
    assert (after.st_size, after.st_mtime_ns, after.st_ino) == (
        before.st_size,
        before.st_mtime_ns,
        before.st_ino,
    )
    with pytest.raises(ValueError, match="rules or baseline changed"):
        lot.lot_changes(mine, 11, pid, data)
