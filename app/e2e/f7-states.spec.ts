// Session F7 (lead decisions of 2026-11-22). F7-9: an unknown path and each workbench path V28b has not built yet show the catch-all
// page (h1 "This page does not exist" and its gloss), never a blank body. F7-11: a browser resource 404 that is the API's honest answer
// (a project with no draft yet) is not a console failure, provided the page renders its stated state; the test asserts that state text.
// Any JS error, uncaught rejection or other console error still fails. Mocked API (page.route, synthetic bodies), both projects.
import { expect, test, type Page, type Route } from "@playwright/test";
import { VOCAB } from "../src/api/vocab";
import { NEW_COPY } from "../src/workbench/copy";

const project = { id: "syn1", title: "Synthetic project", created_at: "2000-01-01T00:00:00Z", label: "synthetic", archived_run_ids: [], bill: null, draft: null, published_run_id: null, rules_versions: [], settings: { summary_enabled: true } };
const summary = { id: "syn1", title: "Synthetic project", created_at: "2000-01-01T00:00:00Z", label: "synthetic", has_bill: false, latest_rules_version: null, published_run_id: null, run_count: 0 };
const API: Record<string, unknown> = {
  "GET /api/projects": [summary],
  "GET /api/projects/syn1": project,
  "GET /api/projects/syn1/rules": [],
  "GET /api/projects/syn1/runs": [],
  "GET /api/jobs": [],
  "GET /api/layers": [],
};

async function mockApi(page: Page): Promise<void> {
  await page.route("**/api/**", async (route: Route) => {
    const req = route.request();
    const key = `${req.method()} ${new URL(req.url()).pathname}`;
    if (key in API) return route.fulfill({ status: 200, json: API[key] });
    if (key === "GET /api/projects/syn1/draft") return route.fulfill({ status: 404, json: { code: "no_draft", reason: "This project has no draft yet.", items: [] } });
    return route.fulfill({ status: 404, json: { code: "not_found", reason: "There is nothing at this address.", items: [] } });
  });
}

/** Console errors and page errors, except the browser's own log of a 404 resource (F7-11). */
function failures(page: Page): string[] {
  const errs: string[] = [];
  page.on("console", (m) => m.type() === "error" && !/Failed to load resource: the server responded with a status of 404/.test(m.text()) && errs.push(m.text()));
  page.on("pageerror", (e) => errs.push(e.message));
  return errs;
}

const NOT_FOUND = VOCAB.terms.page_not_found;
// V28b built /workbench/settings (W8), /workbench/projects/:id/parcels (W7) and /data (W4, layers only), so they leave this list; their
// own e2e (settings-key, parcel-lookup, data-layers) cover them.
for (const path of ["/no-such-page", "/fl/no/such/deep/path", "/workbench/projects/syn1/no-such-section"]) {
  test(`F7-9 ${path}: the catch-all page with its h1 and gloss`, async ({ page }) => {
    const errs = failures(page);
    await mockApi(page);
    await page.goto(path);
    await expect(page.getByRole("heading", { level: 1, name: NOT_FOUND.label })).toBeVisible();
    await expect(page.getByText(NOT_FOUND.gloss)).toBeVisible();
    await expect(page.locator("[data-page-state='not_found']")).toHaveCount(1);
    expect(errs).toEqual([]);
  });
}

for (const path of ["/workbench/projects/syn1/draft", "/workbench/projects/syn1/review"]) {
  test(`F7-11 ${path}: the API's 404 for a missing draft shows the no-draft state and no console failure`, async ({ page }) => {
    const errs = failures(page);
    await mockApi(page);
    await page.goto(path);
    await expect(page.getByText(NEW_COPY.emptyDraft)).toBeVisible();
    expect(errs).toEqual([]);
  });
}
