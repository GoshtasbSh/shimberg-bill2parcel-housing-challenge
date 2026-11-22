// The design fixture's later fields of a frame, placed by their node key, and the readable route aliases they name (Vite mode figma
// only; outside it the node list is empty and callers fall back to Figure values or leave the element out). Session F2 made it (WP1).
import type { RouteParams } from "./links";

export type Later = { key: string; field: string; value: string };

/** The later field placed at <parent>/<its text>[0] (figma mode only; [] elsewhere, so callers fall back or hide). */
export function laterAt(nodes: Later[], parent: string, field?: string): Later | undefined {
  return nodes.find((n) => n.key.slice(0, n.key.lastIndexOf("/")) === parent && (field === undefined || n.field === field));
}

/** Readable route aliases from the frame values (the pack's rule: "HB 1389" -> hb1389, "run 0418" -> 0418); figma mode only. */
export function figmaParams(nodes: Later[], run_hash: string): RouteParams {
  // The phone frame names no run, so both frames' values are read (the same values the pack placeholders use).
  const bill = nodes.map((n) => /\bHB (\d+)\b/.exec(n.value)?.[1]).find(Boolean);
  const run = nodes.map((n) => /\brun (\d{3,})\b/i.exec(n.value)?.[1]).find(Boolean);
  return { run_hash, bill: bill ? `hb${bill}` : undefined, run, id: "design" };
}

