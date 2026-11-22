// Tests for the F2 WP2 pages outside the Vite mode figma: D7 shows only the commands that run here (clone and cd on their own lines,
// make setup) with the run's identity from the DataSource and NOT DONE for the rest; D6 shows the Figure's cannot_say list and the vocab
// glossary; D10 shows the capacity-only stamp and never a passed check; every h1 takes focus (tabIndex -1). Also the WP1 follow-ups:
// an absent bottom-nav item or seal detail renders nothing, and the theme toggle exposes its state. Session F2 made them (WP2).
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { describe, expect, it, vi } from "vitest";
import { vocabLabel } from "../../api/vocab";
import { METHOD_ROWS, MODEL_EQUATIONS } from "../../content/model-sources";
import { REPRO } from "../../content/reproduce";
import App from "../../App";
import { DataSourceProvider } from "../../data/context";
import { FixtureSource, SYNTHETIC_RUNS } from "../../data/fixtureSource";
import { Seal } from "../../kit/Marks";
import { PublicTopBar } from "../../kit/PublicBars";
import { BottomNav } from "../../layout/PhoneShell";

const OK = SYNTHETIC_RUNS.ok;

function open(path: string): HTMLElement {
  return render(
    <DataSourceProvider source={FixtureSource()}>
      <MemoryRouter initialEntries={[path]}>
        <App />
      </MemoryRouter>
    </DataSourceProvider>,
  ).container;
}

describe("D7 Reproduce (production copy)", () => {
  it("renders only real commands, each on its own line, and the run's identity from the DataSource", async () => {
    const c = open(`/fl/hb9999/9999/reproduce?run_hash=${OK}`);
    const h1 = await screen.findByRole("heading", { level: 1 });
    expect(h1).toHaveAttribute("tabindex", "-1");
    // F7-12: no "with one command" title until the fresh-clone walk is recorded (repro_one_command).
    expect(h1).toHaveTextContent(/^Reproduce$/);
    const lines = [...c.querySelectorAll(".pg-term-line")].map((l) => l.textContent);
    // Session F7 (Q1, lead decision 2026-11-22): make reproduce takes RUN, so repro_run is built: its command and the three facts
    // b2p reproduce prints (engine/b2p/cli.py _reproduce) show, with "outputs match" (never "answers.json matches").
    expect(lines).toEqual([
      "$ git clone https://github.com/GoshtasbSh/shimberg-bill2parcel-housing-challenge",
      "$ cd shimberg-bill2parcel-housing-challenge",
      "$ make setup",
      "$ make reproduce-sample",
      "$ make reproduce RUN=synthetic-run",
      "data.lock 5e5e5e5 verified",
      "512 simulated futures, seed 0",
      "outputs match published run_hash cafe…cafe",
      "reproduce: run synthetic-run matches",
    ]);
    // Checker (2026-11-22): the screen shows the CLI's fourth line too, and says that it shortens hashes and leaves out the count.
    expect(screen.getByText(REPRO.shortNote as string)).toBeInTheDocument();
    expect(REPRO.shortNote).toMatch(/shortened/);
    expect(REPRO.shortNote).toMatch(/output hashes compared/);
    expect(c.textContent).not.toContain("answers.json matches");
    // F7-12 (C), lead decision 2026-11-22: the fresh-clone command is the synthetic sample, labelled so; the real RUN command says it
    // needs the Alachua data and that live-service layers can change upstream.
    expect(screen.getByText(REPRO.sampleNote as string)).toBeInTheDocument();
    expect(screen.getByText(REPRO.realNote as string)).toBeInTheDocument();
    expect(REPRO.sampleNote).toContain("synthetic");
    expect(REPRO.sampleNote).toContain("not this run's");
    expect(REPRO.realNote).toMatch(/Alachua data/);
    expect(REPRO.realNote).toMatch(/change upstream/);
    expect(screen.getByText("synthetic-run")).toBeInTheDocument();
    expect(screen.getByText("0.0.0-synthetic")).toBeInTheDocument();
    expect(screen.getByText("512 · seed 0")).toBeInTheDocument();
    expect(screen.getByText("synthetic_option v0")).toBeInTheDocument();
    expect(c.querySelector("[data-figma-key]")).toBeNull();
    expect(screen.queryByText("repro_run (V23)")).toBeNull();
    // B5: "The run hash must match" shows once reproduce takes this run (F7 Q1); B2: no frame value (chip, citation, variant).
    expect(c.textContent).toContain("Same answer");
    for (const v of ["v<v>", "citation", "bebr_identity", "Variants run", "Tornado"]) expect(c.textContent).not.toContain(v);
  });
  it("Copy writes exactly the commands shown (no prompt, no output)", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
    open(`/fl/hb9999/9999/reproduce?run_hash=${OK}`);
    fireEvent.click(await screen.findByRole("button", { name: "Copy" }));
    expect(writeText).toHaveBeenCalledWith("git clone https://github.com/GoshtasbSh/shimberg-bill2parcel-housing-challenge\ncd shimberg-bill2parcel-housing-challenge\nmake setup\nmake reproduce-sample\nmake reproduce RUN=synthetic-run");
  });
});

