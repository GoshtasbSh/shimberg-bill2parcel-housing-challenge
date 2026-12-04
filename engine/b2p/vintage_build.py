"""This module builds the backtest input set of each origin t (06-DESIGN D-1.38) for
Alachua: the DOR Map Data {t-1}F parcel set joined to the current NAL, parcels built in
t-1 or later rolled back to land only, values rescaled to the Data Book level of t-1,
and a protocol naming every input with its as-of and the sample label. Session V15 made
it.

Inputs come only through b2p.vintage: inputs_with_label (the labelled path, team lead
option b) or inputs_for_origin (strict). Data Book rows are read only for an accepted
workbook and only from its read sheets (vintage.SHEETS_READ, lead option i). The NAL
is read by a column allow-list, so owner and name fields are never read (D-2.3).

Rules (every derived value is labelled `estimate`):
- parcel_id: a Map Data id "NNNNN NNN NNN" (2015F writes spaces) becomes "NNNNN-NNN-NNN"
  as in the NAL; "0", "1", blank, "<Null>"/"Null" (any case) and null have no id and
  are counted as unusable;
  any other spelling is kept as written (it then matches nothing and is reported).
- rollback (round 3, lead 2026-11-09, STATUS "V15 rollback cutoff"): a matched parcel
  with ACT_YR_BLT >= t-1 (the {t-1}F roll year, as the PIN set and the Data Book year;
  V16 counts no parcel built in t-1 as an origin-t build or miss) has just value =
  LND_VAL and its building fields cleared (no_buldng 0, no_res_unts 0, tot_lvg_area 0,
  act_yr_blt and eff_yr_blt null, dor_uc the vacant code of its DOR group (VACANT_NOTE;
  null for a group with none) with the current code kept in dor_uc_current). The fit
  years use this same rule (b2p.fit_year imports it; lead 2026-11-16, V26 WP1).
- rescale (team lead 2026-11-09): ratio = Data Book "{t-1} Real Property Just Value"
  (sheet Just Value All Property Types, Alachua row) / the sum of jv_current (after
  rollback) over the matched parcels of the set, so sum(jv_t) hits the Data Book level
  within rounding; jv_t = round(jv_current x ratio) half away from zero, lnd_val_t
  likewise.
- prior roll (V15 round 2): when nal-prior-dor holds the {t-1}F roll, its attributes
  replace the current NAL and no parcel is rolled back; its as-of joins the label
  (labelled path), the strict path refuses a later one, prior_nal=False keeps the
  rollback. Either way the protocol compares the rollback estimate with the real roll
  (agreement).
- label (D-1.8): an origin with a missing pre-registered input (an absent Census or
  fit-vintages vintage, V20) is pseudo-out-of-sample naming it apart from the later
  inputs.
- lost teardown buildings (flag teardown_flag): "absent_from_current" when a {t-1}F
  parcel id is not in the current NAL (split, merged or retired since; whatever stood
  on it at t-1 is not reconstructed), and "rollback_multi_building" when a rolled-back
  parcel lists more than one building now (its older buildings are cleared with the new
  one). A one-building teardown and rebuild on a parcel that kept its id cannot be
  seen without a prior-year NAL (NOT FOUND on the portal's Tax Roll Data Files, V11b),
  so it is not counted; the protocol says so.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.compute as pc  # type: ignore[import-untyped]
import pyarrow.parquet as pq  # type: ignore[import-untyped]

from b2p import vintage as vt
from b2p.datalock import Pin, layer_dir, pinned
from b2p.io import atomic_path, atomic_write
from b2p.store import open_duckdb

if TYPE_CHECKING:
    import duckdb

ALACHUA = 11  # the default county (A3); any county via co_no=
SEALED = tuple(range(2020, 2026))  # the sealed backtest origins (D-1.38)
NAL = "nal-dor"
# The NAL columns the builder reads; nothing else is selected (owner and name fields
# are never read, D-2.3).
NAL_COLUMNS = (
    "parcel_id", "dor_uc", "jv", "lnd_val", "lnd_sqfoot", "tot_lvg_area",
    "act_yr_blt", "eff_yr_blt", "no_res_unts", "no_buldng", "homestead", "tax_auth_cd",
)  # fmt: skip
_DROPPED = re.compile(r"own|name|mail", re.IGNORECASE)
_SPACED = re.compile(r"\d{5} \d{3} \d{3}")
# No-id placeholders, compared trimmed and lower-cased. Map Data PIN .dbf: 2024F writes
# "Null" (6 rows), 2020F has "1" (10 rows) and 2021F "1" (1 row) (checker 2026-11-09).
_NO_ID = ("", "0", "1", "<null>", "null")
TEARDOWN_NOTE = (
    "counted: absent_from_current and rollback_multi_building; a one-building "
    "teardown and rebuild on a parcel that kept its id is NOT FOUND without a "
    "prior-year NAL (prior_nal.agreement counts it where the {t-1}F roll exists)"
)
PRIOR_NOTE = (
    "absent_from_current means absent from the attributes roll (the prior {t-1}F "
    "roll when used); no parcel is rolled back on a prior roll"
)


def parcel_id(raw: str | None) -> str | None:
    """Return the NAL spelling of a Map Data PARCELNO, None when it has no id."""
    if raw is None or raw.strip().lower() in _NO_ID:
        return None
    text = raw.strip()
    return text.replace(" ", "-") if _SPACED.fullmatch(text) else text


_ID_SQL = (
    "CASE WHEN parcel_id IS NULL OR lower(trim(parcel_id)) IN "
    f"({', '.join(repr(x) for x in _NO_ID)}) THEN NULL "
    "WHEN regexp_full_match(trim(parcel_id), '[0-9]{5} [0-9]{3} [0-9]{3}') "
    "THEN replace(trim(parcel_id), ' ', '-') ELSE trim(parcel_id) END"
)


@dataclass(frozen=True)
class OriginSet:
    """One origin's parcel table and protocol (the deterministic artifact)."""

    origin: int
    parcels: pa.Table
    protocol: dict[str, Any]


