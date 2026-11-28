# These tests check the census-seq-vintages layer (V20 WP2, STATUS "V20 ACS 2018-2020
# (A2)"): the ACS 5-year B25031 and B25111 Alachua lines of 2018 to 2020 from the
# keyless sequence-based summary files, each a catalogue entry dated by its zip's
# Last-Modified, raw files deleted after parsing. Session V20 made them; the files are
# synthetic, served from 127.0.0.1, and every number is a fixture.
import hashlib
import io
import threading
import zipfile
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq
import pytest
from b2p import vintage as vt
from b2p.datalock import lock_path, read_lock, verify_lock
from b2p.registry import fetch_function, fetch_layer
from b2p.vintage import CENSUS, SEQ, Catalogue, SkippedVintage, read_catalogue_file
from synth import REAL_LAYERS, copy_real_layers

YEARS = (2018, 2019, 2020)
# Sequence numbers per year (2020 renumbered, as the real lookup files do).
SEQS = {
    2018: {"B25031": 113, "B25111": 118},
    2019: {"B25031": 112, "B25111": 117},  # as the real 2019 lookup (lead check)
    2020: {"B25031": 118, "B25111": 123},
}
START = {"B25031": 10, "B25111": 9}  # 1-based start positions (fixture)
CELLS = {"B25031": 7, "B25111": 11}
DATES = {
    2018: "Wed, 27 Nov 2019 09:58:00 GMT",
    2019: "Tue, 03 Nov 2020 13:21:00 GMT",
    2020: "Thu, 17 Mar 2022 07:38:00 GMT",
}
ALACHUA, OTHER = "0000013", "0000014"


def lookup(year: int) -> bytes:
    head = (
        "File ID,Table ID,Sequence Number,Line Number,Start Position,"
        "Total Cells in Table,Total Cells in Sequence,Table Title,Subject Area"
    )
    rows = [head]
    for table, seq in SEQS[year].items():
        rows.append(
            f"ACSSF,{table},{seq:04d},,{START[table]},{CELLS[table]} CELLS,,"
            f"TITLE,Housing"
        )
        rows.append(f"ACSSF,{table},{seq:04d},,,,,Universe: renters,")
    return ("\r\n".join(rows) + "\r\n").encode("latin-1")


def geo(year: int) -> bytes:
    def row(logrec: str, sumlev: str, county: str) -> str:
        return f"ACSSF,FL,{sumlev},00,{logrec},,,,,12,{county},,,05000US12{county}"

    rows = [
        row("0000001", "040", ""),
        row(ALACHUA, "050", "001"),
        row(OTHER, "050", "003"),
    ]
    return ("\n".join(rows) + "\n").encode("latin-1")


def value(year: int, table: str, i: int) -> int:
    return 800 + 100 * (year - 2018) + 10 * i + (5 if table == "B25111" else 0)


def seqzip(year: int, seq: int) -> bytes:
    """One sequence zip: e and m files, 30 cells after the 6 id fields; the table of
    this sequence sits at its start position, the rest is filler."""
    table = next(t for t, s in SEQS[year].items() if s == seq)
    lines = {}
    for kind in "em":
        out = []
        for logrec in (ALACHUA, OTHER):
            cells = ["1"] * 30
            for i in range(CELLS[table]):
                v = value(year, table, i + 1) if logrec == ALACHUA else 1
                cells[START[table] - 7 + i] = str(v if kind == "e" else v // 10)
            if kind == "e" and logrec == ALACHUA and table == "B25111":
                cells[START[table] - 7 + 1] = "."  # a suppressed cell
            ids = ["ACSSF", f"{year}{kind}5", "fl", "000", f"{seq:04d}", logrec]
            out.append(",".join(ids + cells))
        lines[f"{kind}{year}5fl{seq:04d}000.txt"] = "\n".join(out) + "\n"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, text in lines.items():
            z.writestr(zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0)), text)
    return buf.getvalue()


def routes() -> dict[str, tuple[bytes, str]]:
    files: dict[str, tuple[bytes, str]] = {}
    for y in YEARS:
        base = f"/{y}"
        lk = f"{base}/documentation/user_tools/ACS_5yr_Seq_Table_Number_Lookup.txt"
        files[lk] = (lookup(y), DATES[y])
        folder = (
            f"{base}/data/5_year_seq_by_state/Florida/"
            "All_Geographies_Not_Tracts_Block_Groups"
        )
        files[f"{folder}/g{y}5fl.csv"] = (geo(y), DATES[y])
        for seq in SEQS[y].values():
            files[f"{folder}/{y}5fl{seq:04d}000.zip"] = (seqzip(y, seq), DATES[y])
    return files


