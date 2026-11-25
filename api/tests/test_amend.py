"""Tests of the statewide amendment-job route (B10b, ARCH-16, ARCH-24 (f), A3).
Session V25 WP3 wrote them before the code: on a machine that holds fewer than every
county of the state the route refuses with the missing counties and queues nothing;
on the statewide server it queues one run of the project's committed rules over every
county; on an exposed bind it answers 403 (test_exposure.py).
"""

import dataclasses
import json
import time
from pathlib import Path
from typing import Any

import pytest
from b2p.public import COUNTY_FIPS
from b2p.runnames import DEFAULT_SCENARIOS
from b2p_api import runs
from b2p_api.app import RECORDINGS, Settings, create_app
from fastapi.testclient import TestClient
from synth_store import write_illustrative_assumptions

ROUTE = "/api/projects/{}/amendments/statewide"
BODY = {"benchmarks": list(DEFAULT_SCENARIOS), "draws": 16, "seed": 3}


@pytest.fixture
def settings(
    settings: Settings,
    sample_store: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Settings:
    """The conftest settings on the sample store, as in test_runs.py."""
    folder = tmp_path / "assumptions"
    folder.mkdir()
    assumptions = write_illustrative_assumptions(folder / "illustrative.yaml")
    monkeypatch.setenv("B2P_DATA_DIR", str(sample_store))
    return dataclasses.replace(
        settings,
        data_dir=sample_store,
        assumptions=assumptions,
        recordings_dir=RECORDINGS,
    )


@pytest.fixture(autouse=True)
def _layers(layers_copy: Path) -> None:
    """Fill the temp layers folder (a run checks its layer snapshots)."""


def _jobs(client: TestClient) -> list[dict[str, Any]]:
    jobs: list[dict[str, Any]] = client.get("/api/jobs").json()
    return jobs


def test_a_statewide_job_is_refused_on_an_alachua_only_machine(
    client: TestClient, run_project: str
) -> None:
    before = len(_jobs(client))
    r = client.post(ROUTE.format(run_project), json=BODY)
    assert r.status_code == 409, r.text
    body = r.json()
    assert body["code"] == "statewide_not_here"
    missing = {int(c) for c in body["items"]}
    assert missing == set(COUNTY_FIPS) - {11}
    assert len(_jobs(client)) == before, "nothing is queued"


def test_a_statewide_job_names_no_counties(
    client: TestClient, run_project: str
) -> None:
    r = client.post(ROUTE.format(run_project), json={**BODY, "counties": [11]})
    assert r.status_code == 422, r.text


def test_a_statewide_job_on_the_statewide_server_runs_every_county(
    settings: Settings,
    project_maker: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: dict[str, Any] = {}

    def work(
        ctx: Any, s: Settings, project_id: str, req: Any, record: Any
    ) -> dict[str, str]:
        seen["counties"] = req.counties
        return {"run_id": "planted", "rules_version": record.version, "rules_hash": ""}

    monkeypatch.setattr(runs, "_run_work", work)
    monkeypatch.setattr(runs, "blocking_reasons", lambda *a: [])
    every = tuple(sorted(COUNTY_FIPS))
    wide = dataclasses.replace(settings, counties=every)
    with TestClient(
        create_app(wide), base_url="http://127.0.0.1", headers={"X-B2P-Client": "app"}
    ) as c:
        r = c.post(ROUTE.format(project_maker(c)), json=BODY)
        assert r.status_code == 202, r.text
        job = r.json()
        assert job["kind"] == "run"
        for _ in range(200):
            state = c.get(f"/api/jobs/{job['id']}").json()["state"]
            if state in ("done", "failed"):
                break
            time.sleep(0.05)
        assert state == "done"
    assert seen["counties"] == list(every)


# V25 WP3 (D-3.1, B10b): the affected-county amendment job of one clause at one level.
CLAUSE_ROUTE = "/api/projects/{}/runs/{}/amendments"


@pytest.fixture
def base_run(client: TestClient, run_project: str, job_waiter: Any) -> tuple[str, str]:
    r = client.post(f"/api/projects/{run_project}/runs", json=BODY)
    assert r.status_code == 202, r.text
    job = job_waiter(client, r.json()["id"])
    assert job["state"] == "done", job
    return run_project, str(job["result"]["run_id"])


def _clauses(client: TestClient, pid: str, rid: str) -> list[dict[str, Any]]:
    r = client.get(f"/api/projects/{pid}/runs/{rid}/clauses")
    assert r.status_code == 200, r.text
    levers: list[dict[str, Any]] = r.json()
    return levers


def test_a_runs_clause_levers_are_listed_with_their_levels(
    client: TestClient, base_run: tuple[str, str]
) -> None:
    pid, rid = base_run
    levers = _clauses(client, pid, rid)
    assert levers, "the synthetic ADU bill has numeric parameter rules"
    for lever in levers:
        assert 3 <= len(lever["levels"]) <= 5
        assert lever["default"] in lever["levels"]
        assert lever["counties"], "every lever reaches a run county"
        assert set(lever["affected"]) <= set(lever["counties"]), "re-run covers it"


def test_an_amendment_reruns_the_affected_counties_with_the_clause_edited(
    client: TestClient,
    base_run: tuple[str, str],
    settings: Settings,
    job_waiter: Any,
) -> None:
    pid, rid = base_run
    lever = _clauses(client, pid, rid)[0]
    level = next(x for x in lever["levels"] if x != lever["default"])
    body = {"rule_id": lever["rule_id"], "level": level}
    r = client.post(CLAUSE_ROUTE.format(pid, rid), json=body)
    assert r.status_code == 202, r.text
    assert r.json()["kind"] == "run"
    job = job_waiter(client, r.json()["id"])
    assert job["state"] == "done", job
    amended = job["result"]["amendment_run_id"]
    folder = runs.store.project_dir(settings, pid) / "runs" / rid
    base = runs.read_manifest(folder)
    record = next((folder / "amendments").rglob("amendment.json"))
    m = runs.read_manifest(record.parent / amended)
    assert (m.seed, m.draws) == (base.seed, base.draws), "common random numbers"
    assert m.counties == base.counties
    assert m.outcome_metric == base.outcome_metric
    assert m.rules[0].hash != base.rules[0].hash, "the edited bill ran"
    listed = client.get(CLAUSE_ROUTE.format(pid, rid)).json()
    assert [(a["rule_id"], a["level"], a["run_id"]) for a in listed] == [
        (lever["rule_id"], level, amended)
    ]
    again = client.post(CLAUSE_ROUTE.format(pid, rid), json=body)
    assert again.status_code == 200, "a saved amendment is read, not run again"
    assert again.json()["run_id"] == amended
    assert again.json()["affected"] == lever["affected"]
    # RUNBOOK V25 (TL5, lead 2026-10-18): every cache entry records its lock_sha and
    # a synthetic-store one carries synthetic: true
    from b2p_api.app import SAMPLE_LABEL

    saved = json.loads(record.read_text(encoding="utf-8"))
    assert saved["lock_sha"] == base.lock_sha
    assert saved["synthetic"] is (settings.label == SAMPLE_LABEL)
    # the amended Figure (D-3.1): today, bill and amended columns, amended edited
    assert (record.parent / "figure.json").is_file(), "saved for the static export"
    fig = client.get(CLAUSE_ROUTE.format(pid, rid) + "/figure", params=body)
    assert fig.status_code == 200, fig.text
    f = fig.json()
    assert (f["status"], f["rule_id"], f["level"]) == (
        "edited",
        lever["rule_id"],
        level,
    )
    assert f["base_run_id"] == rid and f["rows"][0]["county_fips"] == ""
    assert (f["lock_sha"], f["synthetic"]) == (base.lock_sha, True), "stamped"
    assert {"today", "bill", "amended", "amended_vs_bill"} <= set(f["rows"][0])
    missing = client.get(
        CLAUSE_ROUTE.format(pid, rid) + "/figure",
        params={"rule_id": lever["rule_id"], "level": lever["default"]},
    )
    assert missing.status_code == 404 and missing.json()["code"] == "no_amendment"


@pytest.mark.parametrize(
    ("body", "code"),
    [
        ({"rule_id": "zz-none", "level": 1.0}, "no_clause_lever"),
        (None, "not_a_level"),
    ],
)
def test_an_unknown_clause_or_level_is_refused_before_any_job(
    client: TestClient, base_run: tuple[str, str], body: Any, code: str
) -> None:
    pid, rid = base_run
    if body is None:
        body = {"rule_id": _clauses(client, pid, rid)[0]["rule_id"], "level": 0.123}
    before = len(_jobs(client))
    r = client.post(CLAUSE_ROUTE.format(pid, rid), json=body)
    assert r.status_code == 400, r.text
    assert r.json()["code"] == code
    assert len(_jobs(client)) == before


def test_the_clauses_job_prebakes_every_non_default_level_once(
    client: TestClient, base_run: tuple[str, str], settings: Settings, job_waiter: Any
) -> None:
    import functools

    from b2p_api import amend

    pid, rid = base_run
    levers = _clauses(client, pid, rid)
    want = sum(len(lv["levels"]) - 1 for lv in levers)
    folder = runs.store.project_dir(settings, pid) / "runs" / rid
    runner = client.app.state.runner  # type: ignore[attr-defined]
    work = functools.partial(
        amend.clauses_work, s=settings, project_id=pid, folder=folder
    )
    done = job_waiter(client, runner.submit("clauses", pid, work).id)
    assert done["state"] == "done", done
    assert (done["result"]["made"], done["result"]["kept"]) == (str(want), "0")
    listed = client.get(CLAUSE_ROUTE.format(pid, rid)).json()
    assert len(listed) == want
    again = job_waiter(client, runner.submit("clauses", pid, work).id)
    assert (again["result"]["made"], again["result"]["kept"]) == ("0", str(want))


def test_a_finished_2x_run_queues_sweep_levers_then_clauses(
    client: TestClient,
    run_project: str,
    job_waiter: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from b2p_api import amend, evaluate

    seen: list[str] = []
    monkeypatch.setattr(runs, "_is_2x", lambda folder: True)
    monkeypatch.setattr(runs, "sweep_child", lambda ctx, s, folder: folder.name)

    def fake(kind: str) -> Any:
        def work(ctx: Any, **k: Any) -> dict[str, str]:
            seen.append(kind)
            return {"run_id": k["folder"].name}

        return work

    monkeypatch.setattr(evaluate, "levers_work", fake("levers"))
    monkeypatch.setattr(amend, "clauses_work", fake("clauses"))
    r = client.post(f"/api/projects/{run_project}/runs", json=BODY)
    run_job = job_waiter(client, r.json()["id"])
    assert run_job["state"] == "done", run_job
    jobs = [j for j in _jobs(client) if j["kind"] in ("sweep", "levers", "clauses")]
    for j in jobs:
        assert job_waiter(client, j["id"])["state"] == "done"
    assert seen == ["levers", "clauses"], "one job of each, in queue order"


def test_a_municipality_bill_reaches_the_counties_of_its_places(
    client: TestClient, base_run: tuple[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Lead Q2: a municipality scope maps its places to run counties through the
    run's place table (engine test_clauses checks the real table); a run without
    one is refused 409 with the engine's reason."""
    from b2p_api import amend

    pid, rid = base_run
    real = amend._bill

    def town(s: Any, project: Any, folder: Path) -> Any:
        rf = real(s, project, folder)
        scope = rf.scope.model_copy(
            update={"applies_to": "municipality", "jurisdictions": ["1225175"]}
        )
        return rf.model_copy(update={"scope": scope})

    monkeypatch.setattr(amend, "_bill", town)
    r = client.get(f"/api/projects/{pid}/runs/{rid}/clauses")
    assert r.status_code == 409 and "places" in r.json()["reason"], r.text
    monkeypatch.setattr(
        amend, "place_counties_of", lambda folder: {"1225175": {"12001"}}
    )
    levers = _clauses(client, pid, rid)
    assert levers and all(lv["counties"] == [11] for lv in levers)


def test_a_running_clauses_job_can_be_cancelled_between_levels(
    client: TestClient,
    base_run: tuple[str, str],
    settings: Settings,
    job_waiter: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Lead (2026-11-22): the clauses pre-bake is cancellable; it stops before the
    next level (saved levels stay, so a later job resumes)."""
    import functools
    import threading

    from b2p_api import amend

    pid, rid = base_run
    folder = runs.store.project_dir(settings, pid) / "runs" / rid
    started, gate = threading.Event(), threading.Event()
    calls: list[tuple[str, float]] = []

    def slow(ctx: Any, s: Any, folder: Path, rf: Any, lever: Any, level: float) -> None:
        calls.append((lever.rule_id, level))
        started.set()
        gate.wait(10)

    monkeypatch.setattr(amend, "run_amendment", slow)
    runner = client.app.state.runner  # type: ignore[attr-defined]
    work = functools.partial(
        amend.clauses_work, s=settings, project_id=pid, folder=folder
    )
    job = runner.submit("clauses", pid, work)
    assert started.wait(10)
    threading.Timer(0.2, gate.set).start()
    r = client.post(f"/api/jobs/{job.id}/cancel")
    assert r.status_code == 200, r.text
    assert job_waiter(client, job.id)["state"] == "cancelled"
    assert len(calls) == 1, "no level starts after the cancel"


def test_a_pooled_alpha_county_widens_the_amendment_to_every_run_county(
    client: TestClient, base_run: tuple[str, str], settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """Lead WP3 Q3 (2026-11-22): when an affected county took a pooled ADU alpha in
    the base run, the amendment re-runs every run county (engine proof in
    test_clause_assembly.py); a run whose pooling is unknown widens too. The sample
    run has one county, so a county-scoped bill is checked over two run counties."""
    from b2p_api import amend

    pid, rid = base_run
    folder = runs.store.project_dir(settings, pid) / "runs" / rid
    project = runs.store.read_project(settings, pid)
    rf = amend._bill(settings, project, folder)
    one = rf.model_copy(
        update={"scope": rf.scope.model_copy(
            update={"applies_to": "county", "jurisdictions": ["12001"]})}
    )  # fmt: skip
    assert amend.pooled_adu_counties(folder) == frozenset(), "the run pooled none"
    assert amend._counties(one, folder, [11, 12]) == ([11], [11])
    monkeypatch.setattr(amend, "pooled_adu_counties", lambda run: frozenset({"12001"}))
    assert amend._counties(one, folder, [11, 12]) == ([11, 12], [11])
    monkeypatch.setattr(amend, "pooled_adu_counties", lambda run: frozenset({"12003"}))
    assert amend._counties(one, folder, [11, 12]) == ([11], [11]), "not affected"
    monkeypatch.setattr(amend, "pooled_adu_counties", lambda run: None)
    assert amend._counties(one, folder, [11, 12]) == ([11, 12], [11])


def test_a_failed_figure_leaves_no_amendment_record(
    client: TestClient,
    base_run: tuple[str, str],
    settings: Settings,
    job_waiter: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Checker B1 (2026-11-22): figure.json is written before amendment.json, so a
    Figure that fails leaves no record and the level is made again later."""
    from b2p_api import amend
    from b2p_api.app import Refusal

    def broken(*a: Any, **k: Any) -> bytes:
        raise Refusal(409, "amendment_unpaired", "planted failure")

    pid, rid = base_run
    lever = _clauses(client, pid, rid)[0]
    level = next(x for x in lever["levels"] if x != lever["default"])
    monkeypatch.setattr(amend, "_figure", broken)
    r = client.post(
        CLAUSE_ROUTE.format(pid, rid),
        json={"rule_id": lever["rule_id"], "level": level},
    )
    job = job_waiter(client, r.json()["id"])
    assert job["state"] == "failed", job
    folder = runs.store.project_dir(settings, pid) / "runs" / rid
    assert not list((folder / "amendments").rglob("amendment.json"))
    assert client.get(CLAUSE_ROUTE.format(pid, rid)).json() == []


def test_an_amendment_counts_in_the_users_job_quota(
    settings: Settings,
    tmp_path: Path,
    project_maker: Any,
    job_waiter: Any,
) -> None:
    """Checker B2 (2026-11-22, ARCH-24 (e)): with login on, a user who holds a job
    is refused 429 job_quota on POST .../amendments and nothing is queued. One API
    holds a workspace, so this test builds its own logged-in app."""
    import json
    import os
    import threading

    from argon2 import PasswordHasher
    from b2p_api.jobs import JobContext, RunnerDep

    creds = tmp_path / "creds" / "users.json"
    creds.parent.mkdir()
    hasher = PasswordHasher(time_cost=2, memory_cost=19456, parallelism=1)
    secret = "fixture-password-not-real"  # noqa: S105 (test fixture)
    users = {"fixture-user": hasher.hash(secret)}
    creds.write_text(json.dumps({"users": users}), encoding="utf-8")
    os.chmod(creds, 0o600)
    gate = threading.Event()
    app = create_app(dataclasses.replace(settings, credentials=creds))

    @app.post("/api/quota-probe")
    def probe(runner: RunnerDep) -> dict[str, str]:
        def work(_: JobContext) -> dict[str, str]:
            assert gate.wait(30)
            return {}

        return {"id": runner.submit("refresh", None, work).id}

    with TestClient(
        app, base_url="https://127.0.0.1", headers={"X-B2P-Client": "app"}
    ) as c:
        body = {"user": "fixture-user", "password": secret}
        assert c.post("/api/login", json=body).status_code == 204
        pid = project_maker(c)
        r = c.post(f"/api/projects/{pid}/runs", json=BODY)
        assert r.status_code == 202, r.text
        run = job_waiter(c, r.json()["id"])
        assert run["state"] == "done", run
        rid = str(run["result"]["run_id"])
        for j in _jobs(c):  # the run's follow-on jobs hold no quota; let them end
            job_waiter(c, j["id"])
        lever = _clauses(c, pid, rid)[0]
        level = next(x for x in lever["levels"] if x != lever["default"])
        assert c.post("/api/quota-probe").status_code == 200
        before = len(_jobs(c))
        r = c.post(
            CLAUSE_ROUTE.format(pid, rid),
            json={"rule_id": lever["rule_id"], "level": level},
        )
        assert r.status_code == 429, r.text
        assert r.json()["code"] == "job_quota"
        assert len(_jobs(c)) == before, "nothing queued"
        gate.set()


@pytest.mark.parametrize(
    ("rule", "level", "code"),
    [("../x", 1.0, "no_clause_lever"), (None, 0.123, "not_a_level")],
)
def test_the_figure_route_checks_the_lever_before_any_folder_read(
    client: TestClient,
    base_run: tuple[str, str],
    monkeypatch: pytest.MonkeyPatch,
    rule: str | None,
    level: float,
    code: str,
) -> None:
    """Checker B3 (2026-11-22): GET .../amendments/figure refuses an unknown clause
    or level 400 before it reads any amendment folder (defence in depth)."""
    from b2p_api import amend

    pid, rid = base_run
    rule = rule or _clauses(client, pid, rid)[0]["rule_id"]
    read: list[Any] = []
    monkeypatch.setattr(amend, "_saved", lambda *a: read.append(a))
    r = client.get(
        CLAUSE_ROUTE.format(pid, rid) + "/figure",
        params={"rule_id": rule, "level": level},
    )
    assert r.status_code == 400, r.text
    assert r.json()["code"] == code
    assert read == [], "no folder read before the lever check"


def test_minus_zero_names_the_same_amendment_folder_as_zero(tmp_path: Path) -> None:
    """Checker B4 (2026-11-22): an int rule of value 1 has the level 0.0 (round of
    0.5), and -0.0 must not make a second folder or record."""
    from b2p_api import amend

    assert amend.amend_dir(tmp_path, "r1", -0.0) == amend.amend_dir(tmp_path, "r1", 0.0)
    assert amend.amend_dir(tmp_path, "r1", 0.0).name == "0.0"
    assert repr(amend.level_of(-0.0)) == "0.0"


def test_an_amendment_on_another_data_lock_is_refused_and_not_saved(
    client: TestClient,
    base_run: tuple[str, str],
    settings: Settings,
    job_waiter: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Item 3 (lead 2026-11-22): an amendment whose run read another data.lock than
    the base run is not comparable draw by draw; the job fails, nothing is saved."""
    from b2p_api import amend

    pid, rid = base_run
    real = amend.read_manifest

    def other(folder: Path) -> Any:
        m = real(folder)
        if folder.name != rid:
            return m.model_copy(update={"lock_sha": "e" * 64})
        return m

    monkeypatch.setattr(amend, "read_manifest", other)
    lever = _clauses(client, pid, rid)[0]
    level = next(x for x in lever["levels"] if x != lever["default"])
    r = client.post(
        CLAUSE_ROUTE.format(pid, rid),
        json={"rule_id": lever["rule_id"], "level": level},
    )
    job = job_waiter(client, r.json()["id"])
    assert job["state"] == "failed", job
    assert job["error"]["code"] == "amendment_lock_differs", job
    assert client.get(CLAUSE_ROUTE.format(pid, rid)).json() == []


def test_a_synthetic_store_amendment_is_stamped_synthetic(
    client: TestClient,
    base_run: tuple[str, str],
    settings: Settings,
    job_waiter: Any,
) -> None:
    """RUNBOOK V25 (TL5): a test fails if a synthetic-store output lacks the stamp."""
    from b2p_api.app import SAMPLE_LABEL

    pid, rid = base_run
    lever = _clauses(client, pid, rid)[0]
    level = next(x for x in lever["levels"] if x != lever["default"])
    r = client.post(
        CLAUSE_ROUTE.format(pid, rid),
        json={"rule_id": lever["rule_id"], "level": level},
    )
    assert job_waiter(client, r.json()["id"])["state"] == "done"
    (saved,) = client.get(CLAUSE_ROUTE.format(pid, rid)).json()
    synthetic = settings.label == SAMPLE_LABEL or "synthetic" in settings.label
    assert synthetic, f"the test store is synthetic: {settings.label!r}"
    assert saved["synthetic"] is True


def test_two_posts_of_one_level_share_one_job(
    client: TestClient,
    base_run: tuple[str, str],
    job_waiter: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Checker re-check (2026-11-22): a second POST of a level whose job is queued or
    running answers that job (202), so two runs never write one folder."""
    import threading

    from b2p_api import amend

    gate = threading.Event()
    calls: list[float] = []

    def slow(ctx: Any, s: Any, folder: Path, rf: Any, lever: Any, level: float) -> Any:
        calls.append(level)
        assert gate.wait(20)
        raise amend.Refusal(409, "planted", "planted stop")

    monkeypatch.setattr(amend, "run_amendment", slow)
    pid, rid = base_run
    lever = _clauses(client, pid, rid)[0]
    level = next(x for x in lever["levels"] if x != lever["default"])
    body = {"rule_id": lever["rule_id"], "level": level}
    one = client.post(CLAUSE_ROUTE.format(pid, rid), json=body)
    two = client.post(CLAUSE_ROUTE.format(pid, rid), json=body)
    assert one.status_code == two.status_code == 202
    assert one.json()["id"] == two.json()["id"], "the running job is answered"
    gate.set()
    assert job_waiter(client, one.json()["id"])["state"] == "failed"
    assert len(calls) == 1
    three = client.post(CLAUSE_ROUTE.format(pid, rid), json=body)
    assert three.json()["id"] != one.json()["id"], "an ended job is not reused"


def test_an_amendment_reads_the_same_fitted_files_as_its_base_run(
    client: TestClient,
    base_run: tuple[str, str],
    job_waiter: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Lead walk 2026-11-25 on real Alachua: every clauses pre-bake of a 2.x run
    failed with "a 2.x run needs the fitted-parameter file of county 12001", because
    the amendment run was started without the base run's fitted files. It now gets
    the base run's own {fips: sha} (None when the base run read none)."""
    from b2p_api import amend

    pid, rid = base_run
    real = amend.read_manifest
    sha = "f" * 64

    def with_fitted(folder: Path) -> Any:
        m = real(folder)
        if folder.name != rid:
            return m
        row = type(m.inputs[0])(
            key="12001", path="validation/fitted/x.json", role="fitted", sha256=sha
        )
        return m.model_copy(update={"inputs": [*m.inputs, row]})

    seen: list[dict[str, Any]] = []

    def stop(ctx: Any, s: Any, args: dict[str, Any]) -> str:
        seen.append(args)
        raise RuntimeError("stop after the arguments are seen")

    monkeypatch.setattr(amend, "read_manifest", with_fitted)
    monkeypatch.setattr(amend, "simulate", stop)
    lever = _clauses(client, pid, rid)[0]
    level = next(x for x in lever["levels"] if x != lever["default"])
    r = client.post(
        CLAUSE_ROUTE.format(pid, rid),
        json={"rule_id": lever["rule_id"], "level": level},
    )
    job_waiter(client, r.json()["id"])
    assert seen and seen[0]["fitted"] == {"12001": sha}, seen


def test_an_amendment_of_a_run_with_no_fitted_files_passes_none(
    client: TestClient,
    base_run: tuple[str, str],
    job_waiter: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A 1.x base run read no fitted file, so its amendment passes fitted None."""
    from b2p_api import amend

    pid, rid = base_run
    seen: list[dict[str, Any]] = []

    def stop(ctx: Any, s: Any, args: dict[str, Any]) -> str:
        seen.append(args)
        raise RuntimeError("stop after the arguments are seen")

    monkeypatch.setattr(amend, "simulate", stop)
    lever = _clauses(client, pid, rid)[0]
    level = next(x for x in lever["levels"] if x != lever["default"])
    r = client.post(
        CLAUSE_ROUTE.format(pid, rid),
        json={"rule_id": lever["rule_id"], "level": level},
    )
    job_waiter(client, r.json()["id"])
    assert seen and "fitted" in seen[0] and seen[0]["fitted"] is None, seen


def test_an_amendment_reads_the_base_runs_assumption_set_not_the_servers(
    client: TestClient,
    base_run: tuple[str, str],
    job_waiter: Any,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Lead walk 2026-11-25 on real Alachua: a server started on the 1.x set
    re-ran a 2.x run's clause on 1.x, so the amendment shared no draws with its
    base run (amendment_unpaired). The amendment now reads the assumption set file
    the base run's manifest names."""
    from b2p_api import amend

    pid, rid = base_run
    real = amend.read_manifest
    other = tmp_path / "base-set.yaml"

    def renamed(folder: Path) -> Any:
        m = real(folder)
        if folder.name != rid:
            return m
        inputs = [
            i.model_copy(update={"path": str(other)}) if i.role == "assumptions" else i
            for i in m.inputs
        ]
        return m.model_copy(update={"inputs": inputs})

    seen: list[dict[str, Any]] = []

    def stop(ctx: Any, s: Any, args: dict[str, Any]) -> str:
        seen.append(args)
        raise RuntimeError("stop after the arguments are seen")

    monkeypatch.setattr(amend, "read_manifest", renamed)
    monkeypatch.setattr(amend, "simulate", stop)
    lever = _clauses(client, pid, rid)[0]
    level = next(x for x in lever["levels"] if x != lever["default"])
    r = client.post(
        CLAUSE_ROUTE.format(pid, rid),
        json={"rule_id": lever["rule_id"], "level": level},
    )
    job_waiter(client, r.json()["id"])
    assert seen and seen[0]["assumptions"] == str(other), seen
