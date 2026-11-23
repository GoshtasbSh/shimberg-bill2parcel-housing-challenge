// Tests for the route registries: public.tsx concatenates static, results and compare; workbench.tsx is its own list; App composes both.
// Session F1 made them (WP3), so F2 to F5 can add routes in separate files and / and /gallery keep working. Session F2 (WP1) moved "/"
// into the static group (the D1/M1 home page), so the static count is 1 and / shows the D1 heading. Session V28 (BN-3) checks routes/app.ts.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { act, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, useNavigate } from "react-router";
import { describe, expect, it } from "vitest";
import App from "../App";
import { HOME } from "../content/home";
import { VOCAB } from "../api/vocab";
import { appRoutes } from "./app";
import { publicRoutes } from "./public";
import { compareRoutes } from "./public/compare";
import { resultsRoutes } from "./public/results";
import { staticRoutes } from "./public/static";
import { workbenchRoutes } from "./workbench";

describe("route registries", () => {
  it("public.tsx is static + results + compare (F2 WP2: static holds \"/\", D6, D7 and D10; F3 WP1: results holds /fl/:bill/:run; WP3 adds /fl/:bill/:run/why)", () => {
    expect(publicRoutes).toEqual([...staticRoutes, ...resultsRoutes, ...compareRoutes]);
    expect([staticRoutes, resultsRoutes, compareRoutes].map((r) => r.length)).toEqual([4, 2, 3]);
    expect(staticRoutes.map((r) => r.path)).toEqual(["/", "/how-it-works", "/fl/:bill/:run/reproduce", "/ut/:bill/:run"]);
  });
  it("workbench.tsx holds only /workbench routes (Session F5 added them)", () => {
    expect(workbenchRoutes.length).toBeGreaterThan(0);
    for (const r of workbenchRoutes) expect(r.path).toMatch(/^\/workbench(\/|$)/);
  });
  it("App.tsx registers routes/app.ts, which composes both registries outside the static build (Session V28 BN-3)", () => {
    const app = readFileSync(join(__dirname, "..", "App.tsx"), "utf8");
    expect(app).toMatch(/appRoutes/);
    const src = readFileSync(join(__dirname, "app.ts"), "utf8");
    expect(src).toMatch(/publicRoutes/);
    expect(src).toMatch(/workbenchRoutes/);
    expect(appRoutes).toEqual([...publicRoutes, ...workbenchRoutes]);
  });
  it("keeps / working", async () => {
    render(<MemoryRouter initialEntries={["/"]}><App /></MemoryRouter>);
    expect(await screen.findByRole("heading", { level: 1, name: HOME.title }, { timeout: 5000 })).toBeInTheDocument();
  });
  it("moving between two unknown paths returns focus to the catch-all h1 (F7-9, checker LOW)", async () => {
    let go: (to: string) => void = () => {};
    function Nav(): null {
      const navigate = useNavigate();
      go = (to) => void navigate(to);
      return null;
    }
    render(<MemoryRouter initialEntries={["/no-such-page"]}><Nav /><App /></MemoryRouter>);
    const h1 = await screen.findByRole("heading", { level: 1, name: VOCAB.terms.page_not_found.label }, { timeout: 5000 });
    await waitFor(() => expect(h1).toHaveFocus());
    act(() => (document.activeElement as HTMLElement).blur());
    expect(h1).not.toHaveFocus();
    act(() => go("/another-missing-page"));
    await waitFor(() => expect(screen.getByRole("heading", { level: 1, name: VOCAB.terms.page_not_found.label })).toHaveFocus());
  });
  it("the catch-all page's copied link labels equal the shell's (F7-9, first-route bytes)", async () => {
    const { NOT_FOUND_LABELS } = await import("../data/NotFound");
    const { SHELL } = await import("../content/shell");
    expect(NOT_FOUND_LABELS).toEqual({ mainNav: SHELL.mainNav, brand: SHELL.brand, how: SHELL.nav.how });
  });
  // Session F7 (F7-9, lead decision 2026-11-22): an unknown path and each workbench path V28b has not built yet (W4, W4b, W7, W8)
  // render the catch-all page (vocab terms.page_not_found) with its h1 and gloss, never a blank body.
  // V28b built /workbench/settings (W8), /parcels (W7) and /data (W4), so they leave this list (their own tests cover them).
  for (const path of ["/no-such-page", "/workbench/projects/p1/no-such-section"]) {
    it(`${path}: the catch-all page, not a blank body (F7-9)`, async () => {
      render(<MemoryRouter initialEntries={[path]}><App /></MemoryRouter>);
      expect(await screen.findByRole("heading", { level: 1, name: VOCAB.terms.page_not_found.label }, { timeout: 5000 })).toBeInTheDocument();
      expect(screen.getByText(VOCAB.terms.page_not_found.gloss)).toBeInTheDocument();
      expect(document.querySelector("[data-page-state='not_found']")).not.toBeNull();
    });
  }
});
