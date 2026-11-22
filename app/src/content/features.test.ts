// Tests for the feature registry (app/src/content/features.ts) and its checks (app/scripts/features-check.mjs): each check kind on a
// planted checkout, every gated claim in the page copy names a registry id, the D7 commands that ship are real in this repository, and
// the CLI check agrees with `b2p --help`. Session F2 made them (WP2); the production-bundle proof is features-dist.test.ts.
import { execFileSync } from "node:child_process";
import { mkdirSync, mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { builtMap, cliPaths, cliWords, evaluate, makeRecipe } from "../../scripts/features-check.mjs";
import { FEATURES, notDone, type FeatureId } from "./features";
import { HOW } from "./how-it-works";
import { REPRO } from "./reproduce";

const REPO = join(__dirname, "..", "..", "..");
const COPY = [
  ...["home.ts", "how-it-works.ts", "reproduce.ts", "utah.ts"].map((f) => join(__dirname, f)),
  ...["HowItWorks.tsx", "Reproduce.tsx", "Utah.tsx"].map((f) => join(__dirname, "..", "pages", "public", f)),
].map((f) => readFileSync(f, "utf8"));

function planted(): string {
  const dir = mkdtempSync(join(tmpdir(), "b2p-features-"));
  mkdirSync(join(dir, "engine", "b2p"), { recursive: true });
  mkdirSync(join(dir, "app", "src", "routes", "public"), { recursive: true });
  writeFileSync(join(dir, "Makefile"), "setup:\n\tuv sync\nfetch fetch-sample:\n\tuv run x\nreproduce:\n\tuv run b2p reproduce $(RUN)\ncalibrate:\n\t@echo \"pass RUN=$(RUN)\" >&2\n\tuv run b2p calibrate\nB2P_DATA ?= x\n");
  writeFileSync(
    join(dir, "engine", "b2p", "cli.py"),
    [
      "def _run(sub):",
      '    run = sub.add_parser("run")',
      "    run_sub = run.add_subparsers()",
      '    run_sub.add_parser("simulate")',
      "def main():",
      "    parser = argparse.ArgumentParser()",
      "    sub = parser.add_subparsers()",
      '    data = sub.add_parser("data")',
      "    data_sub = data.add_subparsers()",
      '    data_sub.add_parser("adopt")',
      '    data_sub.add_parser(\n        "build-store")',
      '    sub.add_parser("reproduce")  # sub.add_parser("build")',
      '    # sub.add_parser("variant")',
      "",
    ].join("\n"),
  );
  writeFileSync(join(dir, "engine", "b2p", "methods.py"), "# mnl is planned\nSLOTS = {}\n");
  writeFileSync(join(dir, "app", "src", "routes", "public", "static.tsx"), 'export const r = [{ path: "/how-it-works", element: null }];\n');
  writeFileSync(join(dir, "app", "src", "routes", "workbench.tsx"), "export const w = [];\n");
  return dir;
}

describe("feature checks", () => {
  it("file, file+contains, make, make+uses, cli and route checks pass and fail on a planted checkout", () => {
    const dir = planted();
    expect(evaluate({ file: "engine/b2p/methods.py" }, dir)).toBe(true);
    expect(evaluate({ file: "engine/b2p/hazard.py" }, dir)).toBe(false);
    expect(evaluate({ file: "engine/b2p/methods.py", contains: "SLOTS" }, dir)).toBe(true);
    expect(evaluate({ file: "engine/b2p/methods.py", contains: "mnl" }, dir)).toBe(false);
    expect(evaluate({ make: "setup" }, dir)).toBe(true);
    expect(evaluate({ make: "fetch-sample" }, dir)).toBe(true);
    expect(evaluate({ make: "docs" }, dir)).toBe(false);
    expect(evaluate({ make: "reproduce", uses: "RUN" }, dir)).toBe(true);
    expect(evaluate({ make: "setup", uses: "RUN" }, dir)).toBe(false);
    expect(evaluate({ cli: "reproduce" }, dir)).toBe(true);
    expect(evaluate({ cli: "run simulate" }, dir)).toBe(true);
    expect(evaluate({ cli: "run variant" }, dir)).toBe(false);
    // Review round 1 (B4): one parser level at a time, comments ignored.
    expect(evaluate({ cli: "build" }, dir)).toBe(false);
    expect(evaluate({ cli: "variant" }, dir)).toBe(false);
    expect(evaluate({ cli: "adopt simulate" }, dir)).toBe(false);
    expect(evaluate({ cli: "simulate" }, dir)).toBe(false);
    expect(evaluate({ cli: "data adopt" }, dir)).toBe(true);
    expect(evaluate({ cli: "data build-store" }, dir)).toBe(true);
    expect(evaluate({ make: "calibrate", uses: "RUN" }, dir)).toBe(false);
    expect(evaluate({ route: "/how-it-works" }, dir)).toBe(true);
    expect(evaluate({ route: "/fl/:bill/:run/reproduce" }, dir)).toBe(false);
  });
  it("makeRecipe reads a target's recipe and ignores variable assignments", () => {
    expect(makeRecipe("a:\n\techo a\nb: a\n\techo b\nX := 1\n", "b")).toBe("\techo b");
    expect(makeRecipe("X := 1\n", "X")).toBeNull();
  });
});

describe("feature registry", () => {
  const used = new Set(COPY.flatMap((src) => [...src.matchAll(/__B2P_FEATURE__\.(\w+)/g)].map((m) => m[1])));
  it("every gated claim in the page copy names a registry id, and every id gates something", () => {
    for (const id of used) expect(Object.keys(FEATURES), id).toContain(id);
    for (const id of Object.keys(FEATURES).filter((i) => i !== "repro_route")) expect([...used], id).toContain(id);
  });
  it("the step 3 sentence (the run hash must match) is gated on a reproduce that takes this run, not on b2p reproduce alone (B5)", () => {
    expect(COPY[2]).toMatch(/__B2P_FEATURE__\.repro_run \? \{ title: "Same answer"/);
  });
  it("every entry names its session and a check", () => {
    for (const [id, f] of Object.entries(FEATURES)) {
      expect(f.session, id).toMatch(/^(S\d\d|V\d\d[a-z]?|F\d)$/);
      expect(Object.keys(f.check).length, id).toBeGreaterThan(0);
    }
  });
  it("the build-time flags equal the checks on this checkout, and NOT DONE lists exactly the failing ids", () => {
    const built = builtMap(FEATURES, REPO);
    for (const id of Object.keys(FEATURES) as FeatureId[]) expect(__B2P_FEATURE__[id], id).toBe(built[id]);
    expect(notDone().map((f) => f.id).sort()).toEqual(Object.keys(built).filter((id) => !built[id]).sort());
  });
  // Session V34 (WP2): its own claims turn on once make docs and the guide exist; how_citations points at the real
  // CITATIONS rows in methods.py (lead decision "V34 prep answers" 1), and the shipped D6 copy names methods.py, never a citations.yaml.
  it("V34 turns on make docs, the adding guide, NOTICE and the citations claim, and nothing it did not build", () => {
    const built = builtMap(FEATURES, REPO);
    for (const id of ["how_make_docs", "how_adding_method", "repro_notice", "how_citations"] as FeatureId[]) expect(built[id], id).toBe(true);
    expect(FEATURES.how_citations.check).toEqual({ file: "engine/b2p/methods.py", contains: "CITATIONS" });
    expect(FEATURES.how_citations.session).toBe("V34");
    expect(`${HOW.forms} ${HOW.generated}`).not.toContain("citations.yaml");
    expect(HOW.forms).toContain("methods.py");
    for (const id of ["repro_run", "repro_download", "how_data_used", "ut_capacity"] as FeatureId[]) expect(FEATURES[id].session, id).not.toBe("V34");
  });
});

describe("D7 commands are real in this repository", () => {
  it("the clone URL is the team lead's (decision v3-F0b copy) and cd is its own command", () => {
    expect(REPRO.commands.clone).toBe("git clone https://github.com/GoshtasbSh/shimberg-bill2parcel-housing-challenge");
    expect(REPRO.commands.cd).toBe("cd shimberg-bill2parcel-housing-challenge");
  });
  it("every shipped make command names a Makefile target; make reproduce RUN= ships only once the target reads RUN", () => {
    const makefile = readFileSync(join(REPO, "Makefile"), "utf8");
    expect(REPRO.commands.setup).toBe("make setup");
    expect(makeRecipe(makefile, "setup")).not.toBeNull();
    const takesRun = evaluate({ make: "reproduce", uses: "RUN" }, REPO);
    expect(REPRO.commands.run === null).toBe(!takesRun);
    expect(REPRO.output === null).toBe(!takesRun);
  });
  it("the CLI check agrees with `b2p --help` (skips when uv cannot run the CLI here)", (ctx) => {
    let help = "";
    try {
      help = execFileSync("uv", ["run", "--no-sync", "b2p", "--help"], { cwd: REPO, encoding: "utf8", stdio: ["ignore", "pipe", "ignore"], timeout: 60_000 });
    } catch {
      ctx.skip();
    }
    const listed = /\{([\w,-]+)\}/.exec(help)?.[1].split(",") ?? [];
    expect(listed.length).toBeGreaterThan(0);
    const words = cliWords(REPO);
    for (const w of listed) expect(words.has(w), w).toBe(true);
    expect([...cliWords(REPO)].sort()).toEqual([...listed].sort());
    // A real path and invalid ones on the real CLI.
    expect(cliPaths(REPO).has("run simulate")).toBe(true);
    expect(evaluate({ cli: "build" }, REPO)).toBe(false);
    expect(evaluate({ cli: "adopt simulate" }, REPO)).toBe(false);
  }, 90_000);
});
