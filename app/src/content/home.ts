// The shipped copy of the public home page (D1 desktop, M1 phone); the shell copy is in shell.ts (first-route chunk).
// Session F2 made it (WP1). This is static UI copy from the frames, never data: every number, run, bill name or clause comes from the
// DataSource (Figure fields) or, in the Vite mode figma only, from the design fixture's later fields. Status and badge words come from
// app/src/api/vocab.ts (vocabLabel); FIGMA_ONLY holds frame words that name a result or a status vocab.ts lacks, rendered only in the Vite mode figma.
import { vocabLabel } from "../api/vocab";

const cap = (t: string) => t.charAt(0).toUpperCase() + t.slice(1);

export const HOME = {
  title: "From a state housing bill to the homes it could add, with every number traced to its clause.",
  lead: "Bill2Parcel reads the bill, a person approves each rule it finds, and a public engine tests those rules on every Florida parcel. Start with a question.",
  whyFailed: "Why we publish a failed check",
  answerOverline: "This run's answer · statewide",
  openAnswerMap: "Open the answer and the map",
  questions: "Questions this run answers",
  openAnswer: "Open the answer",
  bracket: "8 in 10 futures",
  threshold: "T",
  cards: {
    statewide: { overline: "Statewide" },
    // The body claims the county table (D2b) and the tier map (F3's results route): gated on that route (features.ts, Session F2 WP2).
    counties: { overline: "Counties", question: "Which counties would change the most?", body: __B2P_FEATURE__.home_county_table ? "Shown by coverage tier until counties pass their backtest; every county is in the table." : null },
    rules: { overline: "Rules", question: "Which part of the bill matters most?" },
    benchmarks: { overline: "Benchmarks", question: "How does the bill compare with the five benchmark policies?", body: `Ranked by median ${vocabLabel("terms", "change_in_homes")}, with the input that would flip each ranking.` },
    districts: { overline: "Districts", question: "What changes in my House or Senate district?", body: "District numbers pending plan confirmation." },
    fees: { overline: "Fees", question: "What happens to local impact-fee revenue?", body: `${cap(vocabLabel("source_status", "not_computed"))} yet in this run.` },
    who: { overline: "Who benefits", question: "Who benefits from the affordable units?" },
    // "Every number ... no AI model and no account" holds only once one command reproduces a run (features.ts repro_one_command).
    reproduce: {
      overline: "Reproduce",
      question: __B2P_FEATURE__.repro_one_command ? "Run every number yourself, with no AI model and no account." : null,
      // V30 fresh e2e F15: what the reproduce page holds today (its commands and the run's data lock and seed), so the card is never empty.
      lead: "The commands, data lock and seed that rebuild this run.",
    },
  },
  audience: [
    { overline: "Built for", body: "Legislative and housing-finance staff reading a state bill." },
    { overline: "Also useful for", body: "Local planning staff: how a state bill changes their lots, and writing a local ordinance's rules by hand." },
    { overline: "Not for", body: "Permitting, zoning verification, plan review or legal conflict findings. Local values outside opened codes are PROXY." },
  ],
  phone: {
    title: "What would this bill change for Florida homes?",
    countiesBody: __B2P_FEATURE__.home_county_table ? "Shown by coverage tier until counties pass their backtest." : null,
  },
} as const;

/** Frame words that state a result (rule names and ranking) or a status vocab.ts does not hold yet (session report TEAM NOTE): the
 *  Vite mode figma renders them as drawn so the pixel gate proves the layout; every other build leaves them out (A1 ground rule). */
export const FIGMA_ONLY = {
  illustrative: "Illustrative numbers for design review",
  illustrativeShort: "Illustrative",
  baselineShort: "Baseline: backtest not passed",
  districtsPending: "District numbers pending",
  whoNotModeled: "affordable units: not modeled",
  rules: ["Parking near transit", "Density on commercial", "Height cap", "Fee waivers"],
  benchmarks: ["TOD", "ADU by right"],
  rulesBody: "The parking cut near transit moves the statewide answer most, then the density rule.",
  rulesBodyShort: "The parking cut near transit.",
} as const;

/** Sentence templates around Figure numbers (the frame's own wording); the numbers are the engine's, formatted only. */
export const TEMPLATES = {
  statewide: (median: string, p10: string, p90: string) => `Changes homes permitted by a median of about ${median}; in 8 of 10 futures between ${p10} and ${p90}.`,
  futures: (runId: string, draws: string) => `Run ${runId} \u00b7 ${draws} ${vocabLabel("terms", "simulated_futures")}`,
  seal: (runId: string) => `Bill2Parcel check · run ${runId}`,
} as const;