describe("D7 analyses come from the run only (Session F7, Q2)", () => {
  it("a run that computed no analysis lists none and keeps repro_analyses under NOT DONE", async () => {
    const c = open(`/fl/hb9999/9999/reproduce?run_hash=${OK}`);
    await screen.findByRole("heading", { level: 1 });
    expect(c.textContent).not.toContain("Analyses computed");
    expect(screen.getByText("repro_analyses (V26)")).toBeInTheDocument();
  });
  it("a run's own analyses list shows each as id and version, never the frame's rows", async () => {
    const base = FixtureSource();
    const source = {
      ...base,
      run: async (h: string) => {
        const r = await base.run(h);
        return r.status === "ok" ? { ...r, figure: { ...r.figure, analyses: ["tornado_oat@1.0.0"] } } : r;
      },
    };
    const c = render(
      <DataSourceProvider source={source}>
        <MemoryRouter initialEntries={[`/fl/hb9999/9999/reproduce?run_hash=${OK}`]}>
          <App />
        </MemoryRouter>
      </DataSourceProvider>,
    ).container;
    expect(await screen.findByRole("heading", { level: 2, name: "Analyses computed" })).toBeInTheDocument();
    expect(screen.getByText("tornado_oat v1.0.0")).toBeInTheDocument();
    expect(c.textContent).not.toContain("Sobol");
    expect(screen.queryByText("repro_analyses (V26)")).toBeNull();
  });
});

describe("D6 How it works (production copy)", () => {
  it("shows the engine's equations and registry rows, the Figure's cannot_say list, the vocab glossary and NOT DONE, and no unbuilt claim", async () => {
    const c = open("/how-it-works");
    // V17 WP3 (lead decision "V17 app feature gate" option (a)): hazard.py and methods.py exist, so the equations and the registry
    // are built claims, and their values come from model-sources.ts (generated from the engine), never from the figma frame.
    const h1 = await screen.findByRole("heading", { level: 1, name: "The model in five equations, and the check it has not passed yet" });
    expect(h1).toHaveAttribute("tabindex", "-1");
    expect(screen.getByText("Synthetic numbers for tests only (synthetic).")).toBeInTheDocument();
    expect(screen.getByText(vocabLabel("terms", "method_sensitivity"))).toBeInTheDocument();
    expect(screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent)).toEqual(expect.arrayContaining(MODEL_EQUATIONS.map((e) => e.title)));
    for (const e of MODEL_EQUATIONS) expect(screen.getByText(e.formula)).toBeInTheDocument();
    // V30 fresh e2e F5: the equations are the default option rule's (smooth_max@2.0.0), never the max_g pick.
    const formulas = MODEL_EQUATIONS.map((e) => e.formula).join(" ");
    expect(formulas).toContain("z = log sum_i exp(v_i)");
    expect(formulas).toContain("P = logistic(z + shock)");
    expect(formulas).toContain("softmax(v)");
    expect(formulas).not.toContain("argmax");
    expect(METHOD_ROWS.find((r) => r.slot === "option_rule" && r.default)?.method).toBe("smooth_max");
    const reg = screen.getByRole("region", { name: "Methods registry" });
    const rows = within(reg).getAllByRole("row");
    expect(rows).toHaveLength(METHOD_ROWS.length + 1);
    METHOD_ROWS.forEach((r, i) => expect(rows[i + 1].textContent).toContain(`${r.slot}${r.method}${r.version}`));
    expect(reg.textContent).not.toContain("<v>");
    expect(reg.textContent).not.toContain("\u2197");
    expect(c.textContent).not.toContain("how_model_equations (V17)");
    expect(c.textContent).not.toContain("how_methods_registry (V17)");
    expect(screen.getByText("how_backtest (V26)")).toBeInTheDocument();
  });
});

