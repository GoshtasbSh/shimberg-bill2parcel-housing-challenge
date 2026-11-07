// Specimen text for the gallery's Figma page-04 component sheet. In the Vite mode figma the specimens carry the page-04 text (light:
// the component defaults; dark: the page-06 instance each dark PNG was rendered from), so the component gate can compare pixels.
// Session F1 made it (WP2). Every other build folds the mode check and tree-shakes the Figma text away; it shows the SYNTHETIC set.
// Session V09 (D-3.12): the status, stamp and tier labels come from the one vocabulary (vocab.ts), never typed here.
import { vocabLabel } from "../api/vocab";

type Theme = "light" | "dark";
const STAMP_NOT_PASSED = vocabLabel("stamp", "backtest_not_passed");
const EXCLUDED = vocabLabel("coverage_tier", "excluded");
const sentence = (text: string): string => text.charAt(0).toUpperCase() + text.slice(1);
export type SpecimenText = {
  button: string;
  buttonDark: Record<"primary-l" | "primary-m" | "secondary-l" | "secondary-m" | "ghost-l" | "ghost-m", string>;
  stamp: string;
  stampDark: Record<"not-passed" | "passed" | "not-backtested" | "estimate" | "proxy" | "illustrative", string>;
  tiers: Record<"1" | "2" | "3" | "excluded", string>;
  seal: { overline: string; status: string; detail: string };
  clause: Record<Theme, { section: string; source: string; quote: string; review: string }>;
  trace: Array<{ label: string; value: string }>;
  futures: { bracket: string; zero: string; t: string };
};

const FIGMA: SpecimenText = {
  button: "Button",
  buttonDark: { "primary-l": "Read the Housing Impact Note", "primary-m": "Commit rules v1.3.0", "secondary-l": "Compare scenarios", "secondary-m": "Download county CSV", "ghost-l": "Save as draft", "ghost-m": "Open lookup table" },
  stamp: STAMP_NOT_PASSED,
  stampDark: { "not-passed": STAMP_NOT_PASSED, passed: vocabLabel("source_status", "found"), "not-backtested": vocabLabel("stamp", "builder_response_not_backtested"), estimate: "District numbers pending", proxy: vocabLabel("source_status", "proxy"), illustrative: "Illustrative numbers for design review" },
  tiers: { "1": vocabLabel("coverage_tier", "tier_1"), "2": vocabLabel("coverage_tier", "tier_2"), "3": vocabLabel("coverage_tier", "tier_3"), excluded: EXCLUDED },
  seal: { overline: "Bill2Parcel check · run 0418 · 29 Oct 2026", status: STAMP_NOT_PASSED, detail: "0 of 67 counties passed · pass rule written before we looked" },
  clause: {
    light: {
      section: "§ 166.04151(7)(a)",
      source: "HB 1389 (2026), sample text, lines 112 to 114",
      quote: "“A municipality must authorize multifamily and mixed-use residential as allowable uses in any area zoned for commercial, industrial, or mixed use if at least 40 percent of the residential units are affordable for a period of at least 30 years.”",
      review: "Verbatim quote found in bill text · approved by a person · Illustrative",
    },
    dark: {
      section: "§ 166.04151(7)(e)",
      source: "HB 1389, lines 125 to 126",
      quote: "“(e) A municipality must reduce parking requirements by at least 15 percent if the development is located within one-half mile of a major transit stop.”",
      review: "Verbatim quote found in bill text · approved by a person · Illustrative",
    },
  },
  trace: [
    { label: "Clause", value: "§ 166.04151(7)(a)" },
    { label: "Rule", value: "R-07 · multifamily allowed" },
    { label: "Engine", value: "Feasibility, then hazard" },
    { label: "Figure", value: sentence(vocabLabel("terms", "change_in_homes")) },
  ],
  futures: { bracket: "8 in 10 futures", zero: "0", t: "T" },
};

/** Clearly synthetic stand-ins (labelled synthetic) for every build that is not the figma pixel gate. */
const SYNTHETIC: SpecimenText = {
  button: "Button",
  buttonDark: { "primary-l": "Primary action", "primary-m": "Primary small", "secondary-l": "Secondary action", "secondary-m": "Secondary small", "ghost-l": "Ghost action", "ghost-m": "Ghost small" },
  stamp: "Synthetic stamp label",
  stampDark: { "not-passed": "Synthetic: not passed", passed: "Synthetic: passed", "not-backtested": `Synthetic: ${vocabLabel("terms", "not_backtested")}`, estimate: "Synthetic: estimate", proxy: "SYNTHETIC PROXY", illustrative: "Synthetic: illustrative" },
  tiers: { "1": "Tier 1 · synthetic", "2": "Tier 2 · synthetic", "3": "Tier 3 · synthetic", excluded: EXCLUDED },
  seal: { overline: "Synthetic check · run S-01", status: "Synthetic status line", detail: "Synthetic detail line, not a result" },
  clause: {
    light: { section: "§ 0.0(0)(a)", source: "Synthetic bill, synthetic lines", quote: "“Synthetic sample clause text for the component sheet; it quotes no bill.”", review: "Synthetic review line · not a real check" },
    dark: { section: "§ 0.0(0)(b)", source: "Synthetic bill, synthetic lines", quote: "“Synthetic sample clause text for the dark specimen.”", review: "Synthetic review line · not a real check" },
  },
  trace: [
    { label: "Clause", value: "Synthetic clause" },
    { label: "Rule", value: "Synthetic rule" },
    { label: "Engine", value: "Synthetic engine step" },
    { label: "Figure", value: "Synthetic figure" },
  ],
  futures: { bracket: "8 in 10 futures", zero: "0", t: "T" },
};

export const SPECIMEN: SpecimenText = import.meta.env.MODE === "figma" ? FIGMA : SYNTHETIC;
export const SPECIMEN_IS_SYNTHETIC = import.meta.env.MODE !== "figma";
