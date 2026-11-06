// Types for fixture-grep.mjs, so the TypeScript tests can import the shared dist-grep rules.
// Session F1 made it (WP3).
export function grepEligible(value: string): boolean;
export function leakPattern(value: string): RegExp;
export function findLeaks(text: string, values: Iterable<string>): string[];
