// UI copy of the WP1 workbench pages: the static labels the Figma frames draw (W1, W2, W2b, M8) plus the strings of the states that
// have no frame (entry, switcher, create form, pending, error, empty). Session F5 made it (WP1); every string not drawn in a frame is a
// TEAM NOTE for vocab.ts (vocab.ts is generated from engine/b2p/vocab.yaml, which this session may not edit).
import { vocabGloss, vocabLabel } from "../api/vocab";

export const NAV = {
  tasks: "Project tasks",
  bill: "Bill",
  draft: "Draft rules (AI)",
  review: "Review rules",
  data: "Data and methods",
  check: "Check and run",
  results: "Results",
  parcel: "Parcel lookup",
  settings: "Settings",
} as const;

export const COPY = {
  workbench: "Workbench",
  project: "Project",
  aiName: "AI: UF NaviGator",
  aiKey: "key in this tab only",
  search: "Go to rule, parcel, county…",
  searchKey: "⌘K",
  preview: "Preview as published",
  noJobs: "No jobs running",
  w1Lead: "Five steps from the bill to a published run. Each step says what is left and what is blocked.",
  groups: ["Prepare the bill", "Decide the rules", "Choose data", "Run", "Publish"],
  addBill: "Add the bill",
  draftWithAi: "Draft rules with AI",
  reviewRules: "Review rules",
  commitVersion: "Commit rules version",
  chooseLayers: "Choose data layers",
  checkAndRun: "Check and run",
  previewPublish: "Preview and publish",
  needsDecided: "Needs every rule decided first",
  needsRun: "Needs a finished run",
  cannotStart: "Cannot start yet",
  done: "Done",
  inProgress: "In progress",
  nextStep: "Next step",
  continueReview: "Continue review",
  recentRuns: "Recent runs",
  /** As the W1 frame prints them (figma mode only); live mode prints the API status value (runStatusLive). */
  runStatus: { published: "Published", unpublished: "Variant", archived: "Archived" },
  draftingFrom: "Drafting rules from",
  stop: "Stop",
  modelNote: "The model only reads text and proposes rules with quotes. It never computes a number. A person approves every rule.",
  steps: {
    split: "Split the bill into clauses",
    resolve_statute: "Fetch the amended statute text",
    extract: "Draft rules with quotes",
    attach_quotes: "Check every quote word for word",
    score: "Score each rule",
    flag: "Flag scope rules and exemptions",
  } as Record<string, string>,
  stopped: "stopped",
  log: "Log",
  logFollow: "follow · line links",
  draftedSoFar: "Drafted so far",
  draftedNote: "A rule can be reviewed once its quote passes the word-for-word check.",
  refusedTitle: "Drafting stopped: the provider refused the key",
  refusedBody: "The key may be wrong or expired. It was never stored, so entering it again is safe. You can also switch to None and write the remaining rules by hand; runs never need the AI.",
  enterKey: "Enter the key again",
  switchNone: "Switch to None",
  quoteFound: "Quote found word for word · pending your decision",
  readClause: "I have read the clause and the value",
  reject: "Reject",
  edit: "Edit",
  approve: "Approve",
  phoneNav: ["Tasks", "Review", "Runs", "Settings"],
  // WP3: W5 and W6 frame copy that is true of the live page too.
  w5Title: "Check your run before you start",
  w5Rows: ["Rules", "Data layers", "Assumptions", "Scenarios", `S${vocabLabel("terms", "simulated_futures").slice(1)}`, "Geography", "Compared with"],
  whatDiffers: (id: string) => `What differs from run ${id}`,
  tierNote: "Counties keep their coverage tier until their backtest passes.",
} as const;

