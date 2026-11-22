// The D7/M12 frame values that no run unit carries yet: the method registry chips and citation links, the variant rows and the
// analysis rows, as the frames draw them. Session F2 made it (review round 1, B2). Design-review values, never data: the page reads them
// only in the Vite mode figma, so every other build drops them; outside it these rows render from a real source only (V17, V25b, V26).
import { vocabLabel } from "../../api/vocab";

const FIGMA = import.meta.env.MODE === "figma";
const PRE = vocabLabel("terms", "pre_registered_default");

export const FRAME_REPRO = FIGMA
  ? {
      chips: [
        { method: "max_g v<v>", status: "design choice, no published source", warn: true, flags: `${PRE} · ${vocabLabel("terms", "not_backtested")}` },
        { method: "bebr_identity v<v>", status: "sourced", warn: false, flags: `${PRE} · ${vocabLabel("terms", "backtest")}ed` },
        { method: "studies v<v>", status: "sourced", warn: false, flags: `${PRE} · ${vocabLabel("terms", "not_backtested")}` },
      ],
      slots: ["option_rule", "demand_ceiling", "beta_source"],
      citation: "citation ↗",
      variants: {
        title: "Variants run (n)",
        showAll: "Show all",
        kinds: ["data", "method"],
        rows: ["removed layer X: median Δ, A to B", "demand_ceiling: none instead of bebr_identity: median Δ, A to B"],
        note: "Every variant is listed; none is dropped.",
      },
      analyses: ["Tornado (one at a time) · citation · open figure", "Sobol (Saltelli first order, Jansen total order) · citation · open figure", "Backtest metrics · citation · open figure"],
    }
  : null;
