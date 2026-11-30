// Playwright checks for the WP1 workbench routes with a mocked API (page.route, synthetic bodies): the no-frame states (pending, empty,
// 500), the switcher and create form by keyboard, axe (V31: zero violations of any impact, V31 tags) in light and dark, a clean console, and no page-level
// horizontal scroll at 390 and 320 px. Session F5 made it (WP1); it runs in both projects of playwright.config.ts (1440 and 390 px).
import AxeBuilder from "@axe-core/playwright";
import { AXE_TAGS } from "./a11y-checks";
import { expect, test, type Page, type Route } from "@playwright/test";

const H = "1".repeat(64);
const project = { id: "syn1", title: "Synthetic project", created_at: "2000-01-01T00:00:00Z", label: "synthetic", archived_run_ids: [], bill: { stored_name: "b.txt", original_name: "pasted text", kind: "text", url: null, bytes: 1, sha256: H, uploaded_at: "2000-01-02T00:00:00Z", metadata: { bill_number: "SB 0", status: "filed" }, warnings: [] }, draft: { rules_id: "syn1", file: "d.yaml", hash: H, compiled_at: "2000-01-03T00:00:00Z", log_file: "l.json" }, published_run_id: null, rules_versions: [], settings: { summary_enabled: true } };
const rule = (id: string, status: string) => ({ id, kind: "parameter", field: "synthetic_field", value: "synthetic value", unit: "none", citation: { clause: "0(a)", line_start: 1, line_end: 2 }, confidence: 0.3, status, note: "Synthetic rule", evidence_quote: "a synthetic quote" });
const draft = { rules_file: { id: "syn1", title: "t", version: "0.0.2", changelog: [], source: { kind: "synthetic", status: "synthetic" }, scope: { applies_to: "state", jurisdictions: ["x"] }, scenario_type: "bill", rules: [rule("S-1", "approved"), rule("S-2", "pending")] }, hash: H, runnable: false, problems: ["S-2 is a synthetic pending rule."], not_consumed: [], counts: { pending: 1, approved: 1, edited: 0, rejected: 0 } };
const summary = { id: "syn1", title: "Synthetic project", created_at: "2000-01-01T00:00:00Z", label: "synthetic", has_bill: true, latest_rules_version: null, published_run_id: null, run_count: 0 };
const job = { id: "j1", kind: "compile", project_id: "syn1", state: "failed", submitted_at: "2000-01-01T00:00:00Z", started_at: "2000-01-01T00:00:00Z", finished_at: "2000-01-01T00:01:00Z", steps: [{ name: "split", count: 3, detail: "3 synthetic clauses", elapsed_s: 1, state: "done" }, { name: "extract", count: 1, detail: "1 of 3", elapsed_s: 2, state: "failed" }], error: { code: "provider_error", reason: "synthetic provider refusal", items: [] } };

type Api = Record<string, unknown>;
const BASE: Api = {
  "GET /api/projects": [summary],
  "GET /api/projects/syn1": project,
  "GET /api/projects/syn1/draft": draft,
  "GET /api/projects/syn1/rules": [],
  "GET /api/projects/syn1/runs": [],
  "GET /api/jobs": [job],
  "GET /api/layers": [],
  "GET /api/projects/syn1/compile/log": { provider: "fake", model: "synthetic-model", status: "failed", steps: [] },
};

