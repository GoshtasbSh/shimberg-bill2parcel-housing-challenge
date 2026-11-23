# These tests check the sub-row sums of b2p.hazard.evaluate (V23, A2-10 and D-4.4
# geo-cell outputs): in the same pass as the row sums, the expected five-year units
# (summed over classes) and ADUs per sub row (a geo cell inside a county row), with
# the row outputs byte-identical with or without them. Session V23 made them; every
# number is planted, never real.
import dataclasses

import numpy as np
import pytest
from b2p import hazard, hazard_run, methods
from b2p.atoms import AtomSet
from test_hazard import NO_CAP, _draws
from test_v23_places import _found

CEILING = methods.resolve(methods.default_methods())


def _cells(found):  # the regrouped atoms and each atom's original (cell) row
    atoms, groups = hazard_run.regroup(found)
    return atoms, groups, hazard_run.cell_rows(found)


def _rel(got, want) -> float:
    got, want = np.asarray(got, float), np.asarray(want, float)
    return float(np.max(np.abs(got - want) / np.maximum(np.abs(want), 1.0)))


@pytest.mark.parametrize("run", [NO_CAP, CEILING])
def test_row_outputs_are_byte_identical_with_sub_rows(run) -> None:
    found, u = _found(), _draws(5, 64, 2)
    atoms, groups, sub = _cells(found)
    ceiling = None if run is NO_CAP else np.full(len(groups), 40.0)
    a = hazard.evaluate(atoms, u, ceiling=ceiling, methods=run)
    b = hazard.evaluate(atoms, u, ceiling=ceiling, methods=run,
                        sub=sub, n_sub=found.atoms.n_rows)  # fmt: skip
    for x, y in ((a.units, b.units), (a.uncapped, b.uncapped), (a.adu, b.adu)):
        assert x.tobytes() == y.tobytes()
    assert a.sub_units is None and b.sub_units is not None


def test_sub_sums_equal_evaluating_the_cell_rows_themselves() -> None:
    found, u = _found(), _draws(7, 64, 2)
    atoms, _, sub = _cells(found)
    got = hazard.evaluate(atoms, u, methods=NO_CAP, sub=sub, n_sub=found.atoms.n_rows)
    want = hazard.evaluate(found.atoms, u, methods=NO_CAP)
    assert got.sub_units.shape == (found.atoms.n_rows, 64)
    assert _rel(got.sub_units, want.units.sum(axis=1)) <= 1e-12
    assert _rel(got.sub_adu, want.adu) <= 1e-12


def test_sub_sums_are_uncapped_and_add_up_to_the_row_before_the_ceiling() -> None:
    found, u = _found(), _draws(9, 64, 2)
    atoms, groups, sub = _cells(found)
    ev = hazard.evaluate(atoms, u, ceiling=np.full(len(groups), 1.0), methods=CEILING,
                         sub=sub, n_sub=found.atoms.n_rows)  # fmt: skip
    back = np.zeros_like(ev.uncapped)
    row_group = np.zeros(found.atoms.n_rows, dtype=np.int64)
    row_group[sub] = atoms.row
    np.add.at(back, row_group, ev.sub_units)
    assert _rel(back, ev.uncapped) <= 1e-12


def test_sub_sums_do_not_depend_on_the_chunk_size() -> None:
    found, u = _found(), _draws(11, 64, 2)
    atoms, _, sub = _cells(found)
    kw = {"methods": NO_CAP, "sub": sub, "n_sub": found.atoms.n_rows}
    a = hazard.evaluate(atoms, u, **kw)
    b = hazard.evaluate(atoms, u, chunk_blocks=1, **kw)
    assert a.sub_units.tobytes() == b.sub_units.tobytes()
    assert a.sub_adu.tobytes() == b.sub_adu.tobytes()


def test_scattered_sub_rows_are_refused() -> None:
    found, u = _found(), _draws(5, 64, 2)
    atoms, _, sub = _cells(found)
    bad = sub.copy()
    bad[[0, -1]] = bad[[-1, 0]]  # one sub row in two separate runs
    with pytest.raises(ValueError, match="contiguous"):
        hazard.evaluate(atoms, u, methods=NO_CAP, sub=bad, n_sub=found.atoms.n_rows)


def test_sub_rows_of_the_wrong_length_are_refused() -> None:
    found, u = _found(), _draws(5, 64, 2)
    atoms, _, sub = _cells(found)
    with pytest.raises(ValueError, match="one sub row per atom"):
        hazard.evaluate(atoms, u, methods=NO_CAP, sub=sub[1:], n_sub=found.atoms.n_rows)


def test_a_cell_whose_transit_rows_are_apart_is_one_sub_row() -> None:
    # Lead walk 2026-11-23: a compiled rule set listed a cell's transit rows apart
    # (cell A, cell B, ..., cell A with transit 1), and the 2.x run failed with
    # "every sub row must be one contiguous run of atoms". Each row here gets a
    # transit-1 twin appended after all rows, holding every other atom of the row.
    found, u = _found(), _draws(5, 64, 2)
    rows = list(found.rows)
    twins = [dataclasses.replace(r, transit=1) for r in rows]
    row = np.asarray(found.atoms.row, dtype=np.int64).copy()
    row[1::2] += len(rows)
    order = np.argsort(row, kind="stable")  # atoms stay sorted by row
    atoms = hazard_run._take(found.atoms, order, row=row[order], n_rows=2 * len(rows))
    split = AtomSet(
        atoms=atoms,
        rows=rows + twins,
        lots={},
        missing={},
    )
    sim = hazard_run.simulate(split, u, {}, NO_CAP, cells=True)
    whole = hazard_run.simulate(found, u, {}, NO_CAP, cells=True)
    assert _rel(sim.cell_units, whole.cell_units) <= 1e-12
    assert _rel(sim.permits, whole.permits) <= 1e-12
    assert _rel(sim.cell_adu, whole.cell_adu) <= 1e-12
