"""This module is the b2p command line: validate, schemas, data, compile, run and more.

Validate checks one rules file, assumption set, layer manifest or run manifest.
Session 01 made it; Session 02 added data status, validate, add, remove, fetch and
build-store, and made a fetch that succeeded rebuild the store. Session 03 added
data proxy-accuracy. Session 07 added compile (a bill to a draft rules file) and
compile-eval (a draft scored against gold labels). Session 04 added run deterministic.
Session 05 added run simulate and reproduce. Session 06 added the evidence schema and
calibrate (calibration.json next to a run). The Session 07 recheck added
compiler-accuracy (the committed compiler gold evaluation that calibrate reads). The
NaviGator-only change (2026-10-13) renamed the compile provider openai to navigator.
Session V03 added data verify (data.lock checks) and data adopt (legacy data folders
into immutable objects), data notice (NOTICE from data.lock), data gc (unpinned data
generations) and runs sweep (dead .tmp run folders). Session V06 added geo build (the
ARCH-8 state boundary build from states/<id>.yaml); session F3 (run 9) added geo
context (the Georgia/Alabama context band of the results maps). Session V09 made
schemas export also write figure.v1.json (b2p.figure).
"""

import argparse
import contextlib
import json
import os
import re
import sys
import urllib.parse
from collections import Counter
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

from pydantic import BaseModel, ValidationError

from b2p import states
from b2p.compiler.answer import PROMPT_VERSION as PIECES_PROMPT
from b2p.compiler.answer import ROLE_TIMEOUT_S, Reader
from b2p.compiler.assemble import (
    CompileLog,
    JobError,
    compile_bill,
    dump_requests,
    text_hash,
    write_atomic,
)
from b2p.compiler.evaluation import ARTIFACT, score_line, write_evaluation
from b2p.compiler.extract import PROMPT_VERSION
from b2p.compiler.ingest import MAX_BYTES, IngestError
from b2p.compiler.ledger import (
    Ledger,
    SplitRefused,
    build_ledger,
    ledger_csv,
    ledger_md,
    ledger_paths,
    split_ledger,
)
from b2p.compiler.provider import (
    NAVIGATOR_HOST,
    NAVIGATOR_SAMPLING,
    RECORDED_TARGET,
    Ask,
    ProviderConfig,
    ProviderError,
    Target,
    default_sampling,
    fake_provider,
    load_config,
    navigator_provider,
    recording_provider,
)
from b2p.compiler.user_provider import (
    KEY_ENV,
    NO_MODEL_EXIT,
    NONE_MESSAGE,
    USER_PROVIDERS,
    build_user_ask,
    flag_problem,
    label_for,
)
from b2p.compiler.verify import (
    SLUG,
    GoldError,
    GoldSet,
    evaluate,
    format_eval_table,
    gold_clause_texts,
    gold_sources,
    load_gold,
)
from b2p.io import atomic_write
from b2p.rules import (
    RulesFile,
    YamlError,
    content_hash,
    read_yaml,
    rules_hash,
    runnable_problems,
    unconsumed_fields,
)
from b2p.runnames import DEFAULT_SCENARIOS, METRICS

if TYPE_CHECKING:
    from b2p.registry import LayerState

Kind = Literal["rules", "assumptions", "layer", "run"]

# The simulation stack (b2p.aggregate, calibrate, evidence, pipeline, runs) pulls in
# numpy, pyarrow and scipy, about 1 s of startup; the handlers that need it import it
# inside, so compile, compile-eval and validate start fast (Session 07 recheck PERF-1).
# The layer registry, store, download and input-manifest models (assumptions,
# manifests) load inside the data, validate, schemas and run handlers too, so compile
# and compile-eval start about 20 ms sooner (Session 07 recheck PERF-3).


def _schemas() -> dict[str, type[BaseModel]]:
    """The input and result models whose JSON Schemas b2p schemas export writes
    (V26-sobol added the sensitivity job's record, sensitivity.v1)."""
    from b2p.assumptions import AssumptionSet
    from b2p.manifests import CountyResult, LayerManifest, RunManifest, StateResult
    from b2p.sensitivity import SensitivityRecord

    return {
        "rules-file.schema.json": RulesFile,
        "assumption-set.schema.json": AssumptionSet,
        "layer-manifest.schema.json": LayerManifest,
        "run-manifest.schema.json": RunManifest,
        "state-result.schema.json": StateResult,
        "county-result.schema.json": CountyResult,
        "sensitivity.v1.json": SensitivityRecord,
    }


# evidence-studies.schema.json comes last; export_schemas imports EvidenceLibrary
# there because b2p.evidence loads scipy through b2p.draws.
EVIDENCE_SCHEMA = "evidence-studies.schema.json"


def detect_kind(data: dict[str, object]) -> Kind | None:
    """Guess the file kind from its top-level keys, or return None."""
    # A run manifest also holds rules and assumptions keys, so run_id is checked first.
    if "run_id" in data:
        return "run"
    if "rules" in data:
        return "rules"
    if "assumptions" in data:
        return "assumptions"
    if "join_key" in data:
        return "layer"
    return None


def export_schemas(out_dir: Path) -> list[Path]:
    """Write the seven JSON Schemas (inputs, result rows, evidence) and figure.v1.json
    (the Figure and answers file, session V09) into out_dir."""
    from b2p.evidence import EvidenceLibrary
    from b2p.figure import SCHEMA_FILE, figure_schema

    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    models: dict[str, type[BaseModel]] = {
        **_schemas(),
        EVIDENCE_SCHEMA: EvidenceLibrary,
    }
    for name, model in models.items():
        path = out_dir / name
        schema = model.model_json_schema()
        text = json.dumps(schema, indent=2, sort_keys=True) + "\n"
        atomic_write(path, text)
        written.append(path)
    path = out_dir / SCHEMA_FILE
    atomic_write(path, json.dumps(figure_schema(), indent=2, sort_keys=True) + "\n")
    written.append(path)
    return written


def _report(kind: Kind, data: dict[str, object]) -> list[str]:
    """Validate data as the given kind and return the lines to print."""
    from b2p.assumptions import AssumptionSet, assumptions_hash, missing_core_keys
    from b2p.manifests import LayerManifest, RunManifest

    if kind == "rules":
        rf = RulesFile.model_validate(data)
        lines = [f"OK rules {rf.id} {rf.version} hash {rules_hash(rf)[:12]}"]
        # D-4.11 G257 (Session V09): the note names how the rules were written.
        lines.append(f"authoring: {rf.source.authoring}")
        problems = runnable_problems(rf)
        lines.append("runnable: no" if problems else "runnable: yes")
        lines.extend(f"  {p}" for p in problems)
        unused = unconsumed_fields(rf)
        if unused:
            lines.append(f"not consumed by engine: {', '.join(unused)}")
        return lines
    if kind == "assumptions":
        s = AssumptionSet.model_validate(data)
        lines = [f"OK assumptions {s.id} {s.version} hash {assumptions_hash(s)[:12]}"]
        missing = missing_core_keys(s)
        if missing:
            lines.append(f"missing core keys: {', '.join(missing)}")
        return lines
    if kind == "layer":
        m = LayerManifest.model_validate(data)
        digest = content_hash(m.model_dump(mode="json"))[:12]
        return [f"OK layer {m.id} {m.status} hash {digest}"]
    r = RunManifest.model_validate(data)
    digest = content_hash(r.model_dump(mode="json"))[:12]
    return [f"OK run {r.run_id} {r.engine_version} hash {digest}"]


def _validate(path: Path) -> int:
    from b2p.manifests import error_lines

    if not path.is_file():
        print(f"INVALID {path}: file not found", file=sys.stderr)
        return 1
    try:
        data = read_yaml(path)
    except (YamlError, OSError) as exc:
        print(f"INVALID {path}", file=sys.stderr)
        print(str(exc), file=sys.stderr)
        return 1
    kind = detect_kind(data)
    if kind is None:
        print(f"INVALID {path}: unknown file kind", file=sys.stderr)
        return 1
    try:
        lines = _report(kind, data)
    except ValidationError as err:
        print(f"INVALID {path}", file=sys.stderr)
        for line in error_lines(err):
            print(line, file=sys.stderr)
        return 1
    print("\n".join(lines))
    return 0


# Codes for inputs a person can still give as pasted text.
PASTE_CODES = frozenset({"unreadable", "ocr_unavailable", "empty"})


def _fail(code: str, message: str, subsection: str | None = None) -> int:
    if code == "empty" and subsection is not None:
        code, message = "bad_args", f"subsection {subsection} matched no clause"
    print(f"ERROR {code}: {message}", file=sys.stderr)
    if code in PASTE_CODES:
        print("Paste text instead.", file=sys.stderr)
    return 1


def _summary(log: CompileLog) -> list[str]:
    lines = []
    for step in log.steps:
        lines.append(f"{step.step}: {step.count} ({step.detail}, {step.seconds:.2f} s)")
        lines += [f"  warning {w}" for w in step.warnings]
    shown = {w for step in log.steps for w in step.warnings}
    lines += [f"warning {w}" for w in log.warnings if w not in shown]
    lines += [
        f"rejected {r['clause']} {r['field']}: {r['codes']} (in draft: {r['in_draft']})"
        for r in log.rejected
    ]
    lines.append(f"model: {log.model}; prompt: {log.prompt_version}")
    if log.json_modes:
        modes = ", ".join(f"{mode} {n}" for mode, n in log.json_modes.items())
        lines.append(f"json mode: {modes}")
    lines.append(f"elapsed: {log.elapsed_s:.2f} s; status: {log.status}")
    return lines


