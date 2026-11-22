// Tests for the ARCH-18 per-route title "Question · County · Bill" (06-DESIGN D-3.3) and the focus move to the route h1.
// Session V28 made them (BN-1): every public route has a question label, the county comes only from the run's validated place list,
// and after each navigation the page h1 has focus.
import { act, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, useNavigate } from "react-router";
import { describe, expect, it } from "vitest";
import App from "../App";
import { SHELL } from "../content/shell";
import { publicRoutes } from "../routes/public";
import { workbenchRoutes } from "../routes/workbench";
import { billOf, countyGeo, questionOf, routeTitle, TITLE_SEP } from "./routeTitle";

const CAFE = "cafe".repeat(16);

describe("routeTitle", () => {
  it("joins Question, County and Bill with a middle dot", () => {
    expect(TITLE_SEP).toBe(" · ");
    expect(routeTitle(SHELL.nav.results, "Alachua", "hb-1339")).toBe(`${SHELL.nav.results} · Alachua · hb-1339`);
  });
  it("drops a missing part and ends with the brand when there is no bill", () => {
    expect(routeTitle(SHELL.nav.how, null, null)).toBe(`${SHELL.nav.how} · ${SHELL.brand}`);
    expect(routeTitle(SHELL.nav.results, null, "hb-1")).toBe(`${SHELL.nav.results} · hb-1`);
    expect(routeTitle(null, null, null)).toBe(SHELL.brand);
  });
  it("names every registered public and workbench route", () => {
    for (const r of [...publicRoutes, ...workbenchRoutes]) {
      const sample = r.path.replace(":bill", "hb-1").replace(":run", "r1").replace(":id", "p1");
      expect(questionOf(sample), r.path).toBeTruthy();
    }
    const labels = publicRoutes.map((r) => questionOf(r.path.replace(":bill", "b").replace(":run", "r")));
    expect(new Set(labels).size).toBe(labels.length);
  });
  it("reads the bill alias only from the Florida and Utah run routes, and only a safe alias", () => {
    expect(billOf("/fl/hb-1339/r1")).toBe("hb-1339");
    expect(billOf("/ut/sb-1/r1/x")).toBeNull();
    expect(billOf("/ut/sb-1/r1")).toBe("sb-1");
    expect(billOf("/how-it-works")).toBeNull();
    expect(billOf(`/fl/${encodeURIComponent("<script>")}/r1`)).toBeNull();
  });
  it("parses ?geo= for a county or a district only", () => {
    expect(countyGeo("county:12001")).toEqual({ kind: "county", fips: "12001" });
    expect(countyGeo("district:synthetic-district-1")).toEqual({ kind: "district", id: "synthetic-district-1" });
    expect(countyGeo("county:1200")).toBeNull();
    expect(countyGeo(null)).toBeNull();
  });
});

function Nav({ to }: { to: string }): React.JSX.Element {
  const go = useNavigate();
  return <button type="button" data-testid="go" onClick={() => go(to)} />;
}

describe("RouteTitle in the app", () => {
  it("sets Question · County · Bill on the county route, the county from the run's place list", async () => {
    render(<MemoryRouter initialEntries={[`/fl/hb-1/r1?geo=county:12001&run_hash=${CAFE}`]}><App /></MemoryRouter>);
    await waitFor(() => expect(document.title).toBe(`${SHELL.nav.results} · Example County A (synthetic) · hb-1`), { timeout: 5000 });
  });
  it("names a district from the place list", async () => {
    render(<MemoryRouter initialEntries={[`/fl/hb-1/r1?geo=district:synthetic-district-1&run_hash=${CAFE}`]}><App /></MemoryRouter>);
    await waitFor(() => expect(document.title).toBe(`${SHELL.nav.results} · Example District 1 (synthetic) · hb-1`), { timeout: 5000 });
  });
  it("leaves the county out for a malformed run_hash (no load, no unvalidated text)", async () => {
    render(<MemoryRouter initialEntries={["/fl/hb-1/r1?geo=county:12001&run_hash=nothex"]}><App /></MemoryRouter>);
    await waitFor(() => expect(document.title).toBe(`${SHELL.nav.results} · hb-1`), { timeout: 5000 });
  });
  it("moves focus to the h1 on a page with no own focus hook, and again after a navigation", async () => {
    render(
      <MemoryRouter initialEntries={["/how-it-works"]}>
        <App />
        <Nav to={`/fl/hb-1/r1/reproduce?run_hash=${CAFE}`} />
      </MemoryRouter>,
    );
    await waitFor(() => expect(document.title).toBe(`${SHELL.nav.how} · ${SHELL.brand}`));
    const h1 = await screen.findByRole("heading", { level: 1 }, { timeout: 5000 });
    await waitFor(() => expect(document.activeElement).toBe(h1));
    await act(async () => screen.getByTestId("go").click());
    await waitFor(() => expect(document.title).toBe(`${SHELL.nav.reproduce} · hb-1`));
    await waitFor(() => {
      const next = screen.getByRole("heading", { level: 1 });
      expect(document.activeElement).toBe(next);
    }, { timeout: 5000 });
  });
});