def _part(layer: str, data: Path, pin: Pin, co_no: int = ALACHUA) -> Path:
    path = layer_dir(layer, data, pin) / f"co_no={co_no}" / "part.parquet"
    if not path.is_file():
        name = "Alachua" if co_no == ALACHUA else f"county {co_no}"
        raise FileNotFoundError(f"{layer}: no {name} partition at {path}")
    return path


def _asof_text(asof: vt.AsOf | None) -> str:
    return asof.isoformat() if isinstance(asof, dt.date) else vt.NOT_FOUND


def _databook_cells(
    con: duckdb.DuckDBPyConnection,
    path: Path,
    accepted: list[vt.VintageInput],
    co_no: int = ALACHUA,
) -> dict[tuple[str, str, str], dict[str, Any]]:
    """Return the read-sheet cells of the accepted Data Book workbooks (B3): each row's
    sheet as-of must equal the catalogue's, else the layer is inconsistent (raise)."""
    books = {v.file: v for v in accepted if v.kind == "databook"}
    cells: dict[tuple[str, str, str], dict[str, Any]] = {}
    for file, item in books.items():
        sheets = vt.SHEETS_READ[file]
        dates = {s.sheet: s.asof for s in item.sheets}
        sql = (
            "SELECT sheet, header, value, value_text, source_cell, as_of "  # noqa: S608
            f"FROM {_scan(path)} WHERE co_no = ? AND data_year = ? AND file = ? "
            "AND list_contains(?, sheet) ORDER BY sheet, header"
        )
        rows = con.execute(
            sql,
            [co_no, item.roll_year, file, list(sheets)],
        ).fetchall()
        for sheet, header, value, text, cell, asof in rows:
            want = dates.get(sheet, vt.NOT_FOUND)
            have = asof if asof is not None else vt.NOT_FOUND
            if have != want:
                raise ValueError(
                    f"{item.input_id}#{sheet}: row as-of {have} but the catalogue "
                    f"says {want}"
                )
            cells[(file, sheet, header)] = {
                "value": value, "value_text": text, "cell": cell,
                "id": f"{item.input_id}#{sheet}", "url": item.url,
            }  # fmt: skip
    return cells


def _cell(
    cells: dict[tuple[str, str, str], dict[str, Any]], file: str, header: str
) -> dict[str, Any]:
    sheet = vt.SHEETS_READ[file][0]
    got = cells.get((file, sheet, header))
    if got is None:
        return {"value": None, "status": vt.NOT_FOUND, "sheet": sheet, "header": header}
    return {**got, "sheet": sheet, "header": header, "label": "official"}


