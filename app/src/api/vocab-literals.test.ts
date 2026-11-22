// The D-3.12 literal gate: no vocabulary status, stamp or tier label is typed in app/src outside the generated vocab.ts, user copy never
// says bare "draws", and app code takes the Figure type only from the generated figure.ts. Session V09 made it; every count must be 0.
// Rules (fixed here so the gate is reproducible): every string literal, template chunk and JSX text of each .ts/.tsx file is read with
// the TypeScript parser (comments are never read). A label of two or more words fails when it appears inside a text, ignoring case,
// except an all-capitals label (NOT FOUND), which matches its exact case. A one-word label fails when a text equals it: exactly for a
// label with a capital letter (PROXY, Excluded); a lower-case one-word label (found, estimate, partial) also names code keys, so it
// fails only as JSX text, ignoring case. Test files (*.test.*) assert rendered text and are not read; generated files are skipped.
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join, relative } from "node:path";
import ts from "typescript";
import { describe, expect, it } from "vitest";
import type { CountyFigure, StateFigure } from "./figure";
import { VOCAB, vocabGloss, vocabLabel } from "./vocab";

const SRC = join(__dirname, "..");
const GENERATED = new Set(["api/vocab.ts", "api/emptyValue.ts", "api/figure.ts", "api/types.ts"]);

function sourceFiles(dir: string, out: string[] = []): string[] {
  for (const name of readdirSync(dir)) {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) sourceFiles(path, out);
    else if (/\.(ts|tsx)$/.test(name) && !/\.test\.(ts|tsx)$/.test(name) && !name.endsWith(".d.ts")) out.push(path);
  }
  return out;
}

type Text = { file: string; line: number; text: string; jsx: boolean };

function texts(path: string): Text[] {
  const source = ts.createSourceFile(path, readFileSync(path, "utf8"), ts.ScriptTarget.Latest, true, path.endsWith(".tsx") ? ts.ScriptKind.TSX : ts.ScriptKind.TS);
  const file = relative(SRC, path);
  const out: Text[] = [];
  const visit = (node: ts.Node): void => {
    const jsx = ts.isJsxText(node);
    if (jsx || ts.isStringLiteral(node) || ts.isNoSubstitutionTemplateLiteral(node) || ts.isTemplateHead(node) || ts.isTemplateMiddle(node) || ts.isTemplateTail(node)) {
      const text = jsx ? node.getText() : (node as ts.LiteralLikeNode).text;
      if (text.trim()) out.push({ file, line: source.getLineAndCharacterOfPosition(node.getStart()).line + 1, text, jsx });
    }
    ts.forEachChild(node, visit);
  };
  visit(source);
  return out;
}

const LABELS = [...new Set(Object.values(VOCAB).flatMap((group) => Object.values(group).map((e) => e.label as string)))];

/** The labels a text breaks, under the rules in the file header. */
export function brokenLabels(t: { text: string; jsx: boolean }): string[] {
  const text = t.text.trim();
  return LABELS.filter((label) => {
    if (label.includes(" ")) return label === label.toUpperCase() ? text.includes(label) : text.toLowerCase().includes(label.toLowerCase());
    if (/[A-Z]/.test(label)) return text === label;
    return t.jsx && text.toLowerCase() === label.toLowerCase();
  });
}

const ALL = sourceFiles(SRC)
  .filter((p) => !GENERATED.has(relative(SRC, p)))
  .flatMap(texts);

describe("D-3.12 literal gate", () => {
  it("reads real files", () => {
    expect(ALL.length).toBeGreaterThan(100);
  });

  it("finds no vocabulary label typed outside vocab.ts", () => {
    const hits = ALL.flatMap((t) => brokenLabels(t).map((l) => `${t.file}:${t.line} [${l}] ${JSON.stringify(t.text.slice(0, 60))}`));
    expect(hits).toEqual([]);
  });

  it("finds no user-facing bare draws", () => {
    const hits = ALL.filter((t) => /\bdraws\b/i.test(t.text)).map((t) => `${t.file}:${t.line} ${JSON.stringify(t.text.slice(0, 60))}`);
    expect(hits).toEqual([]);
  });

  it("catches a planted label, a planted lower-case JSX status and a planted bare draws", () => {
    expect(brokenLabels({ text: "Tier 3 · state proxy", jsx: false })).toEqual([vocabLabel("coverage_tier", "tier_3")]);
    expect(brokenLabels({ text: "data is NOT FOUND here", jsx: false })).toEqual(["NOT FOUND"]);
    expect(brokenLabels({ text: "Estimate", jsx: true })).toEqual(["estimate"]);
    expect(brokenLabels({ text: "estimate", jsx: false })).toEqual([]);
    expect(brokenLabels({ text: "the file was not found", jsx: false })).toEqual([]);
    expect(/\bdraws\b/i.test("the 90th percentile of draws")).toBe(true);
  });

  it("takes the Figure type from figure.ts only", () => {
    const hits = sourceFiles(SRC)
      .filter((p) => !GENERATED.has(relative(SRC, p)))
      .filter((p) => /\["(Figure|StateFigure|CountyFigure|AnswersFile)"\]/.test(readFileSync(p, "utf8")))
      .map((p) => relative(SRC, p));
    expect(hits).toEqual([]);
  });
});

describe("vocab.ts and figure.ts", () => {
  it("glosses every label", () => {
    for (const group of Object.values(VOCAB)) for (const e of Object.values(group)) expect(e.gloss.length).toBeGreaterThan(0);
    expect(vocabGloss("terms", "confidence")).toMatch(/^the model's own rating, not measured accuracy/);
  });

  it("types a county and a state Figure with their gate keys (synthetic values)", () => {
    const common = {
      schema_version: "1.0.0",
      scenario: "synthetic",
      stamp_scope: "difference",
      side: null,
      median: 1,
      p10: 0,
      p90: 2,
      n_draws: 16,
      units_basis: "synthetic",
      band_basis: "parameter_uncertainty_only",
      stamp: "builder_response_not_backtested",
      source_status: "synthetic",
      cannot_say: ["synthetic"] as [string, ...string[]],
      run_hash: "a".repeat(64),
      methods_ref: "b".repeat(64),
    } as const;
    const county: CountyFigure = { ...common, level: "county", county_fips: "12001", backtest_pass: null, coverage_tier: "not_computed" };
    const state: StateFigure = { ...common, level: "state", pooled_gate_passed: false, coverage_tier: "not_computed", estimated_counties: ["12001"], excluded_counties: [] };
    expect(county.backtest_pass).toBeNull();
    expect(state.pooled_gate_passed).toBe(false);
    expect(vocabLabel("coverage_tier", county.coverage_tier)).toBe("not computed");
  });
});
