// laterField(key): a design-fixture value whose field V09 figure.v1.json lacks, from later-fields.json, in the Vite mode figma only.
// Session F1 made it (WP3); it is the only reader of that file (tested) and returns undefined in every other mode, so no build ships it.
type LaterEntry = { frame: string; key: string; node?: string; value: string; owner: string };

const files: Record<string, LaterEntry[]> =
  import.meta.env.MODE === "figma" ? import.meta.glob<LaterEntry[]>("./design-v2/later-fields.json", { eager: true, import: "default" }) : {};

/** The first value for the field key (in the given frame when one is named), or undefined. */
export function laterField(key: string, frame?: string): string | undefined {
  if (import.meta.env.MODE !== "figma") return undefined;
  const all = Object.values(files).flat();
  return all.find((e) => e.key === key && (frame === undefined || e.frame === frame))?.value;
}

/** The later fields of one frame as {key: data-figma-key, field, value}, for figma-mode pages that place a text by its node (V09). */
export function laterNodes(frame: string): Array<{ key: string; field: string; value: string }> {
  if (import.meta.env.MODE !== "figma") return [];
  return Object.values(files)
    .flat()
    .filter((e) => e.frame === frame && e.node !== undefined)
    .map((e) => ({ key: e.node as string, field: e.key, value: e.value }));
}
