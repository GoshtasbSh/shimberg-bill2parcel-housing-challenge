// Session F4 WP1: route controls, validated Figure input, and Tornado behavior.
import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter, useRoutes } from "react-router";
import { afterEach, describe, expect, it, onTestFinished, vi } from "vitest";
import { parseFigure } from "../../api/validate";
import { Tornado } from "../../charts/Tornado";
import { DataSourceProvider } from "../../data/context";
import { FixtureSource, SYNTHETIC_RUNS } from "../../data/fixtureSource";
import { compareRoutes } from "../../routes/public/compare";

const hash = SYNTHETIC_RUNS.ok;
const path = `/fl/hb-1389/0418/compare?run_hash=${hash}`;

function Route(): React.ReactNode {
  return useRoutes(compareRoutes);
}

afterEach(() => vi.unstubAllGlobals());

describe("Compare scenarios", () => {
  it.each([1440, 390])("shows comparison without selectors or run controls at %i px", async (width) => {
    vi.stubGlobal("matchMedia", (query: string) => ({
      matches: width <= Number(query.match(/max-width:\s*(\d+)px/)?.[1]),
      addEventListener: () => undefined,
      removeEventListener: () => undefined,
    }));
    render(<MemoryRouter initialEntries={[path]}><Route /></MemoryRouter>);

    await screen.findByRole("heading", { level: 1, name: /compare/i }, { timeout: 5000 });
    expect(screen.queryByRole("combobox")).not.toBeInTheDocument();
    expect(screen.queryByRole("slider")).not.toBeInTheDocument();
    expect(screen.queryByRole("spinbutton")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^(run|rerun|start a run|method|interval|statistic)\b/i })).not.toBeInTheDocument();
  });

  // Session V27 (lead items a, b): the runtime page reads the run's beta sweep unit and offers the comparison PDF and CSV.
  it("shows the ranking across builder response from the sweep unit, and downloads the comparison CSV and PDF", async () => {
    const source = FixtureSource();
    const sweep = { rule: "planted beta sweep: never real", betaCap: 0.08, planted: true,
      points: [{ label: "beta 0 (no builder response)", beta: 0, medians: { s1: 1 } }, { label: "beta 0.08", beta: 0.08, medians: { s1: 2 } }] };
    const saved: Blob[] = [];
    const was = { create: URL.createObjectURL, revoke: URL.revokeObjectURL };
    URL.createObjectURL = vi.fn((b: Blob) => (saved.push(b), "blob:x")) as typeof URL.createObjectURL;
    URL.revokeObjectURL = vi.fn();
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);
    onTestFinished(() => {
      Object.assign(URL, { createObjectURL: was.create, revokeObjectURL: was.revoke });
      click.mockRestore();
    });
    render(
      <DataSourceProvider source={{ ...source, sweep: async (h: string) => ({ status: "ok", ok: true, fixture: true, figure: { run_hash: h, sweep } }) }}>
        <MemoryRouter initialEntries={[path]}><Route /></MemoryRouter>
      </DataSourceProvider>,
    );
    const table = await screen.findByRole("table", { name: /Ranking across builder response/ }, { timeout: 5000 });
    expect(within(table).getByText(/beta 0\.08/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Download the comparison (CSV)" }));
    fireEvent.click(screen.getByRole("button", { name: "Download the comparison (PDF)" }));
    await vi.waitFor(() => expect(saved).toHaveLength(2));
    const [csv, pdf] = await Promise.all(saved.map((b) => b.text()));
    expect(csv.startsWith(`# run_hash,${hash}`)).toBe(true);
    expect(pdf.startsWith("%PDF-1.4")).toBe(true);
    expect(pdf).toContain(hash);
    expect(saved.map((b) => b.type)).toEqual(["text/csv;charset=utf-8", "application/pdf"]);
  });

  // Lead fix 2 after 7c9c6ea: a published sweep that fails its check says so; an absent one stays not computed.
  it("a published beta sweep refused by its check says it failed its check, and no ranking is shown", async () => {
    const source = FixtureSource();
    render(
      <DataSourceProvider source={{ ...source, sweep: async (h: string) => ({ status: "refused", refused: true, schema_version: null, run_hash: h }) }}>
        <MemoryRouter initialEntries={[path]}><Route /></MemoryRouter>
      </DataSourceProvider>,
    );
    expect(await screen.findByText("Ranking across builder response: the published beta sweep failed its check, so no ranking is shown.", {}, { timeout: 5000 })).toBeInTheDocument();
    expect(screen.queryByText(/Ranking across builder response: not computed/)).not.toBeInTheDocument();
  });

  it("with no sweep unit the ranking across builder response says not computed", async () => {
    render(<MemoryRouter initialEntries={[path]}><Route /></MemoryRouter>);
    expect(await screen.findByText(/Ranking across builder response: not computed/, {}, { timeout: 5000 })).toBeInTheDocument();
  });

  // Flake fix (lead, main 594ccd5): the ranking kept its rows while the sweep loaded, but its element was remounted when the sweep
  // arrived (a busy wrapper while pending, none after), so a median node found before then was detached. One node, both states.
  it("keeps the ranking mounted when the beta sweep arrives", async () => {
    const source = FixtureSource();
    const loaded = await source.shell(hash);
    if (loaded.status !== "ok") throw new Error(`Fixture shell: ${loaded.status}`);
    const planted = { ...loaded.figure.state[0], median: 5100 };
    type Sweep = Awaited<ReturnType<typeof source.sweep>>;
    let arrive: (v: Sweep) => void = () => undefined;
    const sweep = new Promise<Sweep>((r) => { arrive = r; });
    render(
      <DataSourceProvider source={{ ...source, shell: async () => ({ ...loaded, figure: { ...loaded.figure, state: [planted] } }), sweep: () => sweep }}>
        <MemoryRouter initialEntries={[path]}><Route /></MemoryRouter>
      </DataSourceProvider>,
    );
    const median = await screen.findByText(/\b5,100\b/, {}, { timeout: 5000 });
    expect(document.querySelector('[aria-busy="true"]')).not.toBeNull();
    arrive({ status: "refused", refused: true, absent: true, schema_version: null, run_hash: hash } as Sweep);
    expect(await screen.findByText(/Ranking across builder response: not computed/, {}, { timeout: 5000 })).toBeInTheDocument();
    expect(median.isConnected).toBe(true);
    expect(document.querySelector('[aria-busy="true"]')).toBeNull();
  });

  it("moves the displayed median when the validated comparison fixture changes", async () => {
    const source = FixtureSource();
    const loaded = await source.shell(hash);
    if (loaded.status !== "ok") throw new Error(`Fixture shell: ${loaded.status}`);
    const [figure] = loaded.figure.state;
    const planted = { ...figure, median: 5100 };
    expect(parseFigure(planted)).toMatchObject({ ok: true });

    render(
      <DataSourceProvider source={{ ...source, shell: async () => ({ ...loaded, figure: { ...loaded.figure, state: [planted] } }) }}>
        <MemoryRouter initialEntries={[path]}><Route /></MemoryRouter>
      </DataSourceProvider>,
    );
    expect(await screen.findByText(/\b5,100\b/, {}, { timeout: 5000 })).toBeInTheDocument();
    expect(screen.queryByText(/\b4,800\b/)).not.toBeInTheDocument();
  });
});

