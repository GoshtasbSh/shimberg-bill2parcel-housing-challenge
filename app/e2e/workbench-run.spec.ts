// Playwright checks for the WP3 workbench routes with a mocked API (page.route, synthetic bodies): W5 /check and W6 /runs/:run in
// light and dark at the project sizes (1440 and 390 px, plus 1280 and 320 px resizes) with axe (V31: zero violations of any impact, V31 tags), a clean console
// and no page-level horizontal scroll, the no-frame states (pending, empty, 500) and a run start that polls the job to W6.
// Session F5 made it (WP3).
import AxeBuilder from "@axe-core/playwright";
import { AXE_TAGS } from "./a11y-checks";
import { expect, test, type Page, type Route } from "@playwright/test";

const H = "1".repeat(64);
const RUN = "7".repeat(64);
const version = { version: "0.1.0", hash: H, file: "r.yaml", note: "synthetic", committed_at: "2000-01-02T00:00:00Z", reviewer: "synthetic" };
const project = { id: "syn1", title: "Synthetic project", created_at: "2000-01-01T00:00:00Z", label: "synthetic", archived_run_ids: [], bill: null, draft: null, published_run_id: null, rules_versions: [version], settings: { summary_enabled: true } };
const runRow = { run_id: RUN, started_at: "2000-01-03T00:00:00Z", duration_s: 1, scenarios: ["syn-rules"], counties: [11], status: "unpublished", stale: false, stale_reasons: [], footer: "synthetic" };
const layer = { id: "syn-layer", name: "synthetic layer", status: "ready", coverage: null, snapshot: null, has_data: true, steps: [], problem: null, known_limits: [] };
const state = (scenario: string, median: number, p10: number, p90: number) => ({ scenario, median, p10, p90, funnel: [], buildout: [], tornado: [], top_driver: null, pooled_gate_passed: false, excluded_counties: [], excluded_parcel_share: null });
const manifest = { run_id: RUN, engine_version: "0.0.0", git_commit: null, rules: { id: "syn-rules", version: "0.1.0", hash: H }, assumptions: { id: "syn-a", version: "0.0.1", hash: H }, layer_snapshots: [], data_snapshot_date: "2000-01-01", scenarios: ["syn-rules", "syn-benchmark"], geography: "county_fips", horizon_years: 5, draws: 16, seed: 7, outcome_metric: "permits_authorized", started_at: "2000-01-03T00:00:00Z", duration_s: 1, status: "unpublished", counties: [11], outputs: {}, inputs: [] };
const county = { scenario: "syn-rules", county_fips: "12001", median: 12, p10: 2, p90: 30, parcels_affected: 40, newly_feasible: 3, proxy_zoning: false, no_estimate_reason: null, residential_parcels: 50, backtest_pass: null, coverage_tier: "tier_2" };
const runJob = (state: string, extra: Record<string, unknown> = {}) => ({ id: "rj1", kind: "run", project_id: "syn1", state, submitted_at: "2000-01-04T00:00:00Z", started_at: "2000-01-04T00:00:00Z", steps: [], ...extra });

type Reply = { status: number; json: unknown };
type Api = Record<string, unknown | Reply>;
const BASE: Api = {
  "GET /api/projects": [],
  "GET /api/projects/syn1": project,
  "GET /api/projects/syn1/rules": [version],
  "GET /api/projects/syn1/runs": [runRow],
  "GET /api/jobs": [],
  "GET /api/layers": [layer],
  "GET /api/layers/removed": [],
  [`GET /api/projects/syn1/runs/${RUN}/check`]: { stale: true, reasons: ["synthetic input changed"] },
  [`GET /api/projects/syn1/runs/${RUN}`]: { label: "synthetic", manifest, status: "unpublished", stale: false, stale_reasons: [], state: [state("syn-rules", 12, 2, 30), state("syn-benchmark", 5, 1, 9)] },
  [`GET /api/projects/syn1/runs/${RUN}/counties`]: [county],
  [`GET /api/projects/syn1/runs/${RUN}/funnel`]: [{ name: "synthetic stage", count: 3 }],
};
const isReply = (v: unknown): v is Reply => typeof v === "object" && v !== null && "status" in v && "json" in v;

async function mockApi(page: Page, api: Api, opts: { status?: number; hold?: RegExp } = {}): Promise<void> {
  await page.route("**/api/**", async (route: Route) => {
    const req = route.request();
    const url = new URL(req.url());
    const key = `${req.method()} ${url.pathname}`;
    if (opts.hold?.test(url.pathname)) return; // never answered: the pending state stays
    if (opts.status) return route.fulfill({ status: opts.status, json: { code: "internal", reason: "Something went wrong on the server; the log has details.", items: [] } });
    if (key in api) {
      const v = api[key];
      return isReply(v) ? route.fulfill({ status: v.status, json: v.json }) : route.fulfill({ status: 200, json: v });
    }
    return route.fulfill({ status: 404, json: { code: "not_found", reason: "There is nothing at this address.", items: [] } });
  });
}

