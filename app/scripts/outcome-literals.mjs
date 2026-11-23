// The D-3.9 outcome-literal rules (worklist row 14): what counts as an outcome number typed into the app, which files are scanned, and
// the narrow allowlist. app/src/outcome-literals.test.ts runs it on the tracked source and the production dist. Session V31 made it.
// An outcome literal is a signed count ("+31,000", "-1,200"), a count of homes, units or lots ("5,900 homes"), a thousands range
// ("14k-58k") or a percentage stated as a probability or chance ("68% probability"). Plain years, draw counts, statute numbers and
// method wording ("8 of 10 simulated futures") are not outcomes. Run data JSON is never scanned: it holds the real numbers by design.
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import ts from "typescript";

const PATTERNS = [
  { kind: "signed count", re: /(?<![\w.$])[+\-\u2212]\d{1,3}(?:,\d{3})+(?![\d,])/g },
  { kind: "count of homes", re: /(?<![\w.$])\d{1,3}(?:,\d{3})+\s+(?:extra\s+|more\s+|new\s+)?(?:homes|units|lots|dwellings)\b/gi },
  { kind: "thousands range", re: /(?<![\w.$])\d{1,4}k\s*[\u2013\u2014-]\s*\d{1,4}k\b/gi },
  { kind: "probability", re: /(?<![\w.$])\d{1,3}(?:\.\d+)?%\s+(?:probability|chance)\b/gi },
];

/** Exempt strings: each is exact, names the one file that holds it, and says why. Keep this list short. */
export const ALLOW = [
  { text: "-999,999,999", file: "app/src/api/vocab.ts", reason: "the under_cap gloss states the smallest count the app prints (a display limit generated from engine/b2p/vocab.yaml), not an outcome" },
];

/** The outcome literals in `text` (minus allowlisted ones for `file`), as { kind, text, file }. */
export function findOutcomeLiterals(text, file, { allow = true } = {}) {
  const hits = [];
  for (const { kind, re } of PATTERNS) for (const m of text.matchAll(re)) hits.push({ kind, text: m[0], file: file ?? "" });
  // In the built dist a string has no source file, so an allowlisted text is exempt there too (the entry was checked in its file).
  return allow ? hits.filter((h) => !ALLOW.some((a) => a.text === h.text && (!file || file === "dist" || file === a.file))) : hits;
}

/** The user-facing text of a .ts/.tsx source: its string literals, template chunks and JSX text (comments and code are not read). */
export function sourceText(path) {
  const src = ts.createSourceFile(path, readFileSync(path, "utf8"), ts.ScriptTarget.Latest, true, path.endsWith(".tsx") ? ts.ScriptKind.TSX : ts.ScriptKind.TS);
  const out = [];
  const visit = (n) => {
    if (ts.isStringLiteralLike(n) || ts.isTemplateHead(n) || ts.isTemplateMiddle(n) || ts.isTemplateTail(n) || ts.isJsxText(n)) out.push(n.text);
    ts.forEachChild(n, visit);
  };
  visit(src);
  return out.join("\n");
}

function walk(dir) {
  return readdirSync(dir).flatMap((n) => {
    if (n === "node_modules" || n === "dist" || n.startsWith(".")) return [];
    const p = join(dir, n);
    return statSync(p).isDirectory() ? walk(p) : [p];
  });
}

/** The tracked user-facing files: app/src non-test .ts/.tsx (content/ included) and app/index.html. Never a .json file. */
export function scanFiles(app) {
  return [...walk(join(app, "src")).filter((f) => /\.(ts|tsx)$/.test(f) && !/\.test\.(ts|tsx)$/.test(f) && !f.endsWith(".d.ts")), join(app, "index.html")];
}
