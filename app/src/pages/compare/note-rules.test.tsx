// Session F4 WP2. Run units drive the note caveats, clause evidence, and rejection count.
import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter, useRoutes } from "react-router";
import { describe, expect, it, onTestFinished, vi } from "vitest";
import { parseFigure } from "../../api/validate";
import { DataSourceProvider } from "../../data/context";
import { FixtureSource, SYNTHETIC_RUNS } from "../../data/fixtureSource";
import type { DataSource, Entry } from "../../data/source";
import * as later from "../../fixtures/laterField";
import { compareRoutes } from "../../routes/public/compare";
import { RankAcrossBeta } from "../../charts/RankAcrossBeta";

const hash = SYNTHETIC_RUNS.ok;
const source = FixtureSource();

function Route(): React.ReactNode {
  return useRoutes(compareRoutes);
}

function renderPage(page: string, overrides: Partial<DataSource>, runHash = hash) {
  return render(
    <DataSourceProvider source={{ ...source, ...overrides }}>
      <MemoryRouter initialEntries={[`/fl/hb-1389/0418/${page}?run_hash=${runHash}`]}><Route /></MemoryRouter>
    </DataSourceProvider>,
  );
}

describe("Housing Impact Note", () => {
  it("puts the staff-analysis disclaimer below the title and uses the validated Figure's caveats", async () => {
    const loaded = await source.shell(hash);
    if (loaded.status !== "ok") throw new Error(`Fixture shell: ${loaded.status}`);
    const [figure] = loaded.figure.state;
    const county = loaded.figure.places.find((place) => place.kind === "county" && place.fips === "12001");
    if (!county) throw new Error("Missing synthetic county 12001");
    const caveat = "Planted fixture caveat: does not predict construction on individual parcels.";
    const planted = parseFigure({ ...figure, cannot_say: [caveat], excluded_counties: ["12001"] });
    if (!planted.ok) throw new Error(planted.reason);
    if (planted.figure.level !== "state") throw new Error("Expected a state Figure");
    const state = [planted.figure];

    renderPage("note", { shell: async () => ({ ...loaded, figure: { ...loaded.figure, state } }) });
    const title = await screen.findByRole("heading", { level: 1, name: /Housing Impact Note/ }, { timeout: 5000 });
    const disclaimer = screen.getByText("This is not an official legislative staff analysis.");
    expect(title.compareDocumentPosition(disclaimer) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(within(screen.getByRole("region", { name: /cannot tell you/i })).getByText(caveat)).toBeInTheDocument();
    expect(screen.queryByText(figure.cannot_say[0])).not.toBeInTheDocument();
    expect(within(screen.getByRole("region", { name: "Excluded counties" })).getByText(county.name)).toBeInTheDocument();
  });
});

describe("Rules from the bill", () => {
  it.each([1, 2])("quotes clause evidence and reports %i rejected rules from the rules unit", async (count) => {
    const evidence = "Planted fixture clause evidence.";
    const rules: Entry[] = [
      { id: "r-quoted", status: "approved", evidence_quote: evidence, citation: { clause: "166.04151(7)(a)1." } },
      ...Array.from({ length: count }, (_, i) => ({ id: `r-rejected-${i}`, status: "rejected" })),
    ];
    renderPage("rules", { rules: async () => ({ status: "ok", ok: true, fixture: true, figure: { run_hash: hash, rules } }) });
    expect(await screen.findByText(evidence, {}, { timeout: 5000 })).toBeInTheDocument();
    expect(screen.getByText(/166\.04151\(7\)\(a\)1\./)).toBeInTheDocument();
    expect(screen.getByText(`Rejected rules: ${count}`)).toBeInTheDocument();
  });
});

it.skipIf(import.meta.env.MODE !== "figma")("validates the generated D8/M13 Figure caveats through FixtureSource", async () => {
  const design = "2e2cb981009bebbff24b3672334d176ec88152b8ec0e23c7c4db852089e5d9e6";
  for (const slug of ["d8", "m13"] as const) {
    const unit = await source.shell(design, slug);
    if (unit.status !== "ok") throw new Error(`Design shell ${slug}: ${unit.status}`);
    const [figure] = unit.figure.state;
    expect(parseFigure(figure)).toMatchObject({ ok: true });
    expect(figure.cannot_say.length).toBeGreaterThan(1);
  }
});

it.skipIf(import.meta.env.MODE !== "figma")("shows not-computed states when note later fields are missing", async () => {
  const design = "2e2cb981009bebbff24b3672334d176ec88152b8ec0e23c7c4db852089e5d9e6";
  const readNodes = later.laterNodes;
  const readField = later.laterField;
  const nodes = vi.spyOn(later, "laterNodes").mockImplementation((frame) =>
    readNodes(frame).filter((node) => node.field !== "note_caveat"),
  );
  const field = vi.spyOn(later, "laterField").mockImplementation((key, frame) =>
    key === "note_citation" ? undefined : readField(key, frame),
  );
  try {
    renderPage("note", {}, design);
    const limits = await screen.findByRole("region", { name: /cannot tell you/i }, { timeout: 5000 });
    expect.soft(within(limits).getAllByRole("listitem").map((item) => item.textContent)).toEqual(["not computed"]);
    expect.soft(screen.queryByText("Citation: not computed", { exact: true })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Copy" })).not.toBeInTheDocument();
  } finally {
    nodes.mockRestore();
    field.mockRestore();
  }
});

// Session V23 (lead decision 2, 2026-11-22): the note and the compare list round as results and home do ("about 200", "0 to 750");
// the exact engine numbers stay in the CSV and PDF downloads only.
// Session V23 (lead GO 2026-11-23, D-3.8): the Note page offers its tagged PDF and its CSV; both hold the page's Figure and every
// cannot-say line, with the run_hash.
describe("Housing Impact Note downloads (V23)", () => {
  it("downloads the Note PDF (tagged, with the cannot-say block) and the Note CSV (tier and status columns, cannot-say rows)", async () => {
    const loaded = await source.shell(hash);
    if (loaded.status !== "ok") throw new Error(`Fixture shell: ${loaded.status}`);
    const caveat = "Planted fixture caveat for the downloads.";
    const planted = parseFigure({ ...loaded.figure.state[0], cannot_say: [caveat] });
    if (!planted.ok) throw new Error(planted.reason);
    const fig = planted.figure;
    if (fig.level !== "state") throw new Error("Expected a state Figure");
    const saved: Blob[] = [];
    const names: string[] = [];
    const was = { create: URL.createObjectURL, revoke: URL.revokeObjectURL };
    URL.createObjectURL = vi.fn((b: Blob) => (saved.push(b), "blob:x")) as typeof URL.createObjectURL;
    URL.revokeObjectURL = vi.fn();
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) { names.push(this.download); });
    onTestFinished(() => {
      Object.assign(URL, { createObjectURL: was.create, revokeObjectURL: was.revoke });
      click.mockRestore();
    });
    renderPage("note", { shell: async () => ({ ...loaded, figure: { ...loaded.figure, state: [fig] } }) });
    fireEvent.click(await screen.findByRole("button", { name: "Download the note (PDF)" }, { timeout: 5000 }));
    fireEvent.click(screen.getByRole("button", { name: "Download the note (CSV)" }));
    await vi.waitFor(() => expect(saved).toHaveLength(2));
    const [pdf, csv] = await Promise.all(saved.map((b) => b.text()));
    expect(saved.map((b) => b.type)).toEqual(["application/pdf", "text/csv;charset=utf-8"]);
    expect(names).toEqual([`note-${hash.slice(0, 8)}.pdf`, `note-${hash.slice(0, 8)}.csv`]);
    expect(pdf).toContain("/StructTreeRoot");
    expect(pdf).toContain("/MarkInfo << /Marked true >>");
    expect(pdf).toContain("(4. What this analysis cannot tell you) Tj");
    expect(pdf).toContain(`(${caveat}) Tj`);
    expect(csv.startsWith(`# run_hash,${hash}`)).toBe(true);
    expect(csv).toContain("coverage_tier,pooled_gate_passed");
    expect(csv).toContain(`what_this_cannot_tell_you\r\n${caveat}\r\n`);
  });

  it("the page shows the Figure's stamp and labels as text under the answer, as the PDF does (D-3.8 stamps as text)", async () => {
    const loaded = await source.shell(hash);
    if (loaded.status !== "ok") throw new Error(`Fixture shell: ${loaded.status}`);
    const planted = parseFigure({ ...loaded.figure.state[0], stamp: "builder_response_not_backtested", labels: ["Planted label for the note."] });
    if (!planted.ok) throw new Error(planted.reason);
    const fig = planted.figure;
    if (fig.level !== "state") throw new Error("Expected a state Figure");
    renderPage("note", { shell: async () => ({ ...loaded, figure: { ...loaded.figure, state: [fig] } }) });
    const answer = await screen.findByRole("region", { name: "1. The answer" }, { timeout: 5000 });
    expect(within(answer).getByText("Status: Builder response from studies, not backtested")).toBeInTheDocument();
    expect(within(answer).getByText("Planted label for the note.")).toBeInTheDocument();
  });
});