def _census(
    con: duckdb.DuckDBPyConnection,
    data: Path,
    pin: Pin,
    items: list[vt.VintageInput],
    layer: str = vt.CENSUS,
    co_no: int = ALACHUA,
) -> dict[str, dict[str, float | None]]:
    """The measures of each read vintage input of a tidy vintage layer (census,
    fit-vintages), by input id."""
    if not items:
        return {}
    path = _part(layer, data, pin, co_no)
    out: dict[str, dict[str, float | None]] = {}
    rows = con.execute(
        f"SELECT input_id, measure, value FROM {_scan(path)} "  # noqa: S608
        "WHERE list_contains(?, input_id) ORDER BY input_id, measure",
        [[i.input_id for i in items]],
    ).fetchall()
    for iid, measure, value in rows:
        out.setdefault(iid, {})[measure] = value
    return out


VACANT_NOTE = (
    "rolled-back dor_uc: the vacant code of the DOR group (000 residential 000-009, "
    "010 commercial 010-039, 040 industrial 040-049, 070 institutional 070-079, 080 "
    "governmental 080-089; layers/zoning-proxy/lookup.yaml, DOR 2026 NAL Users "
    "Guide); agricultural and miscellaneous groups have none (null, counted); estimate"
)
# DOR group -> its vacant code (first code of the group, lookup.yaml)
_VACANT = ((0, 9, "000"), (10, 39, "010"), (40, 49, "040"), (70, 79, "070"),
           (80, 89, "080"))  # fmt: skip


def vacant_code(code: str | None) -> str | None:
    """Return the DOR vacant code of a 3-digit use code's group, None when the group
    has none or the code is not 3 digits."""
    if code is None or len(code) != 3 or not code.isdigit():
        return None
    n = int(code)
    return next((v for lo, hi, v in _VACANT if lo <= n <= hi), None)


# The same rule in SQL ({col} is the code column); a test pins it to vacant_code.
_VACANT_SQL = (
    "CASE WHEN NOT coalesce(regexp_full_match({col}, '[0-9][0-9][0-9]'), false) "
    "THEN NULL "
    + " ".join(
        f"WHEN TRY_CAST({{col}} AS INTEGER) BETWEEN {lo} AND {hi} THEN '{v}'"
        for lo, hi, v in _VACANT
    )
    + " END"
)

# Statewide id spelling (2026-12-03, a Liberty (49) test): some counties' older Map
# Data vintages write a parcel id with dashes and spaces ("001-1N-6W-00306 000") that
# the NAL writes without ("0011N6W00306000"). A Map Data id that is not a roll id
# takes the roll id with the same letters and digits (KEY_SQL) when exactly one roll
# id has them; an id the roll already has is kept. On Alachua's 2015F and 2018F
# vintages it changes no id (every key match is an exact match).
KEY_SQL = "regexp_replace(upper(trim({col})), '[^0-9A-Z]', '', 'g')"
SPELLED_CTE = """
nal_ids AS (SELECT DISTINCT parcel_id FROM ({roll}) WHERE parcel_id IS NOT NULL),
nal_keys AS (
    SELECT {key} AS key, any_value(parcel_id) AS nid FROM nal_ids
    GROUP BY key HAVING count(*) = 1
),
{name} AS (
    SELECT s.* EXCLUDE (pid0),
        CASE WHEN s.pid0 IS NULL OR e.parcel_id IS NOT NULL THEN s.pid0
             ELSE coalesce(k.nid, s.pid0) END AS pid
    FROM {src} s
    LEFT JOIN nal_ids e ON e.parcel_id = s.pid0
    LEFT JOIN nal_keys k ON k.key = {skey}
)"""


def spelled_cte(name: str, src: str, roll: str) -> str:
    """Return the CTEs that give relation src (a pid0 column, the Map Data id rule's
    id) the column pid in the spelling of roll (a SELECT with parcel_id): see
    KEY_SQL."""
    return SPELLED_CTE.format(
        roll=roll,
        key=KEY_SQL.format(col="parcel_id"),
        name=name,
        src=src,
        skey=KEY_SQL.format(col="s.pid0"),
    )


