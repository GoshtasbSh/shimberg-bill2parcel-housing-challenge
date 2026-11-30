"""This module is the one door from the API into the engine (ARCH-1).

The API imports engine names only from here. Names load lazily (PEP 562): importing it
loads no engine module, and asking for a name loads only the module that defines it,
keeping API startup cheap. Session V01 made it. Session V03 added the licence classes
and the data.lock reader names (layer_dir, verify_lock). Session V09 added the Figure
schema (Figure, figure_schema).
"""

import sys
from typing import TYPE_CHECKING, Any

from b2p import __version__ as __version__

# ARCH-6: the atomic writers of b2p.io (V05a); transport.open_url joins them later.

# Each engine module and the public names the API takes from it.
_NAMES: dict[str, tuple[str, ...]] = {
    "b2p.assumptions": (
        "AssumptionSet",
        "assumptions_hash",
        "keys_citing",
        "load_assumptions",
    ),
    "b2p.budget": (  # V08 review round 1: the run cap's one source (D-2.5)
        "API_BYTES",
        "BYTES_PER_PARCEL",
        "CHUNK_BLOCK",
        "DEFAULT_PARCELS_PER_CHUNK",
        "LIVE_BYTES",
        "MEMORY_CAP_BYTES",
        "RUN_FIXED_BYTES",
        "RUN_SHARE_BYTES",
    ),
    # V25 WP1, WP3 (D-4.5, D-4.12): lever points and grids, one path for both lanes
    # V25 WP3 (D-3.1, B10b): the clause levers of a bill file
    "b2p.clauses": (
        "AmendedFigure",
        "ClauseLever",
        "affected_counties",
        "amended_figure",
        "amendment_counties",
        "clause_levers",
        "edited_rules",
        "place_counties_of",
        "pooled_adu_counties",
    ),
    "b2p.levers": (
        "GRID_ONLY",
        "LEVER_IDS",
        "bake",
        "evaluate_point",
        "grid",
        "level_ok",
        "load_levers",
        "point_file",
        "saved_point",
        "saved_refusal",
    ),
    "b2p.livestore": (  # V23 WP2 (ARCH-15): the live worker's mapped run store
        "LiveStore",
        "budget_bytes",
        "county_band",
    ),
    "b2p.calibrate": (
        "OUT",
        "CalibrateError",
        "calibrate",
        "read_compiler_accuracy",
        "run_label",
    ),
    "b2p.cli": ("PASTE_CODES",),
    "b2p.compiler.answer": (
        "REFERENCE_TABLES",
        "ROLE_TIMEOUT_S",
        "Reader",
        "ReaderScore",
        "RuleConflict",
        "field_ops",
        "reader_scores",
        "rule_conflicts",
    ),
    "b2p.compiler.assemble": (
        "CompileLog",
        "read_pieces",
        "compile_bill",
        "serialize_draft",
    ),
    # Draft rules question setup (team lead approval 2026-11-25): the cited list and
    # a project's own questions
    "b2p.compiler.questions": (
        "CUSTOM_MAX",
        "CustomQuestion",
        "QuestionBook",
        "load_question_book",
    ),
    "b2p.compiler.pieces": (
        "Ledger",
        "build_pieces",
        "html_marked_lines",
        "pdf_marked_lines",
    ),
    "b2p.compiler.evaluation": (
        "ARTIFACT",
        "EVAL_INPUTS",
        "FIXTURES",
        "compiler_score",
    ),
    "b2p.compiler.ingest": (
        "HTML_START",
        "BillCheck",
        "BillMetadata",
        "BillText",
        "IngestError",
        "check_url",
        "fetch_url",
        "ingest_bytes",
    ),
    # Lead walk 2026-11-23: the bill's numbered lines for the review page's reader.
    "b2p.compiler.split": ("numbered_lines",),
    # Team lead live check 2026-11-23: the methods catalogue of the Data page.
    "b2p.methods": ("method_catalog",),
    "b2p.compiler.provider": (
        "MIN_KEY_CHARS",  # V05d: the shortest model key any path accepts
        "NAVIGATOR_HOST",
        "NAVIGATOR_SAMPLING",
        "RECORDED_TARGET",
        "AnswerError",
        "Ask",
        "ChatRequest",
        "ProviderError",
        "Target",
        "ProviderConfig",  # V05c: the per-request provider choice (A1-2)
        "chat_provider",
        "check_base_url",
        "default_sampling",
        "fake_provider",
        "is_chat_model",  # J10 round 3: a compile refuses a non-chat model (BUG-3)
        "list_models",
        "load_config",
        "llm_hosts",  # V28b: the Settings screen lists the allowlist
        "local_mode",  # V28b: and whether a loopback model is allowed
        "navigator_provider",
        "read_env_file",
    ),
    # V08: a run job records the generation data/current names when it is submitted.
    "b2p.datalock": ("LockError", "layer_dir", "pinned", "verify_lock"),
    "b2p.download": ("ManualStepsNeeded",),
    "b2p.draws": ("DrawFrame", "draw_frame", "draws_max"),
    "b2p.evidence": ("EVIDENCE", "EvidenceLibrary", "load_evidence", "priors_payload"),
    "b2p.fields": ("REGISTRY", "field_spec"),
    "b2p.scenario": ("CLASS_GROUPS", "ZONING_CLASSES"),
    # V09 (ARCH-17): the Figure schema the API registers as its Figure component.
    "b2p.figure": ("Figure", "figure_schema"),
    # V14b (D-1.17): the run's loan terms, so the inspector reads financed rows.
    "b2p.hazard": ("inspect_lot",),
    "b2p.histograms": ("FinanceTerms",),
    "b2p.io": ("atomic_path", "atomic_write", "move_dir", "move_file", "write_once"),
    # V30 (WP1, D-3.1): the per-draw outcomes the run diff pairs draw by draw.
    "b2p.outcome_draws": ("OUTCOME_DRAWS_FILE", "paired_band", "read_outcome_draws"),
    # V30 (A2-10 UI): the place rollup unit file the API serves.
    "b2p.places": ("PLACE_UNIT_FILE",),
    "b2p.manifests": (
        "AduResult",
        "CountyResult",
        "Level",
        "FunnelStage",
        "LayerForm",
        "LayerManifest",
        "ParcelResult",
        "RunManifest",
        "Snapshot",
        "StateResult",
        "BetaSweepRow",
        "classify_licence",
        "footer_line",
        "is_active",
        "license_problem",
        "load_layer",
        "ships",
    ),
    "b2p.neighbours": ("BoxIndex",),
    # V04 ARCH-5: the cross-machine comparator under the committed rule.
    "b2p.numprint": ("Comparison", "compare_runs", "load_rule"),
    "b2p.pipeline": ("RUN_OPTIONS",),
    # V08 (ARCH-16): the supervisor records a child's start time; cancel reads drafts,
    # removes a killed run's scratch and the API sweeps unowned scratch at start.
    "b2p.retention": (
        "DraftError",
        "discard_scratch",
        "process_start",
        "read_draft",
    ),
    "b2p.rules": (
        "MAX_YAML_BYTES",
        "ChangelogEntry",
        "Rule",
        "RulesFile",
        "YamlError",
        "load_rules",
        "read_yaml",
        "rules_hash",
        "runnable_problems",
        "unconsumed_fields",
        "value_problems",
    ),
    # V28b WP3 (A1-7, A2-8): one lot of a finished 2.x run, for the parcel card.
    "b2p.lot": (
        "A17_LINE",
        "UNCAPPED_LABEL",
        "lot_changes",
        "lot_facts",
        "lot_outlook",
        "lot_place",
        "lot_run",
    ),
    "b2p.runnames": ("DEFAULT_SCENARIOS", "Metric"),
    "b2p.runs": (
        "BETA_SWEEP_FILE",
        "DETERMINISTIC",
        "RESULT_FILES",
        "check_inputs",
        "resolve_fitted",  # V28b (lead F7-7): a workbench 2.x run's fitted files
        "resolve_input",  # lead walk 2026-11-25: an amendment reads its base run's set
        "run_simulation",
        "require_sweep",
        "run_sweep",
        "run_variant",
        "sweep_of",
    ),
    # V26-sobol (B14, D-1.25): the Sobol sensitivity job and its record
    "b2p.sensitivity": (
        "SensitivityRecord",
        "read_record",
        "record_path",
        "run_sensitivity",
    ),
    # Lead walk 2026-11-23: the store's metric CRS, so the parcel sketch is projected
    # to Web Mercator for the basemap.
    "b2p.states": ("metric_crs",),
    "b2p.store": ("COUNTY_FIPS", "STORE", "build_store"),
    # The lead, 2026-11-25: the one HTTP guard (ARCH-6) for the parcel lookup's
    # address geocoder (b2p_api.geocode): a host policy and no redirects.
    "b2p.transport": ("DownloadError", "Guard", "open_url", "wire_budget"),
    # V25b WP2 (A1-4, A2-M5): the variant job and its delta Figure.
    "b2p.variant_delta": ("VariantDelta", "variant_delta"),
}
# Whole modules the API uses as a namespace (tests patch attributes on them), and
# names exported under another name: name -> (module, attribute or None for module).
_OTHER: dict[str, tuple[str, str | None]] = {
    "download": ("b2p.download", None),
    "registry": ("b2p.registry", None),
    "ingest": ("b2p.compiler.ingest", None),
    "pdf": ("b2p.compiler.pdf", None),
    "connect_store": ("b2p.store", "connect"),
    "sweep_runs": ("b2p.retention", "sweep"),  # V08: the API's startup sweep
}
# Every exported name: (module, attribute or None for the module itself).
LAZY: dict[str, tuple[str, str | None]] = {
    **{name: (module, name) for module, names in _NAMES.items() for name in names},
    **_OTHER,
}

