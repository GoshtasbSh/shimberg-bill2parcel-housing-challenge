// Session F4. Layout from the D4/M6 node boxes. Design values use the F1 later-field reader.
import type { RankFixtureRow } from "../../charts/RankAcrossBeta";
import type { Later } from "../home/later";

const ON = import.meta.env.MODE === "figma";
const DESK = "Body[0]/Frame[1]/Ranked dot-whisker[0]";

// x and width of the interval, x of the dot centre, and x and width of the label pill, relative to the plot.
const DESKTOP = !ON ? [] : [
  [116, 320, 256, 213, 86],
  [112, 264, 226, 183, 86],
  [78, 278, 204, 164, 80],
  [66, 210, 160, 121, 78],
  [40, 148, 98, 102, 77],
  [28, 106, 68, 18, 80],
];
// M6 interval x and width and dot centre relative to the 326 px track, measured from nodes/light/m6.json.
const PHONE = !ON ? [] : [
  [74.09, 237.09, 177.82],
  [71.13, 195.6, 155.59],
  [45.94, 205.97, 139.29],
  [37.05, 155.59, 106.69],
  [17.78, 109.65, 60.75],
  [8.89, 78.54, 38.53],
];

const desktopLabels = ["TOD near major transit", "ADU by right", null, null, "No parking minimums", "Missing middle"] as const;
const phoneLabels = ["TOD near transit", "ADU by right", null, null, "No parking minimums", "Missing middle"] as const;
const drivers = ["Transit buffer distance", "Lot rules, ADU size", "Parking cut near transit", "Fee per unit", "Rent premium", "Minimum lot size"] as const;

export function rankFixture(slug: "d4" | "m6", nodes: readonly Later[]): RankFixtureRow[] {
  const phone = slug === "m6";
  const find = (parent: string, predicate: (n: Later) => boolean): Later | undefined =>
    nodes.find((n) => n.key.slice(0, n.key.lastIndexOf("/")) === parent && predicate(n));
  return (phone ? PHONE : DESKTOP).flatMap(([intervalX, intervalWidth, dotX, pillX, pillWidth], i) => {
    const row = `${slug}/${phone ? "Scroll[0]" : DESK}/Frame[${phone ? i : i + 1}]`;
    const labelPath = `${row}/Frame[0]`;
    const trackPath = `${row}/Frame[1]`;
    const value = find(phone ? labelPath : trackPath, (n) => n.key.split("/").at(-1)?.startsWith("about ") ?? false);
    const numericLabel = find(labelPath, (n) => !/^(about |Benchmark )/.test(n.key.split("/").at(-1) ?? ""));
    const staticLabel = (phone ? phoneLabels : desktopLabels)[i];
    const label = staticLabel ? { key: `${labelPath}/${staticLabel}[0]`, value: staticLabel } : numericLabel;
    if (!value || !label) return [];
    const benchmark = find(labelPath, (n) => (n.key.split("/").at(-1) ?? "").startsWith("Benchmark "));
    const probability = find(row, (n) => / in /.test(n.key.split("/").at(-1) ?? ""));
    return [{
      key: row, label, value, trackPath, intervalX, intervalWidth, dotX, pillX, pillWidth,
      benchmark: benchmark ?? (i === 2 ? { key: `${labelPath}/The bill[0]`, value: "The bill" } : undefined),
      // The F1 extractor treats "8 in 10" as frame copy (hasDataDigit).
      probability: probability ?? (!phone && i === 3 ? { key: `${row}/8 in 10[0]`, value: "8 in 10" } : undefined),
      driver: { key: `${row}/${drivers[i]}[0]`, value: drivers[i] },
      bill: i === 2,
    }];
  });
}

export const DESK_RANK = DESK;

// Visible specimen bar widths in px from nodes/light/d4.json. These are not outcome values.
export const TORNADO_SPECIMEN = !ON ? [] : [
  { label: "Builder response (beta)", leftWidth: 90, rightWidth: 72 },
  { label: "Construction cost scale", leftWidth: 54, rightWidth: 42 },
  { label: "Rents (ACS)", leftWidth: 36, rightWidth: 33 },
  { label: "Land value", leftWidth: 27, rightWidth: 24 },
  { label: "Impact fees", leftWidth: 18, rightWidth: 15 },
];