describe("display rounding on the note and the compare list (V23)", () => {
  const exact = { median: 198.411234342, p10: 0, p90: 745.412331725 };
  it("the note says about 200 and 0 to 750, never 198.411", async () => {
    const loaded = await source.shell(hash);
    if (loaded.status !== "ok") throw new Error(`Fixture shell: ${loaded.status}`);
    const planted = parseFigure({ ...loaded.figure.state[0], ...exact });
    if (!planted.ok) throw new Error(planted.reason);
    if (planted.figure.level !== "state") throw new Error("Expected a state Figure");
    const state = [planted.figure];
    renderPage("note", { shell: async () => ({ ...loaded, figure: { ...loaded.figure, state } }) });
    expect(await screen.findByText(/^Median .*: about 200\.$/, {}, { timeout: 5000 })).toBeInTheDocument();
    expect(screen.getByText("80% simulation interval: 0 to 750.")).toBeInTheDocument();
    expect(screen.queryByText(/198\.4|745\.4/)).toBeNull();
  });
  it("the compare list says about 200 and 0 to 750", () => {
    render(<RankAcrossBeta rows={[{ scenario: "livelocal-sb1730-2025", ...exact, no_value_reason: null }]} />);
    const row = screen.getByRole("list", { name: "Scenarios" });
    expect(within(row).getByText("about 200")).toBeInTheDocument();
    expect(within(row).getByText("0 to 750")).toBeInTheDocument();
    expect(row.textContent).not.toMatch(/198\.4|745\.4/);
  });
});