def _ask(args: argparse.Namespace, modes: Counter[str]) -> tuple[Ask, str, Target]:
    """Build the ask function, the model name the log records and the target the
    request keys are built for (key v2); the NaviGator ask counts the json mode of
    each answer in modes. A replay keys for RECORDED_TARGET and never calls a model."""
    if args.provider == "fake":
        label = "fake provider replaying recordings"
        return fake_provider(args.recordings), label, RECORDED_TARGET
    if args.provider in USER_PROVIDERS:
        # V05d (A1-2): the user's key comes only from B2P_USER_LLM_KEY or a prompt.
        return build_user_ask(args, modes, f"prompt {PROMPT_VERSION}")
    # load_config refuses a model or base url holding the key (V20-keycheck).
    config = load_config(env_file=Path(".env"))
    ask = navigator_provider(config, modes=modes)
    host = urllib.parse.urlsplit(config.base_url).hostname or ""
    # V05c (A1-2): the host's own sampling; for NaviGator still NAVIGATOR_SAMPLING.
    target = Target(host=host, model=config.model, sampling=default_sampling(host))
    if args.record is not None:
        label = (
            f"UF NaviGator {config.model} ({host}), prompt {PROMPT_VERSION}"
            if host == NAVIGATOR_HOST
            else f"{label_for(host, config.model, False)}, prompt {PROMPT_VERSION}"
        )
        ask = recording_provider(ask, args.record, produced_by=label, modes=modes)
    return ask, config.model, target


def _reader(args: argparse.Namespace, model: str, modes: Counter[str]) -> Reader:
    """Step 6: a second reader or tie-breaker on the env file's host (NaviGator by
    default) with another model, recorded and replayed like the first reader."""
    if args.provider == "fake":
        target = Target(host=NAVIGATOR_HOST, model=model, sampling=NAVIGATOR_SAMPLING)
        return Reader(model, fake_provider(args.recordings), target)
    base = load_config(env_file=Path(".env"))
    config = ProviderConfig.model_validate({**base.model_dump(), "model": model})
    host = urllib.parse.urlsplit(config.base_url).hostname or ""
    target = Target(host=host, model=model, sampling=default_sampling(host))
    ask = navigator_provider(config, modes=modes, timeout_s=ROLE_TIMEOUT_S)
    if args.record is not None:
        label = f"{label_for(host, model, False)}, prompt {PIECES_PROMPT}"
        ask = recording_provider(ask, args.record, produced_by=label, modes=modes)
    return Reader(model, ask, target)


def _is_file(path: Path) -> bool:
    """Path.is_file, but a name the system refuses (too long) is simply not a file."""
    try:
        return path.is_file()
    except OSError:
        return False


def _target_problem(
    targets: list[Path], args: argparse.Namespace
) -> tuple[str, str] | None:
    """Refuse mismatched provider flags and outputs that would overwrite other work;
    an existing file is replaced only with --force."""
    if message := flag_problem(args):
        return "bad_args", message
    if args.recordings is None and args.provider == "fake" and not args.dump_requests:
        return "bad_args", "--recordings DIR is needed with --provider fake"
    inputs = {Path(str(i)).resolve() for i in args.inputs if _is_file(Path(str(i)))}
    try:
        return _clash(targets, args, inputs)
    except OSError:
        return "unwritable", "an output name the system refuses (too long?)"


def _clash(
    targets: list[Path], args: argparse.Namespace, inputs: set[Path]
) -> tuple[str, str] | None:
    seen: set[Path] = set()
    for target in targets:
        if not target.parent.is_dir():
            return "unwritable", f"folder for {target.name} does not exist"
        if target.is_dir() and target != args.dump_requests:
            return "unwritable", f"{target.name} is a folder"
        if target.resolve() in inputs | seen:
            return "unwritable", f"{target.name} is an input or another output"
        if target.is_file() and not args.force:
            return "unwritable", f"{target.name} already exists (use --force)"
        seen.add(target.resolve())
    return None


def _ask_or_log(
    args: argparse.Namespace, modes: Counter[str]
) -> tuple[Ask, str, Target]:
    """Build the ask; a config error still leaves a failed log at --log."""
    try:
        return _ask(args, modes)
    except ProviderError as exc:
        if args.log is not None:
            log = CompileLog(provider=args.provider, model="unknown")
            log.error = f"provider_error: {exc}"
            with contextlib.suppress(OSError):
                write_atomic(args.log, log.model_dump_json(indent=2) + "\n")
        raise


def _cache_note(log: CompileLog, args: argparse.Namespace) -> list[str]:
    """Name the default statute cache folder when the compile looked statutes up."""
    folder = Path(os.environ.get("B2P_DATA_DIR", "data")) / "statutes"
    looked = [s for s in log.steps if s.step == "resolve_statute"]
    fetched = any(
        s.count or [w for w in s.warnings if "new_section" not in w] for s in looked
    )
    return [f"statute cache: {folder}"] if fetched and not args.statute_cache else []


def _compile(args: argparse.Namespace, subsection: str | None) -> int:
    if subsection == "":
        return _fail("bad_args", "subsection is empty")
    stem = Path(urllib.parse.urlsplit(str(args.inputs[0])).path).stem.lower()
    rules_id = args.id or re.sub(r"[^a-z0-9]+", "-", stem).strip("-") or "draft"
    if not SLUG.fullmatch(rules_id):
        return _fail("bad_id", f"{rules_id!r} is not a lowercase slug")
    out = args.out or Path(f"{rules_id}-draft.yaml")
    ledger = list(ledger_paths(out))
    targets = [args.dump_requests] if args.dump_requests else [out, args.log, *ledger]
    if problem := _target_problem([t for t in targets if t is not None], args):
        return _fail(*problem)
    if args.dump_requests:
        if args.dump_requests.exists():
            return _fail("unwritable", f"{args.dump_requests.name} already exists")
        count = dump_requests(
            args.inputs,
            args.dump_requests,
            subsection=subsection,
            statute_cache=args.statute_cache,
            target=RECORDED_TARGET,
        )
        print(f"wrote {count} request files to {args.dump_requests}")
        return 0
    if args.provider == "none":  # V05d: no provider, no key, no env file, no call
        print(NONE_MESSAGE, file=sys.stderr)
        return NO_MODEL_EXIT
    modes: Counter[str] = Counter()
    ask, model, target = _ask_or_log(args, modes)
    if (args.second_model or args.tiebreak_model) and not args.pieces:
        return _fail("bad_args", "--second-model and --tiebreak-model need --pieces")
    if args.tiebreak_model and not args.second_model:
        return _fail("bad_args", "--tiebreak-model needs --second-model")
    second = _reader(args, args.second_model, modes) if args.second_model else None
    tie = _reader(args, args.tiebreak_model, modes) if args.tiebreak_model else None
    log = compile_bill(
        args.inputs,
        ask,
        provider=args.provider,
        model=model,
        target=target,
        rules_id=rules_id,
        title=args.title or f"Draft compiled from {stem}",
        out=out,
        log=args.log,
        subsection=subsection,
        statute_cache=args.statute_cache,
        json_modes=modes,
        ledger=(ledger[0], ledger[1]),
        pieces=args.pieces,
        second=second,
        tiebreak=tie,
    )
    print("\n".join(_summary(log) + _cache_note(log, args)))
    print(score_line(target.host, target.model))
    if log.status == "failed":
        code, _, message = (log.error or "internal: unknown").partition(": ")
        return _fail(code, message, subsection)
    print(f"draft: {out}")
    print(f"clause ledger: {ledger[0]}, {ledger[1]}")
    return 0


def _write_ledger(ledger: Ledger, csv_path: Path, md_path: Path) -> None:
    """Write the clause ledger CSV and Markdown and name them; OSError is unwritable."""
    for path, text in ((csv_path, ledger_csv(ledger)), (md_path, ledger_md(ledger))):
        try:
            write_atomic(path, text)
        except OSError as exc:
            raise JobError(f"unwritable: {path.name} ({type(exc).__name__})") from None
    print(f"clause ledger: {csv_path}, {md_path}")


def _ledger_parser(sub: "SubParsers") -> None:
    led = sub.add_parser(
        "clause-ledger",
        help="write the clause ledger of a rules file from its compile log",
    )
    led.add_argument("rules", type=Path, help="rules file whose statuses are counted")
    src = led.add_mutually_exclusive_group(required=True)
    src.add_argument("--log", type=Path, help="compile log (JSON)")
    src.add_argument(
        "--statutes",
        type=Path,
        nargs="+",
        help="statute texts <section>-<year>.txt to split instead of a compile log "
        "(a hand-written rules file: no compile, zero model calls)",
    )
    led.add_argument(
        "--subsection", help="with --statutes: split only this subsection, e.g. 7"
    )
    led.add_argument(
        "--out-prefix",
        type=Path,
        help="write <prefix>.csv and <prefix>.md; default <rules stem>-clause-ledger "
        "next to the rules file",
    )
    led.add_argument(
        "--review", type=Path, help="review sheet for the fallback clause total"
    )
    led.add_argument("--force", action="store_true", help="replace existing outputs")