if TYPE_CHECKING:
    from b2p import download as download
    from b2p import registry as registry
    from b2p.assumptions import (
        AssumptionSet,
        assumptions_hash,
        keys_citing,
        load_assumptions,
    )
    from b2p.budget import (
        API_BYTES,
        BYTES_PER_PARCEL,
        CHUNK_BLOCK,
        DEFAULT_PARCELS_PER_CHUNK,
        LIVE_BYTES,
        MEMORY_CAP_BYTES,
        RUN_FIXED_BYTES,
        RUN_SHARE_BYTES,
    )
    from b2p.calibrate import (
        OUT,
        CalibrateError,
        calibrate,
        read_compiler_accuracy,
        run_label,
    )
    from b2p.clauses import (
        AmendedFigure,
        ClauseLever,
        affected_counties,
        amended_figure,
        amendment_counties,
        clause_levers,
        edited_rules,
        place_counties_of,
        pooled_adu_counties,
    )
    from b2p.cli import PASTE_CODES
    from b2p.compiler import ingest as ingest
    from b2p.compiler import pdf as pdf
    from b2p.compiler.answer import (
        REFERENCE_TABLES,
        ROLE_TIMEOUT_S,
        Reader,
        ReaderScore,
        RuleConflict,
        field_ops,
        reader_scores,
        rule_conflicts,
    )
    from b2p.compiler.assemble import (
        CompileLog,
        compile_bill,
        read_pieces,
        serialize_draft,
    )
    from b2p.compiler.evaluation import (
        ARTIFACT,
        EVAL_INPUTS,
        FIXTURES,
        compiler_score,
    )
    from b2p.compiler.ingest import (
        HTML_START,
        BillCheck,
        BillMetadata,
        BillText,
        IngestError,
        check_url,
        fetch_url,
        ingest_bytes,
    )
    from b2p.compiler.pieces import (
        Ledger,
        build_pieces,
        html_marked_lines,
        pdf_marked_lines,
    )
    from b2p.compiler.provider import (
        MIN_KEY_CHARS,
        NAVIGATOR_HOST,
        NAVIGATOR_SAMPLING,
        RECORDED_TARGET,
        AnswerError,
        Ask,
        ChatRequest,
        ProviderConfig,
        ProviderError,
        Target,
        chat_provider,
        check_base_url,
        default_sampling,
        fake_provider,
        is_chat_model,
        list_models,
        llm_hosts,
        load_config,
        local_mode,
        navigator_provider,
        read_env_file,
    )
    from b2p.compiler.questions import (
        CUSTOM_MAX,
        CustomQuestion,
        QuestionBook,
        load_question_book,
    )
    from b2p.compiler.split import numbered_lines
    from b2p.datalock import LockError, layer_dir, pinned, verify_lock
    from b2p.download import ManualStepsNeeded
    from b2p.draws import DrawFrame, draw_frame, draws_max
    from b2p.evidence import EVIDENCE, EvidenceLibrary, load_evidence, priors_payload
    from b2p.fields import REGISTRY, field_spec
    from b2p.figure import Figure, figure_schema
    from b2p.hazard import inspect_lot
    from b2p.histograms import FinanceTerms
    from b2p.io import atomic_path, atomic_write, move_dir, move_file, write_once
    from b2p.levers import (
        GRID_ONLY,
        LEVER_IDS,
        bake,
        evaluate_point,
        grid,
        level_ok,
        load_levers,
        point_file,
        saved_point,
        saved_refusal,
    )
    from b2p.livestore import LiveStore, budget_bytes, county_band
    from b2p.lot import (
        A17_LINE,
        UNCAPPED_LABEL,
        lot_changes,
        lot_facts,
        lot_outlook,
        lot_place,
        lot_run,
    )
    from b2p.manifests import (
        AduResult,
        BetaSweepRow,
        CountyResult,
        FunnelStage,
        LayerForm,
        LayerManifest,
        Level,
        ParcelResult,
        RunManifest,
        Snapshot,
        StateResult,
        classify_licence,
        footer_line,
        is_active,
        license_problem,
        load_layer,
        ships,
    )
    from b2p.methods import method_catalog
    from b2p.neighbours import BoxIndex
    from b2p.numprint import Comparison, compare_runs, load_rule
    from b2p.outcome_draws import OUTCOME_DRAWS_FILE, paired_band, read_outcome_draws
    from b2p.pipeline import RUN_OPTIONS
    from b2p.places import PLACE_UNIT_FILE
    from b2p.retention import (
        DraftError,
        discard_scratch,
        process_start,
        read_draft,
    )
    from b2p.retention import sweep as sweep_runs
    from b2p.rules import (
        MAX_YAML_BYTES,
        ChangelogEntry,
        Rule,
        RulesFile,
        YamlError,
        load_rules,
        read_yaml,
        rules_hash,
        runnable_problems,
        unconsumed_fields,
        value_problems,
    )
    from b2p.runnames import DEFAULT_SCENARIOS, Metric
    from b2p.runs import (
        BETA_SWEEP_FILE,
        DETERMINISTIC,
        RESULT_FILES,
        check_inputs,
        require_sweep,
        resolve_fitted,
        resolve_input,
        run_simulation,
        run_sweep,
        run_variant,
        sweep_of,
    )
    from b2p.scenario import CLASS_GROUPS, ZONING_CLASSES
    from b2p.sensitivity import (
        SensitivityRecord,
        read_record,
        record_path,
        run_sensitivity,
    )
    from b2p.states import metric_crs
    from b2p.store import COUNTY_FIPS, STORE, build_store
    from b2p.store import connect as connect_store
    from b2p.transport import DownloadError, Guard, open_url, wire_budget
    from b2p.variant_delta import VariantDelta, variant_delta
