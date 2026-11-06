// figmaKey -> data-figma-key (RUNBOOK-v3 section 5.0 Keys): a page passes the key of the frame it is in, and a component tags its own
// Figma layers below that key (for example "<key>/Label[0]"). Session F1 made it (WP2). No component ever carries a Figma node id.
export type FigmaKeyed = { figmaKey?: string };

/** Spread onto an element: data-figma-key = key, or key + "/" + layer path; nothing when the page passed no key. */
export function fk(key: string | undefined, layer?: string): { "data-figma-key"?: string } {
  if (!key) return {};
  return { "data-figma-key": layer ? `${key}/${layer}` : key };
}