def _clause_ledger(args: argparse.Namespace) -> int:
    """Run b2p clause-ledger: read only the rules file and the log (or the statute
    texts), write two files."""
    inputs = [args.rules, *(args.statutes or [args.log])]
    for path in inputs:
        if not _is_file(path):
            return _fail("not_found", f"{path.name} not found")
    log = None
    texts: list[tuple[str, str, str]] = []
    if args.statutes is None:
        try:
            log = _read_log(args.log)
        except (OSError, TooLargeError, UnicodeDecodeError, ValidationError) as exc:
            return _fail("log", f"{args.log.name} is not a compile log ({_why(exc)})")
    else:
        for path in args.statutes:
            try:
                _check_size(path)
                text = path.read_text(encoding="utf-8")
            except (OSError, TooLargeError, UnicodeDecodeError) as exc:
                return _fail("statutes", f"{path.name}: {_why(exc)}")
            texts.append((path.as_posix(), path.name.split("-", 1)[0], text))
    try:
        _check_size(args.rules)
        rf = RulesFile.model_validate(read_yaml(args.rules))
    except (YamlError, ValidationError, OSError, TooLargeError) as exc:
        return _fail("rules", f"{args.rules.name}: {_why(exc)}")
    if args.out_prefix is not None:
        base = args.out_prefix
        csv_path = base.with_name(base.name + ".csv")
        md_path = base.with_name(base.name + ".md")
    else:
        csv_path, md_path = ledger_paths(args.rules)
    review = args.review
    if review is None:
        guess = args.rules.with_name(f"{args.rules.stem}-review.md")
        review = guess if _is_file(guess) else None
    for target in (csv_path, md_path):
        if not target.parent.is_dir():
            return _fail("unwritable", f"folder for {target.name} does not exist")
        if target.resolve() in {p.resolve() for p in inputs}:
            return _fail("unwritable", f"{target.name} is an input")
        if target.exists() and not args.force:
            return _fail("unwritable", f"{target.name} already exists (use --force)")
    name = args.rules.as_posix()
    if log is None:
        try:
            ledger = split_ledger(
                rf, texts, rules_name=name, subsection=args.subsection
            )
        except SplitRefused as exc:
            return _fail("statutes", str(exc))
    else:
        ledger = build_ledger(log, rf, rules_name=name, review=review)
    if ledger.fallback:
        print(f"fallback: {ledger.fallback}", file=sys.stderr)
    try:
        _write_ledger(ledger, csv_path, md_path)
    except JobError as exc:
        return _fail(*str(exc).split(": ", 1))
    return 0


# argparse names its subparser type privately; the alias keeps it in one place.
type SubParsers = argparse._SubParsersAction[argparse.ArgumentParser]


def _compile_parser(sub: SubParsers) -> None:
    compile_ = sub.add_parser("compile", help="compile a bill into a draft rules file")
    compile_.add_argument("inputs", nargs="+")
    compile_.add_argument(
        "--provider",
        choices=(
            "fake",
            "navigator",
            "anthropic",
            "openai-compatible",
            "local",
            "none",
        ),
        required=True,
        help="navigator calls the model at B2P_LLM_BASE_URL (UF NaviGator "
        "https://api.ai.it.ufl.edu/v1 by default; any host must be on "
        "llm_hosts.yaml) with B2P_LLM_* from the environment or from .env in "
        "the current folder (the team's own use); anthropic "
        "(https://api.anthropic.com/v1), openai-compatible (--base-url, default "
        "https://api.openai.com/v1, allowlisted hosts only) and local (a loopback "
        "--base-url, needs B2P_LOCAL_MODE=1) need --model "
        f"and read your key only from the {KEY_ENV} variable or, with --key-prompt, "
        "from a hidden prompt; the key is never read from a file and never stored or "
        "printed; none calls no model and exits with "
        f"exit code {NO_MODEL_EXIT} (no model chosen; write the rules by hand, "
        "docs/hand-written-rules.md); fake replays --recordings",
    )
    compile_.add_argument(
        "--model", help="model id for anthropic, openai-compatible, local"
    )
    compile_.add_argument("--base-url", help="openai-compatible or local base url")
    compile_.add_argument(
        "--key-prompt",
        action="store_true",
        help=f"read the model key from a hidden prompt instead of {KEY_ENV}",
    )
    for flag in ("--recordings", "--record", "--out", "--log", "--statute-cache"):
        compile_.add_argument(flag, type=Path)
    compile_.add_argument("--dump-requests", type=Path)
    compile_.add_argument(
        "--second-model",
        help="with --pieces: a second reader on the same host (another maker's model); "
        "model-field rules are kept when both agree (step 6)",
    )
    compile_.add_argument(
        "--tiebreak-model",
        help="with --second-model: a model that reads only the pieces where the two "
        "readers disagree; a rule two of three give is kept",
    )
    compile_.add_argument(
        "--pieces",
        action="store_true",
        help="read the bill's own markup into pieces and ask every piece every "
        "question of the cited question file (step 4 of the extraction proof plan)",
    )
    compile_.add_argument(
        "--force", action="store_true", help="replace an existing --out or --log file"
    )
    compile_.add_argument(
        "--subsection", help="statute subsection number, e.g. 7 (parentheses allowed)"
    )
    for flag in ("--id", "--title"):
        compile_.add_argument(flag)


def _run_compile(args: argparse.Namespace) -> int:
    """Run compile; an error prints one line and a type only, never a traceback."""
    subsection = args.subsection
    if subsection is not None:  # "(7)" and "7" name the same subsection
        subsection = subsection.strip().strip("()")
    try:
        return _compile(args, subsection)
    except IngestError as exc:
        return _fail(exc.code, exc.message, subsection)
    except JobError as exc:
        code, _, message = str(exc).partition(": ")
        return _fail(code, message)
    except ProviderError as exc:
        return _fail("provider_error", str(exc))
    except Exception as exc:  # noqa: BLE001 - only the type, never a message
        print(f"ERROR internal: {type(exc).__name__}", file=sys.stderr)
        return 1


# The gold fixtures folder of this checkout, so compile-eval works from any folder.
FIXTURES_DIR = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "compiler"


def _eval_parser(sub: SubParsers) -> None:
    eval_ = sub.add_parser("compile-eval", help="score a draft against gold labels")
    eval_.add_argument("gold", type=Path)
    eval_.add_argument("draft", type=Path)
    eval_.add_argument("--log", type=Path, help="compile log; adds its rejections")
    eval_.add_argument("--fixtures", type=Path, default=FIXTURES_DIR)


class EvalInputError(Exception):
    """An eval input that cannot be used; args are the _fail code and message."""


class TooLargeError(Exception):
    """A file over MAX_BYTES; its message is safe to print (no path)."""


def _check_size(path: Path) -> None:
    """Refuse a file over MAX_BYTES before it is read."""
    size = path.stat().st_size
    if size > MAX_BYTES:
        raise TooLargeError(f"{size} bytes is over the {MAX_BYTES} byte limit")


def _why(exc: Exception) -> str:
    """The size message for a TooLargeError, else only the type name."""
    return str(exc) if isinstance(exc, TooLargeError) else type(exc).__name__


def _read_log(path: Path) -> CompileLog:
    """Read a compile log; a file over MAX_BYTES is refused before it is read."""
    _check_size(path)
    return CompileLog.model_validate_json(path.read_text(encoding="utf-8"))


def _no_rules(log: CompileLog | None) -> bool:
    """A job that failed with no_rules wrote no draft; it proposed nothing."""
    return bool(
        log and log.status == "failed" and (log.error or "").startswith("no_rules:")
    )


def _foreign(clauses: list[str], texts: dict[str, str]) -> str | None:
    """The first clause id that is not in the gold's source fixtures, if any."""
    return next((c for c in clauses if c not in texts), None)


def _load_eval_inputs(
    args: argparse.Namespace,
) -> tuple[GoldSet, dict[str, str], CompileLog | None, RulesFile | None]:
    """Read gold, log and draft; the draft is None for a no_rules job."""
    for path in (args.gold, args.log):
        if path is not None and not _is_file(path):
            raise EvalInputError("not_found", f"{path.name} not found")
    try:
        _check_size(args.gold)
        gold = load_gold(args.gold)
        texts = gold_clause_texts(gold, args.fixtures)
    except (GoldError, IngestError) as exc:
        raise EvalInputError("gold", str(exc)) from exc
    except (OSError, TooLargeError) as exc:
        raise EvalInputError("gold", _why(exc)) from exc
    try:
        log = None if args.log is None else _read_log(args.log)
    except (OSError, TooLargeError, UnicodeDecodeError, ValidationError) as exc:
        msg = f"{args.log.name} is not a compile log ({_why(exc)})"
        raise EvalInputError("log", msg) from exc
    if not _is_file(args.draft):
        if not _no_rules(log):
            raise EvalInputError("not_found", f"{args.draft.name} not found")
        return gold, texts, log, None
    try:
        _check_size(args.draft)
        draft = RulesFile.model_validate(read_yaml(args.draft))
    except (YamlError, ValidationError, OSError, TooLargeError) as exc:
        raise EvalInputError("draft", f"{args.draft.name}: {_why(exc)}") from exc
    return gold, texts, log, draft


