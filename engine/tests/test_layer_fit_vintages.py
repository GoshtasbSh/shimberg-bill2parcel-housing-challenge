# These tests check the fit-vintages layer (V20 WP2, W1-12): the H.15 bank prime rate
# of November t-1 and the NFIP policies in force at December 31 of t-1, Alachua, for
# origins 2020 to 2025, each a catalogue entry with its own data.lock row and a later
# as-of (both sources serve only their current revision). Session V20 made them; the
# files are synthetic, served from 127.0.0.1, and every number is a fixture.
import datetime as dt
import json
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pyarrow.parquet as pq
import pytest
from b2p import vintage as vt
from b2p.datalock import lock_path, read_lock, verify_lock
from b2p.registry import fetch_function, fetch_layer
from b2p.vintage import FIT, read_catalogue_file
from synth import REAL_LAYERS, copy_real_layers

YEARS = range(2019, 2025)
# Fixture prime rates in percent, November of each year (not real values).
PRIME = {y: 3.0 + 0.25 * (y - 2019) for y in YEARS}


def package(months: dict[str, str], series: str = "H15/H15/RIFSPBLP_N.M") -> bytes:
    """A synthetic DDP package: the label rows, then one line per month."""
    head = [
        '"Series Description","Federal funds effective rate","Prime rate"',
        '"Unit:","Percent:_Per_Year","Percent:_Per_Year"',
        '"Multiplier:","1","1"',
        '"Currency:","NA","NA"',
        f'"Unique Identifier: ","H15/H15/RIFSPFF_N.M","{series}"',
        '"Time Period","RIFSPFF_N.M","RIFSPBLP_N.M"',
    ]
    lines = [f"{m},1.00,{v}" for m, v in months.items()]
    return ("\n".join(head + lines) + "\n").encode("utf-8")


def h15_body() -> bytes:
    months = {f"{y}-{m:02d}": f"{PRIME[y] + (m - 11) * 0.01:.2f}"
              for y in YEARS for m in range(1, 13)}  # fmt: skip
    months["2024-12"] = "ND"
    return package(months)


def nfip_rows(year: int) -> list[dict[str, Any]]:
    """Two single-family policies and one RCBAP of 4 units in force at year end."""
    eff = f"{year}-06-01T00:00:00.000Z"
    end = f"{year + 1}-06-01T00:00:00.000Z"
    base = 400 + 10 * (year - 2019)
    return [
        {"censusGeoid": "12001000100", "occupancyType": 1, "policyCost": base,
         "policyCount": 1, "policyEffectiveDate": eff, "policyTerminationDate": end},
        {"censusGeoid": "12001000200", "occupancyType": 11, "policyCost": base + 100,
         "policyCount": 1, "policyEffectiveDate": eff, "policyTerminationDate": end},
        {"censusGeoid": "12001000300", "occupancyType": 15, "policyCost": 2000,
         "policyCount": 4, "policyEffectiveDate": eff, "policyTerminationDate": end},
    ] + (
        [{"censusGeoid": "12001000400", "occupancyType": 1, "policyCost": -225,
          "policyCount": 1, "policyEffectiveDate": eff,
          "policyTerminationDate": end}] if year == 2019 else []
    )  # fmt: skip


