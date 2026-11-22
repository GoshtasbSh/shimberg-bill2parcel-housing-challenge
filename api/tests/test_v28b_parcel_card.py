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


def test_a_1x_run_folder_has_no_card(settings: Settings, tmp_path: Path) -> None:
    import json

    from b2p_api.parcels import lot_card

    folder = tmp_path / ("a" * 64)
    folder.mkdir()
    manifest = {"assumptions": {"id": "x", "version": "1.6.0", "hash": "0" * 64}}
    (folder / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    assert lot_card(settings, folder, 11, "anything") is None