def _check_sources(
    args: argparse.Namespace,
    gold: GoldSet,
    texts: dict[str, str],
    log: CompileLog | None,
    draft: RulesFile | None,
) -> None:
    """Refuse a draft or log compiled from inputs other than the gold's sources,
    and a failed log given with a draft (so no rejection is counted twice).
    With no draft, the log's input hashes must all be hashes of gold sources."""
    source = gold.source_fixture
    if draft and log and log.status == "failed":  # a failed job wrote no draft
        raise EvalInputError("log", f"{args.log.name} is the log of a failed job")
    if draft and log and text_hash(log.input_sha256) != draft.source.text_hash:
        raise EvalInputError("log", f"{args.log.name} is the log of another job")
    if draft and (bad := _foreign([r.citation.clause for r in draft.rules], texts)):
        raise EvalInputError("draft", f"not compiled from {source} (clause {bad})")
    if log and (bad := _foreign([e.get("clause", "") for e in log.rejected], texts)):
        raise EvalInputError("log", f"not compiled from {source} (clause {bad})")
    if log and draft is None:
        hashes = {s.sha256 for s in gold_sources(gold, args.fixtures)}
        if not log.input_sha256 or not set(log.input_sha256) <= hashes:
            raise EvalInputError("log", f"not compiled from {source}")


def _compile_eval(args: argparse.Namespace) -> int:
    try:
        gold, texts, log, draft = _load_eval_inputs(args)
        _check_sources(args, gold, texts, log, draft)
        result = evaluate(gold, draft, texts, rejected=log.rejected if log else [])
    except EvalInputError as exc:
        return _fail(*exc.args)
    except (GoldError, IngestError) as exc:
        return _fail("gold", str(exc))
    except Exception as exc:  # noqa: BLE001 - only the type, never a message
        print(f"ERROR internal: {type(exc).__name__}", file=sys.stderr)
        return 1
    if draft is None:
        print("no draft: the compile failed with no_rules; scored as no proposals")
    print(format_eval_table(result))
    return 0


def _compiler_accuracy(out: Path) -> int:
    """Run b2p compiler-accuracy: compile every gold fixture and write the result."""
    if not out.parent.is_dir():
        return _fail("unwritable", f"folder for {out.name} does not exist")
    try:
        path = write_evaluation(out)
    except (ValueError, OSError) as exc:
        return _fail("eval", str(exc))
    print(f"compiler evaluation written to {path}")
    return 0


def _data_validate() -> int:
    """Print one line per layer and return 1 when any manifest is invalid."""
    from b2p.registry import scan

    invalid = 0
    for s in scan():
        if s.status == "invalid":
            invalid += 1
            print(f"INVALID {s.id}: {s.problem}", file=sys.stderr)
        elif s.status == "missing":
            print(f"MISSING {s.id}: {s.problem}")
        else:
            print(f"OK {s.id} {s.status}")
    return 1 if invalid else 0


def _data_unregister(layer_id: str) -> int:
    """b2p data unregister: the Session 02 registry delete (renamed by V25b)."""
    from b2p.datalock import layer_dir
    from b2p.registry import remove_layer

    deps = remove_layer(layer_id)
    folder = layer_dir(deps.layer_id)
    print(f"removed layers/{deps.layer_id}/ and its index entry")
    print(f"steps that used it: {', '.join(deps.steps) or 'none'}")
    print(f"assumption keys that cite it: {', '.join(deps.assumption_keys) or 'none'}")
    print(f"data in {folder} is kept; delete it by hand if unused")
    return 0


ALACHUA = 11
LOCAL_ONLY = (
    "Alachua only (DOR county 11) on this machine (team lead rule A3, 2026-11-06); "
    "other counties run only on the statewide server with B2P_STATEWIDE=1"
)


def _statewide() -> bool:
    """True only on the statewide server, where B2P_STATEWIDE is exactly 1 (A3)."""
    return os.environ.get("B2P_STATEWIDE") == "1"


def _county_list(text: str) -> list[int]:
    """Parse --counties 11,1 style text into sorted county numbers of the state pack.

    Outside the statewide server (A3) only Alachua (11) is accepted."""
    try:
        numbers = sorted({int(part) for part in text.split(",")})
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"not a list of numbers: {text!r}") from exc
    pack = states.active()
    if not all(n in pack.county_fips for n in numbers):
        lo, hi = pack.county_numbers
        raise argparse.ArgumentTypeError(f"DOR county numbers run from {lo} to {hi}")
    if numbers != [ALACHUA] and not _statewide():
        raise argparse.ArgumentTypeError(LOCAL_ONLY)
    return numbers


def _other_county_run(folder: Path, command: str) -> int | None:
    """Refuse (exit 2) a run folder whose manifest counties are not Alachua alone,
    unless the statewide server (A3, V20-alachua): reproduce, run sweep, run variant
    and sensitivity run the run's own counties, which --counties never checked. A
    folder or manifest that cannot be read is left to the command's own error."""
    if _statewide():
        return None
    path = Path(folder)
    path = path if path.name == "manifest.json" else path / "manifest.json"
    try:
        body = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None  # no readable manifest: the command reports its own error
    # checker low 1: a manifest that names no county list cannot be shown to be
    # Alachua, so it is refused, never let through
    counties = body.get("counties") if isinstance(body, dict) else None
    ints = isinstance(counties, list) and all(
        type(c) is int
        for c in counties  # bool and float are not county numbers
    )
    if ints and counties and set(counties) == {ALACHUA}:
        return None
    print(f"b2p {command}: {LOCAL_ONLY} (the run's counties: {counties})",
          file=sys.stderr)  # fmt: skip
    return 2


LARGE = (
    "lists a single download over 100 MB; ask the team lead first (CLAUDE.md), then "
    "fetch it on purpose with --allow-large"
)


def _fetched(s: "LayerState") -> str:
    snap = s.manifest.snapshot if s.manifest else None
    detail = f", {snap.rows:,} rows, snapshot {snap.date}" if snap else ""
    coverage = s.manifest.coverage if s.manifest else "-"
    return f"fetched {s.id}: {s.status}, {coverage}{detail}"


def _build_store() -> int:
    """Rebuild the store, print its views and join report, and return the exit code."""
    import duckdb  # loaded here, so the other commands start without it

    from b2p.districts import last_report
    from b2p.download import data_dir
    from b2p.store import build_store, join_report, view_names

    try:
        path = build_store()
        views = view_names()
        print(f"built {path} with views: {', '.join(views) or 'none'}")
        if "parcels" in views:
            for key, value in join_report().items():
                print(f"  {key}: {value:,}")
        if "parcel_districts" in views and (rep := last_report(data_dir())):
            for line in rep.lines():
                print(f"  {line}")
    except (ValueError, OSError, duckdb.Error) as exc:
        print(f"b2p data build-store: {exc}", file=sys.stderr)
        return 1
    return 0


def _data_fetch(args: argparse.Namespace) -> int:
    """Fetch one layer or all, then rebuild the store when any fetch succeeded.

    Exit 2 when only manual steps are missing, else 1 for any failure.
    """
    if args.all == (args.id is not None):
        print("b2p data fetch: give one layer id or --all", file=sys.stderr)
        return 1
    from b2p.download import ManualStepsNeeded
    from b2p.registry import (
        MANUAL,
        SAMPLE_MAX_BYTES,
        SKIPPED,
        fetch_all,
        fetch_layer,
        listed_over,
    )  # fmt: skip

    if args.counties is None and not _statewide():
        args.counties = [ALACHUA]
        print(f"b2p data fetch: {LOCAL_ONLY}; fetching county 11", file=sys.stderr)
    if not args.all:
        big = None if args.allow_large else listed_over(args.id)
        if big is not None:
            print(f"b2p data fetch {args.id}: {big:,} bytes; it {LARGE}",
                  file=sys.stderr)  # fmt: skip
            return 1
        try:
            print(_fetched(fetch_layer(args.id, args.counties)))
        except ManualStepsNeeded as exc:
            print(f"{args.id}: {MANUAL}{exc}", file=sys.stderr)
            return 2
        except Exception as exc:  # one line, not a traceback, for any fetch failure
            print(f"b2p data fetch {args.id}: {exc}", file=sys.stderr)
            return 1
        return _build_store()
    code, fetched = 0, False
    # V20-alachua: --all skips every layer listing a download over 100 MB (as
    # --sample always did) unless --allow-large; a skipped layer is named, with size.
    cap = None if args.allow_large else SAMPLE_MAX_BYTES
    for s in fetch_all(args.counties, max_bytes=cap):
        if s.problem is None:
            print(_fetched(s))
            fetched = True
            continue
        if s.problem.startswith(SKIPPED):  # F7 for V34 (G1): named, not a failure
            print(f"{s.id}: {s.problem}", file=sys.stderr)
            continue
        print(f"{s.id}: {s.problem}", file=sys.stderr)
        code = 2 if s.problem.startswith(MANUAL) and code != 1 else 1
    if fetched and _build_store() != 0:
        return 1
    return code


def _matched(got: dict[str, Any]) -> str:
    """Return 'M of N parcels match (S%)', or say that nothing was compared."""
    share = "no parcel has both classes" if got["share"] is None else ""
    share = share or f"({100 * got['share']:.1f}%)"
    return f"{got['matches']} of {got['compared']} parcels match {share}"


def _proxy_accuracy(co_no: int) -> int:
    """Print the share of parcels whose proxy class equals the verified class."""
    from b2p.parcels_view import proxy_accuracy
    from b2p.registry import data_dir

    got = proxy_accuracy(data_dir(), co_no)
    print(f"county {co_no}: {_matched(got)}")
    print(f"  verified class not other: {_matched(got['excluding_other'])}")
    if got["two_family_note"]:
        print(f"  note: {got['two_family_note']}")
    for verified, row in sorted(got["confusion"].items()):
        for proxy, count in sorted(row.items()):
            print(f"  {verified} -> {proxy}: {count:,}")
    return 0