describe("D10 Utah (capacity-only stamp state)", () => {
  it("shows the vocab capacity-only stamp, never a passed check, and leaves the Utah claims under NOT DONE", async () => {
    const c = open(`/ut/hb9999/9999?run_hash=${OK}`);
    const h1 = await screen.findByRole("heading", { level: 1 });
    expect(h1).toHaveAttribute("tabindex", "-1");
    expect(screen.getByText(`${vocabLabel("source_status", "capacity_only")}: no permit model for Utah`)).toBeInTheDocument();
    expect(c.textContent).not.toContain(vocabLabel("stamp", "backtest_passed"));
    expect(c.querySelector(".stamp.k-passed")).toBeNull();
    expect(c.textContent).not.toContain("Utah has no statewide zoning layer");
    expect(screen.getByText("ut_capacity (V33)")).toBeInTheDocument();
  });
});

describe("D1 home (review round 1, B1)", () => {
  it("drops the claims no built feature backs (the one-command reproduce) and shows the county table claim once F3 builds it", async () => {
    const c = open("/");
    await screen.findByRole("heading", { level: 1 });
    await waitFor(() => expect(c.querySelector(".hm-grid")).not.toBeNull());
    // Session F3 (WP1) registered /fl/:bill/:run (features.ts home_county_table), so the D1 Counties card now states it.
    expect(c.textContent).toContain("every county is in the table");
    // Session F7 (F7-12): the one-command claim waits for the recorded fresh-clone walk (features.ts repro_one_command).
    expect(c.textContent).not.toContain("Run every number yourself");
  });
});

describe("WP1 follow-ups", () => {
  it("L2: an absent bottom-nav item renders no placeholder", () => {
    const { container } = render(<BottomNav label="Sections" items={[{ id: "questions", label: "Questions", href: "/" }, null, null, null]} />);
    expect(container.querySelectorAll(".ps-bnav-item")).toHaveLength(1);
    expect(container.querySelector("[aria-hidden='true'].ps-bnav-item")).toBeNull();
  });
  it("L2: a seal with no detail renders no detail line; a given detail still renders", () => {
    const { container, rerender } = render(<Seal overline="o" status="s" />);
    expect(container.querySelector(".seal-detail")).toBeNull();
    rerender(<Seal overline="o" status="s" detail="d" />);
    expect(container.querySelector(".seal-detail")).toHaveTextContent("d");
  });
  it("L4: the theme toggle exposes its state with aria-pressed and flips it", async () => {
    document.documentElement.setAttribute("data-theme", "light");
    render(<PublicTopBar nav={[]} navLabel="Main" theme={{ label: "Toggle light and dark theme", onToggle: () => document.documentElement.setAttribute("data-theme", document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark") }} />);
    const b = screen.getByRole("button", { name: "Toggle light and dark theme" });
    expect(b).toHaveAttribute("aria-pressed", "false");
    act(() => b.click());
    await waitFor(() => expect(b).toHaveAttribute("aria-pressed", "true"));
    document.documentElement.removeAttribute("data-theme");
  });
});