_PARCELS_SQL = """
WITH pin0 AS (
    SELECT parcel_id AS raw, {id_sql} AS pid0
    FROM {pin} WHERE co_no = {co} AND vintage = $vintage
),
nal AS ({attrs}),
{spelled},
ids AS (
    SELECT pid, min(raw) AS pin_parcel_id FROM pin WHERE pid IS NOT NULL GROUP BY pid
),
j AS (
    SELECT ids.pid, ids.pin_parcel_id, nal.*,
        nal.parcel_id IS NOT NULL AS matched,
        coalesce(nal.act_yr_blt >= $rollback, false) AS back
    FROM ids LEFT JOIN nal ON nal.parcel_id = ids.pid
)
SELECT
    pid AS parcel_id, pin_parcel_id, matched, back AS rolled_back,
    CASE WHEN NOT matched THEN 'absent_from_current'
         WHEN back AND coalesce(no_buldng, 0) > 1 THEN 'rollback_multi_building'
    END AS teardown_flag,
    CASE WHEN back THEN {vacant} ELSE dor_uc END AS dor_uc,
    dor_uc AS dor_uc_current,
    CASE WHEN back THEN lnd_val ELSE jv END AS jv_current,
    lnd_val AS lnd_val_current, lnd_sqfoot,
    CASE WHEN back THEN 0 ELSE tot_lvg_area END AS tot_lvg_area,
    CASE WHEN back THEN 0 ELSE no_res_unts END AS no_res_unts,
    CASE WHEN back THEN 0 ELSE no_buldng END AS no_buldng,
    CASE WHEN back THEN NULL ELSE act_yr_blt END AS act_yr_blt,
    CASE WHEN back THEN NULL ELSE eff_yr_blt END AS eff_yr_blt,
    homestead, tax_auth_cd,
    CAST(NULL AS BIGINT) AS jv_t, CAST(NULL AS BIGINT) AS lnd_val_t,
    CASE WHEN matched THEN 'estimate' ELSE 'NOT FOUND' END AS value_label
FROM j
ORDER BY pid
"""


def _scan(path: Path) -> str:
    """Return a read_parquet() call for a layer file path (quoted, never user input)."""
    return "read_parquet('" + str(path).replace("'", "''") + "')"


def _attrs_sql(nal_path: Path, prior: tuple[Path, str] | None) -> str:
    """Return the SELECT of the attributes roll: the current NAL, or the prior roll's
    rows of one vintage (columns NAL_COLUMNS only either way)."""
    cols = ", ".join(NAL_COLUMNS)
    if prior is None:
        return f"SELECT {cols} FROM {_scan(nal_path)}"  # noqa: S608
    path, vintage = prior
    quoted = vintage.replace("'", "''")
    return f"SELECT {cols} FROM {_scan(path)} WHERE vintage = '{quoted}'"  # noqa: S608


def _parcels(
    con: duckdb.DuckDBPyConnection,
    pin_path: Path,
    attrs: str,
    rollback: int | None,
    pin_vintage: str,
    co_no: int = ALACHUA,
) -> pa.Table:
    """Return the origin's parcel table (rules in the module docstring) before the
    rescale: jv_t and lnd_val_t are filled by rescale. rollback None rolls nothing
    back (a prior roll)."""
    sql = _PARCELS_SQL.format(
        id_sql=_ID_SQL,
        pin=_scan(pin_path),
        attrs=attrs,
        co=int(co_no),
        vacant=_VACANT_SQL.format(col="dor_uc"),
        spelled=spelled_cte("pin", "pin0", "SELECT parcel_id FROM nal"),
    )
    params = {"vintage": pin_vintage, "rollback": rollback}
    table = con.execute(sql, params).to_arrow_table()
    return table.cast(PARCEL_SCHEMA)


ID_SQL = _ID_SQL  # public name of the Map Data id rule (V20 WP3b fit-year folder)


def rolled_parcels(
    con: duckdb.DuckDBPyConnection,
    pin_path: Path,
    nal_path: Path,
    rollback: int,
    pin_vintage: str,
    co_no: int = ALACHUA,
) -> pa.Table:
    """Return the parcel table of a PIN vintage joined to the current NAL and rolled
    back at ACT_YR_BLT >= rollback, by the origins' rule (module docstring), before
    any rescale. Session V20 WP3b reuses it for the fit-year atoms (STATUS "V20 WP3b
    cutoff correction": one rule for the fit and the backtest)."""
    return _parcels(
        con, pin_path, _attrs_sql(nal_path, None), rollback, pin_vintage, co_no
    )


def _scaled(values: pa.ChunkedArray, ratio: float | None) -> pa.Array:
    if ratio is None:
        return pa.nulls(len(values), pa.int64())
    out = pc.multiply(pc.cast(values, pa.float64()), ratio)
    return pc.cast(pc.round(out, round_mode="half_towards_infinity"), pa.int64())