def _data_verify(previous: Path | None, counties: list[int] | None = None) -> int:
    """Print one line per data.lock problem and return 1 when there is any; with
    counties, only those counties' rows (and statewide rows) are checked against the
    local data."""
    from b2p.datalock import head_previous, lock_path, read_lock, verify_lock

    path = lock_path()
    old = previous if previous is not None else head_previous()
    fips = (
        None if counties is None else [states.active().county_fips[n] for n in counties]
    )
    problems = verify_lock(path, previous=old, counties=fips)
    for line in problems:
        print(line, file=sys.stderr)
    if problems:
        return 1
    rows = len(read_lock(path).entries)
    print(f"data.lock ok: {rows} rows in {path}")
    return 0


def _data_adopt() -> int:
    """Move legacy layer folders into immutable objects and print each layer."""
    from b2p.datalock import adopt, pinned

    skipped: list[str] = []
    before = pinned().lock_sha
    adopted = adopt(skipped=skipped)
    moved = pinned().lock_sha != before
    for layer_id in adopted:
        print(f"adopted {layer_id}")
    for line in skipped:
        print(f"skipped {line}")
    if moved and not adopted:
        print("data/current moved to the generation of the current data.lock")
    if not adopted and not skipped:
        print("nothing to adopt: every layer with data is in data/current already")
    print(f"data/current: gen/{pinned().lock_sha or '(none, legacy folders)'}")
    return 0


def _data_notice(check: bool) -> int:
    """Write NOTICE from data.lock; with check, exit 1 when NOTICE differs."""
    from b2p.datalock import lock_path, read_lock, write_atomic_bytes
    from b2p.notice import notice_path, render_notice

    path = lock_path()
    body = render_notice(read_lock(path))
    target = notice_path(path)
    try:
        same = target.read_bytes() == body
    except FileNotFoundError:
        same = False
    if check:
        if not same:
            print(f"{target} is stale; run b2p data notice", file=sys.stderr)
            return 1
        print(f"NOTICE ok: {target}")
        return 0
    if not same:
        write_atomic_bytes(target, body)
    print(f"NOTICE written to {target}")
    return 0


def _data_gc(args: argparse.Namespace) -> int:
    """Run b2p data gc in the main checkout; one line and exit 1 when refused or
    when a pin source cannot be read (then nothing is deleted)."""
    from b2p.download import REPO, data_dir
    from b2p.retention import gc

    rep = gc(
        REPO,
        data_dir(),
        runs=args.runs or (),
        worktrees=args.worktrees,
        dry_run=args.dry_run,
    )
    if rep.refused:
        print(f"b2p data gc: {rep.refused}", file=sys.stderr)
        return 1
    for line in rep.skipped:
        print(f"skipped: {line}")
    if rep.problems:
        print("b2p data gc: deleted nothing (fail closed):", file=sys.stderr)
        for line in rep.problems:
            print(f"  {line}", file=sys.stderr)
        return 1
    for sha, sources in rep.pins.items():
        print(f"kept gen/{sha[:12]}: {'; '.join(sources)}")
    verb = "would delete" if rep.dry_run else "deleted"
    for sha in rep.deleted_gens:
        print(f"{verb} gen/{sha}")
    for item in rep.deleted_objects:
        print(f"{verb} objects/{item}")
    print(
        f"gc: {verb} {len(rep.deleted_gens)} generations and "
        f"{len(rep.deleted_objects)} objects"
    )
    return 0


def _runs(args: argparse.Namespace) -> int:
    """Run b2p runs sweep: remove .tmp run folders that are not live."""
    from b2p.retention import SWEEP_TTL, sweep

    rep = sweep(args.out, dry_run=args.dry_run)
    verb = "would remove" if args.dry_run else "removed"
    for name in rep.removed:
        print(f"{verb} {args.out / name}")
    for name in rep.live:
        print(f"kept live {args.out / name}")
    for name in rep.refused:
        print(f"refused {args.out / name}: a symbolic link, not followed")
    hours = SWEEP_TTL.total_seconds() / 3600
    print(f"sweep: {verb} {len(rep.removed)} (ttl {hours:g} h, an estimate)")
    return 0


def _publish(args: argparse.Namespace) -> int:
    """Run b2p publish (WD-4): refusals, k null first, print to stderr and exit 1."""
    from b2p.grid_export import CONFIG_PATH, ExportRefused
    from b2p.publish import publish_site

    try:
        result = publish_site(
            args.workspace,
            args.out,
            args.config or CONFIG_PATH,
            allow_synthetic=args.allow_synthetic,
        )
    except ExportRefused as err:
        print(err, file=sys.stderr)
        return 1
    n = len(result.run_ids)
    k = (
        "null (grid not published: small-cell limit not set)"
        if result.k is None
        else result.k
    )
    print(f"publish: {n} published runs, k {k}, to {result.out}")
    return 0


def _publish_run(args: argparse.Namespace) -> int:
    """Run b2p publish-run: add a run folder to a project as its published run."""
    from b2p.grid_export import ExportRefused
    from b2p.publish import add_published_run

    try:
        pid, rid = add_published_run(
            args.workspace, args.run, args.project, args.title, args.label
        )
    except ExportRefused as err:
        print(err, file=sys.stderr)
        return 1
    print(f"publish-run: project {pid} publishes run {rid} in {args.workspace}")
    return 0


def _data(action: str, args: argparse.Namespace) -> int:
    """Run one b2p data action and turn refusals into exit code 1."""
    from b2p.registry import add_layer, error_lines, layers_dir, scan, status_table

    try:
        if action == "status":
            print(status_table(scan()))
            return 0
        if action == "validate":
            return _data_validate()
        if action == "build-store":
            return _build_store()
        if action == "fetch":
            return _data_fetch(args)
        if action == "proxy-accuracy":
            return _proxy_accuracy(args.county)
        if action == "verify":
            return _data_verify(args.previous, args.counties)
        if action == "adopt":
            return _data_adopt()
        if action == "notice":
            return _data_notice(args.check)
        if action == "gc":
            return _data_gc(args)
        if action in ("disable", "remove"):  # V25b, lead Q7 (b): remove = disable
            return _data_disable(args.id)
        if action == "add" and args.user:
            return _data_add_user(args.form)
        if action == "add":
            state = add_layer(args.form)
            print(f"added {state.id} as {state.status} in {layers_dir() / state.id}")
            return 0
        if action == "unregister":
            return _data_unregister(args.id)
        # lead re-check (2026-11-22): a new subcommand must never delete by default
        raise ValueError(f"unknown action {action!r}")
    except ValidationError as err:
        print(f"b2p data {action}: refused", file=sys.stderr)
        for line in error_lines(err):
            print(line, file=sys.stderr)
    except (ValueError, OSError) as exc:
        print(f"b2p data {action}: {exc}", file=sys.stderr)
    return 1


def _data_disable(layer_id: str) -> int:
    """b2p data disable (V25b, lead Q1): check the layer may be turned off and print
    its fallback and the variant command; nothing is written."""
    from b2p import layerset

    layerset.check([layer_id])
    print(f"{layer_id}: {layerset.fallbacks()[layer_id].text}")
    print(f"b2p run variant --parent <run folder> --layers=-{layer_id}")
    return 0


def _data_add_user(form: Path) -> int:
    """b2p data add --user (V25b, A1-4): validate and copy a user layer."""
    from b2p.assumptions import load_assumptions
    from b2p.pipeline import ASSUMPTIONS
    from b2p.registry import add_user_layer

    keys = {a.key for a in load_assumptions(ASSUMPTIONS).assumptions}
    print(f"added user layer in {add_user_layer(form, keys)}")
    return 0


def _geo_build(state: str, point_join: str | None = None) -> int:
    """Run b2p geo build for states/<state>.yaml; print sizes, shas and attempts.

    With point_join (comma separated layer keys, Session V07) only those point join
    files are fetched and written; the display layers and app files are untouched.
    """
    from b2p.download import safe_child
    from b2p.geo import (
        GeoBuildError,
        build,
        build_point_join,
        default_outputs,
        load_pack,
    )

    try:
        pack_path = safe_child(states.STATES_DIR, f"{state}.yaml")
        pack = load_pack(pack_path)
        if point_join is not None:
            keys = [k.strip() for k in point_join.split(",") if k.strip()]
            rep = build_point_join(pack_path, keys)
            for line in rep.attempts:
                print(line)
            for name, size, sha in rep.files:
                print(f"file {name}: {size:,} bytes, sha256 {sha}")
            print(f"point join files written; data.lock sha256 {rep.lock_sha}")
            return 0
        topo, ts = default_outputs(pack)
        rep = build(pack_path, topo_path=topo, ts_path=ts)
    except (GeoBuildError, ValueError, OSError) as exc:
        print(f"b2p geo build: NOT DONE: {exc}", file=sys.stderr)
        for line in getattr(exc, "attempts", ()):
            print(f"  {line}", file=sys.stderr)
        return 1
    for line in rep.attempts:
        print(line)
    for name, size, sha in rep.files:
        print(f"file {name}: {size:,} bytes, sha256 {sha}")
    for key, ok in rep.coverage_valid.items():
        print(f"coverage {key}: {'valid' if ok else 'NOT valid before simplify'}")
    for key, size in rep.layer_bytes.items():
        print(f"topojson {key}: {size:,} bytes")
    print(f"topojson total: {rep.topo_bytes:,} bytes, {rep.arcs} arcs, crs {rep.crs}")
    print(f"svg module: {rep.ts_bytes:,} bytes; data.lock sha256 {rep.lock_sha}")
    print(f"wrote {topo} and {ts}")
    return 0


