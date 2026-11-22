# These tests check the force path of datalock.commit_fetch: when a re-fetch must make
# a new generation, only the layer's own rows are forced into data.lock, while its
# unchanged vintage rows (extra_rows) keep the usual dedupe. Session V15 made them
# (lead follow-up, STATUS "V11b follow-ups answered" item 2); every row is synthetic.
import datetime as dt
import hashlib
import shutil
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from b2p.datalock import (
    LockRow,
    _make_gen,
    _swap_current,
    commit_fetch,
    lock_path,
    read_lock,
    verify_lock,
)
from b2p.manifests import LayerManifest, classify_licence
from synth import layer_manifest

LAYER = "syn-vin"
LICENCE = "public domain"


@pytest.fixture
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "data"
    root.mkdir()
    monkeypatch.setenv("B2P_DATA_DIR", str(root))
    return root


def scratch(tmp_path: Path, name: str) -> Path:
    folder = tmp_path / name
    part = folder / "co_no=11" / "part.parquet"
    part.parent.mkdir(parents=True)
    rows = {"parcel_id": ["11-0", "11-1"], "co_no": [11, 11], "value": [1, 1]}
    pq.write_table(pa.table(rows), part)
    return folder


def extra(when: dt.datetime) -> LockRow:
    return LockRow(
        source=f"{LAYER}-2019",
        county_fips="12001",
        url="https://example.org/synthetic/2019.zip",
        last_edit_date=dt.date(2019, 4, 4),
        rows=2,
        distinct_ids=2,
        sha256="b" * 64,
        licence_text=LICENCE,
        licence_class=classify_licence(LICENCE),
        fetched_at=when,
    )


def lock_sha() -> str:
    return hashlib.sha256(lock_path().read_bytes()).hexdigest()


def test_unchanged_extras_gen_lacking_the_layer_appends_exactly_one_row(
    tmp_path: Path, data: Path
) -> None:
    manifest = LayerManifest.model_validate(layer_manifest(LAYER))
    first = dt.datetime(2026, 11, 1, tzinfo=dt.UTC)
    when = dt.date(2026, 10, 1)
    commit_fetch(
        LAYER, scratch(tmp_path, "a"), None, manifest, when, data, [extra(first)]
    )
    before = len(read_lock(lock_path()).entries)
    assert before == 2  # the layer row and its one vintage row
    # The generation of the current lock maps no object for the layer (the state the
    # force path exists for), so the re-fetch must record a new generation.
    sha = lock_sha()
    shutil.rmtree(data / "gen" / sha)
    _make_gen(data, sha, {})
    _swap_current(data, sha)
    later = dt.datetime(2026, 11, 2, tzinfo=dt.UTC)
    commit_fetch(
        LAYER, scratch(tmp_path, "b"), None, manifest, when, data, [extra(later)]
    )
    rows = read_lock(lock_path()).entries
    assert len(rows) == before + 1
    assert rows[-1].source == LAYER
    assert [r.source for r in rows].count(f"{LAYER}-2019") == 1
    assert verify_lock(data=data) == []