def rescale(table: pa.Table, level: float | None) -> tuple[pa.Table, int, float | None]:
    """Return the table with jv_t and lnd_val_t, the matched jv sum (jv_current after
    rollback over the matched parcels) and the ratio level / that sum (None when the
    level is NOT FOUND or the sum is 0); rounding is half away from zero."""
    matched = pc.sum(table["jv_current"]).as_py() or 0
    ratio = float(level) / float(matched) if level is not None and matched else None
    for name, src in (("jv_t", "jv_current"), ("lnd_val_t", "lnd_val_current")):
        idx = table.schema.get_field_index(name)
        table = table.set_column(idx, name, _scaled(table[src], ratio))
    return table, int(matched), ratio


_AGREE_SQL = """
WITH rb AS (SELECT * FROM rb_tab WHERE matched),
pr AS ({prior}),
cur AS (SELECT parcel_id, act_yr_blt FROM {nal}),
c AS (
    SELECT rb.parcel_id, rb.act_yr_blt IS NOT NULL AS rb_has,
        pr.act_yr_blt IS NOT NULL AS pr_has, rb.act_yr_blt AS rb_yr,
        pr.act_yr_blt AS pr_yr, rb.jv_current, rb.jv_t, pr.jv AS pr_jv,
        coalesce(cur.act_yr_blt < $origin, false) AS alt_has
    FROM rb JOIN pr ON pr.parcel_id = rb.parcel_id
    LEFT JOIN cur ON cur.parcel_id = rb.parcel_id
)
SELECT
    count(*),
    count(*) FILTER (WHERE rb_has = pr_has),
    count(*) FILTER (WHERE rb_has AND NOT pr_has),
    count(*) FILTER (WHERE pr_has AND NOT rb_has),
    count(*) FILTER (WHERE rb_has AND pr_has),
    count(*) FILTER (WHERE rb_has AND pr_has AND rb_yr = pr_yr),
    count(*) FILTER (WHERE alt_has = pr_has),
    median(jv_current / pr_jv) FILTER (WHERE pr_jv > 0),
    median(jv_t / pr_jv) FILTER (WHERE pr_jv > 0),
    corr(jv_t, pr_jv),
    corr(ln(jv_t + 1), ln(pr_jv + 1)) FILTER (WHERE jv_t >= 0 AND pr_jv >= 0),
    (SELECT count(*) FROM rb_tab WHERE NOT matched
        AND parcel_id IN (SELECT parcel_id FROM pr)),
    (SELECT count(*) FROM rb_tab WHERE matched
        AND parcel_id NOT IN (SELECT parcel_id FROM pr))
FROM c
"""


def agreement(
    con: duckdb.DuckDBPyConnection,
    rollback: pa.Table,
    prior_sql: str,
    nal_path: Path,
    origin: int,
) -> dict[str, Any]:
    """Compare the rollback estimate (current NAL rolled back at t-1, rescaled) with
    the real prior roll: a parcel has a building when act_yr_blt is set; the old
    cutoff t is reported as building_agree_if_cutoff_t."""
    con.register("rb_tab", rollback)
    try:
        sql = _AGREE_SQL.format(prior=prior_sql, nal=_scan(nal_path))
        row = _one(con, sql, {"origin": origin})
    finally:
        con.unregister("rb_tab")
    n = int(row[0])
    keys = (
        "compared", "building_agree", "rollback_present_real_absent",
        "rollback_absent_real_present", "building_both", "act_yr_blt_equal",
        "building_agree_if_cutoff_t",
    )  # fmt: skip
    out: dict[str, Any] = {k: int(v) for k, v in zip(keys, row[:7], strict=True)}
    out |= {
        "building_agree_pct": _pct(out["building_agree"], n),
        "building_agree_if_cutoff_t_pct": _pct(out["building_agree_if_cutoff_t"], n),
        "act_yr_blt_equal_pct": _pct(out["act_yr_blt_equal"], out["building_both"]),
        "median_ratio_unscaled": _round(row[7]),
        "median_ratio_scaled": _round(row[8]),
        "jv_t_corr": _round(row[9]),
        "log_jv_t_corr": _round(row[10]),
        "only_in_prior": int(row[11]),
        "matched_not_in_prior": int(row[12]),
        "rule": "building present = act_yr_blt set; rollback estimate = current NAL "
        "rolled back at act_yr_blt >= origin - 1 and rescaled; median ratios = "
        "rollback jv_current (unscaled) or jv_t (scaled) / real prior jv, prior jv > "
        "0; building_agree_if_cutoff_t = the old cutoff (a building counts when "
        "act_yr_blt < origin)",
    }
    return out