/** Strings no frame draws (TEAM NOTE, vocab.ts candidates; the lead approves them before merge). */
export const NEW_COPY = {
  // V21 3b (lead decision (c)): the beta sensitivity sweep beside the headline
  sweepComputing: "Sensitivity to beta: computing",
  sweepTitle: "Sensitivity to beta",
  sweepHead: ["Beta", "Median", "8 in 10 futures"],
  newProject: "New project",
  projectTitle: "Project title",
  createProject: "Create project",
  creating: "Creating…",
  emptyProjects: "No projects yet. Name the first one to start.",
  switcherLabel: "Projects",
  sections: "Project sections",
  needsProject: "Open a bill first",
  // Live test 2026-11-30 BUG-16 (J11): the Review rules badge says what it counts, the Blocked line's decisionCount total.
  decisionsLeft: (n: number) => `${n} ${n === 1 ? "decision" : "decisions"} left`,
  decisionsLeftWhy: (n: number) => `${n} ${n === 1 ? "decision" : "decisions"} left before commit (conflicts and checks), as on the Blocked line`,
  pending: "Loading from the API…",
  errorTitle: "The API refused this request",
  stoppedGeneric: "Drafting stopped",
  emptyReview: "Every rule is decided.",
  emptyDraft: "No draft yet. Add the bill, then draft rules with AI.",
  emptyRuns: "No runs yet.",
  notStarted: "Not started",
  billText: "Bill text",
  billUrl: "Bill address (URL)",
  fetchBill: "Fetch the bill",
  billFile: "Bill file (PDF, text or HTML) from your computer",
  uploadBill: "Upload the bill",
  quoteChecked: "Quote found word for word",
  quoteNotChecked: "Quote not checked yet",
  fakeProvider: "fake replay",
  jobsRunning: (n: number) => `${n} job${n === 1 ? "" : "s"} running`,
  jobsFailed: (n: number) => `${n} job${n === 1 ? "" : "s"} failed`,
  reviewDrafted: (n: number) => `Review the ${n} drafted rules`,
  startReviewing: (n: number) => `Start reviewing (${n} checked)`,
  decideLast: (n: number) => `Decide the last ${n} rules`,
  // WP2 (TEAM NOTE copy): WP1-checker fixes.
  errorTitleNoAnswer: "The request did not complete",
  failed: "Failed",
  stoppedState: (state: string) => `Drafting stopped: ${state}`,
  refusedBodyLive: "The key may be wrong or expired. It was never stored. Runs never need the AI.",
  // V28b (WP1): the compile with None held, and the link to the provider settings.
  aiOff: "AI drafting is off (None is chosen on Settings). Write or import rules by hand, or choose a provider.",
  openSettings: "Open AI provider settings",
  // WP2 (TEAM NOTE copy): W3, W3c, W3d, W3e and M8 strings no frame draws, or live variants of frame text that would be untrue live.
  reviewerName: "Reviewer name",
  needReviewer: "Enter your name as reviewer to decide rules.",
  reviewerSet: (name: string) => `Decisions are signed by ${name}. Kept in this page only, never stored.`,
  decidedOf: (d: number, t: number) => `${d} of ${t} decided`,
  ruleQueue: "Rule queue",
  decisions: "Decisions",
  edited: "Edited",
  rejected: "Rejected",
  totalEdited: "edited",
  reviewerLine: (name: string) => `Reviewer: ${name}. Each rule was decided one at a time; no bulk approval exists.`,
  // Team lead 2026-11-23: rules the reviewer does not reject or edit are approved by default at commit, marked as such.
  defaultShort: "Rules you do not reject or edit are approved by default at commit",
  defaultLong: "Every rule is approved by default unless you reject or edit it. At commit you see the counts and confirm; each default approval is marked \"approved by default at commit (no reviewer action)\".",
  notReviewed: (ids: string[]) => `${ids.length} rules not acted on: approved by default when you commit`,
  defaultTotal: "approved by default (no action taken)",
  defaultLine: (pending: number, approved: number, edited: number, rejected: number, name: string) =>
    `Reviewer: ${name}. You approved ${approved}, edited ${edited} and rejected ${rejected}. The other ${pending} rules were approved by default because you took no action on them; each is marked "approved by default at commit (no reviewer action)".`,
  committed: (v: string) => `Committed rules v${v}.`,
  rejectSaved: "Your reason is saved with the rule.",
  otherNote: "Note for Other",
  value: "Value",
  unit: "Unit",
  lookupTable: "Lookup table",
  editReasonSent: "This reason is sent with the edit and kept with the rule.",
  editSaveNote: 'Saving marks the rule "edited" under your name; it is never approved by itself.',
  pendingLinks: "Pending rules:",
  // WP3 (TEAM NOTE copy): W5 and W6 strings no frame draws, or live variants of frame text that would be untrue live.
  startRun: "Start run",
  firstRun: "None: this is the first run",
  noCommitted: "No committed version yet",
  rulesLine: (v: string, hash: string) => `v${v} committed · hash ${hash.slice(0, 7)}`,
  inReview: (v: string) => ` (v${v} in review)`,
  layersLine: (n: number, removed: string[]) =>
    `${n} layer${n === 1 ? "" : "s"} in use${removed.length ? ` · ${removed.length} removed layer${removed.length === 1 ? "" : "s"} not yet accepted: ${removed.join(", ")}` : ""}`,
  comparedWith: (id: string, status: string) => `run ${id} (${status})`,
  checkPending: (id: string) => `Checking every input of run ${id} again…`,
  inputsSame: (id: string) => `No input changed since run ${id}.`,
  inputsChanged: (id: string) => `Inputs changed since run ${id}:`,
  runState: (state: string) => `Run ${state}`,
  runStopped: "The run did not finish",
  runRefused: "The API refused to start the run",
  resultsTitle: "Run results",
  resultsTop: (id: string) => `Results · run ${id}`,
  scenario: "Scenario",
  overline: (years: number) => `C${vocabLabel("terms", "change_in_homes").slice(1)}, ${years} years`,
  /** The live W5 panel note (the frame's "New run_hash ..." text is a design-fixture data value, shown in the Vite mode figma only). */
  runHashNote: "The new run's hash is shown when the run starts.",
  headline: (median: string, p10: string, p90: string, fewer: boolean) => `About ${median} ${fewer ? "fewer" : "more"} homes; in 8 of 10 futures between ${p10} and ${p90}.`,
  stripLabel: (p10: string, median: string, p90: string) => `8 in 10 futures between ${p10} and ${p90}; median ${median}`,
  counties: "Counties",
  county: "County",
  median: "Median change",
  range: "8 in 10 futures",
  tier: "Coverage tier",
  backtest: "Backtest",
  parcels: "Parcels affected",
  funnel: "Eligibility funnel",
  emptyResults: "This run has no results for this scenario.",
  emptyCounties: "No county rows for this scenario.",
  tierMap: "Florida counties by coverage tier",
  // Session V27 (F6): the W6 lever panel; the re-running line is D-3.2's words.
  leverBusy: (run: string) => `Re-running; values shown are from previous settings (run ${run})`,
  leverReset: (median: string) => `Run default: about ${median}. Reset`,
  leverNote: (level: string) => `Bars: median change at each exact point. ${level} is this run as computed.`,
  // Lead 2026-11-23: a cost, fee or rent lever whose every saved point is the run's own median (the headline builder response beta 0).
  leverFlat: "At the headline builder response (beta 0) cost, fee and rent do not change permits; move the builder-response slider to see their effect.",
  leverSummary: (median: string, p10: string, p90: string) => `Median ${median}; in 8 of 10 futures between ${p10} and ${p90}.`,
  // Live test 2026-11-30 fix round 1 (J6, BUG-31): a scenario whose every approved clause is recorded but not simulated.
  notModeled: (notSimulated: number, approved: number) => `Not modeled: no clause of this bill reaches the model (${notSimulated} of ${approved} approved clauses not simulated).`,
  notModeledList: "Clauses not simulated",
  // J6 round 2 (F2 API): a scenario with no approved rule at all (approved 0, no clauses).
  notModeledNone: "Not modeled: this bill has no approved clause, so nothing reaches the model.",
  // J6 round 2: the county table cell and the map note of a not-modeled scenario (no per-county or per-place change is shown).
  notModeledCell: "Not modeled",
  notModeledMap: "Not modeled: no clause of this bill reaches the model, so the map shows no per-place change for this scenario.",
  // J6 BUG-32 (1): the Sensitivity and levers tab is never blank.
  sweepNone: (legacy: boolean) => (legacy ? "Sensitivity to beta needs a 2.x run; this run used the legacy 1.x model." : "No sensitivity to beta for this run: the beta sweep does not apply to it."),
  leversNone: (legacy: boolean) => (legacy ? "Levers need a 2.x run; this run used the legacy 1.x model, so it lists no levers." : "This run lists no levers."),
  // J6 BUG-32 (2): why parcels sit under "missing inputs" (the fields NOT FOUND, top five, parcel counts).
  missingWhy: (fields: string) => `Missing inputs, by field ${vocabLabel("source_status", "not_found")} (a parcel can miss several, so counts overlap): ${fields}.`,
  // J6 BUG-32 (4): the baseline level (no bill) with its range, its calibration state and the observed Census BPS permits.
  baselineLevel: (median: string, p10: string, p90: string, years: number, mean?: string) =>
    `Baseline level without the bill: about ${median} homes permitted in ${years} years (median); ${mean === undefined ? "" : `mean ${mean}; `}in 8 of 10 futures between ${p10} and ${p90}.`,
  // J6 round 2: the bill-side level of a modeled scenario, with the mean of its draws when the API sent one.
  billLevel: (median: string, p10: string, p90: string, years: number, mean?: string) =>
    `Level under the bill: about ${median} homes permitted in ${years} years (median); ${mean === undefined ? "" : `mean ${mean}; `}in 8 of 10 futures between ${p10} and ${p90}.`,
  uncalibrated: "Baseline not calibrated: legacy take-up rates (estimate), not fitted to Census permits.",
  calibrated: "Baseline from the fitted hazard model; its demand ceiling reads the Census BPS permits below.",
  noBps: "Baseline not checked against Census BPS permits in this run.",
  bpsSource: "source",
  bpsAnchor: (county: string, first: number, last: number, units: string, perYear: string) => `Census BPS ${county} ${first}-${last}: ${units} units, about ${perYear} a year.`,
  bpsCeiling: (perYear: string, binding: string) => `Demand ceiling ${perYear} a year (binding: ${binding}). Source files:`,
  // J6 BUG-32 (7): the coverage tier map's legend.
  tierLegend: "Coverage tier legend",
} as const;

