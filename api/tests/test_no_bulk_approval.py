"""Tests that the review API and the app expose no bulk or confidence-threshold rule
approval (AMENDMENT-A2 A2-4, YC R5 rejected): no route, model, constant or client call
for it in api/ or app/src, and no such path in the OpenAPI schema. Session V09 made
them when it removed POST /draft/approve-high-confidence."""

from pathlib import Path

from b2p_api.app import Settings, create_app

REPO = Path(__file__).resolve().parents[2]
ROOTS = (REPO / "api", REPO / "app" / "src")
SUFFIXES = {".py", ".ts", ".tsx", ".js", ".mjs", ".json", ".sh", ".yaml", ".yml", ".md"}
BANNED = (
    "approve-high-confidence",
    "approve_high_confidence",
    "BulkApprove",
    "BULK_MIN_CONFIDENCE",
)


def scanned() -> list[Path]:
    me = Path(__file__).resolve()
    return [
        p
        for root in ROOTS
        for p in root.rglob("*")
        if p.is_file()
        and p.suffix in SUFFIXES
        and p.resolve() != me
        and not {"node_modules", "__pycache__", "dist"} & set(p.parts)
    ]


def test_no_file_in_api_or_app_src_names_a_bulk_or_threshold_approval() -> None:
    files = scanned()
    assert any(p.name == "review.py" for p in files)  # the scan reached the API
    assert any(p.name == "types.ts" for p in files)  # and the app's generated types
    hits = [
        f"{p.relative_to(REPO)}: {word}"
        for p in files
        for word in BANNED
        if word in p.read_text(encoding="utf-8", errors="replace")
    ]
    assert hits == []


def test_the_openapi_schema_has_no_bulk_approval_path_or_model(
    settings: Settings,
) -> None:
    schema = create_app(settings).openapi()
    paths = [p for p in schema["paths"] if "approve" in p or "bulk" in p.lower()]
    assert paths == []
    models = [m for m in schema["components"]["schemas"] if "Bulk" in m]
    assert models == []


def test_the_review_payload_carries_no_measured_score_beside_the_confidence() -> None:
    # A2-4: the model's confidence only orders the review queue; the measured compiler
    # score is served on its own route (/api/evidence/compiler-accuracy), never here.
    from b2p_api.review import DraftView

    fields = set(DraftView.model_fields)
    assert fields == {
        "rules_file",
        "hash",
        "runnable",
        "problems",
        "not_consumed",
        "counts",
        # Extraction step 6 (2026-11-24): rules that disagree on one fact, for the
        # reviewer to settle; a list of rules, not a score.
        "conflicts",
    }