class Served(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        got = self.server.files.get(self.path)  # type: ignore[attr-defined]
        if got is None:
            self.send_error(404)
            return
        body, date = got
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Last-Modified", date)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: Any) -> None:
        return


@pytest.fixture(autouse=True)
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    folder = tmp_path / "data"
    monkeypatch.setenv("B2P_DATA_DIR", str(folder))
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Served)
    httpd.files = routes()  # type: ignore[attr-defined]
    threading.Thread(target=httpd.serve_forever, args=(0.05,), daemon=True).start()
    monkeypatch.setenv(
        "B2P_CENSUS_SEQ_VINTAGES_BASE_URL",
        f"http://127.0.0.1:{httpd.server_address[1]}",
    )
    yield folder
    httpd.shutdown()
    httpd.server_close()


def fetched(tmp_path: Path) -> Path:
    out = tmp_path / "out"
    out.mkdir()
    fetch_function(SEQ, REAL_LAYERS)(out, [11])
    return out / "co_no=11" / "part.parquet"


def test_alachua_only() -> None:
    with pytest.raises(ValueError, match="Alachua only"):
        fetch_function(SEQ, REAL_LAYERS)(Path("unused"), [11, 12])


def test_each_year_and_table_is_one_entry_dated_by_its_zip(tmp_path: Path) -> None:
    cat = read_catalogue_file(fetched(tmp_path))
    assert cat is not None and cat.skipped == []
    assert sorted((v.vintage, v.file) for v in cat.inputs) == sorted(
        (str(y), f"acs5-{t}") for y in YEARS for t in ("b25031", "b25111")
    )
    by = {(v.vintage, v.file): v for v in cat.inputs}
    assert by[("2018", "acs5-b25031")].asof.isoformat() == "2019-11-27"  # type: ignore[union-attr]
    assert by[("2020", "acs5-b25111")].asof.isoformat() == "2022-03-17"  # type: ignore[union-attr]
    assert all(v.kind == "acs-county-line" for v in cat.inputs)
    # the lookup of each year decides the sequence (2019 and 2020 renumber)
    for (vintage, file), v in by.items():
        seq = SEQS[int(vintage)][file.split("-")[1].upper()]
        assert v.url.endswith(f"{vintage}5fl{seq:04d}000.zip"), (vintage, file)
        assert v.details["sequence"] == seq


