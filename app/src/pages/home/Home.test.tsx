// Tests for the public home page "/" (D1 desktop, M1 phone) outside the Vite mode figma: the Figure-driven sentences, the
// build-condition ranges planted through a DataSource (final-approval.md:105), the no-frame states of the landing cards, and the
// section 5.0 Actions rule (no data-figma-key, no fixture value, no link to an unbuilt page). Session F2 made them (WP1).
import { act, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { StateFigure } from "../../api/figure";
import App from "../../App";
import { HOME } from "../../content/home";
import { REFUSAL_TITLE } from "../../gate/RefusalPage";
import { DataSourceProvider } from "../../data/context";
import { FixtureSource, SYNTHETIC_RUNS } from "../../data/fixtureSource";
import { createSource, type UnitLoader, type UnitRequest } from "../../data/source";
import runFile from "../../fixtures/synthetic/public/run.cafecafecafecafecafecafecafecafecafecafecafecafecafecafecafecafe.json";
import { about, benchmarkRows, headline, statewideSentence } from "./HomeBody";
import { BodyLoading } from "./Home";
import { isBuilt } from "./links";
import { rangeBox } from "./RangeBars";

const RUN = SYNTHETIC_RUNS.ok;
const base = runFile.answers.figures.find((f) => f.level === "state") as unknown as StateFigure;

/** A loader serving the synthetic run with the given state Figures (every one passes the V09 validator). */
function planted(state: Array<Partial<StateFigure>>): UnitLoader {
  const a = runFile.answers;
  return {
    async load(_h: string, req: UnitRequest) {
      if (req.unit === "run") return { found: true, data: runFile.run, fixture: true, superseded_by: null };
      return { found: true, data: { run_hash: RUN, schema_version: a.schema_version, methods_ref: a.methods_ref, figures: state.map((f) => ({ ...base, ...f })), places: runFile.places }, fixture: true, superseded_by: null };
    },
    laterField: () => undefined,
  };
}

function phone(on: boolean) {
  vi.stubGlobal("matchMedia", (q: string) => ({ matches: on && q.includes("max-width"), media: q, addEventListener: () => {}, removeEventListener: () => {} }));
}

function show(loader?: UnitLoader, path = "/") {
  return render(
    <DataSourceProvider source={loader ? createSource(loader) : FixtureSource()}>
      <MemoryRouter initialEntries={[path]}>
        <App />
      </MemoryRouter>
    </DataSourceProvider>,
  );
}

afterEach(() => vi.unstubAllGlobals());

describe("number formatting and sentences (the engine's numbers, formatted only)", () => {
  it("about() keeps two significant figures from 100 up, grouped", () => {
    expect(about(9412)).toBe("9,400");
    expect(about(3091)).toBe("3,100");
    expect(about(16_870)).toBe("17,000");
    expect(about(87)).toBe("87");
    expect(about(-1234)).toBe("-1,200");
  });
  it("statewideSentence uses median, p10 and p90 of the Figure", () => {
    expect(statewideSentence({ ...base, median: 4817, p10: 3091, p90: 6263 })).toBe("Changes homes permitted by a median of about 4,800; in 8 of 10 futures between 3,100 and 6,300.");
  });
  it("statewideSentence says No value (vocab) when the Figure has no median", () => {
    expect(statewideSentence({ ...base, median: null, p10: null, p90: null, no_value_reason: "excluded" })).toBe("No value: excluded");
  });
});

describe("V30 fresh e2e F15: no blank body, no empty card", () => {
  it("while the body chunk loads, a busy skeleton of the hero and cards stands in, with no text and no number", () => {
    const { container } = render(<BodyLoading />);
    const skel = container.querySelector("[data-skeleton][aria-busy='true']");
    expect(skel).not.toBeNull();
    expect(skel?.querySelectorAll(".card").length).toBeGreaterThanOrEqual(3);
    expect(skel?.textContent).toBe("");
  });
  it("the Reproduce card says what the reproduce page holds and links to it; the Who benefits card links to the note", async () => {
    phone(false);
    const { container } = show();
    await screen.findByRole("heading", { level: 1, name: HOME.title });
    const repro = container.querySelector("a.hm-repro");
    expect(repro?.getAttribute("href")).toMatch(/^\/fl\/[^/]+\/[^/]+\/reproduce\?/);
    expect(repro?.textContent).toContain(HOME.cards.reproduce.lead);
    const who = container.querySelector("#hm-who")?.closest("article");
    expect(who?.querySelector("a[href*='/note?']")).not.toBeNull();
  });
});

describe("D1 desktop at / (synthetic FixtureSource)", () => {
  it("renders the D1 heading, the FIXTURE banner and the statewide sentence from the Figure", async () => {
    phone(false);
    const { container } = show();
    expect(await screen.findByRole("heading", { level: 1, name: HOME.title })).toBeInTheDocument();
    expect(container.querySelector(".fixture-banner")).not.toBeNull();
    expect(screen.getAllByText(statewideSentence(base)).length).toBeGreaterThan(0);
  });
  it("marks each question card with its id (F2r: the Districts card holds its open label at the Figma box width)", async () => {
    phone(false);
    const { container } = show();
    await screen.findByRole("heading", { level: 1, name: HOME.title });
    const card = container.querySelector("#hm-statewide")?.closest("article");
    expect(card?.classList.contains("q-statewide")).toBe(true);
  });
  it("emits no data-figma-key and no figma-only control outside the Vite mode figma", async () => {
    phone(false);
    const { container } = show();
    await screen.findByRole("heading", { level: 1, name: HOME.title });
    expect(container.querySelector("[data-figma-key]")).toBeNull();
    expect(screen.queryByRole("button", { name: /find a place/i })).toBeNull();
    expect(screen.queryByText("Illustrative numbers for design review")).toBeNull();
  });
  it("links only to registered pages (section 5.0: no dead control)", async () => {
    phone(false);
    const { container } = show();
    await screen.findByRole("heading", { level: 1, name: HOME.title });
    const hrefs = [...container.querySelectorAll("a[href]")].map((a) => a.getAttribute("href") ?? "");
    // V30 fresh e2e F1: the answer cards link to the built results pages with the bill and run aliases and the run_hash.
    const live = hrefs.filter((h) => h.startsWith("/fl/"));
    expect(live.length).toBeGreaterThan(0);
    for (const h of live) {
      expect(isBuilt(h), h).toBe(true);
      expect(h, h).toMatch(/^\/fl\/hb9999\/synthetic-run(\/|\?)/);
      expect(h, h).toContain(`run_hash=${runFile.run_hash}`);
    }
    expect(hrefs.filter((h) => h.startsWith("/workbench/"))).toEqual([]);
    expect(hrefs).toContain("/");
  });
  // V28b (lead 2026-11-22): the :bill alias comes from the active DataSource, so a real (static or API) source never links the
  // fixture's alias; a source that names no bill leaves those links out.
  it("takes the bill alias from the active DataSource, never the fixture's", async () => {
    phone(false);
    const named = render(
      <DataSourceProvider source={createSource({ ...planted([{}]), bill: () => "sb0007" })}>
        <MemoryRouter initialEntries={["/?run_hash=" + RUN]}>
          <App />
        </MemoryRouter>
      </DataSourceProvider>,
    );
    await screen.findByRole("heading", { level: 1, name: HOME.title });
    const live = [...named.container.querySelectorAll("a[href^='/fl/']")].map((a) => a.getAttribute("href") ?? "");
    expect(live.length).toBeGreaterThan(0);
    for (const h of live) expect(h, h).toMatch(/^\/fl\/sb0007\//);
    named.unmount();
    const { container } = show(planted([{}]), "/?run_hash=" + RUN);
    await screen.findByRole("heading", { level: 1, name: HOME.title });
    const hrefs = [...container.querySelectorAll("a[href]")].map((a) => a.getAttribute("href") ?? "");
    expect(hrefs.filter((h) => h.includes("hb9999"))).toEqual([]);
  });
  it("pending: the busy state and no number before the data passed the validator", () => {
    phone(false);
    const never: UnitLoader = { load: () => new Promise(() => {}), laterField: () => undefined };
    const { container } = show(never);
    expect(container.querySelector("[data-page-state='pending'][aria-busy='true']")).not.toBeNull();
    expect(container.querySelector("main.hm-main")).toBeNull();
  });
  it("error: a failed load renders the refusal page, never a partial page", async () => {
    phone(false);
    const failing: UnitLoader = { load: () => Promise.reject(new Error("missing file")), laterField: () => undefined };
    show(failing);
    expect(await screen.findByRole("heading", { name: REFUSAL_TITLE })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: HOME.title })).toBeNull();
  });
  it("empty: no benchmark Figures gives the not-computed card state (vocab), no bars", async () => {
    phone(false);
    show(planted([{}]));
    const card = (await screen.findByText(HOME.cards.benchmarks.question)).closest("article") as HTMLElement;
    expect(within(card).getByText("not computed")).toBeInTheDocument();
    expect(card.querySelector("[data-range]")).toBeNull();
  });
});

