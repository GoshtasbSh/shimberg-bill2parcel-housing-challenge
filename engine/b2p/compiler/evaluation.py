"""This module builds the compiler gold evaluation that b2p calibrate reads.

It compiles every gold fixture with the fake provider replaying the committed
recordings, scores each draft against its gold labels and writes one canonical JSON file
(evidence/compiler-accuracy.json) with the hashes of the gold, recordings and sources it
used, so calibrate can tell a stale file from a current one without compiling. The
Session 07 recheck made it (Session 07 Task 6.5); since the NaviGator-only change
(2026-10-13) the recordings are UF NaviGator answers (plus 4 hand-planted ones).
"""

import hashlib
import json
import math
import tempfile
from collections import Counter
from pathlib import Path
from typing import Any

from b2p.compiler.assemble import compile_bill, write_atomic
from b2p.compiler.extract import PROMPT_VERSION
from b2p.compiler.provider import RECORDED_TARGET, fake_provider
from b2p.compiler.verify import (
    EvalResult,
    GoldSet,
    evaluate,
    gold_clause_texts,
    load_gold,
)
from b2p.rules import RulesFile, read_yaml

FIXTURES = Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "compiler"
ARTIFACT = Path(__file__).resolve().parents[3] / "evidence" / "compiler-accuracy.json"
PROVIDER = (
    "fake provider replaying UF NaviGator gemma-4-31b-it recordings, "
    f"prompt {PROMPT_VERSION}"
)
# Each gold set: its id (gold/<id>.gold.yaml, recordings/<id>/), the compile inputs
# relative to the fixtures folder, the subsection compiled (the WP5 and WP6 runs) and
# the source fixtures its gold file names. The last are listed here, and checked
# against the gold file when the evaluation is built, so calibrate can hash every
# source without parsing the gold YAML (that parse was most of its hashing time).
EVAL_INPUTS: tuple[tuple[str, tuple[str, ...], str | None, tuple[str, ...]], ...] = (
    (
        "synthetic-adu",
        ("bills/synthetic-adu.txt",),
        None,
        ("bills/synthetic-adu.txt",),
    ),
    (
        "synthetic-missing-middle",
        ("bills/synthetic-missing-middle.txt",),
        None,
        ("bills/synthetic-missing-middle.txt",),
    ),
    (
        "synthetic-transit",
        ("bills/synthetic-transit.txt",),
        None,
        ("bills/synthetic-transit.txt",),
    ),
    (
        "synthetic-parking",
        ("bills/synthetic-parking.txt",),
        None,
        ("bills/synthetic-parking.txt",),
    ),
    (
        "synthetic-fees",
        ("bills/synthetic-fees.txt",),
        None,
        ("bills/synthetic-fees.txt",),
    ),
    (
        "synthetic-contradiction",
        ("bills/synthetic-contradiction.txt",),
        None,
        ("bills/synthetic-contradiction.txt",),
    ),
    (
        "synthetic-hallucination",
        ("bills/synthetic-hallucination.txt",),
        None,
        ("bills/synthetic-hallucination.txt",),
    ),
    (
        "livelocal",
        ("statutes/166.04151-2026.html", "statutes/125.01055-2026.html"),
        "7",
        ("statutes/166.04151-2026.txt", "statutes/125.01055-2026.txt"),
    ),
)


def _gold_path(fixtures: Path, gold_id: str) -> Path:
    return fixtures / "gold" / f"{gold_id}.gold.yaml"


def _digest(fixtures: Path, paths: list[Path]) -> str:
    """One sha256 over the sorted lines '<path relative to fixtures>\\t<sha256>'."""
    lines = sorted(
        f"{p.relative_to(fixtures).as_posix()}\t{hashlib.sha256(p.read_bytes()).hexdigest()}"
        for p in paths
    )
    return hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()


def _recordings(fixtures: Path) -> list[Path]:
    return [
        p
        for gold_id, *_ in EVAL_INPUTS
        for p in (fixtures / "recordings" / gold_id).glob("*.json")
    ]


def fixture_hashes(fixtures: Path) -> dict[str, str]:
    """Hash the gold files, the recordings and the sources (compile inputs plus the
    gold's source fixtures) of every gold set; a missing file raises OSError."""
    gold = [_gold_path(fixtures, gold_id) for gold_id, *_ in EVAL_INPUTS]
    names = {n for _, inputs, _, sources in EVAL_INPUTS for n in inputs + sources}
    return {
        "gold": _digest(fixtures, gold),
        "recordings": _digest(fixtures, _recordings(fixtures)),
        "sources": _digest(fixtures, [fixtures / n for n in names]),
    }


def _ratio(top: int, bottom: int) -> float | None:
    return round(top / bottom, 4) if bottom else None


