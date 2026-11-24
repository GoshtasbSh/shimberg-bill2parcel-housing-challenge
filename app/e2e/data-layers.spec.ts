// W4 Data and methods, Layers tab, on the production build with a mocked API (page.route, synthetic bodies): the layer table with the
// source host, version, steps and registry status, no Create variant run or Add a layer button, the Methods tab by keyboard (variant runs from the CLI or API), axe with
// zero violations in light and dark, and no page-level horizontal scroll. It runs in both projects (1440 and 390 px).
// Session V28b made it (WP2a, lead W4-1 to W4-4); every value is synthetic.
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page, type Route } from "@playwright/test";
import { AXE_TAGS } from "./a11y-checks";

const layer = (over: Record<string, unknown>) => ({
  id: "syn-a", name: "Synthetic A", status: "connected", coverage: "county", snapshot: { date: "2000-01-03", sha256: "a".repeat(64), rows: 3 },
  has_data: true, steps: ["feasibility"], problem: null, known_limits: [], source_url: "https://data.example.test/a.zip", license: "CC0-1.0", ...over,
});
const API: Record<string, unknown> = {
  "GET /api/projects": [],
  "GET /api/projects/syn1": { id: "syn1", title: "Synthetic project", created_at: "2000-01-01T00:00:00Z", label: "synthetic", archived_run_ids: [], bill: null, draft: null, published_run_id: null, rules_versions: [], settings: { summary_enabled: true } },
  "GET /api/projects/syn1/rules": [],
  "GET /api/projects/syn1/runs": [],
  "GET /api/jobs": [],
  "GET /api/methods": {
    equations: [{ title: "Synthetic step one", formula: "g = a / b - 1", body: "A synthetic meaning.", source: "Synthetic source 1" }],
    methods: [{ slot: "option_rule", id: "syn_rule", version: "1.0.0", default: true, formula: "pick = f(g)", gloss: "A synthetic gloss.", sources: ["Synthetic citation"], tests: [] }],
  },
  "GET /api/layers": [
    layer({}),
    layer({ id: "syn-b", name: "Synthetic B", status: "proposed", snapshot: null, has_data: false, steps: ["costs"], source_url: null, known_limits: ["a synthetic limit"] }),
  ],
};

async function mockApi(page: Page): Promise<void> {
  await page.route("**/api/**", async (route: Route) => {
    const req = route.request();
    const key = `${req.method()} ${new URL(req.url()).pathname}`;
    if (key in API) return route.fulfill({ status: 200, json: API[key] });
    return route.fulfill({ status: 404, json: { code: "not_found", reason: "There is nothing at this address.", items: [] } });
  });
}

for (const scheme of ["light", "dark"] as const) {
  test(`W4: the layer table, no variant or add button; axe clean (${scheme})`, async ({ page }) => {
    await mockApi(page);
    await page.emulateMedia({ colorScheme: scheme });
    await page.goto("/workbench/projects/syn1/data");
    const table = page.getByRole("table", { name: /Data layers/ });
    await expect(table.getByRole("row", { name: /Synthetic A/ }).getByText("data.example.test")).toBeVisible();
    await expect(table.getByRole("row", { name: /Synthetic B/ }).getByText("not fetched")).toBeVisible();
    await expect(page.getByRole("button", { name: /variant/i })).toHaveCount(0);
    await expect(page.getByRole("button", { name: /add a layer/i })).toHaveCount(0);
    const res = await new AxeBuilder({ page }).withTags([...AXE_TAGS]).analyze();
    expect(res.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`)).toEqual([]);
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    expect(overflow).toBeLessThanOrEqual(0);
  });
}

test("W4: the Methods tab by arrow key lists the model equations and the registered methods (variant runs from the CLI or the API)", async ({ page }) => {
  await mockApi(page);
  await page.goto("/workbench/projects/syn1/data");
  const layers = page.getByRole("tab", { name: "Layers" });
  await layers.focus();
  await page.keyboard.press("ArrowRight");
  const methods = page.getByRole("tab", { name: "Methods" });
  await expect(methods).toBeFocused();
  await expect(methods).toHaveAttribute("aria-selected", "true");
  await expect(page.getByRole("tabpanel")).toContainText("b2p run variant");
  await expect(page).toHaveURL(/tab=methods/);
});