/** W3, W3c, W3d, W3e strings the frames draw (the live page uses them where they are true of the API data). */
export const REVIEW = {
  read: "Read",
  readNote: "· clears if the bill text or this rule changes",
  pending: "Pending",
  approved: "Approved",
  chip: (label: string, n: number) => `${label} ${n}`,
  commitRules: (v: string) => `Commit rules v${v}`,
  commitV: (v: string) => `Commit v${v}`,
  undecided: (ids: string[]) => `${ids.length} rules undecided: ${ids.join(", ")}`,
  allDecided: (n: number) => `All ${n} rules decided`,
  noBulkShort: "No bulk approval: one rule at a time",
  noBulk: "No bulk approval exists: each rule is approved, edited or rejected one at a time by a named reviewer.",
  quoteLines: (a: number, b: number) => `Quote found word for word in lines ${a} to ${b}`,
  appliesTo: "Applies to",
  cancel: "Cancel",
  changelogNote: "Changelog note",
  totals: ["approved", "edited, then approved", "rejected", "undecided"],
  rejectTitle: (id: string) => `Reject ${id}?`,
  rejectButton: (id: string) => `Reject ${id}`,
  reasonRequired: "Reason (required)",
  editTitle: (id: string, field: string) => `Edit ${id} · ${field}`,
  field: "Field",
  why: "Why you changed it",
  saveEdit: "Save edit",
} as const;

