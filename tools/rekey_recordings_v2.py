"""This one-off script migrates committed clause recordings from recording key v1 to
key v2 (D-4.3), only for recordings that store the exact host and model they came from.

It rebuilds every gold set's requests offline (no model, no network), finds each v1
recording by its old key, and moves it to its v2 key with key_version, host, model and
sampling stored; a recording whose produced_by does not name exactly api.ai.it.ufl.edu
and gemma-4-31b-it (a hand-planted one, say) is refused and left untouched, to be
re-recorded. Session V09 made it. Dry run by default; --apply writes.

--replant-hand-planted <dir> (team lead decision 2026-11-07) re-plants the 4
hand-written synthetic hallucination recordings under key v2 for RECORDED_TARGET, the
target the tests send: it accepts only the synthetic-hallucination folder and only a
recording whose produced_by starts with "hand-planted test recording"; produced_by
and the answer stay byte-identical, and a second run changes nothing.

Sampling proof: every engine/b2p/compiler/provider.py version from 362e1e4 (2026-10-04)
to cf33d09 sends only "temperature": 0 (no top_p, max_tokens or seed), so the
recordings of 2026-10-13 (commit b9e19b8) were made with NAVIGATOR_SAMPLING.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path
from typing import NoReturn

from b2p.compiler.assemble import compile_bill
from b2p.compiler.evaluation import EVAL_INPUTS, FIXTURES
from b2p.compiler.provider import (
    KEY_VERSION,
    NAVIGATOR_HOST,
    RECORDED_TARGET,
    ChatRequest,
    canonical_json,
)
from b2p.io import atomic_write

# The only host and model a recording may name to be migrated (D-4.3).
HOST = NAVIGATOR_HOST
MODEL = "gemma-4-31b-it"
# The earliest provider.py whose sampling is proven (see the module docstring).
PROVEN_SINCE = "2026-10-04"
LABEL = re.compile(
    r"UF NaviGator (?P<model>\S+) \((?P<host>[^)\s]+)\), prompt (?P<prompt>\S+)"
)
CLAUSE_TEXT = "\nClause text:\n"
RECORDINGS = FIXTURES / "recordings"
# The one gold set whose recordings were written by hand, and their produced_by mark.
PLANTED_SET = "synthetic-hallucination"
PLANTED_LABEL = "hand-planted test recording"


class _Offline(urllib.request.BaseHandler):
    """Refuses every request, so the rebuild never downloads a statute."""

    handler_order = 100

    def http_open(self, req: urllib.request.Request) -> NoReturn:
        raise urllib.error.URLError("network refused for the offline rekey")

    https_open = ftp_open = file_open = data_open = http_open


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def v1_key(request: ChatRequest) -> str:
    """The key v1 name of a request (provider.py before Session V09)."""
    text = request.user.split(CLAUSE_TEXT, 1)[1]
    if _sha(text) != request.clause_sha256:
        raise ValueError(f"clause text of {request.clause_id} cannot be recovered")
    joined = "\n".join(
        (
            request.prompt_version,
            request.clause_id,
            text,
            _sha(request.system),
            _sha(request.user),
            _sha(canonical_json(request.response_format)),
        )
    )
    return _sha(joined)


def requests_of(
    gold_id: str, inputs: tuple[str, ...], sub: str | None
) -> list[ChatRequest]:
    """Every request a replay of the gold set sends, keyed v2 for RECORDED_TARGET."""
    seen: list[ChatRequest] = []

    def capture(request: ChatRequest) -> dict[str, object]:
        seen.append(request)
        return {"rules": []}

    with tempfile.TemporaryDirectory(prefix=".b2p-rekey-") as tmp:
        compile_bill(
            [FIXTURES / name for name in inputs],
            capture,
            provider="fake",
            model="rekey capture",
            target=RECORDED_TARGET,
            rules_id=gold_id,
            title=gold_id,
            out=Path(tmp) / "draft.yaml",
            subsection=sub,
            handlers=(_Offline(),),
        )
    return seen


def refusal(data: dict[str, object], request: ChatRequest, old: str) -> str | None:
    """Why a v1 recording may not be migrated, or None when it may."""
    label = data.get("produced_by")
    match = LABEL.fullmatch(label) if isinstance(label, str) else None
    if match is None:
        return f"produced_by {label!r} names no exact host and model"
    if (match["host"], match["model"]) != (HOST, MODEL):
        return f"produced_by names {match['host']} {match['model']}"
    if match["prompt"] != request.prompt_version:
        return f"produced_by names prompt {match['prompt']}"
    if data.get("request_sha256") != old or data.get("clause_sha256") != (
        request.clause_sha256
    ):
        return "stored v1 key or clause sha does not match the rebuilt request"
    if data.get("prompt_version") != request.prompt_version:
        return "stored prompt_version differs"
    if not str(data.get("recorded_on", "")) >= PROVEN_SINCE:
        return f"recorded_on is before {PROVEN_SINCE} (sampling not proven)"
    if "key_version" in data:
        return "already a key v2 recording"
    return None


def replant_refusal(
    data: dict[str, object], request: ChatRequest, old: str
) -> str | None:
    """Why a v1 recording may not be re-planted as hand-planted, or None when it may."""
    label = data.get("produced_by")
    if not (isinstance(label, str) and label.startswith(PLANTED_LABEL)):
        return f"produced_by {label!r} is not marked hand-planted"
    if data.get("request_sha256") != old or data.get("clause_sha256") != (
        request.clause_sha256
    ):
        return "stored v1 key or clause sha does not match the rebuilt request"
    if data.get("prompt_version") != request.prompt_version:
        return "stored prompt_version differs"
    if "key_version" in data:
        return "already a key v2 recording"
    return None


def _write(folder: Path, data: dict[str, object], request: ChatRequest) -> None:
    text = json.dumps(migrated(data, request), ensure_ascii=False, indent=2)
    atomic_write(folder / f"{request.key}.json", text + "\n", mode=0o644)


def replant(folder: Path, apply: bool) -> int:
    """Re-plant the hand-written hallucination recordings under key v2 (idempotent)."""
    moved, refused, done = 0, 0, 0
    for gold_id, inputs, sub, _ in EVAL_INPUTS:
        if gold_id != PLANTED_SET:
            continue
        on_disk = {p.name for p in folder.glob("*.json")}
        reached: set[str] = set()
        for request in requests_of(gold_id, inputs, sub):
            old = v1_key(request)
            new, path = folder / f"{request.key}.json", folder / f"{old}.json"
            if new.is_file():
                reached.add(new.name)
                stored = json.loads(new.read_text(encoding="utf-8"))
                done += stored.get("key_version") == KEY_VERSION
            if not path.is_file():
                continue
            reached.add(path.name)
            data = json.loads(path.read_text(encoding="utf-8"))
            why = replant_refusal(data, request, old)
            if why is not None:
                refused += 1
                print(f"REFUSED {gold_id}/{path.name}: {why}")
                continue
            moved += 1
            print(f"REPLANT {gold_id}/{old} -> {request.key}")
            if apply:
                _write(folder, data, request)
                path.unlink()
        for name in sorted(on_disk - reached):
            print(f"UNREACHED {gold_id}/{name}: no rebuilt request names it")
    verb = "replanted" if apply else "would replant"
    print(f"{verb} {moved}; refused {refused}; already v2 {done}")
    return 0


def migrated(data: dict[str, object], request: ChatRequest) -> dict[str, object]:
    out = dict(data)
    out.update(
        request_sha256=request.key,
        key_version=KEY_VERSION,
        host=request.host,
        model=request.model,
        sampling=request.sampling,
    )
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--apply", action="store_true", help="write the migration")
    parser.add_argument(
        "--replant-hand-planted",
        type=Path,
        metavar="DIR",
        help=f"re-plant the hand-written recordings of {PLANTED_SET} only",
    )
    args = parser.parse_args(argv)
    if args.replant_hand_planted is not None:
        folder = args.replant_hand_planted.resolve()
        if folder != (RECORDINGS / PLANTED_SET).resolve() or not folder.is_dir():
            parser.error(f"--replant-hand-planted takes only the {PLANTED_SET} folder")
        return replant(folder, args.apply)
    moved, refused, unused = 0, 0, 0
    for gold_id, inputs, sub, _ in EVAL_INPUTS:
        folder = RECORDINGS / gold_id
        on_disk = {p.name for p in folder.glob("*.json")}
        reached: set[str] = set()
        for request in requests_of(gold_id, inputs, sub):
            old = v1_key(request)
            path = folder / f"{old}.json"
            if not path.is_file():
                continue
            reached.add(path.name)
            data = json.loads(path.read_text(encoding="utf-8"))
            why = refusal(data, request, old)
            if why is not None:
                refused += 1
                print(f"REFUSED {gold_id}/{path.name}: {why}")
                continue
            moved += 1
            print(f"MIGRATE {gold_id}/{old[:12]} -> {request.key[:12]}")
            if args.apply:
                _write(folder, data, request)
                path.unlink()
        for name in sorted(on_disk - reached):
            stored = json.loads((folder / name).read_text(encoding="utf-8"))
            if stored.get("key_version") == KEY_VERSION:
                continue  # migrated by an earlier --apply
            unused += 1
            print(f"UNREACHED {gold_id}/{name}: no rebuilt request names it")
    verb = "migrated" if args.apply else "would migrate"
    print(f"{verb} {moved}; refused {refused}; unreached {unused}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
