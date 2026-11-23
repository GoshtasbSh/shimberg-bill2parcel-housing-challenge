// The shipped copy of the Florida results pages (D2, D2b, D2c, D2-loading, D2-zoom200 desktop; M2, M3, M9, M10, M16 phone).
// Session F3 made it (WP1). Static UI copy as the frames draw it, never data: every number, run, bill name, county value or clause
// comes from the DataSource (Figure fields) or, in the Vite mode figma only, from the design fixture's later fields. Status words come
// from app/src/api/vocab.ts. Every string here is new at F3 and listed as a TEAM NOTE in the session report for the team lead's OK.
import { vocabLabel } from "../api/vocab";

const cap = (t: string) => t.charAt(0).toUpperCase() + t.slice(1);
const CHANGE = vocabLabel("terms", "change_in_homes");

export const RESULTS = {
  florida: "Florida",
  question: "What changes statewide?",
  whatYouCanSay: "What you can say",
  bracket: "8 in 10 futures",
  threshold: "T",
  copySentence: "Copy sentence",
  citeThis: "Cite this",
  share: "Share",
  copied: "Copied to the clipboard",
  copyFailed: "Copy did not work; select the text instead",
  why: "Why this number: clause, rule, engine",
  whyShort: "Why",
  note: "Read the Housing Impact Note",
  compare: "Compare scenarios",
  todayRules: "Today's rules, for comparison",
  mapHeader: "Where our rules come from",
  map: "Map",
  table: "Table",
  viewLabel: "Map or table",
  coverageTier: "Coverage tier",
  whyNoColour: "Why there is no outcome colour yet",
  seeBacktest: "See the backtest",
  getData: "Get the data",
  // Session V28 (BN-5): the D2b county table's download (the frame's foot text ends "· Download CSV").
  downloadCsv: "Download CSV",
  reproduce: "Reproduce this run",
  mapLabel: "Florida counties by coverage tier",
  mapPassedLabel: `Florida counties: ${CHANGE} where the county passed its backtest`,
  tableLabel: "Counties, sortable table",
  cols: { county: "County", tier: "Coverage tier", backtest: "Backtest", change: `${cap(CHANGE)}, median`, changeSub: "(8 in 10)", share: vocabLabel("map", "pct_of_today"), excl: "Excl." },
  sortHint: "sort by",
  loadingRun: (run: string) => `Loading run ${run} (answers.json). Numbers never appear until they are loaded and checked against the run hash.`,
  // D2c / M10 (the passed state; the signed map logic is V29's)
  passedHeader: `${cap(CHANGE)} where the model passed its check`,
  changeLegend: `${cap(CHANGE)}, five years`,
  fewer: "fewer",
  aboutZero: vocabLabel("map", "about_zero"),
  more: "more",
  notPassedYet: "Not passed yet (outline; number in the table)",
  sheetLabel: "Answer sheet",
  sheetHandle: "Resize the answer sheet",
  legendShort: { local: "Local", partly: "Partly", proxy: "Proxy", excluded: vocabLabel("coverage_tier", "excluded") },
} as const;

/** Frame words for the cells and lines the Vite mode figma renders as drawn (design-review states and frame copy around fixture
 *  values); the cells use them in every build where a Figure gives the same meaning (none, not run). TEAM NOTE. */
export const RESULTS_FIGMA = {
  breadcrumb: "Breadcrumb",
  none: "none",
  notRun: "not run",
} as const;

