// The shipped copy of the Reproduce page (D7 desktop, M12 phone). Session F2 made it (WP2). Every sentence or CLI command that claims
// a feature is written as `__B2P_FEATURE__.<id> ? <text> : null` (app/src/content/features.ts): a production build keeps only commands
// that run in this repository (checked against the Makefile and the b2p CLI) and drops the rest until their check passes. Run values
// (run id, run_hash, data.lock sha, seed, engine, futures) come from the DataSource; frame values come from the design fixture in figma mode.

import { vocabLabel } from "../api/vocab";

const FUTURES = vocabLabel("terms", "simulated_futures");
const SYNTHETIC = vocabLabel("source_status", "synthetic");

/** The public repository (team lead decision v3-F0b copy) and the folder git clone makes. */
const REPO_URL = "https://github.com/GoshtasbSh/shimberg-bill2parcel-housing-challenge";
const REPO_DIR = "shimberg-bill2parcel-housing-challenge";

export const REPRO = {
  overline: "Reproduce",
  title: __B2P_FEATURE__.repro_one_command ? "Get every number on this site yourself, with one command, no AI model and no account." : null,
  before: "Before you start",
  copy: "Copy",
  /** WCAG 4.1.3 (V31 d): the polite status after Copy. */
  copied: "Copied the commands.",
  copyFailed: "Copy did not work: select the commands and copy them by hand.",
  /** Terminal commands in order; each is shown only when it runs here. The clone and cd lines are separate (decision v3-F0b copy). */
  commands: {
    clone: __B2P_FEATURE__.repro_clone ? `git clone ${REPO_URL}` : null,
    cd: __B2P_FEATURE__.repro_clone ? `cd ${REPO_DIR}` : null,
    setup: __B2P_FEATURE__.repro_setup ? "make setup" : null,
    sample: __B2P_FEATURE__.repro_sample ? "make reproduce-sample" : null,
    run: __B2P_FEATURE__.repro_run ? (run: string) => `make reproduce RUN=${run}` : null,
  },
  /** What make reproduce prints for this run (shown only once that command takes RUN). */
  output: __B2P_FEATURE__.repro_run
    ? {
        lock: (sha: string) => `data.lock ${sha} verified`,
        futures: (n: string, seed: string) => `${n} ${FUTURES}, seed ${seed}`,
        match: (hash: string) => `outputs match published run_hash ${hash}`,
        done: (run: string) => `reproduce: run ${run} matches`,
      }
    : null,
  /** Session F7 (F7-12 (C), lead decision 2026-11-22, copy approved): what each reproduce command needs, shown under the terminal. */
  sampleNote: __B2P_FEATURE__.repro_sample
    ? `make reproduce-sample works on a fresh clone and downloads no data: it builds a ${SYNTHETIC} store in a temporary folder, runs it and reproduces it. Its numbers are ${SYNTHETIC}, not this run's.`
    : null,
  /** Checker (2026-11-22): how the terminal's output lines differ from the CLI's. */
  shortNote: __B2P_FEATURE__.repro_run
    ? "Hashes are shortened on this page, and the last line leaves out the count of output hashes compared that the command prints."
    : null,
  realNote: __B2P_FEATURE__.repro_run
    ? "make reproduce RUN=<id> re-runs this run and needs its run folder and the Alachua data it read, fetched first (README, Data step). A layer served by a live web service can change upstream; the command then refuses and names each changed input."
    : null,
  steps: [
    __B2P_FEATURE__.repro_inputs ? { title: "Same inputs", body: "Every source is pinned by hash in data.lock, with its licence." } : null,
    __B2P_FEATURE__.repro_seed ? { title: "Same randomness", body: `The seed and the ${FUTURES} are fixed.` } : null,
    __B2P_FEATURE__.repro_run ? { title: "Same answer", body: "The run hash must match, or the command fails and says why." } : null,
  ],
  thisRun: "This run",
  rows: { run: "run", run_hash: "run_hash", rules: "rules", assumptions: "assumptions", engine: "engine", lock: "data.lock", futures: "futures" },
  noAi: __B2P_FEATURE__.repro_no_ai ? { label: "AI model needed", value: "No" } : null,
  methodsUsed: __B2P_FEATURE__.repro_methods ? "Methods used" : null,
  /** Plain names of the method slots the frame lists (a slot not named here shows its id). */
  slots: { option_rule: "How a builder picks among allowed building options", demand_ceiling: "Household-growth cap", beta_source: "Builder-response source" } as Record<string, string>,
  analyses: __B2P_FEATURE__.repro_analyses ? "Analyses computed" : null,
  licensed: "Open and licensed",
  download: __B2P_FEATURE__.repro_download ? "Download answers.json" : null,
  notice: __B2P_FEATURE__.repro_notice ? "NOTICE" : null,
  notDone: "NOT DONE",
} as const;