function consoleErrors(page: Page): string[] {
  const errs: string[] = [];
  page.on("console", (m) => m.type() === "error" && !/Failed to load resource/.test(m.text()) && errs.push(m.text()));
  page.on("pageerror", (e) => errs.push(e.message));
  return errs;
}
async function noHorizontalScroll(page: Page): Promise<void> {
  expect(await page.evaluate(() => (document.scrollingElement?.scrollWidth ?? 0) <= (document.scrollingElement?.clientWidth ?? 0))).toBe(true);
}

const ROUTES = ["/workbench/projects/syn1/check", `/workbench/projects/syn1/runs/${RUN}`];

for (const theme of ["light", "dark"] as const) {
  test.describe(`workbench run routes ${theme}`, () => {
    test.use({ colorScheme: theme });
    for (const path of ROUTES) {
      test(`${path.replace(RUN, ":run")}: axe clean, console clean, no horizontal scroll at the project size, 1280 and 320 px`, async ({ page }) => {
        const errs = consoleErrors(page);
        await mockApi(page, BASE);
        await page.goto(path);
        await page.evaluate((t) => document.documentElement.setAttribute("data-theme", t), theme);
        await expect(page.locator("h1").first()).toBeVisible();
        await expect(page.locator("[aria-busy='true']")).toHaveCount(0);
        const axe = await new AxeBuilder({ page }).withTags(AXE_TAGS).analyze();
        const bad = axe.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).slice(0, 3).join(", ")}`);
        expect(bad).toEqual([]);
        await noHorizontalScroll(page);
        for (const width of [1280, 320]) {
          await page.setViewportSize({ width, height: 800 });
          await noHorizontalScroll(page);
        }
        expect(errs).toEqual([]);
      });
    }
  });
}

for (const path of ROUTES) {
  const name = path.replace(RUN, ":run");
  test(`${name} pending: aria-busy while the API has not answered`, async ({ page }) => {
    await mockApi(page, BASE, { hold: /\/api\/projects\/syn1$/ });
    await page.goto(path);
    await expect(page.locator("[aria-busy='true']").first()).toBeVisible();
    await expect(page.getByText("Loading from the API…")).toBeVisible();
  });
  test(`${name} error: a 500 shows the API's own reason`, async ({ page }) => {
    await mockApi(page, BASE, { status: 500 });
    await page.goto(path);
    await expect(page.getByRole("alert")).toContainText("Something went wrong on the server; the log has details.");
  });
}

test("/check empty: no runs means a first run, no What differs panel", async ({ page }) => {
  await mockApi(page, { ...BASE, "GET /api/projects/syn1/runs": [] });
  await page.goto("/workbench/projects/syn1/check");
  await expect(page.getByText("None: this is the first run")).toBeVisible();
  await expect(page.getByRole("region", { name: /What differs/ })).toHaveCount(0);
});

test("/runs/:run empty: a run with no results for the scenario", async ({ page }) => {
  await mockApi(page, { ...BASE, [`GET /api/projects/syn1/runs/${RUN}`]: { label: "s", manifest, status: "unpublished", stale: false, stale_reasons: [], state: [] }, [`GET /api/projects/syn1/runs/${RUN}/counties`]: [] });
  await page.goto(`/workbench/projects/syn1/runs/${RUN}`);
  await expect(page.getByText("This run has no results for this scenario.")).toBeVisible();
  await page.getByRole("tab", { name: "Counties" }).click(); // the map-first layout (2026-11-25) holds the county table in a tab
  await expect(page.getByText("No county rows for this scenario.")).toBeVisible();
});

test("/check: a 409 run_blocked lists the items verbatim; a 202 polls the job and opens W6", async ({ page }) => {
  let posts = 0;
  const items = ["no_parcels: county 11 has no parcels in the store"];
  await mockApi(page, BASE);
  await page.route("**/api/projects/syn1/runs", async (route) => {
    if (route.request().method() !== "POST") return route.fallback();
    expect(route.request().headers()["x-b2p-client"]).toBe("app");
    posts++;
    return posts === 1 ? route.fulfill({ status: 409, json: { code: "run_blocked", reason: "The run cannot start yet.", items } }) : route.fulfill({ status: 202, json: runJob("queued") });
  });
  await page.route("**/api/jobs/rj1", (route) => route.fulfill({ status: 200, json: runJob("done", { result: { run_id: RUN, rules_version: "0.1.0", rules_hash: H } }) }));
  await page.goto("/workbench/projects/syn1/check");
  await page.getByRole("button", { name: "Start run" }).click();
  await expect(page.getByRole("alert")).toContainText(items[0]);
  await page.getByRole("button", { name: "Start run" }).click();
  await expect(page).toHaveURL(new RegExp(`/workbench/projects/syn1/runs/${RUN}$`));
  await expect(page.getByText("About 12 more homes; in 8 of 10 futures between 2 and 30.")).toBeVisible();
});