# The confidence-vs-match table (AMENDMENT-A2 A2-11 Y7b, Session V34): every kept
# proposal by the confidence the verifier gave it, matched or not to a gold rule,
# with the Wilson score interval of the matched share. The bin edges are a design
# choice (no published source): tenths from 0.6, one bin below. Each bin is
# [lo, hi) except the last, which holds 1.0. Published whatever it shows; the n
# per bin is small, so do not over-read it.
CONFIDENCE_BINS: tuple[tuple[float, float, str], ...] = (
    (0.0, 0.6, "0.0-0.6"),
    (0.6, 0.7, "0.6-0.7"),
    (0.7, 0.8, "0.7-0.8"),
    (0.8, 0.9, "0.8-0.9"),
    (0.9, 1.0, "0.9-1.0"),
)
# z for a two-sided 95% interval (standard normal quantile 0.975).
WILSON_Z = 1.959964


def wilson(k: int, n: int, z: float = WILSON_Z) -> tuple[float | None, float | None]:
    """The Wilson score interval of k successes in n trials (Wilson 1927, JASA
    22:209-212, eq. for the score interval), rounded to 4 decimals; (None, None)
    when n is 0."""
    if n == 0:
        return None, None
    p, z2 = k / n, z * z
    centre = (p + z2 / (2 * n)) / (1 + z2 / n)
    half = z * math.sqrt(p * (1 - p) / n + z2 / (4 * n * n)) / (1 + z2 / n)
    return round(max(0.0, centre - half), 4), round(min(1.0, centre + half), 4)


def _bin_index(confidence: float) -> int:
    """The CONFIDENCE_BINS index of a confidence, clamped to [0, 1]; NaN is refused
    (it has no bin)."""
    if math.isnan(confidence):
        raise ValueError("refused: a proposal confidence is NaN; it has no bin")
    confidence = min(max(confidence, 0.0), 1.0)
    for i, (lo, hi, _) in enumerate(CONFIDENCE_BINS):
        if lo <= confidence < hi:
            return i
    return len(CONFIDENCE_BINS) - 1


def _bin_rows(counts: list[tuple[int, int]]) -> list[dict[str, Any]]:
    rows = []
    for (_, _, label), (n, k) in zip(CONFIDENCE_BINS, counts, strict=True):
        lo, hi = wilson(k, n)
        rows.append(
            {
                "bin": label,
                "n": n,
                "matched": k,
                "unmatched": n - k,
                "match_share": _ratio(k, n),
                "wilson_low": lo,
                "wilson_high": hi,
            }
        )
    return rows


def confidence_bins(pairs: list[tuple[float, bool]]) -> list[dict[str, Any]]:
    """One row per CONFIDENCE_BINS bin: n proposals, matched, unmatched, the matched
    share and its 95% Wilson interval."""
    counts = [[0, 0] for _ in CONFIDENCE_BINS]
    for confidence, hit in pairs:
        c = counts[_bin_index(confidence)]
        c[0] += 1
        c[1] += 1 if hit else 0
    return _bin_rows([(n, k) for n, k in counts])


def _score(
    gold_id: str,
    inputs: tuple[str, ...],
    sub: str | None,
    sources: tuple[str, ...],
    fixtures: Path,
) -> tuple[GoldSet, EvalResult, bool]:
    """Compile one gold set into a temporary folder and score it like compile-eval;
    a gold file naming other sources than EVAL_INPUTS lists is refused."""
    gold = load_gold(_gold_path(fixtures, gold_id))
    named = tuple(filter(None, (gold.source_fixture, gold.also_source_fixture)))
    if named != sources:
        raise ValueError(f"{gold_id}: the gold names {named}, not {sources}")
    texts = gold_clause_texts(gold, fixtures)
    with tempfile.TemporaryDirectory(prefix=".b2p-eval-") as tmp:
        out = Path(tmp) / "draft.yaml"
        log = compile_bill(
            [fixtures / name for name in inputs],
            fake_provider(fixtures / "recordings" / gold_id),
            provider="fake",
            model="fake provider replaying recordings",
            target=RECORDED_TARGET,
            rules_id=gold_id,
            title=f"Draft compiled from {gold_id}",
            out=out,
            subsection=sub,
        )
        no_rules = log.status == "failed" and (log.error or "").startswith("no_rules:")
        if log.status != "ok" and not no_rules:
            raise ValueError(f"{gold_id}: the compile failed ({log.error})")
        draft = None if no_rules else RulesFile.model_validate(read_yaml(out))
    return gold, evaluate(gold, draft, texts, rejected=log.rejected), no_rules


def _row(result: EvalResult) -> dict[str, Any]:
    return {
        "proposed": result.proposed,
        "gold": result.gold,
        "matched": result.matched,
        "precision": result.precision,
        "recall": result.recall,
        "citation_accuracy": result.citation_accuracy,
        "rejected_hallucinations": result.rejected_hallucinations,
        "gold_without_proposal": len(result.gold_without_proposal),
        "gold_without_proposal_rules": result.gold_without_proposal,
        "per_field": [f.model_dump() for f in result.per_field],
        "confidence_vs_match": confidence_bins(result.confidence_matched),
    }


