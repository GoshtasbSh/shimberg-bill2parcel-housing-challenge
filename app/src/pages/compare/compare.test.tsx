// Session F4 WP1: route controls, validated Figure input, and Tornado behavior.
import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter, useRoutes } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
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