/** DC-3: the AI confidence carries the vocab gloss and is never shown as a measured score. */
export const CONFIDENCE_GLOSS = vocabGloss("terms", "confidence");

/**
 * The model's own rating as the live page prints it: the number the API sends with the vocab gloss, never a band word (lead ruling,
 * WP2: band words were this session's invention). In figma mode the pages print the frame text instead.
 */
export const ratingLine = (confidence: number): string => `AI's own rating: ${confidence} (${CONFIDENCE_GLOSS}).`;

/** Live run status: the API status value, capitalised ("unpublished" reads "Unpublished"). */
export const runStatusLive = (status: string): string => status.charAt(0).toUpperCase() + status.slice(1);

/** Provider names as the frames print them: NaviGator by name, the replay provider as "fake replay". */
export function providerName(provider: string | null | undefined): string {
  if (provider === "navigator") return "UF NaviGator";
  if (provider === "fake") return NEW_COPY.fakeProvider;
  return provider ?? "";
}

/**
 * Frame copy the W3 family and M8 draw that is not true of live API data (shortcut letters, the lookup-table control, direction and
 * scope words, W3e's sample edit, statements the API does not back): rendered in the Vite mode figma only, as drawn (WP2). The live page
 * uses REVIEW and NEW_COPY instead, or renders nothing.
 */
/** W5 and W6 frame copy the live page cannot back yet (Change links, the edited-assumption chips, Save as draft, the slider levers and
 *  the between-points job are F6, V25 or V28b): drawn in the Vite mode figma only (WP3). */