it("Tornado preserves direction in text and widest-first table values", () => {
  render(<Tornado source="group_sobol" bars={[
    { label: "Narrow", low: 11, high: 13, base: 12 },
    { label: "Reversed", low: 20, high: 4, base: 12 },
  ]} />);
  const chart = screen.getByRole("img", { name: /widest swing first/i });
  expect(Array.from(chart.querySelectorAll('[data-mark="swing"] > title'), (node) => node.textContent))
    .toEqual(["Reversed: low input 20, high input 4, base 12", "Narrow: low input 11, high input 13, base 12"]);
  fireEvent.click(screen.getByRole("button", { name: "Show as table" }));
  expect(within(screen.getByRole("table")).getAllByRole("row").map((row) => row.textContent))
    .toEqual(["InputLow inputHigh inputBase", "Reversed20412", "Narrow111312"]);
});

it("exposes the specimen input and both illustrated directions and sizes", () => {
  render(<Tornado specimen={{
    figmaKey: "d4/test",
    rows: [{ label: "Input A", leftWidth: 90, rightWidth: 72 }],
  }} />);
  expect(screen.getByRole("listitem")).toHaveAccessibleName(
    "Input A. Low end lowers the median (90-pixel illustrated bar). High end raises the median (72-pixel illustrated bar).",
  );
});