/** Sentence templates around Figure numbers (the frames' own wording); the numbers are the engine's, formatted only. TEAM NOTE. */
export const RESULTS_TEMPLATES = {
  answer: (median: string, p10: string, p90: string) => `The bill changes homes permitted by a median of about ${median} over five years. In 8 of 10 ${vocabLabel("terms", "simulated_futures")}, between about ${p10} and ${p90}.`,
  phoneAnswer: (median: string, p10: string, p90: string) => `Changes homes permitted by a median of about ${median} over five years; ${p10} to ${p90} in 8 of 10 futures.`,
  today: (median: string) => `About ${median} homes permitted in five years`,
  seal: (runId: string) => `Bill2Parcel check · run ${runId}`,
  sealDetail: (passed: number, n: number) => `${passed} of ${n} counties passed · pass rule written before we looked`,
  tierCounts: (t1: number, t2: number, t3: number, ex: number) =>
    `${t1} ${t1 === 1 ? "county uses its" : "counties use their"} own local rules, ${t2} partly local, ${t3} ${t3 === 1 ? "uses" : "use"} a state proxy, ${ex} ${ex === 1 ? "is" : "are"} excluded. Outcome colour appears only where a county passes its backtest.`,
  methods: (pairs: string) => `Methods: ${vocabLabel("terms", "pre_registered_default")}s: ${pairs}`, // DC-16: no "(see provenance)" suffix until DC-12 ships
  provenance: (engine: string, lock: string | null, run: string, seed: number, draws: string | null) =>
    [`engine ${engine}`, lock ? `data.lock ${lock}` : null, `run ${run}`, `seed ${seed}`, draws ? `${draws} ${vocabLabel("terms", "simulated_futures")}` : null].filter(Boolean).join(" · "),
  /** Cite this: a citation from fields already on the page only (bill, run, run_hash, engine, data.lock). TEAM NOTE: template string. */
  cite: (bill: string, run: string, runHash: string, engine: string, lock: string | null, url: string) =>
    `Bill2Parcel, ${bill}, run ${run} (run_hash ${runHash}), engine ${engine}${lock ? `, data.lock ${lock}` : ""}. ${url}`,
  range: (p10: string, p90: string) => `${p10} to ${p90}`,
  showing: (shown: number, total: number) => `Showing ${shown} of ${total} counties · sort by any column · every row carries its stamp`,
  backtest: (passed: boolean | null) => (passed === null ? vocabLabel("source_status", "not_computed") : passed ? "passed" : "not passed"),
} as const;

/** Tier words for the chips and the D2b column (vocab.ts coverage_tier labels). */
export const tierLabel = (t: "tier_1" | "tier_2" | "tier_3" | "excluded" | "not_computed"): string => vocabLabel("coverage_tier", t);

/** Phone copy (M2, M3, M9, M10, M16) that the desktop frames do not draw. Session F3 (WP1, phone build). TEAM NOTE: new strings. */
export const RESULTS_PHONE = {
  copy: "Copy",
  countiesPassed: (passed: number, n: number) => `${passed} of ${n} counties passed the backtest`,
} as const;

/** County page and "Why this number" copy (D3, M4, M5). Session F3 (WP2). Static UI words only, never data: the county name, FIPS,
 *  numbers, rule ids, clause text and every "could not check" line come from Figures (cannot_say) or, in the Vite mode figma only,
 *  from the design fixture. TEAM NOTE: every string here is new at F3 and needs the team lead's OK. */
export const RESULTS_COUNTY = {
  // V30 (A2-10 UI): the cities and towns table under the county Figure (wording editable here).
  placesTitle: (county: string) => `Cities and towns in ${county}`,
  placesCaption: `${vocabLabel("terms", "change_in_homes").replace(/^./, (c) => c.toUpperCase())} over five years by place, bill minus today in each simulated future`,
  placesColPlace: "Place",
  placesColChange: "Median change",
  placesColRange: "8 in 10 futures",
  placesUnnamed: (code: string) => `Place ${code}`,
  placesUnincorporated: (county: string) => `Unincorporated ${county}`,
  placesNewPlats: "New subdivisions (not yet in any place)",
  placesCounty: "County total",
  placesAddUp: "Places, unincorporated land and new subdivisions add up to the county in every simulated future.",
  placesNoAddUp: "These rows do not add up to the county in every simulated future; treat them with caution.",
  placesNotComputed: () => `Cities and towns: ${vocabLabel("source_status", "not_computed")}`,
  why: "Why this number",
  close: "Close why this number",
  showingWhy: "Showing: why this number",
  underToday: "Under today's rules",
  cannotCheck: "What we could not check",
  steps: "How the number was made",
  stepEngine: "Engine stage: feasibility, then the hazard of building",
  stepEngineShort: "Engine: feasibility, then the hazard of building",
  stepInputs: "Top three inputs that moved it",
  stepRule: "The rule, approved by a person",
  stepWords: "The exact words of the bill",
  review: "Verbatim quote found in bill text · approved by a person · Illustrative",
  inputsHere: "Inputs used here",
  downloadCsv: "Download county CSV",
  reportCorrection: "Report a correction",
  getData: "Get the data",
  backToFlorida: "Florida",
  backLabel: "Back to the Florida results",
  overline: (fips: string) => `County · FIPS ${fips}`,
  changesHere: (bill: string) => `What ${bill} changes here`,
  inputsFor: (county: string) => `Inputs used for ${county}`,
  /** The county sentence around Figure numbers (desktop, D3). */
  answer: (change: string, p10: string, p90: string) => `About ${change} homes permitted over five years; in 8 of 10 futures between ${p10} and ${p90}.`,
  /** The county sentence around Figure numbers (phone, M5). */
  answerPhone: (change: string, p10: string, p90: string) => `About ${change} homes over five years; ${p10} to ${p90} in 8 of 10 futures.`,
  today: (median: string, p10: string, p90: string) => `About ${median} homes permitted in five years; in 8 of 10 futures between ${p10} and ${p90}.`,
  todayPhone: (median: string, p10: string, p90: string) => `About ${median} homes in five years; ${p10} to ${p90}.`,
  whySummary: (change: string, place: string) => `About ${change} homes in ${place} over five years`,
  whySummaryState: (change: string) => `About ${change} homes statewide`,
  /** A signed median as the change phrase the templates above take: "1,700 more" or "1,700 fewer" (round 1 review). */
  change: (rounded: string, negative: boolean) => `${rounded} ${negative ? "fewer" : "more"}`,
  runHash: (short: string) => `run_hash ${short}`,
  noCounty: "County",
} as const;

