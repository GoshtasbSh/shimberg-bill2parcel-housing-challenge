"""Tests of the published run payload (V27 WP1c, ARCH-19, AMENDMENT-A2 A2-M2) and the
make publish target (WP1b, lead Q2 binding note): a real simulation run on the clearly
synthetic sample store goes out as runs/<run_id>/run.json, whose Figures are byte for
byte the job's own Figures (answers_from_run of the run folder). Session V27 made them;
every number is synthetic (illustrative) and the k here is a fixture value only."""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

import pytest
from b2p import publish
from b2p.figure import answers_from_run
from b2p.grid_export import ExportRefused, dumps
from b2p.io import spawn
from b2p.publish import RUN_FILE, RUNS_DIR, SOURCE_FILE, publish_site
from b2p.runs import run_simulation
from synth_store import build_sample, write_illustrative_assumptions

ROOT = Path(__file__).resolve().parents[2]
FIXTURE_K = 5  # fixture value only; the real k is NOT FOUND until counsel
PID = "a-bill"


def _config(tmp: Path, k: int | None) -> Path:
    path = tmp / "publish.yaml"
    path.write_text("k: null\n" if k is None else f"k: {k}\n", encoding="utf-8")
    return path


@pytest.fixture(scope="module")
def job(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """One real run job folder: the synthetic sample store, Alachua, 16 draws."""
    base = tmp_path_factory.mktemp("publish-run")
    data = build_sample(base / "data")
    a = write_illustrative_assumptions(data / "illustrative.yaml")
    return run_simulation(
        [11],
        ["adu-benchmark"],
        base / "runs",
        draws=16,
        seed=7,
        metric="permits_authorized",
        data=data,
        assumptions=a,
    )


def _workspace(tmp: Path, job: Path) -> Path:
    """A workspace whose one project publishes a copy of the job's run folder."""
    ws = tmp / "workspace"
    folder = ws / "projects" / PID
    shutil.copytree(job, folder / "runs" / job.name)
    project = {
        "id": PID,
        "title": "Synthetic sample bill",
        "label": "synthetic sample (illustrative)",
        "published_run_id": job.name,
        "archived_run_ids": [],
    }
    (folder / "project.json").write_text(json.dumps(project), encoding="utf-8")
    return ws


def test_published_figures_are_the_job_figures_byte_for_byte(
    tmp_path: Path, job: Path
) -> None:
    # V27 checker gate "grid point == job Figure byte-equal": the static site serves
    # the Figures the job computed, never a re-derived copy.
    ws = _workspace(tmp_path, job)
    out = tmp_path / "site"
    publish_site(ws, out, _config(tmp_path, FIXTURE_K), allow_synthetic=True)
    payload = json.loads((out / RUNS_DIR / job.name / RUN_FILE).read_bytes())
    want = answers_from_run(job)
    assert want.figures, "the sample run has Figures"
    got = [dumps(f) for f in payload["figures"]]
    assert got == [dumps(f.model_dump(mode="json")) for f in want.figures]
    assert payload["run_hash"] == want.run_hash == job.name
    assert payload["methods_ref"] == want.methods_ref
    assert payload["methods"] == {want.methods_ref: want.methods}
    assert payload["variants_run"] == [] and payload["method_deltas"] == []
    source = json.loads((out / RUNS_DIR / job.name / SOURCE_FILE).read_bytes())
    assert source == {"project_id": PID, "data_kind": "synthetic"}  # V23


def test_the_payload_is_deterministic(tmp_path: Path, job: Path) -> None:
    ws = _workspace(tmp_path, job)
    a = publish.run_payload(PID, ws / "projects" / PID / "runs" / job.name, FIXTURE_K)
    b = publish.run_payload(PID, ws / "projects" / PID / "runs" / job.name, FIXTURE_K)
    assert a == b
    assert set(a) == {SOURCE_FILE, RUN_FILE, publish.RULES_FILE}  # V27 item c


def test_a_run_over_the_size_cap_is_refused_and_nothing_written(
    tmp_path: Path, job: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ws = _workspace(tmp_path, job)
    monkeypatch.setattr(publish, "RUN_BYTES_MAX", 100)
    out = tmp_path / "site"
    with pytest.raises(ExportRefused, match="25 MB|bytes"):
        publish_site(ws, out, _config(tmp_path, FIXTURE_K), allow_synthetic=True)
    assert not out.exists()
    assert not list(tmp_path.glob(".site.tmp-*"))


def test_the_size_cap_is_per_county_on_the_statewide_server(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 2026-12-19: one statewide run holds every county, so its cap is 25 MB a county.
    monkeypatch.delenv("B2P_STATEWIDE", raising=False)
    assert publish.run_bytes_max() == 25 * 1024 * 1024
    monkeypatch.setenv("B2P_STATEWIDE", "1")
    assert publish.run_bytes_max() == 67 * 25 * 1024 * 1024


@pytest.mark.parametrize("name", ["manifest.json", "state.json", "counties.json"])
def test_a_damaged_run_folder_is_refused_not_a_traceback(
    tmp_path: Path, job: Path, name: str
) -> None:
    ws = _workspace(tmp_path, job)
    out = tmp_path / "site"
    cfg = _config(tmp_path, FIXTURE_K)
    publish_site(ws, out, cfg, allow_synthetic=True)
    before = {p: p.read_bytes() for p in out.rglob("*") if p.is_file()}
    run_dir = ws / "projects" / PID / "runs" / job.name
    (run_dir / name).write_text("{damaged", encoding="utf-8")
    with pytest.raises(ExportRefused, match=job.name):
        publish_site(ws, out, cfg, allow_synthetic=True)
    assert {p: p.read_bytes() for p in out.rglob("*") if p.is_file()} == before


# make publish (WP1b): the target calls the b2p publish CLI, so the k refusal holds ---


def _make(*args: str) -> tuple[int, str, str]:
    # b2p.io.spawn (posix_spawn, never fork): after the in-process run fixture a
    # forked child segfaults before exec on macOS (seen: make -v exit -11).
    r = spawn(
        ["make", "--no-print-directory", "-C", str(ROOT), "publish", *args],
        timeout=300,
    )
    return r.returncode, r.stdout.decode(), r.stderr.decode()


def test_make_publish_has_a_target_that_calls_the_cli() -> None:
    makefile = (ROOT / "Makefile").read_text(encoding="utf-8")
    assert "\npublish:" in makefile
    after = makefile.split("\npublish:", 1)[1].splitlines()[1:]
    recipe = []
    for line in after:
        if not line.startswith("\t"):
            break
        recipe.append(line)
    assert recipe and all("b2p publish" in line for line in recipe)
    assert "publish" in makefile.split("\n", 5)[4].split()  # in .PHONY


def test_make_publish_with_k_null_writes_the_site_without_a_grid(
    tmp_path: Path, job: Path
) -> None:
    # Lead decision 2026-11-22: the repo's assumptions/publish.yaml holds k: null
    # until the team lead sets k with counsel; make publish writes every page of the
    # run and labels the 1 km grid not published (no grid file).
    ws = _workspace(tmp_path, job)
    out = tmp_path / "site"
    code, text, err = _make(
        f"PUBLISH_WORKSPACE={ws}", f"PUBLISH_OUT={out}", "PUBLISH_ALLOW_SYNTHETIC=1"
    )
    assert code == 0, err
    assert "grid not published" in text
    site = json.loads((out / "publish.json").read_bytes())
    assert site["k"] is None
    assert site["grid"] == "not published: small-cell limit not set"
    assert (out / RUNS_DIR / job.name / RUN_FILE).is_file()
    assert not [p for p in out.rglob("*") if "grid" in p.name]
    assert not list(tmp_path.glob(".site.tmp-*"))


def test_make_publish_with_a_fixture_k_writes_the_site(
    tmp_path: Path, job: Path
) -> None:
    ws = _workspace(tmp_path, job)
    out = tmp_path / "site"
    cfg = _config(tmp_path, FIXTURE_K)
    code, text, err = _make(
        f"PUBLISH_WORKSPACE={ws}",
        f"PUBLISH_OUT={out}",
        f"PUBLISH_CONFIG={cfg}",
        "PUBLISH_ALLOW_SYNTHETIC=1",
    )
    assert code == 0, err
    assert "1 published runs" in text
    assert (out / RUNS_DIR / job.name / RUN_FILE).is_file()


# places_unit.json (lead 2026-11-22, V30 A2-10 place unit): the public page has no API
# loader, so the run's place unit ships beside run.json, the run's bytes, sha checked
# against the manifest's outputs entry. The body below is a synthetic fixture only.

UNIT_BODY = b'{"label":"synthetic fixture (illustrative)","unit":"units"}'


def _with_unit(ws: Path, job: Path, body: bytes | None, listed: bytes) -> Path:
    """Put a place unit in the workspace's run copy; list sha256(listed) in its
    manifest outputs. body None leaves the file out."""
    run_dir = ws / "projects" / PID / "runs" / job.name
    if body is not None:
        (run_dir / publish.PLACES_UNIT_FILE).write_bytes(body)
    path = run_dir / "manifest.json"
    manifest = json.loads(path.read_bytes())
    manifest.setdefault("outputs", {})[publish.PLACES_UNIT_FILE] = hashlib.sha256(
        listed
    ).hexdigest()
    path.write_text(json.dumps(manifest), encoding="utf-8")
    return run_dir


def test_the_file_name_is_the_v30_writer_s() -> None:
    from b2p.places import PLACE_UNIT_FILE

    assert PLACE_UNIT_FILE == publish.PLACES_UNIT_FILE


def test_a_listed_place_unit_goes_out_byte_for_byte(tmp_path: Path, job: Path) -> None:
    ws = _workspace(tmp_path, job)
    _with_unit(ws, job, UNIT_BODY, UNIT_BODY)
    out = tmp_path / "site"
    publish_site(ws, out, _config(tmp_path, FIXTURE_K), allow_synthetic=True)
    sent = out / RUNS_DIR / job.name / publish.PLACES_UNIT_FILE
    assert sent.read_bytes() == UNIT_BODY


def test_an_unlisted_place_unit_is_not_published(tmp_path: Path, job: Path) -> None:
    # Only a file the run's manifest vouches for goes out (a stray file is ignored).
    ws = _workspace(tmp_path, job)
    run_dir = ws / "projects" / PID / "runs" / job.name
    (run_dir / publish.PLACES_UNIT_FILE).write_bytes(UNIT_BODY)
    files = publish.run_payload(PID, run_dir, FIXTURE_K)
    assert publish.PLACES_UNIT_FILE not in files


@pytest.mark.parametrize("body", [b'{"tampered":true}', None])
def test_a_tampered_or_missing_listed_place_unit_is_refused(
    tmp_path: Path, job: Path, body: bytes | None
) -> None:
    ws = _workspace(tmp_path, job)
    _with_unit(ws, job, body, UNIT_BODY)
    out = tmp_path / "site"
    with pytest.raises(ExportRefused, match="place unit"):
        publish_site(ws, out, _config(tmp_path, FIXTURE_K), allow_synthetic=True)
    assert not out.exists()
    assert not list(tmp_path.glob(".site.tmp-*"))


# Lead checker H1 on 8027c02: a leaf file that is a link (or resolves outside its run
# folder) is refused even when its sha matches; a linked run folder still publishes
# (the publish bench links the run folder, never the files in it).


def test_a_place_unit_that_is_a_link_out_of_the_run_is_refused(
    tmp_path: Path, job: Path
) -> None:
    ws = _workspace(tmp_path, job)
    run_dir = _with_unit(ws, job, None, UNIT_BODY)
    outside = tmp_path / "outside.json"
    outside.write_bytes(UNIT_BODY)  # same bytes, so only the link check can refuse
    (run_dir / publish.PLACES_UNIT_FILE).symlink_to(outside)
    out = tmp_path / "site"
    with pytest.raises(ExportRefused, match="link or leaves"):
        publish_site(ws, out, _config(tmp_path, FIXTURE_K), allow_synthetic=True)
    assert not out.exists()
    assert not list(tmp_path.glob(".site.tmp-*"))


def test_a_linked_run_folder_still_publishes_its_place_unit(
    tmp_path: Path, job: Path
) -> None:
    real = tmp_path / "real"
    ws_real = _workspace(real, job)
    _with_unit(ws_real, job, UNIT_BODY, UNIT_BODY)
    ws = tmp_path / "workspace"
    folder = ws / "projects" / PID
    (folder / "runs").mkdir(parents=True)
    (folder / "runs" / job.name).symlink_to(
        ws_real / "projects" / PID / "runs" / job.name, target_is_directory=True
    )
    shutil.copy(ws_real / "projects" / PID / "project.json", folder / "project.json")
    out = tmp_path / "site"
    publish_site(ws, out, _config(tmp_path, FIXTURE_K), allow_synthetic=True)
    sent = out / RUNS_DIR / job.name / publish.PLACES_UNIT_FILE
    assert sent.read_bytes() == UNIT_BODY


def test_a_place_unit_linked_to_a_file_inside_the_run_is_refused(
    tmp_path: Path, job: Path
) -> None:
    # A link that stays in the run folder is refused too (the leaf must be a file).
    ws = _workspace(tmp_path, job)
    run_dir = _with_unit(ws, job, None, UNIT_BODY)
    (run_dir / "unit-copy.json").write_bytes(UNIT_BODY)
    (run_dir / publish.PLACES_UNIT_FILE).symlink_to(run_dir / "unit-copy.json")
    with pytest.raises(ExportRefused, match="link or leaves"):
        publish_site(
            ws, tmp_path / "site", _config(tmp_path, FIXTURE_K), allow_synthetic=True
        )


# V27 static adapter (lead GO 2026-11-22): run.json carries what the static site's
# shell and run units need (schema_version, the county place list, the run's identity),
# and publish.json lists each run file's sha256 so the static loader checks every byte.


def test_run_json_carries_the_static_site_fields(tmp_path: Path, job: Path) -> None:
    from b2p.manifests import load_run_manifest

    ws = _workspace(tmp_path, job)
    out = tmp_path / "site"
    publish_site(ws, out, _config(tmp_path, FIXTURE_K), allow_synthetic=True)
    payload = json.loads((out / RUNS_DIR / job.name / RUN_FILE).read_bytes())
    want = answers_from_run(job)
    m = load_run_manifest(job / "manifest.json")
    assert payload["schema_version"] == want.schema_version
    # county 11 is Alachua: the name is states/fl.yaml's Census NAME plus "County"
    assert payload["places"] == [
        {"kind": "county", "fips": "12001", "name": "Alachua County"}
    ]
    assert payload["run"] == {
        "run_hash": job.name,
        "run_id": m.run_id,
        "lock_sha": m.lock_sha,
        "data_kind": "synthetic",  # V23: the sample store has no data.lock
        "seed": 7,
        "engine_version": m.engine_version,
        # V26-analyses (lead 2026-11-22): the app's Reproduce page lists these
        "analyses": m.analyses,
    }


def test_publish_json_lists_each_run_file_sha(tmp_path: Path, job: Path) -> None:
    ws = _workspace(tmp_path, job)
    _with_unit(ws, job, UNIT_BODY, UNIT_BODY)
    out = tmp_path / "site"
    publish_site(ws, out, _config(tmp_path, FIXTURE_K), allow_synthetic=True)
    site = json.loads((out / publish.MANIFEST_FILE).read_bytes())
    (entry,) = site["runs"]
    assert entry["project_id"] == PID and entry["run_id"] == job.name
    folder = out / RUNS_DIR / job.name
    on_disk = {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest()
        for p in folder.iterdir()
        if p.is_file()
    }
    assert entry["files"] == on_disk
    assert publish.PLACES_UNIT_FILE in on_disk and RUN_FILE in on_disk


def test_a_county_outside_the_state_pack_is_refused(
    tmp_path: Path, job: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from b2p import states

    pack = states.active()
    monkeypatch.setattr(
        states,
        "active",
        lambda: pack.model_copy(
            update={"counties": [c for c in pack.counties if c.fips != "12001"]}
        ),
    )
    ws = _workspace(tmp_path, job)
    with pytest.raises(ExportRefused, match="12001"):
        publish_site(
            ws, tmp_path / "site", _config(tmp_path, FIXTURE_K), allow_synthetic=True
        )


# V30 fresh-e2e finding (lead 2026-11-22): a CLI run could not be published (no way to
# set published_run_id outside the API). `b2p publish-run` adds a run folder to a
# workspace project and marks it the bill's published run; `b2p publish` then ships it.
# k stays counsel-gated: the refusal holds, and these tests use the test-only k.


def test_publish_run_then_publish_ships_a_cli_run(
    tmp_path: Path, job: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from b2p.cli import main

    ws, out = tmp_path / "workspace", tmp_path / "site"
    code = main(["publish-run", str(job), "--workspace", str(ws), "--title", "A bill"])
    assert code == 0, capsys.readouterr().err
    said = capsys.readouterr().out
    (project,) = (ws / "projects").iterdir()
    data = json.loads((project / "project.json").read_bytes())
    assert data["published_run_id"] == job.name and data["title"] == "A bill"
    assert data["id"] == project.name and project.name in said
    assert (project / "runs" / job.name / "manifest.json").read_bytes() == (
        job / "manifest.json"
    ).read_bytes()
    # k null (the repo file) publishes the run without the 1 km grid
    sample = ["--allow-synthetic"]  # the synthetic sample run (V23)
    assert main(["publish", "--workspace", str(ws), "--out", str(out), *sample]) == 0
    assert "grid not published" in capsys.readouterr().out
    assert json.loads((out / "publish.json").read_bytes())["k"] is None
    args = ["--workspace", str(ws), "--out", str(out)]
    cfg = str(_config(tmp_path, FIXTURE_K))
    assert main(["publish", *args, "--config", cfg, "--allow-synthetic"]) == 0
    assert "1 published runs" in capsys.readouterr().out
    bills = json.loads((out / "bills.json").read_bytes())["bills"]
    assert [b["run_id"] for b in bills] == [job.name]
    assert (out / RUNS_DIR / job.name / RUN_FILE).is_file()


def test_publish_run_into_an_existing_project_replaces_its_published_run(
    tmp_path: Path, job: Path
) -> None:
    from b2p.cli import main

    ws = _workspace(tmp_path, job)  # project a-bill already publishes job.name
    path = ws / "projects" / PID / "project.json"
    data = json.loads(path.read_bytes())
    data["published_run_id"] = None
    data["extra_field_kept"] = {"x": 1}  # fields the API owns are kept as they are
    path.write_text(json.dumps(data), encoding="utf-8")
    shutil.rmtree(ws / "projects" / PID / "runs")
    assert (
        main(["publish-run", str(job), "--workspace", str(ws), "--project", PID]) == 0
    )
    after = json.loads(path.read_bytes())
    assert after["published_run_id"] == job.name
    assert after["extra_field_kept"] == {"x": 1} and after["title"] == data["title"]


@pytest.mark.parametrize("damage", ["no-run", "no-manifest", "archived", "no-title"])
def test_publish_run_refusals_change_nothing(
    tmp_path: Path, job: Path, damage: str, capsys: pytest.CaptureFixture[str]
) -> None:
    from b2p.cli import main

    ws = tmp_path / "workspace"
    run = job
    extra: list[str] = ["--title", "A bill"]
    if damage == "no-run":
        run = tmp_path / "missing"
    elif damage == "no-manifest":
        run = tmp_path / job.name
        shutil.copytree(job, run)
        (run / "manifest.json").unlink()
    elif damage == "archived":
        ws = _workspace(tmp_path, job)
        path = ws / "projects" / PID / "project.json"
        data = json.loads(path.read_bytes())
        data.update(published_run_id=None, archived_run_ids=[job.name])
        path.write_text(json.dumps(data), encoding="utf-8")
        extra = ["--project", PID]
    elif damage == "no-title":
        extra = []
    before = sorted(p for p in tmp_path.rglob("*")) if ws.exists() else []
    code = main(["publish-run", str(run), "--workspace", str(ws), *extra])
    assert code != 0
    assert "refused" in capsys.readouterr().err
    assert (sorted(p for p in tmp_path.rglob("*")) if ws.exists() else []) == before


def test_publish_run_never_overwrites_another_run_under_the_same_id(
    tmp_path: Path, job: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from b2p.cli import main

    ws = _workspace(tmp_path, job)
    kept = ws / "projects" / PID / "runs" / job.name / "manifest.json"
    kept.write_text('{"another": "run"}', encoding="utf-8")
    assert (
        main(["publish-run", str(job), "--workspace", str(ws), "--project", PID]) == 1
    )
    assert "holds another run" in capsys.readouterr().err
    assert kept.read_text(encoding="utf-8") == '{"another": "run"}'