def _geo_context(state: str) -> int:
    """Run b2p geo context (Session F3 run 9): fetch the pack's context state file,
    write app/src/map/<state>ContextData.ts fitted to the committed county build and
    append its data.lock row; print the file, size, sha and the other states check."""
    from b2p.download import safe_child
    from b2p.geo import (
        GeoBuildError,
        build_context,
        default_context_output,
        default_outputs,
        load_pack,
    )

    try:
        pack_path = safe_child(states.STATES_DIR, f"{state}.yaml")
        pack = load_pack(pack_path)
        topo, _ = default_outputs(pack)
        ts = default_context_output(pack)
        rep = build_context(pack_path, topo_path=topo, ts_path=ts)
    except (GeoBuildError, ValueError, OSError) as exc:
        print(f"b2p geo context: NOT DONE: {exc}", file=sys.stderr)
        for line in getattr(exc, "attempts", ()):
            print(f"  {line}", file=sys.stderr)
        return 1
    for line in rep.attempts:
        print(line)
    for name, size, sha in rep.files:
        print(f"file {name}: {size:,} bytes, sha256 {sha}")
    print(f"context module: {rep.ts_bytes:,} bytes; data.lock sha256 {rep.lock_sha}")
    print(f"wrote {ts}")
    return 0


def _scenario_list(text: str) -> list[str]:
    names = [part.strip() for part in text.split(",") if part.strip()]
    if not names:
        raise argparse.ArgumentTypeError("name at least one scenario")
    return names


def _run_parser(sub: SubParsers) -> None:
    run = sub.add_parser("run", help="run the engine")
    run_sub = run.add_subparsers(dest="action", required=True)
    det = run_sub.add_parser("deterministic", help="one run with no draws")
    det.add_argument(
        "--counties", type=_county_list, required=True, help="DOR numbers, e.g. 11"
    )
    det.add_argument(
        "--scenarios",
        type=_scenario_list,
        default=list(DEFAULT_SCENARIOS),
        help="rules file ids in rules/ or paths, comma separated",
    )
    det.add_argument("--out", type=Path, default=Path("workspace/runs"))
    # V27a WP1b: "current" is the headline; "sensitivity" reads the cited
    # sensitivity values of the reference tables (labelled, never the headline).
    det.add_argument(
        "--reference-arm",
        choices=("current", "sensitivity"),
        default="current",
        help="reference table arm: current (headline) or sensitivity",
    )
    sim = run_sub.add_parser("simulate", help="draws, ranges and a run manifest")
    sim.add_argument(
        "--counties", type=_county_list, required=True, help="DOR numbers, e.g. 11"
    )
    sim.add_argument(
        "--scenarios",
        type=_scenario_list,
        default=list(DEFAULT_SCENARIOS),
        help="rules file ids in rules/ or paths, comma separated",
    )
    sim.add_argument("--draws", type=int, help="default: simulation_draws")
    sim.add_argument("--seed", type=int, help="default: simulation_seed")
    sim.add_argument("--metric", choices=METRICS, default="permits_authorized")
    sim.add_argument("--out", type=Path, default=Path("workspace/runs"))
    sim.add_argument(
        "--chunk",
        type=int,
        help="counties per chunk; default: B2P_COUNTIES_PER_CHUNK, else the set's",
    )
    sim.add_argument(
        "--assumptions", type=Path, help="assumption set file; default fl-2026q3.yaml"
    )
    # V21 3b: a 2.x run names each county's fitted-parameter file (b2p.fitted)
    sim.add_argument(
        "--fitted", type=_fitted_pair, action="append", default=[],
        metavar="FIPS=SHA", help="a 2.x run: a county's fitted file sha (repeat)",
    )  # fmt: skip
    sim.add_argument(
        "--allow-planted", action="store_true",
        help="a 2.x run may read a planted (test) fitted file, labelled never real",
    )  # fmt: skip
    # V21 3b (lead decision (c)): the beta sensitivity sweep of a 2.x run, its own job
    swp = run_sub.add_parser(
        "sweep", help="the beta sensitivity sweep of a 2.x run folder (its own job)"
    )
    swp.add_argument("run_folder", type=Path, help="a published 2.x run folder")
    var = run_sub.add_parser(
        "variant",
        help="a layer- or method-variant run of a published run (A1-4, A2-M5; a new "
        "run, one axis)",
    )
    var.add_argument("--parent", type=Path, required=True, help="the parent run folder")
    axis = var.add_mutually_exclusive_group(required=True)  # exactly one axis
    axis.add_argument(
        "--layers",
        help="comma separated -<layer id> (turn off) or +<layer id> (back on); "
        "write --layers=-<id> so the leading minus is not read as an option",
    )
    axis.add_argument(
        "--method",
        help="<slot>=<method id> for one slot of the parent's methods map (2.x runs)",
    )


def _fitted_pair(text: str) -> tuple[str, str]:
    """FIPS=SHA (V21 3b): a county FIPS and its fitted file's 64 hex sha."""
    fips, sep, sha = text.partition("=")
    if (
        not sep
        or not re.fullmatch(r"\d{5}", fips)
        or not re.fullmatch(r"[0-9a-f]{64}", sha)
    ):
        raise argparse.ArgumentTypeError(f"need FIPS=SHA (5 digits = 64 hex): {text!r}")
    return fips, sha


def _simulate(args: argparse.Namespace) -> int:
    """Run b2p run simulate; print the run folder, state medians and the footer."""
    from b2p.manifests import error_lines
    from b2p.runs import run_simulation

    try:
        folder = run_simulation(
            args.counties,
            args.scenarios,
            args.out,
            draws=args.draws,
            seed=args.seed,
            metric=args.metric,
            chunk=args.chunk,
            assumptions=args.assumptions,
            fitted=dict(args.fitted) or None,
            allow_planted=args.allow_planted,
        )
    except ValidationError as err:
        print("b2p run simulate: refused", file=sys.stderr)
        for line in error_lines(err):
            print(line, file=sys.stderr)
        return 1
    except (ValueError, OSError) as exc:
        print(f"b2p run simulate: {exc}", file=sys.stderr)
        return 1
    print(f"run written to {folder}")
    log = (folder / "run.log").read_text(encoding="utf-8").splitlines()
    # V30 fresh e2e F4, F13: the summary run.log records (headline, demand-limited,
    # uncapped, ADU and floor lines), then the footer.
    for line in log:
        if line.startswith("summary: "):
            print(line[len("summary: ") :])
    print(log[-1])
    return 0


def _reproduce(folder: Path, from_atoms: bool = False) -> int:
    """Run b2p reproduce; exit 1 when an input changed or an output differs.
    from_atoms (V23 WP3, D-4.9) re-simulates from the run's atom tables alone."""
    from b2p.runs import ReproduceError, reproduce, reproduce_from_atoms

    try:
        report = reproduce_from_atoms(folder) if from_atoms else reproduce(folder)
    except ReproduceError as exc:
        print(f"b2p reproduce: {exc}", file=sys.stderr)
        return 1
    except (ValueError, OSError) as exc:
        print(f"b2p reproduce: {exc}", file=sys.stderr)
        return 1
    if not report.matches:
        print(
            f"b2p reproduce: run {report.run_id} does not reproduce; "
            f"{len(report.mismatched)} of {len(report.compared)} output hashes differ:",
            file=sys.stderr,
        )
        for name in report.mismatched:
            print(f"  {name}", file=sys.stderr)
        return 1
    # Session F7 (Q1, lead decision 2026-11-22): the facts it verified, the same three
    # lines the Reproduce page (D7, M12) shows; a fact not checked is not printed.
    from b2p.vocab import label

    if report.lock_sha is not None:
        print(f"data.lock {report.lock_sha} verified")
    print(f"{report.draws:,} {label('terms', 'simulated_futures')}, seed {report.seed}")
    if report.run_hash is not None:
        print(f"outputs match published run_hash {report.run_hash}")
    print(
        f"reproduce: run {report.run_id} matches "
        f"({len(report.compared)} output hashes compared"
        + (", from atoms)" if from_atoms else ")")
    )
    return 0


def _fingerprint_compare(a: Path, b: Path, rule: Path | None) -> int:
    """Run b2p fingerprint compare (V04 ARCH-5): exit 0 when the runs agree under
    the committed cross-machine rule, 1 when a value outside near_ties differs, 2
    when a folder or the rule cannot be read."""
    from b2p.numprint import compare_runs, load_rule

    try:
        got = compare_runs(a, b, load_rule(rule))
    except (ValueError, OSError) as exc:
        print(f"b2p fingerprint compare: {exc}", file=sys.stderr)
        return 2
    lines = got.lines()
    print(lines[0])
    for line in lines[1:]:
        print(line, file=sys.stdout if got.ok else sys.stderr)
    return 0 if got.ok else 1


