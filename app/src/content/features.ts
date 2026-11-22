// The feature registry (RUNBOOK-v3 F2): every D6/D7 sentence or CLI command that claims a feature has an entry {id, session, check},
// and the copy in how-it-works.ts and reproduce.ts writes each claim as `__B2P_FEATURE__.<id> ? "<text>" : null`. Session F2 made it (WP2).
// vite.config.ts runs every check at build time (app/scripts/features-check.mjs) and defines each __B2P_FEATURE__.<id> as true or false,
// so a claim of an unbuilt feature is compiled out of the bundle and its id is listed under NOT DONE. In the Vite mode figma every flag
// is true and NOT DONE is empty, so the page equals the frame. A merged session turns its text on by making its check pass, never by hand.
import type { FeatureCheck } from "../../scripts/features-check.d.mts";

export type Feature = { session: string; check: FeatureCheck };

export const FEATURES = {
  // D1 and M1 home (claims of F3's results views and of the one-command reproduce)
  home_county_table: { session: "F3", check: { route: "/fl/:bill/:run" } },
  // D6 How it works
  how_model_equations: { session: "V17", check: { file: "engine/b2p/hazard.py" } },
  // Lead decision "V34 prep answers" 1: the citation rows live in methods.py (CITATIONS); there is no second citations file.
  how_citations: { session: "V34", check: { file: "engine/b2p/methods.py", contains: "CITATIONS" } },
  how_backtest: { session: "V26", check: { file: "validation/protocol.yaml", contains: "pass_rule" } },
  how_cannot_say: { session: "V09", check: { file: "app/src/api/figure.ts", contains: "cannot_say" } },
  how_data_used: { session: "V28", check: { file: "app/src/data/staticSource.ts" } },
  how_methods_registry: { session: "V17", check: { file: "engine/b2p/methods.py" } },
  how_make_docs: { session: "V34", check: { make: "docs" } },
  how_adding_method: { session: "V34", check: { file: "docs/method/ADDING-A-METHOD.md" } },
  // D7 and M12 Reproduce
  repro_clone: { session: "S00", check: { make: "setup" } },
  repro_setup: { session: "S00", check: { make: "setup" } },
  repro_run: { session: "V23", check: { make: "reproduce", uses: "RUN" } },
  // Session F7 (F7-12, lead decision 2026-11-22: never a claim that is not true): "one command, every number" holds only once a fresh
  // clone (clone, cd, make setup, make fetch-sample, make reproduce RUN=) has been walked and recorded, so the check is that record.
  repro_one_command: { session: "F7", check: { file: "docs/reports/v2/fresh-clone-reproduce.md", contains: "fresh clone reproduce: matches" } },
  // Session F7 (F7-12 (C), lead decision 2026-11-22): the synthetic reproduce that runs on a fresh clone with no download.
  repro_sample: { session: "F7", check: { make: "reproduce-sample" } },
  repro_inputs: { session: "V03", check: { file: "data.lock" } },
  repro_seed: { session: "V04", check: { file: "engine/b2p/runhash.py" } },
  repro_no_ai: { session: "S05", check: { cli: "reproduce" } },
  repro_methods: { session: "V09", check: { file: "app/src/api/figure.ts", contains: "methods_ref" } },
  repro_variants: { session: "V25b", check: { cli: "run variant" } },
  // Session F7 (Q2, lead decision 2026-11-22): built once the run manifest records the analyses a run computed; D7 lists only those.
  repro_analyses: { session: "V26", check: { file: "engine/b2p/manifests.py", contains: "analyses: list[AnalysisRef]" } },
  repro_download: { session: "V28", check: { file: "app/src/data/staticSource.ts" } },
  repro_notice: { session: "V34", check: { make: "docs" } },
  repro_route: { session: "F2", check: { route: "/fl/:bill/:run/reproduce" } },
  // D10 and M15 Utah (the claims of a Utah run; the capacity-only stamp itself is a vocab status and always shows)
  ut_capacity: { session: "V33", check: { file: "states/ut.yaml" } },
} as const satisfies Record<string, Feature>;

export type FeatureId = keyof typeof FEATURES;

declare global {
  /** One build-time boolean per registry id (vite.config.ts define); read only as `__B2P_FEATURE__.<id>` so the bundler folds it. */
  const __B2P_FEATURE__: Readonly<Record<FeatureId, boolean>>;
  /** The ids whose check failed in this build (empty in the Vite mode figma). */
  const __B2P_NOT_DONE__: readonly FeatureId[];
}

/** NOT DONE: each unbuilt feature with the session that builds it (empty in the Vite mode figma, where the list is hidden). */
export function notDone(): Array<{ id: FeatureId; session: string }> {
  return __B2P_NOT_DONE__.map((id) => ({ id, session: FEATURES[id].session }));
}
