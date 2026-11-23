// The D6 frame values that no run unit carries yet: the five equation cards, the backtest chart (bar and line positions in px inside
// the 720 x 220 chart) and its legend, the Data used rows and the methods registry rows, as the frame draws them. Session F2 made it
// (WP2; review round 1, B2 moved every frame value here). Design-review values, never data: the page reads them only in the Vite mode
// figma, so every other build drops them; outside it these sections render from a real source only (V17, V26, V28, V34).
const FIGMA = import.meta.env.MODE === "figma";

export type FrameBar = { x: number; y: number; h: number; lineY: number; inside: boolean };

export const FRAME_HOW = FIGMA
  ? {
      /** The equation cards; the formula of cards 1 and 3 and the sentence of card 4 are design-fixture values (undefined here). */
      equations: [
        { title: "Value of each building option", formula: undefined, body: "Rent or sale value of each option on a parcel, from ACS rents and county sales." },
        { title: "Is it worth building?", formula: "g = V − land − hard − soft − fees − parking", body: "g = value minus land and all costs, including fees and parking, per option." },
        { title: "Chance of a permit each year", formula: undefined, body: "A hazard turns g into a yearly chance, fitted so today matches Census permits." },
        { title: "Homes over five years", formula: "Homes = Σ years Σ parcels p × units", body: undefined },
        { title: "The bill's effect", formula: "Effect = Homes(bill) − Homes(today)", body: "Bill minus today, on the same futures, so the difference is not noise." },
      ] as Array<{ title: string; formula?: string; body?: string }>,
      /** Per origin year (frame order): the bar (x, top y, height) and the 48 x 3 Census line (top y, inside or outside the range). */
      bars: [
        { x: 70, y: 40, h: 100, lineY: 90, inside: true },
        { x: 180, y: 53, h: 133, lineY: 37, inside: false },
        { x: 290, y: 66, h: 120, lineY: 133, inside: true },
        { x: 400, y: 49, h: 131, lineY: 33, inside: false },
        { x: 510, y: 62, h: 124, lineY: 46, inside: false },
        { x: 620, y: 45, h: 125, lineY: 107.5, inside: true },
      ] as FrameBar[],
      /** Grid lines (top y; x 50, 640 wide) and the axis label tops, in frame order. */
      grid: [168, 108, 48],
      axis: [40, 100, 160],
      axisTitle: "permits per year",
      level: "Statewide level",
      legend: ["Bar: predicted range (8 in 10)", "Line: Census permits, inside range", "Line: Census permits, outside range"],
      dataUsed: [
        { label: "Parcels", source: "Florida Geographic Information Office" },
        { label: "Parcel attributes", source: "Florida Dept. of Revenue NAL" },
        { label: "Permits", source: "Census Building Permits Survey" },
        { label: "Rents", source: undefined },
        { label: "Flood zones", source: "FEMA National Flood Hazard Layer" },
        { label: "Transit", source: "National Transit Map and GTFS" },
      ] as Array<{ label: string; source?: string }>,
      registry: {
        head: ["Slot", "Method", "Version", "Status", "Default", "Backtested", "Citation"],
        rows: [
          ["option_rule", "max_g", "<v>", "design choice, no published source", "yes", "no", "(none)"],
          ["option_rule", "mnl", "<v>", "sourced", "no", "no", "citation ↗"],
          ["demand_ceiling", "bebr_identity", "<v>", "sourced", "yes", "yes", "citation ↗"],
          ["demand_ceiling", "none", "<v>", "design choice, no published source", "no", "no", "(none)"],
          ["beta_source", "studies", "<v>", "sourced", "yes", "no", "citation ↗"],
        ],
        // The D6 node keeps its frame name as the Figma key; the text says what the registry does (V20 audit 2026-11-23). Build note
        // BN-registry, masks.json.
        noteKey: "Methods are swappable through a tested, cited registry; alternatives run as labelled sensitivities. No retired formula can be registered.",
        note: "Methods are swappable through a tested, cited registry; alternatives run as labelled sensitivities. Known retired formulas are refused at registration (a text check backed by review and oracle tests).",
        adding: "Adding a method ↗",
      },
    }
  : null;
