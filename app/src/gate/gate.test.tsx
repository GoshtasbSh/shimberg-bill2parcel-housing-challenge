// The ARCH-17 refusal gate tests: planted answers files (schema_version 2.0.0, no coverage_tier, no pooled_gate_passed, a county with
// no backtest_pass key) render the refusal page and none of their numbers; the valid synthetic file renders its children.
// Session V09 made them (WP2); it also checks every committed FixtureSource file under app/src/fixtures/synthetic/.
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { parseAnswers, parseFigure } from "../api/validate";
import { formatCount } from "../kit/Panel";
import { AnswersGate, FigureGate } from "./FigureGate";
import { REFUSAL_TITLE, RefusalPage } from "./RefusalPage";

const FIX = join(__dirname, "fixtures");
const load = (name: string): unknown => JSON.parse(readFileSync(join(FIX, `${name}.synthetic.json`), "utf8"));
const HASH = "cafe".repeat(16);

type Fig = { median: number | null; p10: number | null; p90: number | null; n_draws: number; county_fips?: string };

/** Every number a Figure carries, as raw digits and as the app formats it ("4,817"). */
function figureNumbers(answers: unknown): string[] {
  const out = new Set<string>();
  for (const f of (answers as { figures: Fig[] }).figures)
    for (const n of [f.median, f.p10, f.p90, f.n_draws]) if (typeof n === "number") out.add(String(n)).add(formatCount(n));
  return [...out];
}

function Shown({ figures }: { figures: Fig[] }): React.JSX.Element {
  return (
    <ul>
      {figures.map((f, i) => (
        <li key={i}>{`${formatCount(f.median)} (${formatCount(f.p10)} to ${formatCount(f.p90)})`}</li>
      ))}
    </ul>
  );
}

describe("RefusalPage", () => {
  it("states the refusal as the page h1 with the run_hash and schema_version", () => {
    render(<RefusalPage run_hash={HASH} schema_version="2.0.0" />);
    expect(REFUSAL_TITLE).toBe("This run's data does not match this app version");
    expect(screen.getByRole("heading", { level: 1, name: REFUSAL_TITLE })).toBeInTheDocument();
    expect(screen.getByRole("main")).toHaveTextContent(HASH);
    expect(screen.getByRole("main")).toHaveTextContent("2.0.0");
    expect(screen.getByRole("alert")).toHaveTextContent(REFUSAL_TITLE);
  });
  it("says the run_hash and schema_version are unknown when the file has none", () => {
    render(<RefusalPage run_hash={null} schema_version={null} />);
    expect(screen.getByRole("main")).toHaveTextContent(/Run\s*unknown/);
    expect(screen.queryByText(/schema version/i)).toBeNull();
  });
});

describe("refusal gate (ARCH-17)", () => {
  const valid = load("answers.valid");
  const numbers = figureNumbers(valid);

  it("the valid synthetic answers file renders its children with the typed answers", () => {
    render(<AnswersGate data={valid}>{(a) => <Shown figures={a.figures} />}</AnswersGate>);
    expect(screen.queryByRole("heading", { name: REFUSAL_TITLE })).toBeNull();
    expect(screen.getByText("4,817 (3,091 to 6,263)")).toBeInTheDocument();
    expect(numbers.length).toBeGreaterThanOrEqual(8);
  });

  for (const name of ["answers.schema-2.0.0", "answers.no-coverage-tier", "answers.no-pooled-gate", "answers.no-backtest-pass"])
    it(`${name} renders the refusal page and no number of the file`, () => {
      const data = load(name);
      const { container } = render(<AnswersGate data={data}>{(a) => <Shown figures={a.figures} />}</AnswersGate>);
      expect(screen.getByRole("heading", { level: 1, name: REFUSAL_TITLE })).toBeInTheDocument();
      expect(container).toHaveTextContent(HASH);
      const text = container.textContent ?? "";
      expect(numbers.filter((n) => text.includes(n))).toEqual([]);
      expect(container.querySelectorAll("li")).toHaveLength(0);
    });

  it("FigureGate renders a valid county Figure and refuses one with no backtest_pass key", () => {
    const fig = load("county.valid") as Record<string, unknown>;
    const { unmount } = render(<FigureGate data={fig}>{(f) => <p>{formatCount(f.median)}</p>}</FigureGate>);
    expect(screen.getByText("1,729")).toBeInTheDocument();
    unmount();
    const bad = { ...fig };
    delete bad.backtest_pass;
    const { container } = render(<FigureGate data={bad}>{(f) => <p>{formatCount(f.median)}</p>}</FigureGate>);
    expect(screen.getByRole("heading", { level: 1, name: REFUSAL_TITLE })).toBeInTheDocument();
    expect(container.textContent).not.toMatch(/1,729|1729|806|2,954|2954/);
  });

  it("never calls the children for refused data (no partial render)", () => {
    let calls = 0;
    render(<AnswersGate data={load("answers.no-backtest-pass")}>{() => { calls += 1; return null; }}</AnswersGate>);
    expect(calls).toBe(0);
  });
});

describe("FixtureSource synthetic fixtures (app/src/fixtures/synthetic/*.json)", () => {
  // sample.json is F1's field-list fixture ({synthetic, fields: [{field, value}]}); it predates figure.v1.json and holds display strings,
  // not a Figure or an answers file, so the validator refuses it. Any new file there must be a valid Figure or answers file.
  const NOT_FIGURES: Record<string, string> = { "sample.json": "F1 field-list fixture (synthetic, fields[]): predates figure.v1.json, not a Figure" };
  const dir = join(__dirname, "..", "fixtures", "synthetic");
  const files = readdirSync(dir).filter((n) => n.endsWith(".json")).sort();

  it("lists every file", () => {
    expect(files.length).toBeGreaterThan(0);
  });
  for (const name of files)
    it(`${name} is a valid Figure or answers file, or is recorded as not one`, () => {
      const data = JSON.parse(readFileSync(join(dir, name), "utf8"));
      const ok = parseAnswers(data).ok || parseFigure(data).ok;
      expect({ name, ok }).toEqual({ name, ok: !(name in NOT_FIGURES) });
    });
});
