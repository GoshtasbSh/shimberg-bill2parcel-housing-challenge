"""Tests of the A1-7 parcel card on a 2.x run (V28b WP3): GET
/runs/{id}/parcels/{co_no}/{parcel_id} carries a card with the A1-7 line, the uncapped
label, each side's yearly chance and five-year homes with p10 to p90 and its options,
the priced options per side, and What changed here and why (A2-8); no response of
the search or the card holds an owner field. Session V28b made them; the store is the
synthetic sample and the assumption set illustrative, never real."""

import dataclasses
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
import yaml
from b2p.public import A17_LINE, UNCAPPED_LABEL
from b2p_api.app import RECORDINGS, Settings, create_app
from fastapi.testclient import TestClient
from synth_store import ILLUSTRATIVE_CHANGES

V2 = Path(__file__).resolve().parents[2] / "assumptions" / "fl-2026q3-v2.yaml"
DRAWS, SEED = 1024, 42  # the registered Alachua file's draw frame (64 points x 16)


@pytest.fixture
def client2x(
    settings: Settings,
    sample_store: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[tuple[TestClient, Settings]]:
    content = yaml.safe_load(V2.read_text(encoding="utf-8"))
    for item in content["assumptions"]:
        change = ILLUSTRATIVE_CHANGES.get(item["key"])
        if isinstance(change, dict):
            item.update(change)
        elif change is not None:
            item["value"] = change
    aset = tmp_path / "illustrative-v2.yaml"
    aset.write_text(yaml.safe_dump(content, sort_keys=False), encoding="utf-8")
    monkeypatch.setenv("B2P_DATA_DIR", str(sample_store))
    s = dataclasses.replace(
        settings, data_dir=sample_store, assumptions=aset, recordings_dir=RECORDINGS
    )
    with TestClient(
        create_app(s), base_url="http://127.0.0.1", headers={"X-B2P-Client": "app"}
    ) as c:
        yield c, s


OWNER = ("owner", "own_", "fidu", "mail", "homestead")


def keys_of(x: Any) -> set[str]:
    if isinstance(x, dict):
        return set(x) | {k for v in x.values() for k in keys_of(v)}
    if isinstance(x, list):
        return {k for v in x for k in keys_of(v)}
    return set()


def test_the_2x_parcel_card(
    client2x: tuple[TestClient, Settings],
    project_maker: Callable[[TestClient], str],
    job_waiter: Callable[..., dict[str, Any]],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    client, _ = client2x
    pid = project_maker(client)
    res = client.post(f"/api/projects/{pid}/runs", json={"draws": DRAWS, "seed": SEED})
    assert res.status_code == 202, res.text
    job = job_waiter(client, res.json()["id"], timeout_s=300)
    assert job["state"] == "done", job
    run = job["result"]["run_id"]
    base = f"/api/projects/{pid}/runs/{run}/parcels"
    hits = client.get(base, params={"q": "00"}).json()
    assert hits, "the synthetic sample has parcel ids with 00"
    for h in hits:
        assert not any(o in k.lower() for k in h for o in OWNER), h
    scenario = client.get(f"/api/projects/{pid}/runs/{run}").json()["manifest"][
        "scenarios"
    ][0]
    first = hits[0]
    got = client.get(
        f"{base}/{first['co_no']}/{first['parcel_id']}",
        params={"scenario": scenario, "summary": "false"},
    )
    assert got.status_code == 200, got.text
    body = got.json()
    assert not any(o in k.lower() for k in keys_of(body) for o in OWNER)
    card = body["card"]
    assert card["line"] == A17_LINE
    assert card["label"] == UNCAPPED_LABEL
    assert card["place"]["county_fips"] == "12001"
    sides = {(s["scenario"], s["side"]) for s in card["sides"]}
    assert ("today", "today") in sides and any(s[1] == "bill" for s in sides)
    for s in card["sides"]:
        for band in ("yearly_chance", "homes_5y", "adu_5y"):
            b = s[band]
            assert b["p10"] <= b["median"] <= b["p90"], (band, b)
        assert 0 <= s["yearly_chance"]["p90"] <= 1
        assert all(0 <= o["g_positive_share"] <= 1 for o in s["options"])
    assert {(f["scenario"], f["side"]) for f in card["facts"]} == sides
    assert [c["scenario"] for c in card["changes"]] == [
        s for s, side in sorted(sides) if side == "bill"
    ]
    for ch in card["changes"]:
        assert isinstance(ch["in_scope"], bool)
        for c in ch["changes"]:
            assert c["rules"] or c["today_kind"] in ("PROXY", "NOT FOUND"), c
            assert c["direction"] is None
    assert body["card_note"] is None

    # The run's demand-limited label (plan Q1): on the bill side of a one-county
    # run it is the state row's (that county's); today has none.
    detail = client.get(f"/api/projects/{pid}/runs/{run}").json()
    want = {r["scenario"]: r.get("demand_limited_label") for r in detail["state"]}
    for side in card["sides"]:
        got = side["demand_limited_label"]
        assert got == (want.get(side["scenario"]) if side["side"] == "bill" else None)
    import types

    from b2p_api import parcels as pmod
    from b2p_api.runs import _STATE

    folder = Path(".")  # _results is planted below, so no file is read
    rows = _STATE.validate_python(detail["state"])
    planted = [
        r.model_copy(update={"demand_limited": True, "ceiling_binds_share": 0.9,
                             "demand_limited_label": "planted demand-limited label"})
        for r in rows
    ]  # fmt: skip
    monkeypatch.setattr(pmod, "_results", lambda *_a: planted)
    one = types.SimpleNamespace(counties=[11])
    assert set(pmod._demand_labels(folder, one, 11).values()) == {
        "planted demand-limited label"
    }
    two = types.SimpleNamespace(counties=[11, 1])
    assert pmod._demand_labels(folder, two, 11) == {}
    labelled = client.get(
        f"{base}/{first['co_no']}/{first['parcel_id']}",
        params={"scenario": scenario, "summary": "false"},
    ).json()["card"]
    for side in labelled["sides"]:
        assert side["demand_limited_label"] == (
            "planted demand-limited label" if side["side"] == "bill" else None
        )
    monkeypatch.undo()

    # An engine refusal of the card (lead checker 2026-11-22): every kind maps to a
    # clean card_note, never a 500, and the option results of the inspector stay.
    import pyarrow as pa
    from b2p_api import parcels

    # Hosted mode (lead checker 2026-11-22): no server path and no value reaches the
    # client; the note names only the error type, or says the inputs changed.
    server_path = "/srv/b2p/private/rules/alachua.yaml"
    a_value = "max_units=7.25"
    cases = [
        KeyError(a_value),
        pa.lib.ArrowKeyError(server_path),
        OSError(2, "No such file or directory", server_path),
        RuntimeError(server_path),
        AttributeError(a_value),
        ZeroDivisionError(a_value),
        ValueError(f"bad value {a_value} in {server_path}"),
        ValueError(
            f"refused: run x rules or baseline changed: ['rules: {server_path}']"
        ),
    ]
    for exc in cases:

        def refuse(*_a: Any, _e: BaseException = exc, **_k: Any) -> Any:
            raise _e

        monkeypatch.setattr(parcels, "lot_outlook", refuse)
        bad = client.get(
            f"{base}/{first['co_no']}/{first['parcel_id']}",
            params={"scenario": scenario, "summary": "false"},
        )
        assert bad.status_code == 200, (exc, bad.text)
        assert server_path not in bad.text and a_value not in bad.text, bad.text
        # A1-2: the server log names the type only, never the exception's text.
        assert server_path not in caplog.text and a_value not in caplog.text
        assert "/srv" not in bad.text
        out = bad.json()
        assert out["card"] is None
        assert out["results"] == body["results"]
        assert out["not_computed"] == body["not_computed"]
        if "rules or baseline changed" in str(exc):
            assert out["card_note"] == parcels.CARD_CHANGED
        else:
            assert out["card_note"] == parcels.CARD_UNREADABLE.format(
                type(exc).__name__
            )


def test_a_1x_run_folder_has_no_card(settings: Settings, tmp_path: Path) -> None:
    import json

    from b2p_api.parcels import lot_card

    folder = tmp_path / ("a" * 64)
    folder.mkdir()
    manifest = {"assumptions": {"id": "x", "version": "1.6.0", "hash": "0" * 64}}
    (folder / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    assert lot_card(settings, folder, 11, "anything") is None


def test_two_runs_on_one_app_do_not_share_draws(
    client2x: tuple[TestClient, Settings],
    project_maker: Callable[[TestClient], str],
    job_waiter: Callable[..., dict[str, Any]],
) -> None:
    """The per-run lot cache is keyed by the run folder (lead checker 2026-11-22):
    two runs of one app (the registered fit pins seed 42 and 1024 draws, so they
    differ by their benchmarks) get their own draws and folders, and a second card
    of a run reuses its entry."""
    from b2p_api import parcels
    from b2p_api.runs import DEFAULT_SCENARIOS, project_run

    client, s = client2x
    pid = project_maker(client)
    folders, ids = [], []
    for bench in ([], [DEFAULT_SCENARIOS[0]]):
        res = client.post(
            f"/api/projects/{pid}/runs",
            json={"draws": DRAWS, "seed": SEED, "benchmarks": bench},
        )
        assert res.status_code == 202, res.text
        job = job_waiter(client, res.json()["id"], timeout_s=300)
        assert job["state"] == "done", (bench, job.get("error"))
        run = job["result"]["run_id"]
        _, folder, _ = project_run(s, pid, run)
        folders.append(folder)
        ids.append(run)
    assert ids[0] != ids[1] and folders[0] != folders[1]
    one, two = (parcels._lot_ctx(s, f) for f in folders)
    assert one is not two and one.u is not two.u
    assert [str(one.manifest.run_id), str(two.manifest.run_id)] == ids
    assert one.manifest.scenarios != two.manifest.scenarios
    assert all(d.is_relative_to(folders[0]) for d in one.dets)
    assert all(d.is_relative_to(folders[1]) for d in two.dets)
    assert parcels._lot_ctx(s, folders[0]) is one
    assert parcels._lot_ctx(s, folders[1]) is two
