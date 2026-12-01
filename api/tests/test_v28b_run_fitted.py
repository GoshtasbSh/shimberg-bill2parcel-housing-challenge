"""Tests that the workbench can start a 2.x run (lead F7-7, 2026-11-22): POST /runs on a
2.x assumption set takes each county's registered fitted-parameter file
(validation/fitted) by default, accepts an override only from that registered set and
refuses any other; the run's hash equals the engine run (b2p run simulate --fitted)
with the same inputs. Session V28b made them (WP0); the store is the synthetic sample
and the assumption set illustrative, never real."""

import dataclasses
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
import yaml
from b2p.public import resolve_fitted, run_simulation
from b2p_api import store
from b2p_api.app import RECORDINGS, Settings, create_app
from b2p_api.review import committed_path
from fastapi.testclient import TestClient
from synth_store import ILLUSTRATIVE_CHANGES, write_illustrative_assumptions

ROOT = Path(__file__).resolve().parents[2]
V2 = ROOT / "assumptions" / "fl-2026q3-v2.yaml"
DRAWS, SEED = 1024, 42  # the registered Alachua file's draw frame (64 points x 16)


def illustrative_v2(folder: Path) -> Path:
    content = yaml.safe_load(V2.read_text(encoding="utf-8"))
    for item in content["assumptions"]:
        change = ILLUSTRATIVE_CHANGES.get(item["key"])
        if isinstance(change, dict):
            item.update(change)
        elif change is not None:
            item["value"] = change
    path = folder / "illustrative-v2.yaml"
    path.write_text(yaml.safe_dump(content, sort_keys=False), encoding="utf-8")
    return path


@pytest.fixture
def client2x(
    settings: Settings,
    sample_store: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[tuple[TestClient, Settings]]:
    monkeypatch.setenv("B2P_DATA_DIR", str(sample_store))
    s = dataclasses.replace(
        settings,
        data_dir=sample_store,
        assumptions=illustrative_v2(tmp_path),
        recordings_dir=RECORDINGS,
    )
    with TestClient(
        create_app(s), base_url="http://127.0.0.1", headers={"X-B2P-Client": "app"}
    ) as c:
        yield c, s


def test_a_2x_run_takes_the_registered_file_and_equals_the_engine_run(
    client2x: tuple[TestClient, Settings],
    project_maker: Callable[[TestClient], str],
    job_waiter: Callable[..., dict[str, Any]],
    tmp_path: Path,
) -> None:
    client, s = client2x
    pid = project_maker(client)
    res = client.post(f"/api/projects/{pid}/runs", json={"draws": DRAWS, "seed": SEED})
    assert res.status_code == 202, res.text
    job = job_waiter(client, res.json()["id"], timeout_s=300)
    assert job["state"] == "done", job
    run_id = job["result"]["run_id"]
    want = resolve_fitted(list(s.counties), None)
    assert list(want) == ["12001"]
    detail = client.get(f"/api/projects/{pid}/runs/{run_id}").json()
    inputs = [i for i in detail["manifest"]["inputs"] if i["role"] == "fitted"]
    assert [(i["key"], i["sha256"]) for i in inputs] == list(want.items())
    # Live test 2026-11-30 BUG-30 (J3): the run's methods are the ones the Methods
    # tab marks default, and a 2.x run carries no legacy stamp
    shown = {
        r["slot"]: f"{r['id']}@{r['version']}"
        for r in client.get("/api/methods").json()["methods"]
        if r["default"]
    }
    assert detail["manifest"]["methods"] == shown
    assert detail["legacy_model"] is None
    rules = committed_path(s, store.read_project(s, pid), "1.0.0")
    engine = run_simulation(
        list(s.counties), [str(rules)], tmp_path / "engine", draws=DRAWS, seed=SEED,
        data=s.data_dir, assumptions=s.assumptions, fitted=want,
    )  # fmt: skip
    assert engine.name == run_id


def test_an_override_outside_the_registered_set_is_refused(
    client2x: tuple[TestClient, Settings],
    project_maker: Callable[[TestClient], str],
) -> None:
    client, _ = client2x
    pid = project_maker(client)
    res = client.post(f"/api/projects/{pid}/runs", json={"fitted": {"12001": "0" * 64}})
    assert res.status_code == 409, res.text
    assert res.json()["code"] == "fitted_refused"
    assert "not a registered fitted-parameter file" in res.json()["reason"]
    assert client.get("/api/jobs", params={"project_id": pid}).json() == [
        j
        for j in client.get("/api/jobs", params={"project_id": pid}).json()
        if j["kind"] != "run"
    ]


def test_a_badly_formed_override_is_a_422(
    client2x: tuple[TestClient, Settings],
    project_maker: Callable[[TestClient], str],
) -> None:
    client, _ = client2x
    pid = project_maker(client)
    for bad in ({"12001": "xyz"}, {"Alachua": "0" * 64}):
        res = client.post(f"/api/projects/{pid}/runs", json={"fitted": bad})
        assert res.status_code == 422, (bad, res.text)


def test_a_1x_run_takes_no_fitted_file(
    client2x: tuple[TestClient, Settings],
    project_maker: Callable[[TestClient], str],
    tmp_path: Path,
) -> None:
    _, s = client2x
    (tmp_path / "ws1").mkdir()
    one = dataclasses.replace(
        s,
        workspace=tmp_path / "ws1",
        assumptions=write_illustrative_assumptions(tmp_path / "illustrative.yaml"),
    )
    with TestClient(
        create_app(one), base_url="http://127.0.0.1", headers={"X-B2P-Client": "app"}
    ) as client:
        pid = project_maker(client)
        res = client.post(
            f"/api/projects/{pid}/runs", json={"fitted": {"12001": "0" * 64}}
        )
    assert res.status_code == 409, res.text
    assert res.json()["code"] == "fitted_refused"


def test_the_run_child_imports_the_engine_of_the_apis_own_tree(
    client2x: tuple[TestClient, Settings],
    project_maker: Callable[[TestClient], str],
    job_waiter: Callable[..., dict[str, Any]],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Every child runs python -I (PYTHONPATH ignored), so in a worktree or a checker
    copy it could import another tree's b2p and give another run hash than the
    API's own engine (lead checker 2026-11-22, run_fitted hash mismatch). The child
    code puts the API's engine folder first; a planted engine there proves the run
    child imports it."""
    from b2p_api import supervisor

    fake = tmp_path / "engine" / "b2p"
    fake.mkdir(parents=True)
    (fake / "__init__.py").write_text("", encoding="utf-8")
    (fake / "public.py").write_text(
        "def run_simulation(*a, **k):\n"
        "    raise ValueError('planted engine of the API tree')\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(supervisor, "engine_root", lambda: tmp_path / "engine")
    client, _ = client2x
    pid = project_maker(client)
    res = client.post(f"/api/projects/{pid}/runs", json={"draws": DRAWS, "seed": SEED})
    assert res.status_code == 202, res.text
    job = job_waiter(client, res.json()["id"], timeout_s=120)
    assert job["state"] == "failed", job
    assert "planted engine of the api tree" in job["error"]["reason"].lower()