def _round(value: Any) -> float | None:
    return None if value is None else round(float(value), 6)


PARCEL_SCHEMA = pa.schema(
    [
        ("parcel_id", pa.string()), ("pin_parcel_id", pa.string()),
        ("matched", pa.bool_()), ("rolled_back", pa.bool_()),
        ("teardown_flag", pa.string()), ("dor_uc", pa.string()),
        ("dor_uc_current", pa.string()), ("jv_current", pa.int64()),
        ("lnd_val_current", pa.int64()), ("lnd_sqfoot", pa.int64()),
        ("tot_lvg_area", pa.int64()), ("no_res_unts", pa.int64()),
        ("no_buldng", pa.int64()), ("act_yr_blt", pa.int64()),
        ("eff_yr_blt", pa.int64()), ("homestead", pa.bool_()),
        ("tax_auth_cd", pa.string()), ("jv_t", pa.int64()),
        ("lnd_val_t", pa.int64()), ("value_label", pa.string()),
    ]
)  # fmt: skip


def _one(
    con: duckdb.DuckDBPyConnection,
    sql: str,
    params: list[Any] | dict[str, Any] | None = None,
) -> tuple[Any, ...]:
    row = con.execute(sql, params or []).fetchone()
    if row is None:
        raise ValueError(f"no row from {sql[:60]}")
    return tuple(row)


def _pct(part: int, whole: int) -> float:
    return round(100.0 * part / whole, 2) if whole else 0.0


def _check_nal_columns(con: duckdb.DuckDBPyConnection, path: Path) -> None:
    sql = f"DESCRIBE SELECT * FROM {_scan(path)}"  # noqa: S608
    names = [r[0] for r in con.execute(sql).fetchall()]
    if any(_DROPPED.search(c) for c in NAL_COLUMNS):
        raise ValueError("an owner or name field is in NAL_COLUMNS (D-2.3)")
    missing = [c for c in NAL_COLUMNS if c not in names]
    if missing:
        raise ValueError(f"{NAL}: columns {missing} are missing")


def prior_roll(origin: int, cats: dict[str, vt.Catalogue]) -> vt.VintageInput | None:
    """Return the nal-prior-dor {t-1}F roll of an origin, None when not fetched; a
    duplicated entry raises DuplicateVintage, a later roll year LaterVintage."""
    cat = cats.get(vt.PRIOR_NAL)
    want = f"{origin - 1}F"
    hits = [v for v in (cat.inputs if cat else []) if v.vintage == want]
    if len(hits) > 1:
        raise vt.DuplicateVintage(f"{vt.PRIOR_NAL} {want} is listed {len(hits)} times")
    if not hits:
        return None
    vt.require_roll_year(hits[0], origin)
    return hits[0]