describe("build condition final-approval.md:105: the Benchmarks bars draw their 8-in-10 range from the Figure", () => {
  const bench = (p90: number): Array<Partial<StateFigure>> => [
    {},
    { scenario: "benchmark_a", source_status: "benchmark", median: 6000, p10: 4000, p90 },
    { scenario: "benchmark_b", source_status: "benchmark", median: 3000, p10: 2000, p90: 4000 },
  ];
  async function rangeOf(p90: number): Promise<{ left: string; width: string }> {
    phone(false);
    const { unmount } = show(planted(bench(p90)));
    const row = (await screen.findByText("benchmark_a")).closest("li") as HTMLElement;
    const r = row.querySelector<HTMLElement>("[data-range]") as HTMLElement;
    const out = { left: r.style.left, width: r.style.width };
    unmount();
    return out;
  }
  it("plants two p90 values and sees the drawn range change with them", async () => {
    const a = await rangeOf(8000);
    const b = await rangeOf(7000);
    expect(a).not.toEqual(b);
    const want = rangeBox(4000, 8000, 186 / 8000, 210);
    expect(a).toEqual({ left: `${want.left}px`, width: `${want.width}px` });
  });
  it("benchmarkRows ranks the benchmark Figures and the bill's own headline by median", () => {
    const shell = { run_hash: RUN, schema_version: "1.0.0", methods_ref: base.methods_ref, places: [], state: bench(8000).map((f) => ({ ...base, ...f })) as StateFigure[] };
    expect(benchmarkRows(shell).map((r) => [r.label, r.bill ?? false])).toEqual([["benchmark_a", false], ["This bill", true], ["benchmark_b", false]]);
  });
  it("rangeBox follows p10 and p90 and opens the end it clamps", () => {
    expect(rangeBox(10, 20, 2, 210)).toEqual({ left: 168, width: 20, openRight: false });
    expect(rangeBox(100, 200, 1.5, 210)).toEqual({ left: 298, width: 60, openRight: true });
  });
});