class Served(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        url = urlsplit(self.path)
        seen = self.server.seen  # type: ignore[attr-defined]
        if url.path == "/datadownload/Output.aspx":
            body, kind = h15_body(), "text/csv"
            bad = self.server.h15_bad  # type: ignore[attr-defined]
            self.server.h15_hits += 1  # type: ignore[attr-defined]
            if self.server.h15_hits <= bad:  # type: ignore[attr-defined]
                body = b"<html><body>The Data Download Program is busy</body></html>"
        elif url.path == "/api/open/v3/NfipPolicies":
            q = {k: v[0] for k, v in parse_qs(url.query).items()}
            seen.append(q)
            end = q["$filter"].split("policyEffectiveDate le '")[1][:10]
            assert "$orderby" not in q  # a past window is queried unsorted
            rows = nfip_rows(int(end[:4]))
            fips = q["$filter"].split("censusGeoid ge '")[1][:5]
            if fips != "12001":  # Step 2 A: another county gets its own tracts
                rows = [r | {"censusGeoid": fips + str(r["censusGeoid"])[5:]}
                        for r in rows][:1]  # fmt: skip
            start = q["$filter"].split("policyEffectiveDate gt '")[1][:10]
            span = (dt.date.fromisoformat(end) - dt.date.fromisoformat(start)).days
            over = self.server.fail_over  # type: ignore[attr-defined]
            if over is not None and span > over:  # a query too heavy for the server
                self.server.failed += 1  # type: ignore[attr-defined]
                self.send_error(self.server.fail_code)  # type: ignore[attr-defined]
                return
            rows = [r for r in rows  # the date range is served as asked
                    if start < str(r["policyEffectiveDate"])[:10] <= end]  # fmt: skip
            self.server.pages += 1  # type: ignore[attr-defined]
            body, kind = json.dumps({"NfipPolicies": rows}).encode(), "application/json"
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Last-Modified", "Sun, 15 Nov 2026 19:28:25 GMT")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: Any) -> None:
        return


@pytest.fixture(autouse=True)
def server(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Any]:
    monkeypatch.setenv("B2P_DATA_DIR", str(tmp_path / "data"))
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Served)
    httpd.seen = []  # type: ignore[attr-defined]
    httpd.h15_bad = 0  # type: ignore[attr-defined]
    httpd.h15_hits = 0  # type: ignore[attr-defined]
    httpd.pages = 0  # type: ignore[attr-defined]
    httpd.fail_over = None  # type: ignore[attr-defined]
    httpd.fail_code = 503  # type: ignore[attr-defined]
    httpd.failed = 0  # type: ignore[attr-defined]
    threading.Thread(target=httpd.serve_forever, args=(0.05,), daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"
    monkeypatch.setenv("B2P_FIT_VINTAGES_H15_BASE_URL", base)
    monkeypatch.setenv("B2P_FIT_VINTAGES_NFIP_BASE_URL", base)
    yield httpd
    httpd.shutdown()
    httpd.server_close()


def fetched(tmp_path: Path, name: str = "out") -> Path:
    out = tmp_path / name
    out.mkdir()
    fetch_function(FIT, REAL_LAYERS)(out, [11])
    return out / "co_no=11" / "part.parquet"


def _module() -> Any:
    return fetch_function(FIT, REAL_LAYERS).__globals__


def test_alachua_only() -> None:
    with pytest.raises(ValueError, match="Alachua only"):
        fetch_function(FIT, REAL_LAYERS)(Path("unused"), [11, 12])


def test_h15_package_reads_the_prime_column_and_skips_no_data_months() -> None:
    months = _module()["h15_months"](package({"2023-11": "8.50", "2023-12": "ND"}))
    assert months == {"2023-11": 8.5}


def test_h15_package_without_the_prime_series_is_refused() -> None:
    with pytest.raises(ValueError, match="RIFSPBLP_N.M"):
        _module()["h15_months"](package({"2023-11": "8.50"}, series="H15/H15/X"))


# The label rows of the live package as served on 2026-11-16 (the request of H15_PATH),
# cut to the federal funds and prime columns; the month values are fixtures.
LIVE_HEAD = [
    '"Series Description","Federal funds effective rate","Average majority prime rate '
    "charged by banks   on short-term loans to business,   quoted on an investment "
    'basis"',
    '"Unit:","Percent:_Per_Year","Percent:_Per_Year"',
    '"Multiplier:","1","1"',
    '"Currency:","NA","NA"',
    '"Unique Identifier: ","H15/H15/RIFSPFF_N.M","H15/H15/RIFSPBLP_N.M"',
    '"Time Period","RIFSPFF_N.M","RIFSPBLP_N.M"',
]


def test_h15_reads_the_live_2026_11_16_layout() -> None:
    body = "\n".join([*LIVE_HEAD, "2025-10,4.09,7.17", "2025-11,3.88,7.00"]) + "\n"
    months = _module()["h15_months"](body.encode("utf-8-sig"))
    assert months == {"2025-10": 7.17, "2025-11": 7.0}


def test_h15_finds_the_series_by_the_time_period_row_alone() -> None:
    body = "\n".join([LIVE_HEAD[0], LIVE_HEAD[5], "2025-11,3.88,7.00"]) + "\n"
    assert _module()["h15_months"](body.encode()) == {"2025-11": 7.0}


def test_h15_refusal_names_what_came_back() -> None:
    with pytest.raises(ValueError, match="got: <html>"):
        _module()["h15_months"](b"<html><body>busy</body></html>")


def _no_wait(monkeypatch: pytest.MonkeyPatch) -> Any:
    """One loaded fetch function whose retry wait is 0 s (each load is a new module)."""
    run = fetch_function(FIT, REAL_LAYERS)
    monkeypatch.setitem(run.__globals__, "H15_WAIT_S", 0.0)
    return run


def test_a_bad_h15_response_is_retried(
    tmp_path: Path, server: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = _no_wait(monkeypatch)
    server.h15_bad = 2
    out = tmp_path / "out"
    out.mkdir()
    run(out, [11])
    t = pq.read_table(out / "co_no=11" / "part.parquet").to_pylist()
    assert server.h15_hits == 3
    assert {r["input_id"] for r in t} >= {f"{FIT}-h15-prime-{y}" for y in YEARS}


def test_h15_gives_up_after_the_last_try(
    tmp_path: Path, server: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = _no_wait(monkeypatch)
    server.h15_bad = 99
    with pytest.raises(ValueError, match="RIFSPBLP_N.M"):
        run(tmp_path, [11])
    assert server.h15_hits == run.__globals__["H15_TRIES"] == 3


def test_each_year_is_one_entry_per_file_with_a_later_asof(tmp_path: Path) -> None:
    cat = read_catalogue_file(fetched(tmp_path))
    assert cat is not None and cat.skipped == []
    want = {(str(y), f) for y in YEARS for f in ("h15-prime", "nfip-flood")}
    assert {(v.vintage, v.file) for v in cat.inputs} == want
    assert {v.roll_year for v in cat.inputs} == set(YEARS)
    today = dt.date.today()
    assert {v.asof for v in cat.inputs} == {today}  # the fetch date, never back-dated
    assert all("later" in v.asof_evidence for v in cat.inputs)


def test_values_are_the_november_prime_and_the_window_aggregates(
    tmp_path: Path, server: Any
) -> None:
    t = pq.read_table(fetched(tmp_path)).to_pylist()
    got = {(r["input_id"], r["measure"]): r["value"] for r in t}
    for y in YEARS:
        assert got[(f"{FIT}-h15-prime-{y}", "prime_rate")] == pytest.approx(
            PRIME[y] / 100.0, abs=1e-12
        )
        base = 400 + 10 * (y - 2019)
        nf = f"{FIT}-nfip-{y}"
        assert got[(nf, "single_family_rows")] == 2  # the negative row left out
        assert got[(nf, "single_family_negative_rows")] == (1 if y == 2019 else 0)
        assert got[(nf, "multi_unit_negative_rows")] == 0
        assert got[(nf, "single_family_per_unit")] == pytest.approx(base + 50)
        assert got[(nf, "multi_unit_units")] == 4
        assert got[(nf, "multi_unit_per_unit")] == pytest.approx(500)
    ends = sorted(q["$filter"].split("policyEffectiveDate le '")[1][:10]
                  for q in server.seen)  # fmt: skip
    assert ends == [f"{y}-12-31" for y in YEARS]
    assert all("censusGeoid ge '12001'" in q["$filter"] for q in server.seen)


def test_a_full_nfip_page_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fetch = fetch_function(FIT, REAL_LAYERS)
    nfip = fetch.__globals__["_nfip"]()
    monkeypatch.setitem(fetch.__globals__, "_nfip", lambda: nfip)
    monkeypatch.setattr(nfip, "PAGE", 3)
    out = tmp_path / "out"
    out.mkdir()
    with pytest.raises(ValueError, match="whole page"):
        fetch(out, [11])


def _spread_rows(year: int) -> list[dict[str, Any]]:
    """Seven single-family policies on seven days of the window ending year end."""
    days = ("01-15", "03-02", "04-20", "06-01", "08-09", "10-30", "12-31")
    return [
        {"censusGeoid": f"1200100{i:02d}00", "occupancyType": 1,
         "policyCost": 400 + i, "policyCount": 1,
         "policyEffectiveDate": f"{year}-{d}T00:00:00.000Z",
         "policyTerminationDate": f"{year + 1}-{d}T00:00:00.000Z"}
        for i, d in enumerate(days)
    ]  # fmt: skip


def test_a_window_over_one_page_is_split_by_date_and_reads_every_row(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, server: Any
) -> None:
    # 2026-12-06: Broward (12011) filled a 10,000-row page. The window is asked again
    # in non-overlapping date halves until each fits: same rows, same shas.
    monkeypatch.setitem(globals(), "nfip_rows", _spread_rows)
    whole = read_catalogue_file(fetched(tmp_path, "whole"))
    asked = server.pages
    fetch = fetch_function(FIT, REAL_LAYERS)
    nfip = fetch.__globals__["_nfip"]()
    monkeypatch.setitem(fetch.__globals__, "_nfip", lambda: nfip)
    monkeypatch.setattr(nfip, "PAGE", 3)
    out = tmp_path / "split"
    out.mkdir()
    fetch(out, [11])
    split = read_catalogue_file(out / "co_no=11" / "part.parquet")
    assert whole is not None and split is not None
    assert [v.sha256 for v in split.inputs] == [v.sha256 for v in whole.inputs]
    assert [v.rows for v in split.inputs] == [v.rows for v in whole.inputs]
    assert server.pages - asked > 2 * len(YEARS)  # really split
    a = pq.read_table(tmp_path / "whole" / "co_no=11" / "part.parquet").to_pylist()
    b = pq.read_table(out / "co_no=11" / "part.parquet").to_pylist()
    assert a == b


def _failing(
    monkeypatch: pytest.MonkeyPatch, server: Any, over: int, code: int = 503
) -> Any:
    from b2p import download as dl

    monkeypatch.setattr(dl, "BACKOFF_S", 0.0)
    server.fail_over, server.fail_code = over, code
    return fetch_function(FIT, REAL_LAYERS)


def test_a_part_the_server_fails_is_split_and_reads_the_same_rows(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, server: Any
) -> None:
    # 2026-12-20: OpenFEMA answered 503 (its 60 s query limit) on a Brevard quarter
    # until the retries ran out. A part that fails is asked again as date halves:
    # the same rows and shas as the unfailed fetch, no duplicates, no gaps.
    monkeypatch.setitem(globals(), "nfip_rows", _spread_rows)
    whole = fetched(tmp_path, "whole")
    fetch = _failing(monkeypatch, server, over=100)
    out = tmp_path / "split"
    out.mkdir()
    fetch(out, [11])
    assert server.failed > 0  # the whole windows and the halves failed
    a = read_catalogue_file(whole)
    b = read_catalogue_file(out / "co_no=11" / "part.parquet")
    assert a is not None and b is not None
    assert [v.sha256 for v in b.inputs] == [v.sha256 for v in a.inputs]
    assert [v.rows for v in b.inputs] == [v.rows for v in a.inputs]
    assert all(v.rows == 7 for v in b.inputs if v.kind == "nfip-window")
    assert (
        pq.read_table(whole).to_pylist()
        == pq.read_table(out / "co_no=11" / "part.parquet").to_pylist()
    )


def test_a_server_that_keeps_failing_stops_at_the_smallest_part(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, server: Any
) -> None:
    from b2p.download import RETRIES, DownloadError

    fetch = _failing(monkeypatch, server, over=0)
    out = tmp_path / "out"
    out.mkdir()
    with pytest.raises(DownloadError, match="gave up"):
        fetch(out, [11])
    # 365, 182, 91, 45, 22 and 11 days: six parts, each tried RETRIES + 1 times
    assert server.failed == 6 * (RETRIES + 1)


def test_a_client_error_is_not_split(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, server: Any
) -> None:
    from b2p.download import DownloadError

    fetch = _failing(monkeypatch, server, over=0, code=400)
    out = tmp_path / "out"
    out.mkdir()
    with pytest.raises(DownloadError, match="HTTP 400"):
        fetch(out, [11])
    assert server.failed == 1


def test_a_refetch_gives_the_same_shas(tmp_path: Path) -> None:
    a = read_catalogue_file(fetched(tmp_path, "a"))
    b = read_catalogue_file(fetched(tmp_path, "b"))
    assert a is not None and b is not None
    assert [v.sha256 for v in a.inputs] == [v.sha256 for v in b.inputs]


def test_fetch_layer_writes_one_lock_row_per_entry_and_verifies(
    tmp_path: Path,
) -> None:
    layers = copy_real_layers(tmp_path / "layers")
    fetch_layer(FIT, [11], layers)
    rows = [r for r in read_lock(lock_path()).entries if r.source.startswith(FIT)]
    # the layer row plus one row per vintage object (as census-vintages)
    assert sorted(r.source for r in rows) == sorted(
        [FIT]
        + [f"{FIT}-h15-prime-{y}" for y in YEARS]
        + [f"{FIT}-nfip-{y}" for y in YEARS]
    )
    assert {r.licence_class for r in rows} == {"permissive"}
    assert verify_lock() == []


def test_each_origin_reads_its_t_minus_1_entries_and_names_them_later(
    tmp_path: Path,
) -> None:
    cat = read_catalogue_file(fetched(tmp_path))
    assert cat is not None
    for origin in range(2020, 2026):
        found, missing = vt.fit_for_origin(origin, {FIT: cat})
        assert missing == []
        assert {v.roll_year for v in found} == {origin - 1}
        assert sorted(v.file for v in found) == ["h15-prime", "nfip-flood"]
        for v in found:
            with pytest.raises(vt.LaterVintage):
                vt.require_before(v.input_id, v.asof, origin)


def test_an_origin_without_the_layer_names_both_inputs_missing() -> None:
    found, missing = vt.fit_for_origin(2021, {})
    assert found == []
    assert [m for m, _ in missing] == [
        f"{FIT} h15-prime 2020",
        f"{FIT} nfip-flood 2020",
    ]


def test_the_manifest_labels_the_excluded_negative_nfip_rows() -> None:
    from b2p.manifests import load_layer

    limits = " ".join(load_layer(REAL_LAYERS / FIT / "manifest.yaml").known_limits)
    assert "policyCost < 0" in limits and "_negative_rows" in limits
    assert "1 of 2,781" in limits and "-225 USD" in limits
    assert "nfip-policies still refuses them" in limits


# --- Step 2 session A (team lead 2026-11-28): any county on the statewide server ---


def test_each_county_gets_the_h15_rows_and_its_own_nfip_window(
    tmp_path: Path, server: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    alone = fetched(tmp_path, "alone")
    server.seen.clear()
    monkeypatch.setenv("B2P_STATEWIDE", "1")
    out = tmp_path / "two"
    out.mkdir()
    fetch_function(FIT, REAL_LAYERS)(out, [11, 12])
    a = pq.read_table(out / "co_no=11" / "part.parquet")
    assert a.equals(pq.read_table(alone))  # Alachua unchanged
    rows = pq.read_table(out / "co_no=12" / "part.parquet").to_pylist()
    assert {r["co_no"] for r in rows} == {12}
    got = {(r["input_id"], r["measure"]): r for r in rows}
    assert got[(f"{FIT}-h15-prime-2019", "prime_rate")]["value"] == pytest.approx(
        PRIME[2019] / 100.0, abs=1e-12
    )
    # the fixture serves Baker one single-family policy and no multi-unit one
    assert got[(f"{FIT}-nfip-2020", "single_family_rows")]["value"] == 1
    mu = got[(f"{FIT}-nfip-2020", "multi_unit_per_unit")]
    assert mu["value"] is None and "NOT FOUND" in mu["value_text"]
    filters = [q["$filter"] for q in server.seen]
    assert sum("censusGeoid ge '12003'" in f for f in filters) == len(YEARS)
    assert sum("censusGeoid ge '12001'" in f for f in filters) == len(YEARS)