def _total(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Sum counts over rows and recompute the ratios from the sums. The cited count
    of a row is citation_accuracy times matched, exact since ratios keep 4 decimals
    and no row matches more than a few hundred rules."""
    keys = (
        "proposed",
        "gold",
        "matched",
        "rejected_hallucinations",
        "gold_without_proposal",
    )
    sums = {k: sum(r[k] for r in rows) for k in keys}
    cited = sum(round((r["citation_accuracy"] or 0) * r["matched"]) for r in rows)
    fields: dict[str, Counter[str]] = {}
    for r in rows:
        for f in r["per_field"]:
            c = fields.setdefault(f["field"], Counter())
            c.update({k: f[k] for k in ("proposed", "gold", "matched")})
    per_field = [
        {
            "field": name,
            "proposed": c["proposed"],
            "gold": c["gold"],
            "matched": c["matched"],
            "precision": _ratio(c["matched"], c["proposed"]),
            "recall": _ratio(c["matched"], c["gold"]),
        }
        for name, c in sorted(fields.items())
    ]
    bins = [
        (
            sum(r["confidence_vs_match"][i]["n"] for r in rows),
            sum(r["confidence_vs_match"][i]["matched"] for r in rows),
        )
        for i in range(len(CONFIDENCE_BINS))
    ]
    return {
        **sums,
        "inputs": len(rows),
        "confidence_vs_match": _bin_rows(bins),
        "precision": _ratio(sums["matched"], sums["proposed"]),
        "recall": _ratio(sums["matched"], sums["gold"]),
        "citation_accuracy": _ratio(cited, sums["matched"]),
        "per_field": per_field,
    }


def _producers(fixtures: Path) -> dict[str, int]:
    """How many replayed recordings each producer label made."""
    return dict(
        Counter(
            json.loads(p.read_text(encoding="utf-8"))["produced_by"]
            for p in _recordings(fixtures)
        )
    )


def evaluation(fixtures: Path = FIXTURES) -> dict[str, Any]:
    """Compile and score every gold set; return the evaluation as a plain dict."""
    rows: list[dict[str, Any]] = []
    for gold_id, inputs, sub, sources in EVAL_INPUTS:
        gold, result, no_rules = _score(gold_id, inputs, sub, sources, fixtures)
        rows.append(
            {
                "id": gold_id,
                "inputs": list(inputs),
                "subsection": sub,
                "labeler": gold.labeler,
                "status": "no_rules" if no_rules else "ok",
                **_row(result),
            }
        )
    synthetic = [r for r in rows if r["id"].startswith("synthetic-")]
    return {
        "about": (
            "Compiler accuracy on the committed gold fixtures: each input is compiled "
            "offline and scored by field, clause and value (b2p compile-eval). "
            "Written by make compiler-eval; calibrate checks the hashes."
        ),
        "provider": PROVIDER,
        "endpoint": None,
        "prompt_version": PROMPT_VERSION,
        "recording_producers": _producers(fixtures),
        "hashes": fixture_hashes(fixtures),
        "inputs": rows,
        "totals": {"synthetic": _total(synthetic), "all": _total(rows)},
    }


def evaluation_bytes(fixtures: Path = FIXTURES) -> bytes:
    """The evaluation as canonical JSON: sorted keys, two-space indent, newline."""
    text = json.dumps(evaluation(fixtures), sort_keys=True, indent=2)
    return (text + "\n").encode("utf-8")


def write_evaluation(out: Path = ARTIFACT, fixtures: Path = FIXTURES) -> Path:
    """Write the evaluation to out through a temporary file and a rename."""
    write_atomic(out, evaluation_bytes(fixtures).decode("utf-8"))
    return out


NOT_MEASURED = "not measured for this model"


def compiler_score(
    host: str, model: str, path: Path = ARTIFACT
) -> dict[str, dict[str, Any]] | str:
    """Return the committed gold-evaluation totals (without the per-field rows) only
    for the target the recordings were made with (RECORDED_TARGET); any other host or
    model, or a missing or unreadable file, gives "not measured for this model"."""
    if (host, model) != (RECORDED_TARGET.host, RECORDED_TARGET.model):
        return NOT_MEASURED
    try:
        totals = json.loads(path.read_text(encoding="utf-8"))["totals"]
        return {
            name: {k: v for k, v in part.items() if k != "per_field"}
            for name, part in totals.items()
        }
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return NOT_MEASURED


def score_line(host: str, model: str) -> str:
    """One line for b2p compile: the measured totals or that none were measured."""
    got = compiler_score(host, model)
    head = f"compiler test score for {host} {model}: "
    if isinstance(got, str):
        return head + got
    t = got["all"]
    return head + (
        f"{t['matched']} of {t['gold']} gold values matched, "
        f"precision {t['precision']}, "
        f"recall {t['recall']} ({t['inputs']} gold inputs, recorded replay)"
    )
