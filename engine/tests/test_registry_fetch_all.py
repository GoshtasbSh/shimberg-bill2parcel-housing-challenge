# These tests check b2p data fetch --all running several layers at once, each in its
# own process: states come back in index order, one failing or crashing layer does not
# stop the others, and no module state is shared between fetches. Session 03 made them
# in the performance pass; every layer is a synthetic fetch.py in tmp_path.
import os
from pathlib import Path

import pyarrow.parquet as pq
import pytest
from b2p.registry import MANUAL, fetch_all
from synth import add_layer_folder, layer_manifest, layer_path

SCRIPT = """
import datetime as dt
import os
import time
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
from b2p.download import ManualStepsNeeded, snapshot_of

SIGNALS = Path({signals!r})


def wait_for(name):
    end = time.monotonic() + 30
    while not (SIGNALS / name).exists():
        if time.monotonic() > end:
            raise ValueError(f"{{name}} never appeared: the fetches did not overlap")
        time.sleep(0.01)


def fetch(out_dir, counties=None):
    note = ""
{body}
    row = {{"layer": [{layer!r}], "pid": [os.getpid()], "note": [note]}}
    pq.write_table(pa.table(row), out_dir / "{layer}.parquet")
    return snapshot_of(out_dir, dt.date(2026, 1, 2))
"""