def test_values_are_the_alachua_row_at_the_lookup_position(tmp_path: Path) -> None:
    rows = pq.read_table(fetched(tmp_path)).to_pylist()
    got = {(r["input_id"], r["measure"]): (r["value"], r["value_text"]) for r in rows}
    for y in YEARS:
        for t in ("B25031", "B25111"):
            iid = f"{SEQ}-acs5-{t.lower()}-{y}"
            for i in range(1, CELLS[t] + 1):
                e, m = got[(iid, f"{t}_E{i:03d}")], got[(iid, f"{t}_M{i:03d}")]
                if t == "B25111" and i == 2:
                    assert e[0] is None and "NOT FOUND" in (e[1] or "")
                else:
                    assert e == (float(value(y, t, i)), None)
                assert m == (float(value(y, t, i) // 10), None)


def test_raw_files_are_deleted_after_parsing(tmp_path: Path, data: Path) -> None:
    fetched(tmp_path)
    left = (
        [p for p in (data / "tmp").rglob("*") if p.is_file()]
        if (data / "tmp").exists()
        else []
    )
    assert left == []


def test_fetch_layer_writes_one_lock_row_per_entry_and_verifies(tmp_path: Path) -> None:
    layers = copy_real_layers(tmp_path / "layers")
    fetch_layer(SEQ, [11], layers)
    rows = [r for r in read_lock(lock_path()).entries if r.source.startswith(SEQ)]
    # the layer row, one row per (year, table) zip, and (lead check WP2b) one row per
    # year for the lookup and for the geography file, each with its raw sha256
    assert sorted(r.source for r in rows) == sorted(
        [SEQ]
        + [f"{SEQ}-acs5-{t}-{y}" for y in YEARS for t in ("b25031", "b25111")]
        + [f"{SEQ}-lookup-{y}" for y in YEARS]
        + [f"{SEQ}-geo-{y}" for y in YEARS]
    )
    by = {r.source: r for r in rows}
    for y in YEARS:
        assert by[f"{SEQ}-lookup-{y}"].sha256 == hashlib.sha256(lookup(y)).hexdigest()
        assert by[f"{SEQ}-geo-{y}"].sha256 == hashlib.sha256(geo(y)).hexdigest()
        assert by[f"{SEQ}-geo-{y}"].url.endswith(f"g{y}5fl.csv")
        zip_sha = hashlib.sha256(seqzip(y, SEQS[y]["B25031"])).hexdigest()
        assert by[f"{SEQ}-acs5-b25031-{y}"].sha256 == zip_sha
    assert {r.licence_class for r in rows} == {"permissive"}
    assert verify_lock() == []


def test_a_changed_geo_file_sha_in_the_lock_is_reported(tmp_path: Path) -> None:
    from b2p.datalock import append_rows

    fetch_layer(SEQ, [11], copy_real_layers(tmp_path / "layers"))
    row = next(
        r for r in read_lock(lock_path()).entries if r.source == f"{SEQ}-geo-2019"
    )
    append_rows(lock_path(), [row.model_copy(update={"sha256": "b" * 64})])
    assert any(f"{SEQ}-geo-2019 12001: data.lock sha256" in p for p in verify_lock())


def test_a_file_over_the_cap_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fetch = fetch_function(SEQ, REAL_LAYERS)
    monkeypatch.setitem(fetch.__globals__, "MAX_BYTES", 100)
    out = tmp_path / "out"
    out.mkdir()
    with pytest.raises(Exception, match="100|bytes|large"):
        fetch(out, [11])


def _census_skipping_2018() -> Catalogue:
    return Catalogue(
        inputs=[],
        skipped=[
            SkippedVintage(
                layer=CENSUS,
                vintage="2018",
                file=f,
                reason="NOT FOUND: 404",
                url=None,
                bytes=None,
            )
            for f in ("acs5-b25031", "acs5-b25111")
        ],
    )


def test_census_for_origin_reads_the_sequence_layer_for_2018(tmp_path: Path) -> None:
    seq = read_catalogue_file(fetched(tmp_path))
    assert seq is not None
    found, missing = vt.census_for_origin(
        2020, {CENSUS: _census_skipping_2018(), SEQ: seq}
    )
    acs = sorted(
        (v.layer, v.file, v.vintage) for v in found if v.file.startswith("acs")
    )
    assert acs == [(SEQ, "acs5-b25031", "2018"), (SEQ, "acs5-b25111", "2018")]
    assert all(not m.startswith(f"{CENSUS} acs5") for m, _ in missing)


def test_a_vintage_in_both_layers_is_refused(tmp_path: Path) -> None:
    seq = read_catalogue_file(fetched(tmp_path))
    assert seq is not None
    twin = Catalogue(
        inputs=[v.model_copy(update={"layer": CENSUS}) for v in seq.inputs], skipped=[]
    )
    with pytest.raises(vt.DuplicateVintage, match="both"):
        vt.census_for_origin(2020, {CENSUS: twin, SEQ: seq})


# --- Step 2 session A (team lead 2026-11-28): any county on the statewide server ---


def test_two_counties_get_their_own_rows_and_alachua_is_unchanged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "a").mkdir()
    alone = fetched(tmp_path / "a")
    monkeypatch.setenv("B2P_STATEWIDE", "1")
    out = tmp_path / "two"
    out.mkdir()
    fetch_function(SEQ, REAL_LAYERS)(out, [11, 12])
    assert pq.read_table(out / "co_no=11" / "part.parquet").equals(pq.read_table(alone))
    part = out / "co_no=12" / "part.parquet"
    rows = pq.read_table(part).to_pylist()
    assert {r["co_no"] for r in rows} == {12}
    got = {(r["input_id"], r["measure"]): r["value"] for r in rows}
    assert got[(f"{SEQ}-acs5-b25031-2018", "B25031_E001")] == 1.0  # Baker's fixture row
    cat = read_catalogue_file(part)
    assert cat is not None
    assert {v.details["logrecno"] for v in cat.inputs} == {OTHER}


def test_a_county_without_a_geography_row_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("B2P_STATEWIDE", "1")
    out = tmp_path / "three"
    out.mkdir()
    with pytest.raises(ValueError, match="0 county 005 county rows"):
        fetch_function(SEQ, REAL_LAYERS)(out, [11, 13])
