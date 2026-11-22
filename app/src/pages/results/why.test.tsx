// Unit tests of the "why this result" page "/fl/:bill/:run/why" (D9). Session F3 made them (WP3), written before the page.
// Production build: the methods line equals the DC-16 wording over the run's methods map, the "cannot tell you" lines follow the
// headline Figure's cannot_say (plant a change and the page changes), the ledger is the not-computed card until V30 wires it, and every
// rendered value row names a figure.v1.json path. Vite mode figma: the ledger rows come from the fixture's later fields (plant a changed
// row and the page changes), and a walk over every rendered row maps each value to a later-fields.json entry with an owner, a
// figure.v1.json field of the design fixture, or a frame placeholder (never an invented field).
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { render, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

const REPO = join(__dirname, "..", "..", "..", "..");
const SCHEMA = JSON.parse(readFileSync(join(REPO, "docs", "schemas", "figure.v1.json"), "utf8")) as { $defs: Record<string, { properties?: Record<string, unknown> }> };
const LATER = join(__dirname, "..", "..", "fixtures", "design-v2", "later-fields.json");
const DESIGN = join(__dirname, "..", "..", "fixtures", "design-v2", "d9.json");
const OWNERS = JSON.parse(readFileSync(join(__dirname, "..", "..", "fixtures", "later-owners.json"), "utf8")) as Record<string, string>;
const OK = "cafe".repeat(16);
const PATH = `/fl/hb9999/9999/why?run_hash=${OK}`;

/** DC-16 (panel/run-2026-10-16/15-amendment-A2/DESIGN-CHANGES-A2.md, "DC-16. Headline Figure methods line"), quoted:
 *  "Methods: pre-registered defaults: option_rule <id>@<version>, demand_ceiling <id>@<version>, beta_source <id>@<version>" */
const DC16 = "Methods: pre-registered defaults: option_rule <id>@<version>, demand_ceiling <id>@<version>, beta_source <id>@<version>";

/** DC-16 filled from a methods map: the template's slots in its order, then any other slot in map order; "<id>@<version>" is the map value. */
function dc16(methods: Record<string, string>): string {
  const order = [...DC16.matchAll(/(\w+) <id>@<version>/g)].map((m) => m[1]);
  const slots = [...order.filter((s) => s in methods), ...Object.keys(methods).filter((s) => !order.includes(s))];
  return `${DC16.slice(0, DC16.indexOf(":", DC16.indexOf(":") + 1) + 1)} ${slots.map((s) => `${s} ${methods[s]}`).join(", ")}`;
}

/** True when "Def.prop" (or "Def.prop[]") is a property of that $defs entry in docs/schemas/figure.v1.json. */
function inSchema(path: string): boolean {
  const [def, prop] = path.replace(/\[\]$/, "").split(".");
  return !!SCHEMA.$defs[def]?.properties && prop in (SCHEMA.$defs[def].properties as object);
}

afterEach(() => {
  vi.unstubAllEnvs();
  vi.resetModules();
  vi.doUnmock("../../fixtures/laterField");
});

type Edit = (f: Record<string, unknown>) => Record<string, unknown>;

/** Mounts the app at the why route over the synthetic FixtureSource; `shellEdit` plants a change in every state Figure. */
async function mount(opts: { figma?: boolean; shellEdit?: Edit; methods?: Record<string, string>; ledger?: Record<string, unknown>[]; ledgerRefused?: { absent?: true } } = {}): Promise<HTMLElement> {
  if (opts.figma) vi.stubEnv("MODE", "figma");
  vi.resetModules();
  const { default: App } = await import("../../App");
  const { DataSourceProvider } = await import("../../data/context");
  const { FixtureSource } = await import("../../data/fixtureSource");
  const base = FixtureSource();
  const source = {
    ...base,
    shell: async (h: string) => {
      const r = await base.shell(h);
      if (r.status !== "ok" || !opts.shellEdit) return r;
      return { ...r, figure: { ...r.figure, state: r.figure.state.map((f) => opts.shellEdit!({ ...f }) as unknown as typeof f) } };
    },
    ledger: async (h: string) => {
      if (opts.ledgerRefused) return { status: "refused" as const, refused: true as const, schema_version: null, run_hash: h, ...opts.ledgerRefused };
      const r = await base.ledger(h);
      if (r.status !== "ok" || !opts.ledger) return r;
      return { ...r, figure: { ...r.figure, entries: opts.ledger } };
    },
    methods: async (h: string) => {
      const r = await base.methods(h);
      if (r.status !== "ok" || !opts.methods) return r;
      return { ...r, figure: { ...r.figure, methods: opts.methods } };
    },
  };
  return render(
    <DataSourceProvider source={source}>
      <MemoryRouter initialEntries={[PATH]}>
        <App />
      </MemoryRouter>
    </DataSourceProvider>,
  ).container;
}

const ready = (c: HTMLElement) => waitFor(() => {
  const h1 = c.querySelector("h1.wy-h1");
  if (!h1) throw new Error("not rendered");
  return h1;
}, { timeout: 8000 }); // a cold App import (lazy route chunk) can pass 1 s on a loaded machine

describe("D9 why page (production build)", () => {
  it("renders one h1 and the methods line equal to the DC-16 wording over the run's methods map", async () => {
    const c = await mount();
    await ready(c);
    expect(c.querySelectorAll("h1")).toHaveLength(1);
    const label = c.querySelector(".wy-methods [data-methods-label]")?.textContent ?? "";
    const line = c.querySelector(".wy-methods [data-src='figure:AnswersFile.methods']")?.textContent ?? "";
    const sentence = `${label}: ${line.charAt(0).toLowerCase()}${line.slice(1)}`;
    expect(sentence).toBe(dc16({ demand_ceiling: "synthetic_ceiling@0", option_rule: "synthetic_option@0" }));
    expect(sentence).not.toContain("see provenance"); // DC-12 has not shipped: no suffix, no dead link
  });

  it("orders the methods slots as DC-16 lists them and follows a planted methods map", async () => {
    const methods = { beta_source: "studies@3", demand_ceiling: "bebr_identity@2", option_rule: "max_g@1", extra_slot: "x@9" };
    const c = await mount({ methods });
    await ready(c);
    const line = await waitFor(() => c.querySelector(".wy-methods [data-src='figure:AnswersFile.methods']")?.textContent ?? "");
    expect(`Methods: ${line.charAt(0).toLowerCase()}${line.slice(1)}`).toBe(dc16(methods));
    expect(line).toContain("option_rule max_g@1, demand_ceiling bebr_identity@2, beta_source studies@3, extra_slot x@9");
  });

  it("the cannot-tell lines are the headline Figure's cannot_say: plant a change and the page changes", async () => {
    const c = await mount({ shellEdit: (f) => ({ ...f, cannot_say: ["Planted line one (synthetic).", "R-01 · field · clause (synthetic)"] }) });
    await ready(c);
    const lines = [...c.querySelectorAll(".wy-cannot [data-src='figure:StateFigure.cannot_say']")].map((p) => p.textContent);
    expect(lines).toEqual(["Planted line one (synthetic).", "R-01 · field · clause (synthetic)"]);
    expect(c.querySelector(".wy-cannot")?.textContent).not.toContain("Synthetic numbers for tests only");
  });

  it("an empty cannot_say list leaves the box out, never template text", async () => {
    const c = await mount({ shellEdit: (f) => ({ ...f, cannot_say: [] }) });
    await ready(c);
    expect(c.querySelector(".wy-cannot")).toBeNull();
  });

  it("V30 (A2-1): a planted ledger shows its rows and the count over those same rows, x of N clauses modelled", async () => {
    const row = (id: string, status: string) => ({ clause_id: id, citation: `Synthetic Sec. ${id}`, rule_ids: "", rules_proposed: 1, pending: 0, rejected_by_verifier: 0, approved: 1, edited: 0, rejected_by_reviewer: 0, status });
    const c = await mount({ ledger: [row("1", "modelled by R-1"), row("2", "no rule proposed: human check"), row("3", "modelled by R-3")] });
    await ready(c);
    const ledger = await waitFor(() => {
      const el = c.querySelector(".wy-ledger [data-src='ledger:count']");
      if (!el) throw new Error("no count yet");
      return c.querySelector(".wy-ledger") as HTMLElement;
    });
    expect(ledger.querySelector("[data-src='ledger:count']")?.textContent).toBe("2 of 3 clauses modelled");
    expect(ledger.querySelectorAll("[role='row'][data-row]")).toHaveLength(3);
    expect(ledger.querySelectorAll("[data-src='ledger:status']")).toHaveLength(3);
  });

  // Lead fix 2 after 7c9c6ea (checker note a): a published ledger that fails its check says so; a run that publishes none is not computed.
  it("a published ledger refused by its check says the file failed its check, never not computed", async () => {
    const c = await mount({ ledgerRefused: {} });
    await ready(c);
    const ledger = await waitFor(() => c.querySelector(".wy-ledger [data-page-state='refused']") as HTMLElement);
    expect(ledger.textContent).toBe("Clause ledger: the published file failed its check, so no rows are shown");
    expect(c.querySelector(".wy-ledger [data-page-state='empty']")).toBeNull();
  });
  it("a run that publishes no ledger (absent) is the not-computed card", async () => {
    const c = await mount({ ledgerRefused: { absent: true } });
    await ready(c);
    const ledger = await waitFor(() => c.querySelector(".wy-ledger [data-page-state='empty']") as HTMLElement);
    expect(ledger.textContent).toBe("Clause ledger: not computed");
  });

  it("a ledger without the ledger columns is the not-computed card; no method checks, local codes table or placeholder outside figma mode", async () => {
    const c = await mount();
    await ready(c);
    const ledger = c.querySelector(".wy-ledger") as HTMLElement;
    expect(ledger.querySelector("[data-page-state='empty']")?.textContent).toBe("Clause ledger: not computed");
    expect(ledger.querySelectorAll("[role='row']")).toHaveLength(0);
    expect(c.querySelector(".wy-checks")).toBeNull();
    expect(c.querySelector(".wy-local")).toBeNull();
    expect(c.textContent).not.toMatch(/x of N|r0xx|R-xx|City of Gainesville|166\.04151|<v>|Δ/);
  });

  it("every rendered value row names a figure.v1.json path (walk)", async () => {
    const c = await mount();
    await ready(c);
    const rows = [...c.querySelectorAll<HTMLElement>("[data-src]")];
    expect(rows.length).toBeGreaterThan(0);
    for (const el of rows) {
      const src = el.dataset.src ?? "";
      expect(src, el.outerHTML).toMatch(/^figure:/);
      expect(inSchema(src.slice("figure:".length)), src).toBe(true);
    }
  });
});

/** Later nodes of a planted d9 fixture: two ledger rows with their counts and one modelled status, the overline and the breadcrumb. */
function plantedLater(clauseB: string): Array<{ key: string; field: string; value: string }> {
  const L = "d9/Frame[0]/Frame[1]/Clause ledger (DC-4)[0]";
  const zeros = (row: number, n: number, v: string) => Array.from({ length: n }, (_, i) => ({ key: `${L}/Frame[${row}]/0[${i}]`, field: "number", value: v }));
  return [
    { key: "d9/Frame[0]/Frame[0]/Statewide drill · HB 1389[0]", field: "number", value: "Statewide drill · HB 0000 (synthetic)" },
    { key: `${L}/Frame[2]/(7)(f)[0]`, field: "number", value: "(9)(a)" },
    { key: `${L}/Frame[2]/166.04151(7)(f)[0]`, field: "number", value: "999.0(9)(a)" },
    ...zeros(2, 5, "7"),
    { key: `${L}/Frame[6]/(7)(a)[0]`, field: "number", value: clauseB },
    { key: `${L}/Frame[6]/166.04151(7)(a)[0]`, field: "number", value: `999.0${clauseB}` },
    ...zeros(6, 3, "4"),
    { key: `${L}/Frame[6]/Frame[0]/modelled by r0xx[0]`, field: "number", value: "modelled by r999" },
  ];
}

async function mountPlanted(clauseB: string): Promise<HTMLElement> {
  vi.doMock("../../fixtures/laterField", () => ({
    laterField: () => undefined,
    laterNodes: (frame: string) => (frame === "d9" ? plantedLater(clauseB) : []),
  }));
  return mount({ figma: true });
}

const rowTexts = (c: HTMLElement) => [...c.querySelectorAll(".wy-ledger [role='row'][data-row]")].map((r) => [...r.querySelectorAll("[role='cell']")].map((x) => x.textContent?.trim()));

describe("D9 why page (Vite mode figma)", () => {
  it("ledger rows render from the fixture's later fields: plant a changed row and the page changes", async () => {
    const a = await mountPlanted("(9)(b)");
    await ready(a);
    const first = await waitFor(() => {
      const r = rowTexts(a);
      if (r.length < 2) throw new Error("rows");
      return r;
    });
    expect(first[0].slice(0, 7)).toEqual(["(9)(a)", "999.0(9)(a)", "7", "7", "7", "7", "7"]);
    const modelled = first.find((r) => r[0] === "(9)(b)");
    expect(modelled).toEqual(["(9)(b)", "999.0(9)(b)", "a", "4", "b", "4", "4", "modelled by r999"]);
    a.remove();
    vi.doUnmock("../../fixtures/laterField");
    const b = await mountPlanted("(9)(c)");
    await ready(b);
    const second = await waitFor(() => {
      const r = rowTexts(b);
      if (!r.some((x) => x[0] === "(9)(c)")) throw new Error("rows");
      return r;
    });
    expect(second.some((r) => r[0] === "(9)(b)")).toBe(false);
  });

  it("a ledger row with no later field renders nothing for it (no invented row)", async () => {
    const c = await mountPlanted("(9)(b)");
    await ready(c);
    const rows = await waitFor(() => {
      const r = rowTexts(c);
      if (r.length < 2) throw new Error("rows");
      return r;
    });
    expect(rows).toHaveLength(2); // only rows 2 and 6 have later fields in the plant
  });

  it("every rendered row maps to a later-fields.json entry with an owner, a figure.v1.json field or a frame placeholder (walk)", async (ctx) => {
    if (!existsSync(LATER) || !existsSync(DESIGN)) ctx.skip(); // clean checkout: pnpm fixtures:design has not run
    const later = JSON.parse(readFileSync(LATER, "utf8")) as Array<{ frame: string; key: string; node?: string; value: string; owner: string }>;
    const design = JSON.parse(readFileSync(DESIGN, "utf8")) as { data: Array<{ key: string; field: string; value: string }> };
    const c = await mount({ figma: true });
    await ready(c);
    await waitFor(() => {
      if (c.querySelectorAll(".wy-ledger [role='row'][data-row]").length < 8) throw new Error("rows");
    });
    const { FRAME_WHY } = await import("./figmaWhy");
    const placeholders = new Set(FRAME_WHY.placeholders);
    const { RESULTS_WHY } = await import("../../content/results");
    const copy = new Set<string>(Object.values(RESULTS_WHY));
    const cells = [...c.querySelectorAll<HTMLElement>("[data-src]")];
    // 8 ledger rows x 8 cells, the overline, x of N, 5 cannot_say lines, the methods line, 2 checks x 4 lines, 3 local rows x 6 cells.
    expect(cells.length).toBe(98);
    const seen = new Set<string>();
    for (const el of cells) {
      const src = el.dataset.src ?? "";
      const text = el.textContent ?? "";
      const k = el.dataset.figmaKey ?? "";
      if (src.startsWith("later:")) {
        const e = later.find((x) => x.frame === "d9" && x.node === k);
        expect(e, `${k} has no later-fields entry`).toBeDefined();
        expect(e?.key).toBe(src.slice("later:".length));
        expect(e?.value).toBe(text);
        expect(OWNERS[e!.key], `${e?.key} has no owner`).toBeTruthy();
        expect(e?.owner).toBe(OWNERS[e!.key]);
        seen.add(k);
      } else if (src.startsWith("figure:")) {
        expect(inSchema(src.slice("figure:".length)), src).toBe(true);
        const d = design.data.find((x) => x.key === k);
        expect(d, `${k} not in the design fixture`).toBeDefined();
        expect(`StateFigure.${d?.field}`).toBe(src.slice("figure:".length));
        expect(d?.value).toBe(text);
      } else if (src === "copy") {
        expect(copy.has(text), `"${text}" is no RESULTS_WHY copy`).toBe(true);
      } else {
        expect(src, el.outerHTML).toBe("placeholder");
        expect(placeholders.has(text), `"${text}" is no frame placeholder`).toBe(true);
      }
    }
    // Every d9 later field and every d9 Figure field of the fixture is on the page (nothing dropped, nothing doubled).
    const want = later.filter((x) => x.frame === "d9" && x.node && !/^d9\/(Top bar|Breadcrumb)/.test(x.node)).map((x) => x.node as string);
    expect(want.filter((n) => !seen.has(n))).toEqual([]);
  });
});