def _calibrate(folder: Path, data: Path | None) -> int:
    """Run b2p calibrate; print the calibration file path, or one line and exit 1."""
    from b2p.calibrate import calibrate
    from b2p.manifests import error_lines

    try:
        path = calibrate(folder, data)
    except ValidationError as err:
        print("b2p calibrate: refused", file=sys.stderr)
        for line in error_lines(err):
            print(line, file=sys.stderr)
        return 1
    except (ValueError, OSError) as exc:
        print(f"b2p calibrate: {exc}", file=sys.stderr)
        return 1
    print(f"calibration written to {path}")
    return 0


def _sensitivity(args: argparse.Namespace) -> int:
    """Run b2p sensitivity: write the run's Sobol record (b2p.sensitivity); print
    its path and each output's group indices or why none were computed."""
    from b2p.sensitivity import ADDENDUM, run_sensitivity

    try:
        path = run_sensitivity(args.folder, args.data, args.addendum or ADDENDUM)
    except (ValueError, OSError) as err:
        print(f"b2p sensitivity: {err}", file=sys.stderr)
        return 1
    import json as _json

    rec = _json.loads(path.read_text(encoding="utf-8"))
    print(path)
    for label in rec["labels"]:
        print(f"label: {label}")
    for o in rec["outputs"]:
        head = f"{o['scenario']} {o['output']}"
        if o["indices"] is None:
            print(f"{head}: {o['not_computed']}")
            continue
        stamp = (o["convergence"] or {}).get("stamp")
        print(f"{head}: mean {o['mean']:.6g}" + (f" ({stamp})" if stamp else ""))
        for r in o["indices"]:
            print(
                f"  {r['group']} {r['name']}: S {r['first']:.3f} "
                f"[{r['first_ci'][0]:.3f}, {r['first_ci'][1]:.3f}], "
                f"T {r['total']:.3f} [{r['total_ci'][0]:.3f}, {r['total_ci'][1]:.3f}]"
            )
    return 0


def _sweep(args: argparse.Namespace) -> int:
    """Run b2p run sweep: write the run's beta sweep beside it; print its folder and
    the state band at each beta."""
    import json as _json

    from b2p.runs import BETA_SWEEP_FILE, run_sweep

    try:
        folder = run_sweep(args.run_folder)
    except (ValueError, OSError) as err:
        print(f"b2p run sweep: {err}", file=sys.stderr)
        return 1
    print(folder)
    for r in _json.loads((folder / BETA_SWEEP_FILE).read_text(encoding="utf-8")):
        if r["level"] == "state":
            print(
                f"{r['scenario']}: beta {r['beta']:.6g}: median {r['median']}, "
                f"p10 {r['p10']}, p90 {r['p90']}"
            )
    return 0


def _variant(args: argparse.Namespace) -> int:
    """Run b2p run variant (V25b): print the variant's folder and its stamps."""
    from b2p.runs import run_variant

    try:
        folder = run_variant(args.parent, args.layers, method=args.method)
    except (ValueError, OSError) as err:
        print(f"b2p run variant: {err}", file=sys.stderr)
        return 1
    print(folder)
    m = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    for key in ("layer_variant", "method_variant"):
        for line in (m.get(key) or {}).get("labels", []):
            print(f"label: {line}")
    return 0