def build_origin(
    origin: int,
    data: Path | None = None,
    pin: Pin | None = None,
    strict: bool = False,
    con: duckdb.DuckDBPyConnection | None = None,
    prior_nal: bool = True,
    co_no: int = ALACHUA,
) -> OriginSet:
    """Return the input set of one origin. strict raises LaterVintage for an as-of
    problem (inputs_for_origin, read-sheet scope); the default labels it. A missing
    parcel or Data Book vintage raises MissingVintage; a missing Census vintage is
    NOT DONE (named in the protocol and the label), never a stand-in. prior_nal uses
    the nal-prior-dor {t-1}F roll for the attributes when it was fetched."""
    from b2p.registry import data_dir

    root = data or data_dir()
    pin = pin or pinned(root)
    layers = (vt.PARCELS, vt.DATABOOK, vt.CENSUS, vt.PRIOR_NAL, vt.FIT, vt.SEQ)
    cats = vt.read_catalogues(root, pin, layers, co_no=co_no)
    census, census_missing = vt.census_for_origin(origin, cats)
    fit, fit_missing = vt.fit_for_origin(origin, cats)  # V20: H.15, NFIP (W1-12)
    census_missing = census_missing + fit_missing
    prior = prior_roll(origin, cats)
    use_prior = prior is not None and prior_nal
    extra = [pair for item in census + fit for pair in vt.sheet_inputs(item)]
    if use_prior and prior is not None:
        extra.append((prior.input_id, prior.asof))
    missing = [m for m, _ in census_missing]
    if strict:
        vt.inputs_for_origin(origin, cats, scope="read")
        for iid, asof in extra:
            vt.require_before(iid, asof, origin)
    got = vt.inputs_with_label(origin, cats, extra=extra, missing=missing)
    own = con is None
    con = con or open_duckdb()
    try:
        pin_item = next(v for v in got.inputs if v.kind == "mapdata-pin")
        pin_path = _part(vt.PARCELS, root, pin, co_no)
        nal_path = _part(NAL, root, pin, co_no)
        _check_nal_columns(con, nal_path)
        cells = _databook_cells(
            con, _part(vt.DATABOOK, root, pin, co_no), got.inputs, co_no
        )
        year = origin - 1
        real = _cell(cells, "just_value", f"{year} Real Property Just Value")
        level = None if real["value"] is None else float(real["value"])
        current = _attrs_sql(nal_path, None)
        rolled = _parcels(con, pin_path, current, origin - 1, pin_item.vintage, co_no)
        rolled, rolled_jv, rolled_ratio = rescale(rolled, level)
        prior_info: dict[str, Any] = {"input": None, "used": False}
        table, matched_jv, ratio = rolled, rolled_jv, rolled_ratio
        if prior is not None:
            prior_path = _part(vt.PRIOR_NAL, root, pin, co_no)
            _check_nal_columns(con, prior_path)
            prior_sql = _attrs_sql(prior_path, (prior_path, prior.vintage))
            prior_info = {
                "input": prior.input_id, "used": use_prior,
                "asof": _asof_text(prior.asof),
                "agreement": agreement(con, rolled, prior_sql, nal_path, origin),
            }  # fmt: skip
            if use_prior:
                table = _parcels(
                    con, pin_path, prior_sql, None, pin_item.vintage, co_no
                )
                table, matched_jv, ratio = rescale(table, level)
        unusable = f"count(*) FILTER (WHERE ({_ID_SQL}) IS NULL)"
        pins = _one(
            con,
            f"SELECT count(*), {unusable} FROM {_scan(pin_path)} "  # noqa: S608
            "WHERE co_no = ? AND vintage = ?",
            [co_no, pin_item.vintage],
        )
        values = _census(
            con, root, pin, [v for v in census if v.layer == vt.CENSUS], co_no=co_no
        )
        values |= _census(
            con, root, pin, [v for v in census if v.layer == vt.SEQ], vt.SEQ, co_no
        )
        fit_values = _census(con, root, pin, fit, vt.FIT, co_no)
    finally:
        if own:
            con.close()
    flags = table.column("teardown_flag").to_pylist()
    matched = sum(table.column("matched").to_pylist())
    back = sum(table.column("rolled_back").to_pylist())
    size = table.num_rows
    sum_jv_t = pc.sum(table["jv_t"]).as_py()
    inputs: list[dict[str, Any]] = [
        {"id": iid, "asof": _asof_text(a), "later": iid in got.later}
        for iid, a in got.checked
    ]
    others = [*got.inputs, *census, *fit, *([prior] if use_prior and prior else [])]
    detail = {v.input_id: v for v in others}
    for entry in inputs:
        item = detail.get(str(entry["id"]).split("#")[0])
        if item is not None:
            entry |= {"url": item.url, "sha256": item.sha256, "layer": item.layer}
            if item.http_last_modified:
                entry["http_last_modified"] = item.http_last_modified
    if use_prior and prior is not None:
        attributes = (
            f"{vt.PRIOR_NAL} {prior.vintage} roll ({prior.input_id}), columns "
            f"{list(NAL_COLUMNS)}; owner and name fields not read (D-2.3); {PRIOR_NOTE}"
        )
    else:
        attributes = (
            f"{NAL} current roll (as in the store), columns {list(NAL_COLUMNS)}; "
            "owner and name fields not read (D-2.3)"
        )
    protocol: dict[str, Any] = {
        "origin": origin,
        "cutoff": vt.cutoff(origin).isoformat(),
        "label": got.label,
        "later_inputs": got.later,
        "missing_inputs": got.missing,
        "inputs": inputs,
        "not_done": [{"input": i, "reason": r} for i, r in census_missing],
        "parcels": {
            "pin_vintage": pin_item.vintage,
            "pin_rows": pins[0],
            "unusable_ids": pins[1],
            "set_size": size,
            "matched": matched,
            "match_pct": _pct(matched, size),
            "rolled_back": back,
            "rolled_back_pct": _pct(back, matched),
            "rollback_cutoff": f"act_yr_blt >= {origin - 1}",
            "teardown": {
                "absent_from_current": flags.count("absent_from_current"),
                "rollback_multi_building": flags.count("rollback_multi_building"),
                "flagged": sum(f is not None for f in flags),
                "note": TEARDOWN_NOTE,
            },
            "parcel_id_rule": "NNNNN NNN NNN -> NNNNN-NNN-NNN; 0, 1, blank, "
            "<Null> or Null (any case), null: no id; other spellings kept as written",
            "attributes": attributes,
        },
        "prior_nal": prior_info,
        "databook": {
            "real_jv": real,
            "matched_jv": matched_jv,
            "ratio": ratio,
            "sum_jv_t": sum_jv_t,
            "sum_jv_t_over_level": (
                None if not level or sum_jv_t is None else round(sum_jv_t / level, 9)
            ),
            "ratio_rule": "Data Book {t-1} Real Property Just Value (Just Value All "
            "Property Types) / sum of jv_current (after rollback) over the matched "
            "parcels of the set (team lead 2026-11-09); estimate",
            "millage_total": _cell(cells, "millage_taxes_levied", "Total Millage Rate"),
            "millage_county_wide": _cell(
                cells, "millage_taxes_levied", "Sub Total (County Wide Millage)"
            ),
            "new_construction_jv": _cell(cells, "new_construction", str(year)),
        },
        "census": values,
        "fit": fit_values,
        "estimate_fields": ["jv_current (rolled back)", "jv_t", "lnd_val_t",
                            "building fields of rolled-back parcels"],
    }  # fmt: skip
    if co_no != ALACHUA:
        protocol["co_no"] = co_no  # Alachua protocols stay byte-identical
    return OriginSet(origin=origin, parcels=table, protocol=protocol)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def write_origin(built: OriginSet, out: Path) -> Path:
    """Write out/origin=<t>/parcels.parquet and protocol.json (sorted keys) atomically;
    both are byte-identical for the same inputs (no clock in either)."""
    folder = out / f"origin={built.origin}"
    folder.mkdir(parents=True, exist_ok=True)
    parquet = folder / "parcels.parquet"
    with atomic_path(parquet) as dest:
        pq.write_table(built.parcels, dest, compression="zstd", write_statistics=True)
    proto = built.protocol | {
        "parcels_sha256": sha256_file(parquet),
        "parcels_rows": built.parcels.num_rows,
    }
    atomic_write(
        folder / "protocol.json", json.dumps(proto, sort_keys=True, indent=2) + "\n"
    )
    return folder