export const RUN_FIGMA = {
  changed: "changed",
  change: "Change",
  saveDraft: "Save as draft",
  w6Title: "Try a change to the bill",
  w6Lead: "Each slider point is an exact engine run made in advance, never a guess between points.",
  overline: `Statewide ${vocabLabel("terms", "change_in_homes")}, five years`,
  exactPoint: vocabLabel("source_status", "exact_point"),
  inTen: "8 in 10 futures",
  threshold: "T",
  holds: `H${vocabLabel("terms", "no_feedback").slice(1)}.`,
  levers: ["Parking cut near transit", "Impact fees, multiplier"],
  leverNotes: ["", "Scales each county's own fee schedule, not a state average."],
  between: "Need a value between points?",
} as const;

// Session V27 (F6): the W6-rerunning frame's line (the live page prints D-3.2's words with the full run_hash, NEW_COPY.leverBusy).
// Its own const, read only under FIGMA, so the production build drops it (lead 2026-11-23: dist fixture grep).
export const RUN_FIGMA_RERUNNING = "Re-running; values shown are from the previous settings (run 7e3b…c41a).";

export const FIGMA_COPY = {
  shortcuts: "Shortcuts on · ? lists them",
  noRule: "no rule drafted · N next",
  appliesTo: "parcels zoned commercial, industrial, mixed use",
  direction: "Direction",
  directionValue: "relaxing",
  coverage: "Lookup coverage",
  ratingW3: "AI's own rating: low (the model's own rating, not measured accuracy). Used only to order this queue.",
  ratingM8: "AI's own rating: low (not measured accuracy).",
  buttons: ["Approve  A", "Edit  E", "Reject  R"],
  openLookup: "Open lookup table",
  quoteNotFound: `quote ${vocabLabel("source_status", "not_found")}`,
  edited: "Approved · edited",
  reviewerLine: "Reviewer: reviewer A (named on every rule). Each rule was decided one at a time; no bulk approval exists.",
  rejectSub: `Fee waiver for affordable units · quote ${vocabLabel("source_status", "not_found")} in bill text`,
  rejectAudit: "The rejected draft and your reason stay in the audit trail and the clause ledger.",
  diffField: ["− field: height_max_stories", "+ field: height_min_floor_stories"],
  fieldNew: "height_min_floor_stories",
  why: "The clause sets a height the city may not go below; the draft stored it as a cap.",
  saveNote: 'Saving marks the rule "edited" and returns it to pending; it still needs your approval.',
} as const;

/** Session V28 (BN-4, WD-1): the bills dashboard at /workbench. No Figma frame draws it; the step names and states reuse COPY. */
export const DASH = {
  title: "Bills",
  lead: "Every bill in this workspace, one row per project.",
  listLabel: "Bills in this workspace",
  stepsLabel: "Workbench steps",
  newBill: "New bill",
  open: "Open",
  seeResults: "See results",
  lastOpened: "Last opened",
  created: "Created",
  latestRun: "Latest run",
  noRuns: "No runs yet.",
  notStarted: NEW_COPY.notStarted,
} as const;

