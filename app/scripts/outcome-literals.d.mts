// Types for outcome-literals.mjs, so the TypeScript test can import it (lead merge fix
// 2026-11-23; V31 row 14 added the script).
export interface OutcomeLiteral {
  kind: string;
  text: string;
  file?: string;
}
export const ALLOW: { text: string; file: string; reason: string }[];
export function findOutcomeLiterals(text: string, file?: string, opts?: { allow?: boolean }): OutcomeLiteral[];
export function sourceText(path: string): string;
export function scanFiles(app: string): string[];