async function mockApi(page: Page, api: Api, opts: { status?: number; hold?: boolean } = {}): Promise<void> {
  await page.route("**/api/**", async (route: Route) => {
    const req = route.request();
    const url = new URL(req.url());
    const key = `${req.method()} ${url.pathname}`;
    if (opts.hold) return; // never answered: the pending state stays
    if (opts.status) return route.fulfill({ status: opts.status, json: { code: "internal", reason: "Something went wrong on the server; the log has details.", items: [] } });
    if (key in api) return route.fulfill({ status: req.method() === "POST" ? 201 : 200, json: api[key] });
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
  const ok = await page.evaluate(() => (document.scrollingElement?.scrollWidth ?? 0) <= (document.scrollingElement?.clientWidth ?? 0));
  expect(ok).toBe(true);
}

const ROUTES = ["/workbench/projects/syn1", "/workbench/projects/syn1/draft", "/workbench/projects/syn1/review"];

for (const theme of ["light", "dark"] as const) {
  test.describe(`workbench ${theme}`, () => {
    test.use({ colorScheme: theme });
    for (const path of ROUTES) {
      test(`${path}: axe clean, console clean, no horizontal scroll`, async ({ page }) => {
        const errs = consoleErrors(page);
        await mockApi(page, BASE);
        await page.goto(path);
        await page.evaluate((t) => document.documentElement.setAttribute("data-theme", t), theme);
        await expect(page.locator("[aria-busy='true']")).toHaveCount(0);
        await expect(page.locator("h1").first()).toBeVisible();
        const axe = await new AxeBuilder({ page }).withTags(AXE_TAGS).analyze();
        const bad = axe.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).slice(0, 3).join(", ")}`);
        expect(bad).toEqual([]);
        await noHorizontalScroll(page);
        await page.setViewportSize({ width: 320, height: 800 });
        await noHorizontalScroll(page);
        expect(errs).toEqual([]);
      });
    }
    test("entry: empty list shows the New project form; axe clean", async ({ page }) => {
      await mockApi(page, { "GET /api/projects": [] });
      await page.goto("/workbench");
      await page.evaluate((t) => document.documentElement.setAttribute("data-theme", t), theme);
      await expect(page.getByLabel("Project title")).toBeFocused();
      const axe = await new AxeBuilder({ page }).withTags(AXE_TAGS).analyze();
      expect(axe.violations.map((v) => v.id)).toEqual([]);
      await noHorizontalScroll(page);
    });
  });
}

test("pending state: aria-busy while the API has not answered", async ({ page }) => {
  await mockApi(page, BASE, { hold: true });
  await page.goto("/workbench/projects/syn1");
  await expect(page.locator("[aria-busy='true']").first()).toBeVisible();
});

test("error state: a 500 shows the API's own reason", async ({ page }) => {
  await mockApi(page, BASE, { status: 500 });
  await page.goto("/workbench/projects/syn1");
  await expect(page.getByRole("alert")).toContainText("Something went wrong on the server; the log has details.");
});

test("empty state: a draft with no pending rule (phone card list; the desktop says every rule is decided)", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await mockApi(page, { ...BASE, "GET /api/projects/syn1/draft": { ...draft, rules_file: { ...draft.rules_file, rules: [rule("S-1", "approved")] }, counts: { pending: 0, approved: 1, edited: 0, rejected: 0 } } });
  await page.goto("/workbench/projects/syn1/review");
  await expect(page.getByRole("article", { name: /S-1/ })).toBeVisible();
  await expect(page.getByRole("article", { name: /S-1/ }).getByText("Approved", { exact: true })).toBeVisible();
  await page.setViewportSize({ width: 1440, height: 900 });
  await expect(page.getByText("Every rule decided")).toBeVisible();
});

test("keyboard: the switcher opens, lists projects, reaches New project and its form, and Escape closes it", async ({ page }, info) => {
  test.skip(info.project.name.startsWith("phone"), "the switcher lives in the desktop sidebar; the phone review route has no switcher (WP1)");
  await mockApi(page, { ...BASE, "POST /api/projects": { ...project, id: "syn2", title: "Typed by keyboard" } });
  await page.goto("/workbench/projects/syn1");
  const sw = page.locator("button.wb-proj");
  await sw.focus();
  await page.keyboard.press("Enter");
  await expect(sw).toHaveAttribute("aria-expanded", "true");
  await expect(page.getByRole("list", { name: "Projects" }).getByRole("link", { name: /Synthetic project/ })).toBeVisible();
  await page.keyboard.press("Tab");
  await expect(page.getByRole("link", { name: /Synthetic project/ }).first()).toBeFocused();
  await page.keyboard.press("Tab");
  await expect(page.getByRole("button", { name: "New project" })).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.getByLabel("Project title")).toBeFocused();
  await page.keyboard.type("Typed by keyboard");
  await page.keyboard.press("Tab");
  await expect(page.getByRole("button", { name: "Create project" })).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/workbench\/projects\/syn2$/);
  await sw.focus();
  await page.keyboard.press("Enter");
  await page.keyboard.press("Escape");
  await expect(sw).toHaveAttribute("aria-expanded", "false");
  await expect(sw).toBeFocused();
});