/** W8 Settings: AI provider (Session V28b, WP1): the frame's labels plus the live strings of states the frame does not draw. */
export const SETTINGS = {
  title: "AI provider",
  lead: "The AI only drafts rules for a person to review. Runs, results and replication never need it.",
  legend: "AI provider for drafting rules",
  yourKey: "your key",
  yourModel: "your model",
  compatible: "OpenAI-compatible host",
  allowedList: "choose from the allowed list",
  local: "Local model on this computer",
  // The local row's line is built from the loopback host (another frame tags the whole line as a data value, so it never ships whole).
  localSub: ["127.0.0.1", "no key", "free"].join(" · "),
  localOff: "127.0.0.1 · needs local mode (B2P_LOCAL_MODE=1)",
  localHost: "127.0.0.1",
  none: "None",
  noneSub: "No AI. Write or import rules by hand.",
  noneNote: "Full replication works with no model",
  notMeasured: "Compiler score: not measured",
  notMeasuredModel: "Compiler score: not measured for this model",
  score: (precision: number, recall: number, n: number) => `Compiler score: precision ${precision.toFixed(2)}, recall ${recall.toFixed(2)} (n = ${n})`,
  keyLabel: (name: string) => `Your ${name} key`,
  show: "Show",
  hide: "Hide",
  held: (tail: string) => `Key ending …${tail}, held in this tab's memory.`,
  enterKey: "Enter your key. It stays in this tab's memory only.",
  keyOptional: "Optional: with no key of your own, the server's model settings are used.",
  hostLabel: "Host",
  modelLabel: "Model id",
  modelHint: "model id, as the host names it",
  localUrlLabel: "Local model address",
  localUrlHint: "http://127.0.0.1:PORT/v1",
  use: "Use this provider",
  forget: "Forget key now",
  forgotten: "The key is forgotten.",
  saved: (name: string, model: string) => `Drafting now uses ${name} (${model}) in this tab.`,
  savedDefault: (name: string) => `Drafting now uses ${name} with the server's own settings.`,
  savedNone: "No AI: drafting is off. Write or import rules by hand.",
  needModel: "Enter the model id first.",
  needKey: "Enter your key first.",
  needHost: "No allowed host is listed for this choice.",
  needLocalUrl: "Enter the local model address first.",
  lastDraft: (host: string | null, model: string, score: string) => `Last draft in this project: ${host ?? "recorded replay"} · ${model}. ${score}.`,
  where: "Where your key goes",
  kept: "Kept only in this tab's memory.",
  notSaved: "Not saved on this device: no cookies, no storage, not in the URL.",
  reload: "Reloading or closing the tab forgets it.",
  sentTo: (host: string) => `Sent only to ${host} through the local Bill2Parcel API, for drafting rules.`,
  nothingSent: "Nothing is sent: with None no model is called.",
  neverWritten: "Never written to logs, runs, recordings or exports.",
} as const;

/** The live sidebar AI pill (Session V28b, WP1); figma mode draws COPY.aiName and COPY.aiKey. */
export const PILL = {
  name: (label: string) => `AI: ${label.replace(/ \(default\)$/, "")}`,
  serverDefault: "AI: server default",
  serverDefaultShort: "server default",
  off: "AI: off",
  offSub: "drafting by hand",
  noKey: "no key in this tab",
  readers: (n: number) => `AI: ${n} ${n === 1 ? "reader" : "readers"}`,
  keysHeld: "keys held in this tab",
} as const;

/** W7 Parcel lookup (Session V28b, WP3): the live strings; figma mode draws the frame's own texts. */
/** V28b: the source-status labels the parcel card shows, from vocab.ts (D-3.12: never typed elsewhere). */
const PROXY_LABEL = vocabLabel("source_status", "proxy");
const NOT_FOUND = vocabLabel("source_status", "not_found");

export const PARCEL = {
  searchLabel: "Search parcels by parcel ID or site address",
  searchHint: "parcel ID or address",
  hits: "Parcels found",
  noHits: "No parcel of this run matches.",
  noRun: "No run yet: start a run on Check and run, then look up its parcels.",
  pick: "Search a parcel ID or a site address, then open a result.",
  sketch: (id: string) => `Parcel ${id} and its neighbours, outlined from the county parcel polygons`,
  basemap: "Basemap",
  basemapName: { streets: "Streets", aerial: "Aerial" },
  title: (id: string) => `Parcel ${id}`,
  close: "Close the parcel",
  a17: "This is the chance for a lot with these characteristics, not a prediction that this lot will be built.",
  noCard: "This run is not a 2.x run, so it has no parcel card.",
  cardRefused: (why: string) => `The parcel card is not shown: ${why}`,
  county: "County",
  zoning: "Zoning today",
  zoningText: (cls: string | null, code: string | null, source: string | null) =>
    [cls ?? NOT_FOUND, code ? `(${code})` : null].filter(Boolean).join(" ") + (source ? `, ${source}` : ""),
  lot: "Lot",
  lotText: (acres: number | null, use: string | null) => [acres === null ? `size ${NOT_FOUND}` : `${acres.toFixed(2)} acres`, use ? `DOR use code ${use}` : null].filter(Boolean).join(" · "),
  inScope: (bill: string) => `In scope of ${bill}`,
  yes: "Yes",
  no: "No",
  notFound: NOT_FOUND,
  bestOver: "Best option: today vs the bill",
  today: "Today",
  under: (bill: string) => `Under ${bill}`,
  nothing: "Nothing worth building",
  gBelow: "g below zero in every future",
  option: (name: string, units: number) => `${name.charAt(0).toUpperCase()}${name.slice(1)}, ${units.toFixed(units % 1 ? 1 : 0)} units`,
  gPositive: (n: number) => `g positive in ${n} of 10 futures`,
  chance: (m: string, lo: string, hi: string) => `yearly chance ${m} (80% interval ${lo} to ${hi})`,
  homes5: (m: string, lo: string, hi: string) => `five-year homes ${m} (80% interval ${lo} to ${hi})`,
  why: "What changed here and why",
  noChange: "The bill changes no field of this lot.",
  todayVal: (v: string) => `Today ${v}`,
  billVal: (v: string) => `→ bill ${v}`,
  rule: (id: string, clause: string) => `${id} · ${clause} · quote`,
  noQuote: "no evidence quote recorded",
  priced: "Priced options under the bill (USD)",
  option0: "Option",
  value: "Value",
  costs: "Costs",
  margin: "Margin",
  proxy: PROXY_LABEL,
  usd: (x: number | null) => (x === null ? NOT_FOUND : x.toLocaleString("en-US", { maximumFractionDigits: 0 })),
  workbenchOnly: "Workbench only. Not shown on the public site until counsel confirms parcel data can be republished.",
  summary: "Model-written summary",
  writeSummary: "Write a summary with AI",
  aiOff: "AI is off (None is chosen on Settings).",
  noSummary: "No summary came back.",
  modelWritten: (by: string | null) => `Model-written${by ? ` by ${by}` : ""}; every number is the engine's, checked before it is shown.`,
} as const;

