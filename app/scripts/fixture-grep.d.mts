// Types for fixture-grep.mjs, so the TypeScript tests can import the shared dist-grep rules.
// Session F1 made it (WP3); the F1 resume run added the D3 county loader and the layout-value strip.
export function grepEligible(value: string, counties?: Set<string>): boolean;
export function leakPattern(value: string): RegExp;
export function findLeaks(text: string, values: Iterable<string>, counties?: Set<string>): string[];
export const MAP_DATA: string;
export function loadCountyNames(file?: string): Set<string>;
export function stripLayoutValues(text: string, kind: "css" | "js"): string;
