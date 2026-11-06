"""This module holds the D-1.35 per-stage gate: a bench record against the baseline.

Session V02 made it. A stage fails when its median is slower by more than 10% while the
baseline warm spread is under 5%, else by more than twice that spread, never looser than
25%. Session V02b added the load guard and baseline-only spread: the candidate spread no
longer loosens the limit, so a noisy candidate cannot hide a real slowdown.
"""

import math
from typing import Any

# Noise floor for very short stages. These two numbers are `estimate`: chosen in V02
# so timer and scheduler jitter on a stage of a few milliseconds cannot fail the gate
# alone; no official source sets them. A stage whose baseline median is under
# MIN_MEDIAN_S fails only when it is also slower by more than MIN_ABS_DELTA_S.
MIN_MEDIAN_S = 0.020
MIN_ABS_DELTA_S = 0.005
NOISE_FLOOR = {
    "min_median_s": MIN_MEDIAN_S,
    "min_abs_delta_s": MIN_ABS_DELTA_S,
    "label": "estimate",
    "reason": "V02 choice to absorb timer jitter under 20 ms; no official source",
}


SCHEMA_VERSION = 1


def _good_median(v: object) -> bool:
    """Return True for a finite positive number (bools and strings are not numbers)."""
    return (
        isinstance(v, int | float)
        and not isinstance(v, bool)
        and math.isfinite(v)
        and v > 0
    )


def record_problem(data: object) -> str | None:
    """Return what is wrong with a bench record, or None when it can be compared.

    Checks schema_version, machine.machine_id, the cases dict, and for every ok case
    that each stage has a finite positive median and a finite spread_rel >= 0.
    """
    if not isinstance(data, dict):
        return "not a JSON object"
    got = data.get("schema_version")
    if got != SCHEMA_VERSION:
        return f"schema_version is {got!r}, want {SCHEMA_VERSION}"
    machine = data.get("machine")
    if not isinstance(machine, dict) or not isinstance(machine.get("machine_id"), str):
        return "machine.machine_id missing"
    cases = data.get("cases")
    if not isinstance(cases, dict):
        return "cases is not an object"
    for name, case in cases.items():
        if not isinstance(case, dict) or not isinstance(case.get("status"), str):
            return f"case {name}: no status"
        if case["status"] != "ok":
            continue
        stages = case.get("stages")
        if not isinstance(stages, dict):
            return f"case {name}: stages is not an object"
        for st, s in stages.items():
            if not isinstance(s, dict) or not _good_median(s.get("median")):
                return f"case {name} stage {st}: median is not a finite number > 0"
            sp = s.get("spread_rel")
            if (
                not isinstance(sp, int | float)
                or isinstance(sp, bool)
                or not math.isfinite(sp)
                or sp < 0
            ):
                return f"case {name} stage {st}: spread_rel is not a finite number >= 0"
    return None


def threshold(base_spread: float) -> float:
    """Return the allowed relative slowdown for a stage (D-1.35, baseline spread)."""
    return 0.10 if base_spread < 0.05 else min(2 * base_spread, 0.25)


def is_regression(base: dict[str, Any], cand: dict[str, Any]) -> bool:
    """Return True when the candidate stage is slower than the gate allows."""
    b, c = float(base["median"]), float(cand["median"])
    thr = threshold(float(base["spread_rel"]))
    over = c > b * (1 + thr)
    if b < MIN_MEDIAN_S:
        return over and (c - b) > MIN_ABS_DELTA_S
    return over


def compare(
    base: dict[str, Any], cand: dict[str, Any], only: set[str] | None = None
) -> dict[str, Any]:
    """Compare two bench records stage by stage; only limits the cases compared.

    The report lists regressions, rows for every compared stage and missing cases or
    stages ("case" or "case/stage"): every ok baseline case or stage the candidate did
    not measure (absent, skipped, error, or a non-finite median). "incomplete" holds the
    same entries with status and reason. Records from different machines are not
    compared.
    """
    report: dict[str, Any] = {
        "machine_mismatch": False,
        "regressions": [],
        "rows": [],
        "missing": [],
        "incomplete": [],
    }
    if base["machine"]["machine_id"] != cand["machine"]["machine_id"]:
        report["machine_mismatch"] = True
        return report
    for name, bcase in sorted(base["cases"].items()):
        if only is not None and name not in only:
            continue
        if bcase.get("status") != "ok":
            continue
        ccase = cand["cases"].get(name)
        if ccase is None or ccase.get("status") != "ok":
            status = "absent" if ccase is None else str(ccase.get("status", "?"))
            reason = "" if ccase is None else str(ccase.get("reason", "")).strip()
            reason = reason.splitlines()[0] if reason else "not in candidate"
            report["missing"].append(name)
            report["incomplete"].append(
                {"case": name, "stage": "*", "status": status, "reason": reason}
            )
            report["rows"].append(
                {"case": name, "stage": "*", "note": status, "reason": reason}
            )
            continue
        for st, bs in sorted(bcase["stages"].items()):
            cs = ccase.get("stages", {}).get(st)
            if cs is None or not _good_median(cs.get("median")):
                why = "stage not measured" if cs is None else "median not finite > 0"
                report["missing"].append(f"{name}/{st}")
                report["incomplete"].append(
                    {"case": name, "stage": st, "status": "missing", "reason": why}
                )
                continue
            thr = threshold(float(bs["spread_rel"]))
            bad = is_regression(bs, cs)
            row = {
                "case": name,
                "stage": st,
                "base_median": bs["median"],
                "cand_median": cs["median"],
                "change_rel": cs["median"] / bs["median"] - 1 if bs["median"] else 0.0,
                "threshold": thr,
                "regression": bad,
            }
            report["rows"].append(row)
            if bad:
                report["regressions"].append(row)
    return report