def build_all(
    out: Path,
    origins: tuple[int, ...] = SEALED,
    data: Path | None = None,
    prior_nal: bool = True,
    co_no: int = ALACHUA,
) -> list[Path]:
    """Build and write every origin of county co_no with one DuckDB connection and
    one pinned generation, so all origins read the same data."""
    from b2p.registry import data_dir

    root = data or data_dir()
    pin = pinned(root)
    con = open_duckdb()
    try:
        return [
            write_origin(
                build_origin(t, root, pin, con=con, prior_nal=prior_nal, co_no=co_no),
                out,
            )
            for t in origins
        ]
    finally:
        con.close()


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Build the backtest vintage sets.")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--origins", type=int, nargs="*", default=list(SEALED))
    parser.add_argument(
        "--no-prior-nal", action="store_true",
        help="keep the rollback estimate even where a prior {t-1}F roll was fetched",
    )  # fmt: skip
    parser.add_argument("--county", type=int, default=ALACHUA,
                        help="DOR county number (default 11, Alachua)")  # fmt: skip
    args = parser.parse_args(argv)
    for folder in build_all(
        args.out,
        tuple(args.origins),
        prior_nal=not args.no_prior_nal,
        co_no=args.county,
    ):
        proto = json.loads((folder / "protocol.json").read_text())
        p = proto["parcels"]
        print(
            f"{proto['origin']}: {p['pin_vintage']} set {p['set_size']} matched "
            f"{p['match_pct']}% rolled back {p['rolled_back']} "
            f"({p['rolled_back_pct']}%) "
            f"teardowns {p['teardown']['flagged']}; {proto['label']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