@pytest.fixture
def signals(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("B2P_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("B2P_LAYERS_DIR", str(tmp_path / "layers"))
    folder = tmp_path / "signals"
    folder.mkdir()
    return folder


def add(layers: Path, signals: Path, layer: str, *body: str) -> None:
    """Add a synthetic layer whose fetch runs the body lines, then writes one row."""
    add_layer_folder(layers, layer_manifest(layer))
    lines = "\n".join("    " + line for line in body)
    text = SCRIPT.format(signals=str(signals), layer=layer, body=lines)
    (layers / layer / "fetch.py").write_text(text, encoding="utf-8")


def row(data: Path, layer: str) -> dict[str, object]:
    return pq.read_table(layer_path(data, layer) / f"{layer}.parquet").to_pylist()[0]


def test_fetch_all_returns_index_order_when_the_first_layer_finishes_last(
    tmp_path: Path, signals: Path
) -> None:
    layers = tmp_path / "layers"
    add(layers, signals, "syn-first", "wait_for('syn-last')")
    add(layers, signals, "syn-middle")
    add(layers, signals, "syn-last", "(SIGNALS / 'syn-last').touch()")
    states = fetch_all(layers=layers, workers=3)
    assert [s.id for s in states] == ["syn-first", "syn-middle", "syn-last"]
    assert [s.problem for s in states] == [None, None, None]
    assert {s.status for s in states} == {"connected"}


def test_one_failing_or_crashing_layer_does_not_stop_the_others(
    tmp_path: Path, signals: Path
) -> None:
    layers, data = tmp_path / "layers", tmp_path / "data"
    add(layers, signals, "syn-ok-a")
    add(layers, signals, "syn-raises", "raise ValueError('the server said no')")
    add(layers, signals, "syn-crashes", "os._exit(3)")
    add(layers, signals, "syn-manual", "raise ManualStepsNeeded('download it by hand')")
    add(layers, signals, "syn-ok-b")
    kept = layer_path(data, "syn-raises") / "syn-raises.parquet"
    kept.parent.mkdir(parents=True)
    kept.write_bytes(b"the old data")
    states = {s.id: s for s in fetch_all(layers=layers, workers=4)}
    assert [states[i].problem for i in ("syn-ok-a", "syn-ok-b")] == [None, None]
    assert row(data, "syn-ok-a")["layer"] == "syn-ok-a"
    assert row(data, "syn-ok-b")["layer"] == "syn-ok-b"
    assert states["syn-raises"].problem == "fetch failed: the server said no"
    assert states["syn-crashes"].problem == (
        "fetch failed: the fetch process ended with exit code 3"
    )
    assert states["syn-manual"].problem == MANUAL + "download it by hand"
    assert kept.read_bytes() == b"the old data"
    assert not layer_path(data, "syn-crashes").exists()
    assert [s.status for s in states.values() if s.problem] == ["stale"] * 3


def test_a_module_global_one_fetch_swaps_is_not_seen_by_a_fetch_running_beside_it(
    tmp_path: Path, signals: Path
) -> None:
    """The PDF readers swap pypdf's decoder while they read; beside them a fetch must
    still see pypdf's own decoder, so neither guard nor budget is shared."""
    layers, data = tmp_path / "layers", tmp_path / "data"
    swap = [
        "import pypdf.filters",
        "pypdf.filters.decode_stream_data = None",
        "(SIGNALS / 'swapped').touch()",
        "wait_for('looked')",
    ]
    look = [
        "import pypdf.filters",
        "wait_for('swapped')",
        "note = repr(pypdf.filters.decode_stream_data is not None)",
        "(SIGNALS / 'looked').touch()",
    ]
    add(layers, signals, "syn-swaps", *swap)
    add(layers, signals, "syn-looks", *look)
    states = fetch_all(layers=layers, workers=2)
    assert [s.problem for s in states] == [None, None]
    assert row(data, "syn-looks")["note"] == "True"


def test_each_layer_runs_in_its_own_process_and_workers_one_runs_them_here(
    tmp_path: Path, signals: Path
) -> None:
    layers, data = tmp_path / "layers", tmp_path / "data"
    add(layers, signals, "syn-a")
    add(layers, signals, "syn-b")
    fetch_all(layers=layers, workers=2)
    pids = {row(data, i)["pid"] for i in ("syn-a", "syn-b")}
    assert len(pids) == 2 and os.getpid() not in pids
    fetch_all(layers=layers, workers=1)
    assert {row(data, i)["pid"] for i in ("syn-a", "syn-b")} == {os.getpid()}


def test_fetch_all_skips_proposed_layers_and_layers_without_a_fetch_script(
    tmp_path: Path, signals: Path
) -> None:
    layers = tmp_path / "layers"
    add(layers, signals, "syn-real")
    add_layer_folder(layers, layer_manifest("syn-no-script"))
    add_layer_folder(
        layers, layer_manifest("syn-proposed", status="proposed", fetch_command=None)
    )
    script = (layers / "syn-real" / "fetch.py").read_text(encoding="utf-8")
    (layers / "syn-proposed" / "fetch.py").write_text(script, encoding="utf-8")
    assert [s.id for s in fetch_all(layers=layers, workers=3)] == ["syn-real"]


# Session F7 for V34 (G1, lead decision 2026-11-22): make fetch-sample must never pull
# a file over 100 MB (the Alachua-only rule: ask before any single download over
# 100 MB). A layer whose manifest lists a larger download is skipped and named with its
# listed size, its extent and the exact command to fetch it on purpose. Nothing is
# downloaded: the layers are synthetic and the big one's fetch.py would raise.
BIG = {
    "listed_bytes": 872_655_425,
    "extent": "statewide",
    "listed": "synthetic listing for a test",
}
BIG_CMD = "b2p data fetch syn-big --counties 11"


def test_a_sample_fetch_skips_a_layer_listed_over_the_cap_and_names_it(
    tmp_path: Path, signals: Path
) -> None:
    from b2p.registry import SAMPLE_MAX_BYTES, SKIPPED

    layers = tmp_path / "layers"
    add(layers, signals, "syn-small")
    add_layer_folder(
        layers,
        layer_manifest("syn-big", download=BIG, fetch_command=BIG_CMD),
    )
    (layers / "syn-big" / "fetch.py").write_text(
        "def fetch(out_dir, counties=None):\n    raise AssertionError('downloaded')\n",
        encoding="utf-8",
    )
    states = fetch_all(layers=layers, workers=1, max_bytes=SAMPLE_MAX_BYTES)
    got = {s.id: s for s in states}
    assert SAMPLE_MAX_BYTES == 100_000_000
    assert got["syn-small"].problem is None
    big = got["syn-big"].problem
    assert big is not None and big.startswith(SKIPPED)
    for said in ("872,655,425 bytes", "statewide", BIG_CMD):
        assert said in big


def test_a_full_fetch_and_a_layer_under_the_cap_are_not_skipped(
    tmp_path: Path, signals: Path
) -> None:
    layers = tmp_path / "layers"
    add(layers, signals, "syn-listed")
    m = layers / "syn-listed" / "manifest.yaml"
    m.write_text(
        m.read_text(encoding="utf-8")
        + "download:\n  listed_bytes: 8621291\n  extent: county\n  listed: synthetic\n",
        encoding="utf-8",
    )
    for cap in (None, 100_000_000):
        (s,) = fetch_all(layers=layers, workers=1, max_bytes=cap)
        assert s.problem is None


def test_the_repo_sample_fetch_skips_the_statewide_prior_nal_zip() -> None:
    # G1: the real nal-prior-dor layer lists the statewide 2023F zip (872,655,425
    # bytes, layers/nal-prior-dor/fetch.py LISTED_BYTES), and make fetch-sample asks
    # for the capped sample fetch; no other repo layer lists a download over the cap.
    from b2p.registry import SAMPLE_MAX_BYTES, scan

    root = Path(__file__).resolve().parents[2]
    over = {
        s.id: s.manifest.download.listed_bytes
        for s in scan(root / "layers")
        if s.manifest is not None
        and s.manifest.download is not None
        and s.manifest.download.listed_bytes > SAMPLE_MAX_BYTES
    }
    assert over == {"nal-prior-dor": 872_655_425}
    makefile = (root / "Makefile").read_text(encoding="utf-8")
    assert "\tuv run b2p data fetch --all --counties 11 --sample\n" in makefile


def test_b2p_data_fetch_sample_names_the_skipped_layer_and_exits_0(
    tmp_path: Path, signals: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # G1: a skip is reported on stderr with its command and is not a failure.
    from b2p.cli import main

    layers = tmp_path / "layers"
    add_layer_folder(
        layers,
        layer_manifest("syn-big", download=BIG, fetch_command=BIG_CMD),
    )
    (layers / "syn-big" / "fetch.py").write_text(
        "def fetch(out_dir, counties=None):\n    raise AssertionError('downloaded')\n",
        encoding="utf-8",
    )
    assert main(["data", "fetch", "--all", "--counties", "11", "--sample"]) == 0
    err = capsys.readouterr().err
    assert "syn-big: skipped by the sample fetch" in err
    assert "fetch it on purpose with: b2p data fetch syn-big --counties 11" in err


def test_a_layer_listed_at_exactly_the_cap_is_fetched(
    tmp_path: Path, signals: Path
) -> None:
    # Checker LOW (2026-11-22): the cap skips only a download OVER 100 MB; one listed
    # at exactly 100,000,000 bytes is fetched (pins > against >=).
    from b2p.registry import SAMPLE_MAX_BYTES

    layers = tmp_path / "layers"
    add(layers, signals, "syn-edge")
    m = layers / "syn-edge" / "manifest.yaml"
    m.write_text(
        m.read_text(encoding="utf-8")
        + "download:\n  listed_bytes: 100000000\n"
        + "  extent: county\n  listed: synthetic\n",
        encoding="utf-8",
    )
    (s,) = fetch_all(layers=layers, workers=1, max_bytes=SAMPLE_MAX_BYTES)
    assert s.problem is None


def test_counties_census_declares_its_national_zip_under_the_cap() -> None:
    # Checker LOW: the national TIGER county zip is listed at 83,989,800 bytes
    # (layers/counties-census/manifest.yaml known_limits), so the sample keeps it.
    from b2p.registry import SAMPLE_MAX_BYTES, scan

    root = Path(__file__).resolve().parents[2]
    (cc,) = [s for s in scan(root / "layers") if s.id == "counties-census"]
    assert cc.manifest is not None and cc.manifest.download is not None
    d = cc.manifest.download
    assert (d.listed_bytes, d.extent) == (83_989_800, "national")
    assert d.listed_bytes <= SAMPLE_MAX_BYTES
