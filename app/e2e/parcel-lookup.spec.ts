// W7 Parcel lookup on the production build with a mocked API (page.route, synthetic bodies): search, open a parcel and read its card
// (the A1-7 line, the run's chance before the county ceiling, What changed here and why), axe with zero violations in light and dark, and
// no page-level horizontal scroll; focus into the drawer and back to the search box (V31). Since 2026-11-25 the page searches as the
// user types (GET .../parcels/suggest) and a suggestion opens its parcel. It runs in both projects (1440 and 390 px).
// Session V28b made it (WP3); every value is synthetic.
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page, type Route } from "@playwright/test";
import { AXE_TAGS } from "./a11y-checks";

const RUN = "b".repeat(64);
const A17 = "This is the chance for a lot with these characteristics, not a prediction that this lot will be built.";
const band = (m: number, lo: number, hi: number) => ({ median: m, p10: lo, p90: hi });
const card = {
  line: A17,
  label: "before the county demand ceiling: synthetic label",
  place: { county_fips: "12001", zoning_class: "single_family", zoning_source: "verified", zoning_code: "RSF-1", acres: 0.25, use_code: "0100" },
  sides: [
    { scenario: "today", side: "today", yearly_chance: band(0.01, 0, 0.02), homes_5y: band(0.05, 0, 0.1), adu_5y: band(0, 0, 0), best: null, options: [] },
    { scenario: "synthetic-bill", side: "bill", yearly_chance: band(0.04, 0.02, 0.06), homes_5y: band(0.2, 0.1, 0.3), adu_5y: band(0, 0, 0), best: "duplex", options: [{ option: "duplex", units: 2, valid: true, g_positive_share: 0.7 }] },
  ],
  facts: [{ scenario: "synthetic-bill", side: "bill", option: "duplex", allowed: true, units: 2, value: 400000, cost_hard_soft: 250000, cost_fees: 10000, cost_parking: 0, cost_review: 1000, cost_total: 300000, residual: 100000, proxy: false, missing: null }],
  changes: [{ scenario: "synthetic-bill", in_scope: true, changes: [{ field: "max_units", today: "1", today_kind: "citation", today_source: "own code", bill: "2", rules: [{ rule_id: "S-1", clause: "1(a)", quote: "a synthetic quote" }], direction: null }], fit_limits: [] }],
};
const API: Record<string, unknown> = {
  "GET /api/projects": [],
  "GET /api/projects/syn1": { id: "syn1", title: "Synthetic project", created_at: "2000-01-01T00:00:00Z", label: "synthetic", archived_run_ids: [], bill: null, draft: null, published_run_id: null, rules_versions: [], settings: { summary_enabled: true } },
  "GET /api/projects/syn1/rules": [],
  "GET /api/projects/syn1/runs": [{ run_id: RUN, started_at: "2000-01-02T00:00:00Z", duration_s: 1, scenarios: ["synthetic-bill"], counties: [11], status: "unpublished", stale: false, stale_reasons: [], footer: "" }],
  "GET /api/jobs": [],
  "GET /api/layers": [],
  [`GET /api/projects/syn1/runs/${RUN}`]: { manifest: { scenarios: ["synthetic-bill"], counties: [11] } },
  [`GET /api/projects/syn1/runs/${RUN}/parcels/suggest`]: [{ source: "parcel", label: "1 Synthetic St, Synthville", parcel_id: "SYN-1", co_no: 11, county_fips: "12001", lat: null, lon: null }],
  [`GET /api/projects/syn1/runs/${RUN}/parcels`]: [{ parcel_id: "SYN-1", co_no: 11, county_fips: "12001", address: "1 Synthetic St", city: "Synthville", zip: null }],
  [`GET /api/projects/syn1/runs/${RUN}/parcels/11/SYN-1`]: { parcel_id: "SYN-1", co_no: 11, county_fips: "12001", address: "1 Synthetic St", scenario: "synthetic-bill", results: [], not_computed: [], svg: "", summary: null, label: "synthetic", card },
};

async function mockApi(page: Page): Promise<void> {
  await page.route("**/api/**", async (route: Route) => {
    const req = route.request();
    const key = `${req.method()} ${new URL(req.url()).pathname}`;
    if (key in API) return route.fulfill({ status: 200, json: API[key] });
    return route.fulfill({ status: 404, json: { code: "not_found", reason: "There is nothing at this address.", items: [] } });
  });
}

/** Types into the type-ahead, waits for the suggestion and opens it with Enter. */
async function suggestAndOpen(page: Page): Promise<void> {
  await page.goto("/workbench/projects/syn1/parcels");
  const box = page.getByRole("combobox", { name: "Search parcels by parcel ID or site address" });
  await box.fill("Synthetic");
  await expect(page.getByRole("option", { name: /SYN-1/ })).toBeVisible();
  await box.press("Enter");
}

async function openCard(page: Page): Promise<void> {
  await suggestAndOpen(page);
  await expect(page.getByRole("complementary", { name: "Parcel SYN-1" }).getByText("before the county demand ceiling: synthetic label")).toBeVisible();
}

for (const scheme of ["light", "dark"] as const) {
  test(`W7: search, open a parcel and read its card; axe clean (${scheme})`, async ({ page }) => {
    await mockApi(page);
    await page.emulateMedia({ colorScheme: scheme });
    await openCard(page);
    const drawer = page.getByRole("complementary", { name: "Parcel SYN-1" });
    await expect(drawer.getByText(A17)).toBeVisible();
    await expect(drawer.getByText("yearly chance 4.0% (80% interval 2.0% to 6.0%)")).toBeVisible();
    await expect(drawer.getByText("S-1 · 1(a) · quote")).toBeVisible();
    const res = await new AxeBuilder({ page }).withTags([...AXE_TAGS]).analyze();
    expect(res.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`)).toEqual([]);
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    expect(overflow).toBeLessThanOrEqual(0);
  });
}

// V31 (WCAG 2.4.3, 4.1.3): opening a result moves focus to the drawer heading, Close returns it to that result, and a refused card's
// status is in the drawer after the heading (read next from where focus lands).
test("W7: focus moves into the drawer on open and back to the search box on Close", async ({ page }) => {
  await mockApi(page);
  await suggestAndOpen(page);
  const heading = page.getByRole("heading", { name: "Parcel SYN-1" });
  await expect(heading).toBeFocused();
  await page.getByRole("button", { name: "Close the parcel" }).click();
  await expect(page.getByRole("combobox", { name: "Search parcels by parcel ID or site address" })).toBeFocused();
});

test("W7: a refused card says why in a status the reader reaches after the heading", async ({ page }) => {
  await mockApi(page);
  const path = `/api/projects/syn1/runs/${RUN}/parcels/11/SYN-1`;
  await page.route(`**${path}*`, (route: Route) =>
    route.fulfill({ status: 200, json: { ...(API[`GET ${path}`] as object), card: null, card_note: "A synthetic rules file changed." } }),
  );
  await suggestAndOpen(page);
  const drawer = page.getByRole("complementary", { name: "Parcel SYN-1" });
  await expect(drawer.getByRole("heading", { name: "Parcel SYN-1" })).toBeFocused();
  const status = drawer.getByRole("status");
  await expect(status).toHaveText(/The parcel card is not shown: A synthetic rules file changed\./);
  const after = await drawer.evaluate((el) => {
    const h = el.querySelector("h2");
    const st = el.querySelector('[role="status"]');
    return !!h && !!st && (h.compareDocumentPosition(st) & Node.DOCUMENT_POSITION_FOLLOWING) !== 0;
  });
  expect(after).toBe(true);
});
