// Design-review layout and placeholder copy of the D9 frame ("why this result") that no Figure and no later field carries: which
// count column each ledger cell sits in, the placeholder letters, the status chip kind of each drawn row, the DC-15 method check cards
// and the DC-10 local codes rows. Session F3 made it (WP3). Every list is empty outside the Vite mode figma (built behind the mode
// check here, so no production chunk carries it); the values of each row come from the design fixture (later fields), never from here.
import { vocabLabel } from "../../api/vocab";

const ON = import.meta.env.MODE === "figma";

export type StatusKind = "warn" | "stamp" | "good";
/** One drawn ledger row: its frame child index, the layer names of its five count cells in column order (a "0" layer is a later field;
 *  a letter is a placeholder for a measured count) and the status chip kind (good: the label is a later field). */
export type LedgerRowLayout = { row: number; counts: string[]; status: StatusKind };
/** One drawn local codes row (DC-10): the placeholder cells around the later fields (zoning class, bill clause link). */
export type LocalRowLayout = { row: number; jurisdiction: string; field: string; today: string; parcels: string };
/** One DC-15 method check card as drawn (example copy, placeholders only; numbers are V30's). */
export type CheckCard = { swap: string; sentence: string; gloss: string; limit: string };

const Z = ["0", "0", "0", "0", "0"];
const LEDGER: LedgerRowLayout[] = !ON ? [] : [
  { row: 2, counts: Z, status: "warn" },
  { row: 3, counts: Z, status: "warn" },
  { row: 4, counts: Z, status: "warn" },
  { row: 5, counts: ["a", "b", "0", "0", "c"], status: "stamp" },
  { row: 6, counts: ["a", "0", "b", "0", "0"], status: "good" },
  { row: 7, counts: ["a", "0", "b", "c", "0"], status: "good" },
  { row: 8, counts: ["a", "0", "b", "c", "0"], status: "good" },
  { row: 9, counts: ["a", "0", "b", "0", "0"], status: "good" },
];

const CITE = "A (code § cite)";
const LOCAL: LocalRowLayout[] = !ON ? [] : [
  { row: 2, jurisdiction: "City of Gainesville", field: "max density (du/ac)", today: CITE, parcels: "N" },
  { row: 3, jurisdiction: "City of Gainesville", field: "parking per unit", today: CITE, parcels: "fewer than k" },
  { row: 4, jurisdiction: "City of Gainesville", field: "height (stories)", today: CITE, parcels: "N" },
];

const SENTENCE = "Using the alternative instead of the default changes the bill's effect on homes by a median of Δ (8 in 10 futures between A and B).";
const LIMIT = "price feedback not modelled";
const CHECKS: CheckCard[] = !ON ? [] : [
  { swap: "demand_ceiling = none instead of bebr_identity", sentence: SENTENCE, gloss: "How much of the effect assumes projected household growth absorbs the homes.", limit: `design choice, no published source · ${LIMIT}` },
  { swap: "option_rule = mnl instead of max_g", sentence: SENTENCE, gloss: "Shown only if the alternative shipped.", limit: `cited: multinomial logit (citations.yaml) · ${LIMIT}` },
];

const TEXT = !ON
  ? { xOfN: "", ledgerFoot: "", methodsLine: "", localFoot: "" }
  : {
      xOfN: "x of N clauses modelled",
      ledgerFoot: "Sorted: needs a human check first, then not modelled, then modelled. Counts come from the generated ledger file. Placeholder letters stand for measured counts.",
      methodsLine: `${vocabLabel("terms", "pre_registered_default").replace(/^p/, "P")}s: option_rule max_g@<v>, demand_ceiling bebr_identity@<v>, beta_source studies@<v>`,
      localFoot: `All other jurisdictions: ${vocabLabel("badge", "zoning_today_not_found").split(" and ")[0]}.  Counts below k are shown as "fewer than k".`,
    };

/** Every D9 frame placeholder a figma-mode row may render (the walk test checks each placeholder cell against this list). */
const PLACEHOLDERS: string[] = !ON ? [] : [
  "a", "b", "c", TEXT.xOfN, TEXT.methodsLine,
  ...LOCAL.flatMap((r) => [r.jurisdiction, r.field, r.today, r.parcels]),
  ...CHECKS.flatMap((c) => [c.swap, c.sentence, c.gloss, c.limit]),
];

export const FRAME_WHY = { ledger: LEDGER, local: LOCAL, checks: CHECKS, text: TEXT, placeholders: PLACEHOLDERS } as const;
