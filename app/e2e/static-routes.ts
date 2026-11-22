// The public static route list for tests that run outside the app bundle (Playwright): it reads every `path: "..."` string literal of
// app/src/routes/public/static.tsx with the TypeScript parser, plus "/", and fills route params with synthetic values. Session F2 made
// it (WP3); app/src/data/routes-variants.test.tsx proves the list equals the live staticRoutes registry, so paths must stay literals.
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import ts from "typescript";

// Playwright runs this as ESM (import.meta.url is a file URL); Vitest under jsdom gives __dirname instead.
const HERE = typeof __dirname === "string" ? __dirname : dirname(fileURLToPath(import.meta.url));
export const APP_DIR = join(HERE, "..");
const FILE = join(APP_DIR, "src", "routes", "public", "static.tsx");

/** "/" first, then each static route path in file order, without duplicates. */
export function staticPaths(file = FILE): string[] {
  const src = ts.createSourceFile(file, readFileSync(file, "utf8"), ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX);
  const out: string[] = ["/"];
  const visit = (n: ts.Node): void => {
    if (ts.isPropertyAssignment(n) && n.name.getText(src) === "path" && ts.isStringLiteralLike(n.initializer) && !out.includes(n.initializer.text)) out.push(n.initializer.text);
    ts.forEachChild(n, visit);
  };
  visit(src);
  return out;
}

/** Synthetic route params (never a real bill or run): :bill, :run, :id and any other :param, plus ?run_hash=. */
export const PARAMS: Record<string, string> = { bill: "hb9999", run: "9999", id: "synthetic" };

export function fillPath(path: string, run_hash: string): string {
  const filled = path.replace(/:(\w+)\??/g, (_, k: string) => PARAMS[k] ?? "synthetic").replace(/\/\*$/, "");
  return `${filled}${filled.includes("?") ? "&" : "?"}run_hash=${run_hash}`;
}