/** The "why this result" page copy (D9, "/fl/:bill/:run/why"). Session F3 (WP3). Static UI words only, never data: ledger rows, the
 *  "cannot tell you" lines (Figure cannot_say) and the methods map come from the DataSource or, in the Vite mode figma only, from the
 *  design fixture. The DC-15 gloss is quoted from DESIGN-CHANGES-A2.md. TEAM NOTE: every string here is new at F3 (team lead's OK). */
export const RESULTS_WHY = {
  crumb: "Why this result",
  title: "Why this result: which clauses are modelled, and what the methods are",
  ledger: "Clause ledger",
  ledgerNote: "Clauses not modelled are listed below; this does not mean all clauses are covered.",
  ledgerLabel: "Clause ledger, table",
  colClause: "Clause",
  colCitation: "Citation",
  colProposed: "Proposed",
  colVerifier: "Verifier rej.",
  colApproved: "Approved",
  colEdited: "Edited",
  colReviewer: "Reviewer rej.",
  colStatus: "Status",
  humanCheck: "no rule proposed: human check",
  notModelled: "not modelled: no field for this",
  cannotTell: "What this model cannot tell you",
  methods: "Methods",
  methodsNote: "Methods are swappable through a tested, cited registry; alternatives run as labelled sensitivities.",
  checks: "Method checks",
  checksGloss: "These are robustness checks run by the team, not user choices.",
  local: "What changes in opened local codes",
  localChip: "model reading, not a legal determination of preemption",
  localLabel: "What changes in opened local codes, table",
  colJurisdiction: "Jurisdiction",
  colZoning: "Zoning class",
  colField: "Field",
  colToday: "Today (source)",
  colBill: "Bill (clause)",
  colParcels: "Residential parcels changed",
} as const;

/** D9 sentence templates around run fields (DC-16: the methods line names every slot of the run's methods map). TEAM NOTE. */
export const RESULTS_WHY_TEMPLATES = {
  /** DC-16 after its "Methods:" label: "pre-registered defaults: <slot> <id>@<version>, ..." (capitalised as the D9 frame draws it). */
  methodsLine: (pairs: string) => `${cap(vocabLabel("terms", "pre_registered_default"))}s: ${pairs}`,
  ledgerEmpty: () => `${RESULTS_WHY.ledger}: ${vocabLabel("source_status", "not_computed")}`,
  /** V27 (lead fix 2): the run published a ledger and it failed its check (sha or shape). */
  ledgerFailed: () => `${RESULTS_WHY.ledger}: the published file failed its check, so no rows are shown`,
  /** V30 (A2-1): the count over the ledger rows the page shows. */
  clausesModelled: (modelled: number, n: number) => `${modelled} of ${n} clauses modelled`,
} as const;

/** D-3.3, quoted from 06-DESIGN: the district card on ?geo=district:<id> until the district plan is confirmed (Session V28, BN-2). */
export const DISTRICT_PENDING = "District numbers pending plan confirmation";