def _run(args: argparse.Namespace) -> int:
    """Run b2p run deterministic; print the run folder, funnels and timings."""
    if args.action == "simulate":
        return _simulate(args)
    if args.action == "sweep" and (
        got := _other_county_run(args.run_folder, "run sweep")
    ):
        return got
    if args.action == "variant" and (
        got := _other_county_run(args.parent, "run variant")
    ):
        return got
    if args.action == "sweep":
        return _sweep(args)
    if args.action == "variant":
        return _variant(args)
    from b2p.manifests import error_lines
    from b2p.pipeline import run_deterministic

    timings: dict[str, float] = {}  # V21 WP2: run order; run.json keeps them sorted
    try:
        if args.reference_arm == "current":
            folder = run_deterministic(
                args.counties, args.scenarios, args.out, timings=timings
            )
        else:
            from b2p.pipeline import RunSettings

            folder = run_deterministic(
                args.counties,
                args.scenarios,
                args.out,
                settings=RunSettings(reference_arm=args.reference_arm),
                timings=timings,
            )
    except ValidationError as err:
        print("b2p run: refused", file=sys.stderr)
        for line in error_lines(err):
            print(line, file=sys.stderr)
        return 1
    except (ValueError, OSError) as exc:
        print(f"b2p run: {exc}", file=sys.stderr)
        return 1
    print(f"run written to {folder}")
    manifest = json.loads((folder / "run.json").read_text(encoding="utf-8"))
    for scenario in manifest["scenarios"]:
        path = folder / scenario["id"] / "funnel.json"
        stages = json.loads(path.read_text(encoding="utf-8"))["bill"]["all"]
        line = ", ".join(f"{s['name']} {s['count']:,}" for s in stages)
        print(f"{scenario['id']} (under the bill): {line}")
    for step, seconds in (timings or manifest["timings_s"]).items():
        print(f"  {step}: {seconds:.3f} s")
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Return the b2p argument parser (V20-fit split it out of main for tests)."""
    parser = argparse.ArgumentParser(prog="b2p")
    sub = parser.add_subparsers(dest="command", required=True)
    validate = sub.add_parser("validate", help="check one YAML file")
    validate.add_argument("file", type=Path)
    schemas = sub.add_parser("schemas", help="JSON Schema commands")
    schemas_sub = schemas.add_subparsers(dest="action", required=True)
    export = schemas_sub.add_parser("export", help="write the JSON Schemas")
    export.add_argument("dir", type=Path)
    data = sub.add_parser("data", help="layer registry commands")
    data_sub = data.add_subparsers(dest="action", required=True)
    data_sub.add_parser("status", help="list every layer with its status")
    data_sub.add_parser("validate", help="check every layer manifest")
    data_sub.add_parser("build-store", help="rebuild the DuckDB store and its views")
    add = data_sub.add_parser("add", help="add a layer from a form")
    add.add_argument("--from", dest="form", type=Path, required=True)
    add.add_argument(
        "--user",
        action="store_true",
        help="a user layer (A1-4): needs source URL, access date and the assumption "
        "key it feeds; copied to layers/user/<id>/",
    )
    disable = data_sub.add_parser(
        "disable",
        help="print the layer-variant run that turns a layer off (writes nothing)",
    )
    disable.add_argument("id")
    remove = data_sub.add_parser(
        "remove",
        help="print the layer-variant run without this layer (A1-4; writes nothing, "
        "the same as disable)",
    )
    remove.add_argument("id")
    unregister = data_sub.add_parser(
        "unregister",
        help="delete layers/<id>/ and its index entry (data stays; Session 02 remove)",
    )
    unregister.add_argument("id")
    fetch = data_sub.add_parser("fetch", help="download and convert layer data")
    fetch.add_argument("id", nargs="?")
    fetch.add_argument("--all", action="store_true", help="every layer with a fetch")
    fetch.add_argument("--counties", type=_county_list, help="DOR numbers, e.g. 11,12")
    fetch.add_argument(
        "--sample",
        action="store_true",
        help="with --all: skip a layer listing a download over 100 MB (fetch-sample; "
        "the default since V20-alachua, kept for make fetch-sample)",
    )
    fetch.add_argument(
        "--allow-large", action="store_true",
        help="fetch a layer listing a single download over 100 MB (ask the team lead "
        "first, CLAUDE.md)",
    )  # fmt: skip
    accuracy = data_sub.add_parser(
        "proxy-accuracy", help="proxy versus verified zoning"
    )
    accuracy.add_argument(
        "--county", type=int, required=True, help="DOR number, e.g. 11"
    )
    verify = data_sub.add_parser("verify", help="check data.lock against local data")
    verify.add_argument(
        "--previous", type=Path, help="an older data.lock (default: git HEAD's copy)"
    )
    verify.add_argument(
        "--counties",
        type=_county_list,
        help="check only these counties' local data, e.g. 47 (default: every row)",
    )
    data_sub.add_parser(
        "adopt", help="move legacy data/<layer> folders into immutable objects"
    )
    notice = data_sub.add_parser("notice", help="write NOTICE from data.lock")
    notice.add_argument(
        "--check", action="store_true", help="exit 1 when NOTICE is not up to date"
    )
    gc = data_sub.add_parser(
        "gc", help="delete data generations nothing pins (main checkout only)"
    )
    gc.add_argument("--dry-run", action="store_true", help="list, delete nothing")
    gc.add_argument(
        "--runs", type=Path, action="append", help="another runs folder to pin from"
    )
    gc.add_argument(
        "--worktrees", type=Path, help="worktrees folder; default ../worktrees"
    )
    runs = sub.add_parser("runs", help="run folder commands")
    runs_sub = runs.add_subparsers(dest="action", required=True)
    sweep = runs_sub.add_parser("sweep", help="remove dead .tmp run folders")
    sweep.add_argument("--out", type=Path, default=Path("workspace/runs"))
    sweep.add_argument("--dry-run", action="store_true", help="list, remove nothing")
    pub = sub.add_parser(
        "publish", help="write the static judged site (refused while k is null)"
    )
    pub.add_argument("--workspace", type=Path, default=Path("workspace"))
    pub.add_argument("--out", type=Path, default=Path("publish"))
    pub.add_argument(
        "--config", type=Path, default=None, help="default assumptions/publish.yaml"
    )
    pub.add_argument(
        "--allow-synthetic",
        action="store_true",
        help="publish a synthetic run (no data.lock); never for the judged site",
    )
    pub_run = sub.add_parser(
        "publish-run",
        help="mark a run folder as a project's published run (b2p publish ships it)",
    )
    pub_run.add_argument("run", type=Path, help="a finished run folder")
    pub_run.add_argument("--workspace", type=Path, default=Path("workspace"))
    pub_run.add_argument("--project", default=None, help="an existing project id")
    pub_run.add_argument("--title", default=None, help="title of a new project")
    pub_run.add_argument("--label", default=None, help="label of a new project")
    geo = sub.add_parser("geo", help="state boundary commands (ARCH-8)")
    geo_sub = geo.add_subparsers(dest="action", required=True)
    geo_build = geo_sub.add_parser(
        "build", help="fetch Census boundaries, write TopoJSON and the app map module"
    )
    geo_build.add_argument(
        "--state",
        default=states.active_id(),
        help="state pack id (states/<id>.yaml; default B2P_STATE, else fl)",
    )
    geo_build.add_argument(
        "--point-join",
        metavar="LAYERS",
        help="only fetch these point join layers (comma separated, e.g. house,senate)",
    )
    geo_context = geo_sub.add_parser(
        "context",
        help="fetch the context state file, write the app context band module (F3)",
    )
    geo_context.add_argument(
        "--state",
        default=states.active_id(),
        help="state pack id (states/<id>.yaml; default B2P_STATE, else fl)",
    )
    _compile_parser(sub)
    _eval_parser(sub)
    _ledger_parser(sub)
    acc = sub.add_parser(
        "compiler-accuracy", help="score every gold fixture; write the evaluation"
    )
    acc.add_argument("--out", type=Path, default=ARTIFACT)
    _run_parser(sub)
    again = sub.add_parser("reproduce", help="re-run a run and compare its hashes")
    again.add_argument("folder", type=Path, help="run folder or its manifest.json")
    again.add_argument(
        "--from-atoms",
        action="store_true",
        help="re-simulate from the run's atom tables only (D-4.9), no parcels",
    )
    # Session V34 WP1 (D-4.9): the release folder, built locally and never uploaded.
    rel = sub.add_parser("release", help="release asset commands (never uploads)")
    rel_sub = rel.add_subparsers(dest="action", required=True)
    rb = rel_sub.add_parser(
        "build", help="write data.lock, NOTICE and the shippable assets to a new folder"
    )
    rb.add_argument(
        "--out", type=Path, required=True, help="a folder that must not exist"
    )
    rb.add_argument(
        "--sbom",
        type=Path,
        required=True,
        help="the make sbom-local folder; its SBOM files ship in sbom/ (gate 1.7)",
    )
    fp = sub.add_parser("fingerprint", help="numeric fingerprint commands (ARCH-5)")
    fp_sub = fp.add_subparsers(dest="action", required=True)
    cmp = fp_sub.add_parser(
        "compare", help="compare two run folders under the cross-machine rule"
    )
    cmp.add_argument("a", type=Path, help="run folder A")
    cmp.add_argument("b", type=Path, help="run folder B")
    cmp.add_argument(
        "--rule", type=Path, help="rule file; default bench/cross_machine_rule.yaml"
    )
    # V26-sobol (B14, D-1.25): the Sobol sensitivity job of a 2.x run, its own job
    sens = sub.add_parser(
        "sensitivity", help="the group Sobol indices of a 2.x run (its own job)"
    )
    sens.add_argument("--run", dest="folder", type=Path, required=True)
    sens.add_argument("--data", type=Path, help="data folder; default: B2P_DATA_DIR")
    sens.add_argument(
        "--addendum", type=Path, default=None,
        help="groups addendum; default validation/sensitivity-addendum.yaml",
    )  # fmt: skip
    cal = sub.add_parser("calibrate", help="write calibration.json next to a run")
    cal.add_argument("--run", dest="folder", type=Path, required=True)
    cal.add_argument("--data", type=Path, help="data folder; default: B2P_DATA_DIR")
    # V20-fit (lead GO 2026-11-16): the real fitted-parameter file (b2p.fit_write).
    fitp = sub.add_parser("fit", help="fitted-parameter commands")
    fit_sub = fitp.add_subparsers(dest="action", required=True)
    wf = fit_sub.add_parser(
        "write-fitted", help="write validation/fitted/<fips>-<sha>.json (real file)"
    )
    wf.add_argument(
        "--pairs", type=Path, required=True,
        help="json {year: [base run, plus run, fit-year data]}",
    )  # fmt: skip
    wf.add_argument("--out", type=Path, default=None,
                    help="folder (default validation/fitted)")  # fmt: skip
    wf.add_argument(
        "--years", type=_fit_years, default=None,
        help="fit years first-last (default 2016-2019; a rolling-origin refit for "
        "origin t uses 2016-(t-1), V20-rolling)",
    )  # fmt: skip
    # Step 2 A (team lead 2026-11-28): any county's fit; one county only, Alachua
    # unless the statewide server (A3), checked by _fit_county.
    wf.add_argument(
        "--county", type=_fit_county, default=None,
        help="DOR county number to fit (default 11, Alachua; others only with "
        "B2P_STATEWIDE=1)",
    )  # fmt: skip
    # Step 2 B (team lead 2026-11-28, protocol pool_rule): the pooled fit of the
    # statewide server; a one-county pool leaves the file as it is.
    wf.add_argument("--pool", type=Path, default=None,
                    help="pool.json of b2p fit pool: refit under the shared shock sd, "
                    "shares and beta cap (stage 2)")  # fmt: skip
    pl = fit_sub.add_parser("pool", help="shared shock sd, ANOVA shares and beta "
                            "cap of the stage-1 county files")  # fmt: skip
    pl.add_argument("--files", nargs="+", required=True, help="stage-1 fitted files")
    pl.add_argument("--bps", type=Path, default=None, help="permits-bps parquet")
    pl.add_argument("--out", type=Path, required=True, help="pool.json to write")
    sh = fit_sub.add_parser("shrink", help="alpha county to RPC to state shrinkage "
                            "of the stage-2 county files")  # fmt: skip
    sh.add_argument("--pool", type=Path, required=True, help="pool.json")
    sh.add_argument("--files", nargs="+", required=True, help="stage-2 fitted files")
    sh.add_argument("--bps", type=Path, default=None, help="permits-bps parquet")
    sh.add_argument("--out", type=Path, default=None,
                    help="folder (default validation/fitted)")  # fmt: skip
    # Step 2 session D (team lead 2026-11-28, protocol validation_rule): the
    # leave-county-out and leave-region-out folds of the statewide server.
    fo = fit_sub.add_parser("folds", help="leave-county-out or leave-region-out "
                            "fold plan with parcel shares")  # fmt: skip
    fo.add_argument("--kind", choices=("county", "region"), required=True)
    fo.add_argument(
        "--parcels",
        type=Path,
        required=True,
        help='json {"<fips>": parcel count} of the fold counties',
    )
    fo.add_argument("--out", type=Path, required=True, help="plan json to write")
    return parser


def _fit_county(text: str) -> str:
    """Parse --county of b2p fit write-fitted: one DOR county number of the state
    pack, returned as its FIPS; Alachua only off the statewide server (A3)."""
    numbers = _county_list(text)
    if len(numbers) != 1:
        raise argparse.ArgumentTypeError("write-fitted fits one county at a time")
    return states.active().county_fips[numbers[0]]


def _fit_years(text: str) -> tuple[int, ...]:
    """Parse --years lazily: b2p.fit_write costs about 2.5 s to import, so the parser
    never imports it unless the option is given (V20-rolling, speed only)."""
    from b2p import fit_write

    return fit_write.parse_years(text)


def main(argv: list[str] | None = None) -> int:
    """Run the b2p command line and return the exit code."""
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "sensitivity":
        return _other_county_run(args.folder, "sensitivity") or _sensitivity(args)
    if args.command == "fit":
        if args.action == "folds":
            from b2p import folds

            return folds.cli_plan(args)
        if args.action in ("pool", "shrink"):
            from b2p import fit_pool

            return (fit_pool.cli_pool if args.action == "pool"
                    else fit_pool.cli_shrink)(args)  # fmt: skip
        from b2p import fit_write

        return fit_write.cli(args)
    if args.command == "validate":
        return _validate(args.file)
    if args.command == "data":
        return _data(args.action, args)
    if args.command == "geo":
        if args.action == "context":
            return _geo_context(args.state)
        return _geo_build(args.state, args.point_join)
    if args.command == "compile":
        return _run_compile(args)
    if args.command == "compile-eval":
        return _compile_eval(args)
    if args.command == "clause-ledger":
        return _clause_ledger(args)
    if args.command == "compiler-accuracy":
        return _compiler_accuracy(args.out)
    if args.command == "run":
        return _run(args)
    if args.command == "runs":
        return _runs(args)
    if args.command == "publish-run":
        return _publish_run(args)
    if args.command == "publish":
        return _publish(args)
    if args.command == "reproduce":
        return _other_county_run(args.folder, "reproduce") or _reproduce(
            args.folder, args.from_atoms
        )
    if args.command == "calibrate":
        return _calibrate(args.folder, args.data)
    if args.command == "release":
        from b2p import release

        return release.cli(args.out, args.sbom)
    if args.command == "fingerprint":
        return _fingerprint_compare(args.a, args.b, args.rule)
    for path in export_schemas(args.dir):
        print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
