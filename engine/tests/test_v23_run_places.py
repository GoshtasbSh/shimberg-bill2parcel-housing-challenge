# These tests check the place rollup inside a 2.x run on the clearly synthetic store
# sample (V23, A2-10): the run writes places.parquet with its sha in the manifest
# outputs, prints the exactness-gate line, keys its atoms by place, and reproduces.
# Session V23 made them; every number is planted and illustrative, never real.
import hashlib
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq
from b2p import places
from b2p.manifests import load_run_manifest
from b2p.runs import reproduce
from test_v21_run_v2 import (  # noqa: F401 (pytest fixtures)
    _class_baseline,
    _fitted_paths,
    assumptions,
    data,
    reg,
    run,
    sha,
)


def test_a_2x_run_writes_the_place_table_with_its_sha(
    run: Path,  # noqa: F811
) -> None:
    body = (run / places.PLACE_FILE).read_bytes()
    m = load_run_manifest(run / "manifest.json")
    assert m.outputs[places.PLACE_FILE] == hashlib.sha256(body).hexdigest()
    t = pq.read_table(run / places.PLACE_FILE)
    assert t.column_names == list(places.TABLE_COLUMNS)
    assert t.num_rows > 0
    assert set(t.column("county_fips").to_pylist()) == {"12001"}
    assert len(t.column("units")[0].as_py()) == m.draws


def test_the_place_table_sums_to_the_county_figure_per_draw(
    run: Path,  # noqa: F811
) -> None:
    t = pq.read_table(run / places.PLACE_FILE).to_pylist()
    log = (run / "run.log").read_text(encoding="utf-8")
    line = next(x for x in log.splitlines() if x.startswith("place rollup:"))
    gap = float(line.split("gate gap ")[1].split()[0])
    assert gap <= places.GATE_REL
    sides = {(r["scenario"], r["side"]) for r in t}
    assert ("today", "today") in sides
    for key in sides:
        rows = [r for r in t if (r["scenario"], r["side"]) == key]
        assert np.isfinite(np.array([r["units"] for r in rows])).all()


def test_a_2x_run_with_places_reproduces(
    run: Path,  # noqa: F811
    data: Path,  # noqa: F811
) -> None:
    report = reproduce(run / "manifest.json", data=data)
    assert places.PLACE_FILE in report.compared
    assert report.matches, report.mismatched


def test_a_2x_run_writes_each_county_atom_table_with_its_sha(
    run: Path,  # noqa: F811
) -> None:
    from b2p import atomstore

    m = load_run_manifest(run / "manifest.json")
    name = f"{atomstore.ATOM_DIR}/12001.parquet"
    body = (run / name).read_bytes()
    assert m.outputs[name] == hashlib.sha256(body).hexdigest()
    t = pq.read_table(run / name)
    assert t.num_rows > 0 and "parcel_id" not in t.column_names
    assert set(atomstore.KEY_COLUMNS) <= set(t.column_names)
    log = (run / "run.log").read_text(encoding="utf-8")
    line = next(x for x in log.splitlines() if x.startswith("atom store:"))
    assert "one file" in line


def test_the_v30_place_unit_of_a_2x_run_totals_to_its_county_outcome(
    run: Path,  # noqa: F811
) -> None:
    # V30 (A2-10 UI): the unit the app reads sums its places, unincorporated land and
    # new plats per draw to exactly the run's own county outcome (outcome_draws).
    from b2p.outcome_draws import read_outcome_draws

    d = read_outcome_draws(run)
    assert d is not None
    unit = places.place_unit(
        pq.read_table(run / places.PLACE_FILE), {}, "h" * 64, d.diff
    )
    assert unit["counties"]
    for c in unit["counties"]:
        assert c["matches_county"] is True, (c["scenario"], c["county"])
