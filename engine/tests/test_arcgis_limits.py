# These tests check the limits b2p.arcgis puts on a hostile or broken ArcGIS server.
# Session 03 made them; a synthetic layer on 127.0.0.1 trickles, pads or stalls pages.
import json
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest
from b2p import arcgis
from b2p import download as dl
from b2p.arcgis import MAX_INFO_BYTES, layer_info, query_features
from b2p.download import DownloadError, download
from synth import Routes, local_server

LAYER = "/arcgis/rest/services/Syn/FeatureServer/0"
INFO = {
    "name": "Synthetic",
    "maxRecordCount": 4,
    "objectIdField": "OBJECTID",
    "fields": [{"name": "OBJECTID", "type": "esriFieldTypeOID"}],
    "advancedQueryCapabilities": {"supportsPagination": True},
}


def feature(
    i: int, pad: int = 0, extra: dict[str, Any] | None = None
) -> dict[str, Any]:
    props = {"OBJECTID": i + 1, "ZONE": "X" * pad} | (extra or {})
    return {"type": "Feature", "properties": props, "geometry": None}


class Hostile(Routes):
    """Answers like an ArcGIS layer, with the misbehaviour named in the state dict."""

    def do_GET(self) -> None:
        state: dict[str, Any] = self.server.routes  # type: ignore[attr-defined]
        parts = urlsplit(self.path)
        query = {k: v[0] for k, v in parse_qs(parts.query).items()}
        state["pages"] = state.get("pages", 0) + ("resultOffset" in query)
        if parts.path == LAYER:
            body: Any = INFO | state.get("info_extra", {})
        elif query.get("returnCountOnly") == "true":
            body = {"count": state["count"]}
        else:
            start = int(query["resultOffset"])
            size = min(int(query["resultRecordCount"]), state.get("cap", 10**9))
            size = state.get("long") or min(size, state["count"] - start)
            extra = state.get("extra")
            page = [feature(start + j, state.get("pad", 0), extra) for j in range(size)]
            body = {"type": "FeatureCollection", "features": page}
            if state.get("flag") and start + size < state["count"]:
                body["properties"] = {"exceededTransferLimit": True}
            time.sleep(state.get("sleep", 0))
        data = json.dumps(body).encode()
        if state.get("drip") == ("count" if "returnCountOnly" in query else parts.path):
            self.drip(data)
            return
        if "resultOffset" in query and state.get("cut"):
            self.send_response(200)
            self.send_header("Content-Length", str(len(data) + 10_000))
            self.end_headers()
            self.wfile.write(data[: len(data) // 2])
            return
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def drip(self, data: bytes) -> None:
        """Send data one byte every 0.05 seconds, under a true Content-Length."""
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        try:
            for byte in data:
                self.wfile.write(bytes([byte]))
                self.wfile.flush()
                time.sleep(0.05)
        except OSError:
            return


@pytest.fixture(autouse=True)
def no_backoff(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(dl, "BACKOFF_S", 0.0)


@pytest.fixture
def state() -> dict[str, Any]:
    return {"count": 10}


@pytest.fixture
def base(state: dict[str, Any]) -> Iterator[str]:
    with local_server(state, Hostile) as url:  # type: ignore[arg-type]
        yield url + LAYER


def query(base: str, root: Path, **options: Any) -> list[dict[str, Any]]:
    return query_features(
        base, "1=1", ["ZONE"], root=root, allow_local_http=True, **options
    )


def test_query_accepts_short_pages_that_report_the_transfer_limit(
    base: str, state: dict[str, Any], tmp_path: Path
) -> None:
    state["cap"], state["flag"] = 3, True
    assert len(query(base, tmp_path)) == 10


def test_query_refuses_a_short_page_without_the_transfer_limit_before_the_end(
    base: str, state: dict[str, Any], tmp_path: Path
) -> None:
    state["cap"] = 1
    with pytest.raises(ValueError, match="fewer than"):
        query(base, tmp_path)
    assert state["pages"] == 1


def test_query_stops_after_the_pages_the_count_needs_plus_two(
    base: str, state: dict[str, Any], tmp_path: Path
) -> None:
    state["count"], state["cap"], state["flag"] = 40, 1, True
    with pytest.raises(ValueError, match="pages"):
        query(base, tmp_path)
    assert state["pages"] == 12  # ceil(40 / 4) + 2


def test_query_refuses_pages_whose_bytes_together_pass_the_budget(
    base: str, state: dict[str, Any], tmp_path: Path
) -> None:
    state["pad"] = 10_000
    with pytest.raises(ValueError, match="budget"):
        query(base, tmp_path, max_total_bytes=60_000)
    assert list((tmp_path / "tmp").iterdir()) == []


def test_query_refuses_to_go_on_once_its_time_limit_passes(
    base: str, state: dict[str, Any], tmp_path: Path
) -> None:
    state["sleep"] = 0.3
    with pytest.raises(ValueError, match="max_seconds"):
        query(base, tmp_path, max_seconds=0.5)
    assert state["pages"] < 3


@pytest.mark.parametrize("slow", [LAYER, "count"])
def test_query_counts_its_time_limit_from_before_the_description_and_count(
    slow: str, base: str, state: dict[str, Any], tmp_path: Path
) -> None:
    state["drip"] = slow
    began = time.monotonic()
    with pytest.raises(ValueError, match="max_seconds"):
        query(base, tmp_path, max_seconds=0.5)
    assert time.monotonic() - began < 3


def test_layer_info_refuses_a_description_over_its_byte_cap(
    base: str, state: dict[str, Any], tmp_path: Path
) -> None:
    state["info_extra"] = {"pad": "x" * MAX_INFO_BYTES}
    with pytest.raises(DownloadError, match="limit"):
        layer_info(base, root=tmp_path, allow_local_http=True)


def test_query_refuses_a_feature_carrying_a_property_it_did_not_ask_for(
    base: str, state: dict[str, Any], tmp_path: Path
) -> None:
    state["extra"] = {"x": [{}] * 1_000}
    with pytest.raises(ValueError, match="did not ask for"):
        query(base, tmp_path)


def test_query_refuses_a_requested_property_that_is_not_a_plain_value(
    base: str, state: dict[str, Any], tmp_path: Path
) -> None:
    state["extra"] = {"ZONE": {"a": 1}}
    with pytest.raises(ValueError, match="plain value"):
        query(base, tmp_path)


def test_query_refuses_a_page_longer_than_the_page_size_before_keeping_it(
    base: str, state: dict[str, Any], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    kept: list[Any] = []
    monkeypatch.setattr(arcgis, "_compact", lambda *args: kept.append(args) or [])
    state["long"] = 9  # the page size is 4 (maxRecordCount)
    with pytest.raises(ValueError, match="more than the 4 asked for"):
        query(base, tmp_path)
    assert kept == []


def test_query_refuses_a_page_of_more_json_tokens_than_the_cap(
    base: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(arcgis, "MAX_JSON_TOKENS", 50)  # the description holds 34
    with pytest.raises(ValueError, match="JSON tokens"):
        query(base, tmp_path)


def test_a_page_cut_short_leaves_no_part_file_in_the_tmp_folder(
    base: str, state: dict[str, Any], tmp_path: Path
) -> None:
    state["cut"] = True
    with pytest.raises(DownloadError):
        query(base, tmp_path)
    assert list((tmp_path / "tmp").iterdir()) == []


class Drip(Routes):
    """Announces 1,000 bytes and sends one byte every 0.1 seconds."""

    def do_GET(self) -> None:
        self.send_response(200)
        self.send_header("Content-Length", "1000")
        self.end_headers()
        try:
            for _ in range(1000):
                self.wfile.write(b"x")
                self.wfile.flush()
                time.sleep(0.1)
        except OSError:
            return


def test_download_stops_a_slow_drip_at_its_deadline(tmp_path: Path) -> None:
    with local_server({}, Drip) as url:
        began = time.monotonic()
        with pytest.raises(DownloadError, match="deadline"):
            download(
                url + "/f",
                tmp_path / "f.bin",
                root=tmp_path,
                max_bytes=10_000,
                allow_local_http=True,
                deadline=began + 0.5,
            )
    assert time.monotonic() - began < 3