/** W7 copy the frame draws in figma mode only (Session V28b, WP3): its labels and its sample change rows; the live page writes the
 *  run's own fields (PARCEL). */
export const PARCEL_FIGMA = {
  a17: PARCEL.a17,
  county: "County",
  zoning: "Zoning today",
  lot: "Lot",
  scopeYes: "Yes: commercial zoning",
  over: "Best option: today vs the bill",
  today: "Today",
  nothing: "Nothing worth building",
  gBelow: "g below zero",
  why: "What changed here and why",
  c1: "Max density",
  c2: "Parking per unit",
  relaxing: "relaxing",
  t1: "Today A du/acre",
  t2: "Today A",
  cite: "code § cite",
  proxy: PROXY_LABEL,
  b1: "→ bill B du/acre",
} as const;

/** The login page (V23, ARCH-24 (b), TL12): the API's password login. No Figma frame; built from F1 components and tokens. */
export const LOGIN_COPY = {
  title: "Log in to the workbench",
  intro: "This workbench is behind a password login. The session cookie the server sets is the only thing kept; this page stores nothing.",
  user: "User name",
  password: "Password",
  submit: "Log in",
  busy: "Logging in",
  wrong: "The user name or password is wrong.",
  goLogin: "Log in",
  logoutHead: "Done for now?",
  logout: "Log out",
  loggedOut: "You are logged out.",
  loginOff: "This server has no login: the workbench is open on this machine only (loopback).",
} as const;

/** V28b WP2a (frame W4, lead Q5 and W4-1 to W4-4, 2026-11-22): the Layers-only Data page. The Source column is the layer's source_url
 *  host (never an invented publisher), the Status column the registry's own status word, and the switches show state only: variant runs
 *  exist (V25b: b2p run variant, POST /runs/{id}/variants) but W4 has no UI button for them (lead 2026-11-22). */
