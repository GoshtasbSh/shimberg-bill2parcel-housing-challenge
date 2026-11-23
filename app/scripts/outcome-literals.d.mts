// Types for outcome-literals.mjs (V31, D-3.9 outcome-literal gate), so src/outcome-literals.test.ts typechecks under pnpm typecheck.
// Session V27 added it while merging main (the gate shipped without its declaration file).
export type OutcomeHit = { kind: string; text: string; file: string };
export const ALLOW: ReadonlyArray<{
  text: string;
  file: string;
  reason: string;
}>;
export function findOutcomeLiterals(
  text: string,
  file?: string,
  opts?: { allow?: boolean },
): OutcomeHit[];
export function sourceText(path: string): string;
export function scanFiles(app: string): string[];