describe("M1 phone at / (480 px or less)", () => {
  it("renders the M1 heading and the bottom nav with only built sections", async () => {
    phone(true);
    const { container } = show();
    expect(await screen.findByRole("heading", { level: 1, name: /^What would this bill change for (Florida homes|homes in \d+ counties)\?$/ })).toBeInTheDocument();
    const nav = screen.getByRole("navigation", { name: "Sections" });
    const navHrefs = within(nav).getAllByRole("link").map((a) => a.getAttribute("href") ?? "");
    expect(navHrefs[0]).toBe("/");
    for (const h of navHrefs) expect(isBuilt(h), h).toBe(true); // V30 F1: built sections only, now with their links
    expect(container.querySelector("[data-figma-key]")).toBeNull();
  });
});

describe("F2r WCAG 1.4.10: every D1 control is on M1 with the same role and name", () => {
  const controls = (root: HTMLElement) =>
    [...root.querySelectorAll("a[href],button")].map((el) => `${el.tagName === "A" ? "link" : "button"} ${(el.getAttribute("aria-label") ?? el.textContent ?? "").trim()}`).sort();
  it("M1 (section menu opened) holds D1's controls, as often", async () => {
    phone(false);
    const wide = show();
    await screen.findByRole("heading", { level: 1, name: HOME.title });
    const want = controls(wide.container);
    wide.unmount();
    phone(true);
    const narrow = show();
    await screen.findByRole("heading", { level: 1, name: /^What would this bill change for (Florida homes|homes in \d+ counties)\?$/ });
    act(() => screen.getByRole("button", { name: "Menu" }).click());
    const got = controls(narrow.container);
    const left = [...got];
    const missing = want.filter((w) => { const i = left.indexOf(w); if (i < 0) return true; left.splice(i, 1); return false; });
    expect(want.length).toBeGreaterThan(1);
    expect(missing).toEqual([]);
  });
});

describe("variant run hashes still reach the home page", () => {
  it("?run_hash= selects the run (unknown run shows the unknown-run page)", async () => {
    phone(false);
    show(undefined, `/?run_hash=${SYNTHETIC_RUNS.unknown}`);
    await waitFor(() => expect(document.querySelector("[data-page-state='unknown_run']")).not.toBeNull());
  });
});

// 2026-12-08: the engine writes source_status "simulated" on benchmark Figures too; a benchmark is known by its scenario id, so the
// card is not "not computed" and the headline is the bill, never adu-benchmark (first in id order).
describe("benchmarks known by scenario id", () => {
  it("picks the bill as headline and lists the benchmarks by title", () => {
    const sim = (scenario: string, median: number, side: StateFigure["side"] = null) => ({ ...base, scenario, median, p10: median, p90: median, side, source_status: "simulated" }) as StateFigure;
    const shell = { run_hash: RUN, schema_version: "1.0.0", methods_ref: base.methods_ref, places: [], state: [sim("today", 7000, "today"), sim("adu-benchmark", 0), sim("fees-benchmark", 5), sim("hb-1-2026-abc123", 12)] };
    expect(headline(shell)?.scenario).toBe("hb-1-2026-abc123");
    expect(benchmarkRows(shell).map((r) => r.label)).toEqual(["This bill", "Handbook benchmark 5: per-unit fees halved", "Handbook benchmark 1: accessory dwelling units by right"]);
  });
});