export const DATA = {
  title: "Data and methods",
  lede: "Turning a layer off or swapping it creates a new run. The published run is never changed.",
  tabs: "Data and methods views",
  layers: "Layers",
  methods: "Methods",
  caption: "Data layers: source, version, the steps that use each and its status",
  switchCol: "In use",
  layer: "Layer",
  source: "Source",
  version: "Version",
  usedBy: "Used by",
  status: "Status",
  inUse: "In use",
  notInUse: "Not in use",
  noSource: "no source recorded",
  notFetched: "not fetched",
  fetched: (date: string) => `fetched ${date}`,
  limits: (n: number) => `Known limits (${n})`,
  variantLater:
    "Turning a layer off or swapping it makes a data-sensitivity variant run. Variant runs are started from the command line (b2p run variant) or the API (POST …/runs/{run}/variants); this page lists the layers only.",
  methodsLater:
    "This page lists the data layers only. A method variant run is started from the command line (b2p run variant) or the API (POST …/runs/{run}/variants).",
  licence: "Licence check",
  licenceText: "A new layer needs a free licence and a direct download. Layers that fail stay fetch-only and are never shipped.",
  none: "No data layers are registered yet.",
  // BUG-27 and BUG-28 (live test 2026-11-30): live-mode wording only; figma mode keeps the frame's own texts above.
  ledeLive: "This page lists the data layers and the methods the model uses. It changes nothing and has no switches. The published run is never changed.",
  sourceDate: "Source date",
  fetchedOn: "Fetched on",
  notRecorded: "not recorded",
  notUsed: "Not used by a run step (backtest or support layer)",
  legendTitle: "How to read the status and In use columns",
  statusWords: [
    ["connected", "registered, and its data is wired in"],
    ["partial", "only part of the data or area is covered"],
    ["stale", "data held but older than its refresh cadence"],
    ["proposed", "listed as a candidate, not fetched yet"],
    ["missing", "expected data is not there"],
    ["invalid", "failed a check; the problem is shown under the word"],
  ],
  inUseMeans: "status is connected, partial or stale and the data is held on this machine. A layer can be connected and still hold no data: it then is not in use.",
  termsTitle: "Key of terms",
  terms: [
    ["RLV", "residual land value: what the finished building is worth minus what it costs to build, which is what is left to pay for the land."],
    ["g", "the margin of a building option: RLV divided by what the lot costs, minus 1."],
    ["alpha", "the base yearly chance that a lot gets a permit, one per county and building class, fitted to Census Building Permits Survey counts."],
    ["beta", "how much that chance rises with the margin g."],
    ["hazard", "the chance per year that a lot gets a permit."],
    ["shock", "one random number per county in each simulated future that moves every lot's chance up or down together."],
    ["logistic", "an S-shaped function that turns a score into a chance between 0 and 1."],
    ["softmax", "turns the margins of the options into shares that add to 1: a larger margin gets a larger share. A smooth version of picking the best."],
    ["BEBR", "Bureau of Economic and Business Research, University of Florida, which publishes the county population estimates."],
  ],
  sensitivityNote: "The beta sweep and how often the demand ceiling binds are per run: see a run's Results page (Sensitivity tab for the beta sweep; the baseline line for how often the demand ceiling binds).",
  testsCount: (n: number) => `${n} automated test${n === 1 ? "" : "s"}`,
  ceilingEstimate: "The demand ceiling is a team estimate made for this tool. It is not a BEBR figure: BEBR p.6 gives only the identity population = homes x people per home + group quarters. Group quarters, vacancy, seasonal homes and demolition are ignored. When the cap binds in both the bill run and the today run, the bill effect is 0 by construction.",
  teamEstimate: "team estimate",
  notVerified: "NOT VERIFIED",
  terner: "This citation has no link, so it could not be checked.",
  logitNote: "Standard multinomial logit with an outside option: Train (2009) Discrete Choice Methods with Simulation, eq. 3.6 p.36. Caution (IIA): near-duplicate options inflate the chance.",
  estimateStamp: "estimate",
} as const;

/** W4 copy the frame draws in figma mode only (Session V28b, WP2a): its sample layer rows [layer, source, version, used by, stamp], the
 *  Add a layer button and the pending variant card's literals. A null cell is a design-fixture data value (a version, a source, the
 *  variant sentence): figma mode reads it from the fixture in node order, so no fixture value ships in the production bundle. The live
 *  page writes the API's own layers (DATA). */
const NOT_COMPUTED = vocabLabel("source_status", "not_computed");
export const DATA_FIGMA = {
  add: "Add a layer",
  rows: [
    ["Parcels", "Florida Geographic Information Office", "2026", "All stages", "found"],
    ["Parcel attributes", "Dept. of Revenue NAL", null, "All stages", "found"],
    ["Today's zoning", null, null, "Feasibility", PROXY_LABEL],
    ["Impact fees", "County and city schedules", "2025", "Costs", "found"],
    ["Rents", null, null, "Value", "found"],
    ["Construction cost", "Census BPS value per unit", "2025", "Costs", "estimate"],
    ["Flood zones", "FEMA NFHL", null, "Eligibility", "found"],
    ["Transit stops", "National Transit Map + GTFS", null, "Parking rule", "found"],
    ["Property insurance", "Citizens / OIR territories", "not fetched", "Costs", NOT_COMPUTED],
  ] as ReadonlyArray<readonly [string, string | null, string | null, string, string]>,
  notComputed: NOT_COMPUTED,
  variantOver: "Pending variant",
  variantTitle: "Property insurance turned off",
  variantButton: "Create variant run",
} as const;
