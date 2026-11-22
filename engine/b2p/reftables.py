"""This module reads the Live Local reference tables (rules/livelocal-max-*.yaml): per
jurisdiction the highest currently allowed local value and the value allowed on
July 1, 2023, the two vintages of D-1.26. Session V19 (WP1, B11a) made it; resolve
reads a table through a rule's `op: reference` or `op: scale_of_reference`.

A jurisdiction is a 5-digit county FIPS code (its unincorporated land) or a 7-digit
Census place GEOID (a municipality). A row without a 2023 value uses the current value
and is flagged "2023 local maximum NOT FOUND" (D-1.26 TEAM NOTE); a jurisdiction
without a row is NOT FOUND and the rule leaves its parcels at today's value.

Session V27a (WP1b, V19 W3-2) added the reference arm, a run setting. A row may carry a
cited `sensitivity` block (value, quote, section, source_url, fetched, label). The
"current" arm (the headline) never reads it. The "sensitivity" arm reads its value in
place of the current one, and every parcel that reads it is flagged SENSITIVITY.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, field_validator

from b2p.rules import read_yaml

NOT_FOUND_2023 = "2023 local maximum NOT FOUND"
NOT_FOUND = "local maximum NOT FOUND"
DATE_2023 = "2023-07-01"  # s.166.04151(7)(b)-(d): "allowed on July 1, 2023"
# V27a WP1b: "current" is the headline and comes first; "sensitivity" reads a row's
# cited sensitivity value, labelled, never the headline.
REFERENCE_ARMS: tuple[str, ...] = ("current", "sensitivity")
SENSITIVITY = "SENSITIVITY, not the headline"
_SENSITIVITY_KEYS = ("value", "quote", "section", "source_url", "fetched", "label")


class RefRow(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    jurisdiction: str = Field(pattern=r"^(\d{5}|\d{7})$")
    value: float | None
    value_2023_07_01: float | None = None
    # V27a WP1b: set only on the sensitivity arm, the flag text of the value read
    sensitivity: str | None = None

    @field_validator("value", "value_2023_07_01")
    @classmethod
    def _finite(cls, v: float | None) -> float | None:
        if v is not None and not (math.isfinite(v) and v >= 0):
            raise ValueError("a reference value must be finite and not negative")
        return v

    def operand(self, vintage: str = "higher_of_both") -> tuple[float, str | None]:
        """The operand of a reference op, NaN when NOT FOUND, and the flag text:
        higher_of_both the larger of the two vintages; as_of_2023_07_01 the 2023
        value. Without a 2023 value either way reads the current one, flagged."""
        current, then = self.value, self.value_2023_07_01
        if self.sensitivity is not None:
            value, flag = RefRow(
                jurisdiction=self.jurisdiction,
                value=current,
                value_2023_07_01=then,
            ).operand(vintage)
            return value, self.sensitivity + ("" if flag is None else f"; {flag}")
        if then is None:
            return (
                (math.nan, NOT_FOUND) if current is None else (current, NOT_FOUND_2023)
            )
        if vintage == "as_of_2023_07_01" or current is None:
            return then, None
        return max(current, then), None


class RefTable(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str
    unit: str
    field: str  # the row key holding the current value in the YAML file
    rows: tuple[RefRow, ...]

    def lookup(
        self, vintage: str = "higher_of_both"
    ) -> dict[str, tuple[float, str | None]]:
        return {r.jurisdiction: r.operand(vintage) for r in self.rows}


def _sensitivity(path: Path, raw: Mapping[str, object]) -> tuple[float, str] | None:
    """The cited sensitivity value of a row and its flag text, or None without one;
    a block missing any citation key is refused."""
    block = raw.get("sensitivity")
    if block is None:
        return None
    where = f"{path.name}: row {raw.get('jurisdiction')} sensitivity"
    if not isinstance(block, Mapping):
        raise ValueError(f"{where} is a mapping")
    missing = [k for k in _SENSITIVITY_KEYS if not block.get(k)]
    if missing:
        raise ValueError(f"{where} needs {', '.join(missing)}")
    value = block["value"]
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise ValueError(f"{where} value is a number")
    text = (
        f"{SENSITIVITY}: {float(value):g} ({block['label']}; {block['section']}, "
        f"{block['source_url']}, fetched {block['fetched']})"
    )
    return float(value), text


def load_reftable(path: Path, arm: str = REFERENCE_ARMS[0]) -> RefTable:
    """Read one rules/<id>.yaml reference table; raise ValueError or ValidationError.

    The YAML keeps its citation keys (quote, source_url, fetched, note, ...) on every
    row; only the jurisdiction, the current value under `field` and the
    `value_2023_07_01` key are read. A row marked verified: false is refused. arm
    (REFERENCE_ARMS) "sensitivity" reads a row's cited sensitivity value instead of
    the current one (V27a WP1b); every sensitivity block is checked on either arm."""
    if arm not in REFERENCE_ARMS:
        raise ValueError(
            f"unknown reference arm {arm!r}; one of {list(REFERENCE_ARMS)}"
        )
    data = read_yaml(path)
    field = str(data.get("field") or "")
    if not field:
        raise ValueError(f"{path.name}: a reference table names its value field")
    rows = []
    raw_rows = data.get("rows") or []
    if not isinstance(raw_rows, list):
        raise ValueError(f"{path.name}: rows is a list")
    for raw in raw_rows:
        if not isinstance(raw, Mapping):
            raise ValueError(f"{path.name}: every row is a mapping")
        if raw.get("verified") is False:
            raise ValueError(
                f"{path.name}: row {raw.get('jurisdiction')} is not verified"
            )
        alt = _sensitivity(path, raw)
        use = alt is not None and arm == "sensitivity"
        rows.append(
            RefRow(
                jurisdiction=str(raw["jurisdiction"]),
                value=alt[0] if use else raw.get(field),  # type: ignore[index]
                value_2023_07_01=raw.get("value_2023_07_01"),
                sensitivity=alt[1] if use else None,  # type: ignore[index]
            )
        )
    codes = [r.jurisdiction for r in rows]
    if len(set(codes)) != len(codes):
        raise ValueError(f"{path.name}: a jurisdiction appears twice")
    return RefTable(
        id=str(data["id"]), unit=str(data["unit"]), field=field, rows=tuple(rows)
    )


RULES_DIR = Path(__file__).resolve().parents[2] / "rules"


def references_for(
    rf: object, rules_dir: Path = RULES_DIR, arm: str = REFERENCE_ARMS[0]
) -> dict[str, RefTable]:
    """Return the reference tables an applied rule of rf names (approved or edited,
    op reference or scale_of_reference), read from rules/<id>.yaml; a table without
    a file is left out, so resolve lists its rule as a lookup rule (not applied)."""
    if rf is None:
        return {}
    names = {
        r.reference
        for r in rf.rules  # type: ignore[attr-defined]
        if r.status in ("approved", "edited")
        and r.op in ("reference", "scale_of_reference")
        and r.reference
    }
    out: dict[str, RefTable] = {}
    for name in sorted(names):
        path = rules_dir / f"{name}.yaml"
        if path.is_file():
            out[name] = load_reftable(path, arm)
    return out