else:

    def __getattr__(name: str) -> Any:
        """Import the module behind name on first use, then keep the name here."""
        try:
            module, attr = LAZY[name]
        except KeyError:
            raise AttributeError(
                f"module {__name__!r} has no attribute {name!r}"
            ) from None
        __import__(module)  # the C import path, so -X importtime still shows it
        target = sys.modules[module]
        value = target if attr is None else getattr(target, attr)
        globals()[name] = value
        return value


def __dir__() -> list[str]:
    """List the exported names, loaded or not."""
    return sorted(__all__)


__all__ = [
    "A17_LINE",
    "API_BYTES",  # V08 review round 1: the D-2.5 budget (b2p.budget)
    "ARTIFACT",
    "BETA_SWEEP_FILE",
    "BYTES_PER_PARCEL",
    "CHUNK_BLOCK",
    "CLASS_GROUPS",
    "COUNTY_FIPS",
    "DEFAULT_PARCELS_PER_CHUNK",
    "DEFAULT_SCENARIOS",
    "DETERMINISTIC",
    "DownloadError",  # lead 2026-11-25: the geocoder call (b2p.transport)
    "EVAL_INPUTS",
    "EVIDENCE",
    "FIXTURES",
    "GRID_ONLY",  # V25 walk: levers whose only points are registered levels
    "Guard",
    "HTML_START",
    "LEVER_IDS",  # V25: the lever points and grids (b2p.levers)
    "LIVE_BYTES",
    "MAX_YAML_BYTES",
    "MEMORY_CAP_BYTES",
    "MIN_KEY_CHARS",
    "NAVIGATOR_HOST",
    "NAVIGATOR_SAMPLING",
    "OUT",
    "OUTCOME_DRAWS_FILE",  # V30 WP1: the per-draw outcomes (b2p.outcome_draws)
    "PASTE_CODES",
    "PLACE_UNIT_FILE",  # V30 A2-10 UI: the place rollup unit (b2p.places)
    "RECORDED_TARGET",
    "REFERENCE_TABLES",
    "REGISTRY",
    "RESULT_FILES",
    "ROLE_TIMEOUT_S",
    "RUN_FIXED_BYTES",
    "RUN_OPTIONS",
    "RUN_SHARE_BYTES",
    "STORE",
    "UNCAPPED_LABEL",
    "ZONING_CLASSES",
    "AduResult",
    "AmendedFigure",  # V25 WP3: the amended Figure of one clause level (b2p.clauses)
    "AnswerError",
    "Ask",
    "AssumptionSet",
    "BetaSweepRow",
    "BillCheck",
    "BillMetadata",
    "BillText",
    "BoxIndex",
    "CalibrateError",
    "ChangelogEntry",
    "ChatRequest",
    "ClauseLever",  # V25 WP3: the clause levers of a bill file (b2p.clauses)
    "Comparison",
    "CompileLog",
    "CustomQuestion",
    "CUSTOM_MAX",
    "QuestionBook",
    "load_question_book",
    "CountyResult",
    "DraftError",
    "DrawFrame",
    "EvidenceLibrary",
    "Figure",
    "FinanceTerms",
    "FunnelStage",
    "IngestError",
    "LayerForm",
    "LayerManifest",
    "Ledger",
    "Level",  # V30 A2-10 UI: the place unit bands reuse the engine Level
    "LiveStore",  # V23 WP2: the live mapped run store (b2p.livestore)
    "LockError",  # V08: a run job's submit pin
    "ManualStepsNeeded",
    "Metric",
    "ParcelResult",
    "ProviderConfig",
    "ProviderError",
    "Reader",
    "ReaderScore",
    "Rule",
    "RuleConflict",
    "RulesFile",
    "RunManifest",
    "SensitivityRecord",
    "Snapshot",
    "StateResult",
    "Target",
    "VariantDelta",  # V25b WP2: the delta Figure (b2p.variant_delta)
    "YamlError",
    "__version__",
    "affected_counties",
    "amended_figure",
    "amendment_counties",
    "assumptions_hash",
    "atomic_path",
    "atomic_write",
    "bake",
    "budget_bytes",
    "build_pieces",
    "build_store",
    "calibrate",
    "chat_provider",
    "check_base_url",
    "check_inputs",
    "check_url",
    "classify_licence",
    "clause_levers",
    "compare_runs",
    "compile_bill",
    "compiler_score",
    "connect_store",
    "county_band",
    "default_sampling",
    "discard_scratch",
    "download",
    "draw_frame",
    "draws_max",
    "edited_rules",
    "evaluate_point",
    "fake_provider",
    "fetch_url",
    "field_ops",
    "field_spec",
    "figure_schema",
    "footer_line",
    "grid",
    "html_marked_lines",
    "ingest",
    "ingest_bytes",
    "inspect_lot",
    "is_active",
    "is_chat_model",
    "keys_citing",
    "layer_dir",
    "level_ok",
    "license_problem",
    "list_models",
    "llm_hosts",
    "load_assumptions",
    "load_config",
    "load_evidence",
    "load_layer",
    "load_levers",
    "load_rule",
    "load_rules",
    "local_mode",
    "lot_changes",
    "lot_facts",
    "lot_outlook",
    "lot_place",
    "lot_run",
    "method_catalog",
    "metric_crs",
    "move_dir",
    "move_file",
    "navigator_provider",
    "numbered_lines",
    "paired_band",
    "open_url",
    "pdf",
    "pdf_marked_lines",
    "pinned",
    "place_counties_of",
    "point_file",
    "pooled_adu_counties",
    "priors_payload",
    "process_start",
    "read_compiler_accuracy",
    "read_draft",
    "read_env_file",
    "read_outcome_draws",
    "read_pieces",
    "read_record",
    "read_yaml",
    "reader_scores",
    "record_path",
    "registry",
    "require_sweep",
    "resolve_fitted",
    "resolve_input",
    "rule_conflicts",
    "rules_hash",
    "run_label",
    "run_sensitivity",
    "run_simulation",
    "run_sweep",
    "run_variant",  # V25b WP2: the variant job (b2p.runs)
    "runnable_problems",
    "saved_point",
    "saved_refusal",
    "serialize_draft",
    "ships",
    "sweep_of",
    "sweep_runs",
    "unconsumed_fields",
    "value_problems",
    "variant_delta",
    "verify_lock",
    "wire_budget",
    "write_once",
]
