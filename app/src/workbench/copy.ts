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
  // WP2 (TEAM NOTE copy): W3, W3c, W3d, W3e and M8 strings no frame draws, or live variants of frame text that would be untrue live.
  reviewerName: "Reviewer name",
  needReviewer: "Enter your name as reviewer to decide rules.",
  decidedOf: (d: number, t: number) => `${d} of ${t} decided`,
  ruleQueue: "Rule queue",
  decisions: "Decisions",
  edited: "Edited",
  rejected: "Rejected",
  totalEdited: "edited",
  reviewerLine: (name: string) => `Reviewer: ${name}. Each rule was decided one at a time; no bulk approval exists.`,
  committed: (v: string) => `Committed rules v${v}.`,
  rejectSaved: "Your reason is saved with the rule.",
  otherNote: "Note for Other",
  value: "Value",
  unit: "Unit",
  lookupTable: "Lookup table",
  editNotSent: "This note is not sent: the API keeps no edit reason yet.",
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
  // Session V27 (F6): the W6-rerunning frame's line (the live page prints D-3.2's words with the full run_hash, NEW_COPY.leverBusy).
  rerunning: "Re-running; values shown are from the previous settings (run 7e3b…c41a).",
} as const;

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
